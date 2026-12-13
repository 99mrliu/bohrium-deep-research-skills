#!/usr/bin/env python3
"""Recover, index, search, and render a document library using the stdlib."""

from __future__ import annotations

import argparse
import csv
import hashlib
import html
import json
import os
import re
import shutil
import subprocess
import sys
import urllib.parse
import zipfile
from collections import defaultdict
from html.parser import HTMLParser
from pathlib import Path
from typing import Any
from xml.etree import ElementTree as ET

SCHEMA_VERSION = "recovery-search-indexer/1.0"
CONTROL_NAMES = {"case.json", "task.md", "curated.json"}
TEXT_SUFFIXES = {
    ".txt", ".md", ".csv", ".tsv", ".json", ".xml", ".html", ".htm",
    ".yaml", ".yml", ".log", ".py", ".js", ".css", ".sql", ".ini",
}
QUERY_KEYS = ("query", "question", "q", "search", "text", "prompt")
QUESTION_CONTAINER_KEYS = {
    "questions", "queries", "searches", "search_requests",
    "retrieval_requests", "asks",
}
NOTE_KEYS = {"administrative_notes", "admin_notes", "version_notes"}
STOPWORDS = {
    "a", "an", "and", "are", "as", "at", "be", "by", "for", "from",
    "in", "is", "it", "of", "on", "or", "that", "the", "this", "to",
    "what", "when", "where", "which", "who", "with",
}
CORE_RESULT_FIELDS = {
    "case_id", "schema_version", "status", "partial", "summary", "documents",
    "searches", "operations", "input_inventory", "output_files",
    "administrative_notes", "alias_index", "warnings", "errors", "skipped",
    "uncertainties", "unresolved_contract_fields", "verification",
}


class RecoveryError(Exception):
    """An input or materialization error that must produce a nonzero exit."""


class VerificationError(RecoveryError):
    """A generated artifact failed internal verification."""


def read_json(path: Path) -> Any:
    try:
        with path.open("r", encoding="utf-8-sig") as handle:
            return json.load(handle)
    except FileNotFoundError as exc:
        raise RecoveryError(f"Required JSON file is missing: {path}") from exc
    except (OSError, UnicodeError, json.JSONDecodeError) as exc:
        raise RecoveryError(f"Cannot read JSON {path}: {exc}") from exc


def is_within(path: Path, root: Path) -> bool:
    return path == root or root in path.parents


def safe_path(root: Path, relative: str) -> Path:
    if not isinstance(relative, str) or not relative.strip():
        raise RecoveryError("An output path must be a nonempty relative string")
    candidate = Path(relative)
    if candidate.is_absolute() or ".." in candidate.parts:
        raise RecoveryError(f"Unsafe relative path: {relative!r}")
    resolved_root = root.resolve()
    resolved = (resolved_root / candidate).resolve()
    if not is_within(resolved, resolved_root):
        raise RecoveryError(f"Path escapes its permitted root: {relative!r}")
    return resolved


def write_text(root: Path, relative: str, text: str) -> str:
    path = safe_path(root, relative)
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = safe_path(root, relative + ".tmp")
    with temporary.open("w", encoding="utf-8", newline="\n") as handle:
        handle.write(text)
    os.replace(temporary, path)
    return relative


def write_json(root: Path, relative: str, value: Any) -> str:
    return write_text(root, relative, json.dumps(value, ensure_ascii=False, indent=2) + "\n")


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for block in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def sha256_text(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def add_once(items: list[Any], value: Any) -> None:
    if value not in items:
        items.append(value)


def slug(value: Any, fallback: str) -> str:
    text = str(value or "").strip().lower()
    text = re.sub(r"[^a-z0-9._-]+", "-", text).strip("-.")
    return (text or fallback)[:80]


def clean_filename(value: Any, fallback: str) -> str:
    name = str(value or "").strip()
    if not name:
        name = fallback
    if name in {".", ".."} or "/" in name or "\\" in name or "\x00" in name:
        raise RecoveryError(f"Unsafe canonical filename: {name!r}")
    name = re.sub(r"[\r\n\t]+", " ", name).strip()
    return name[:180]


def contract_specs(contract: Any) -> dict[str, dict[str, Any]]:
    """Return field descriptors from mapping, list, or JSON-schema-like contracts."""
    if contract is None:
        return {}
    if isinstance(contract, list):
        specs: dict[str, dict[str, Any]] = {}
        for entry in contract:
            if isinstance(entry, str):
                specs[entry] = {}
            elif isinstance(entry, dict):
                name = next((entry.get(k) for k in ("name", "key", "field", "id") if entry.get(k)), None)
                if name:
                    specs[str(name)] = dict(entry)
        return specs
    if not isinstance(contract, dict):
        return {}
    if isinstance(contract.get("properties"), dict):
        specs = {str(k): dict(v) if isinstance(v, dict) else {} for k, v in contract["properties"].items()}
        for name in contract.get("required", []):
            specs.setdefault(str(name), {})
        return specs
    if "fields" in contract:
        return contract_specs(contract["fields"])
    for key in ("required_fields", "required"):
        if key in contract and set(contract).issubset({key, "description", "type", "$schema"}):
            return contract_specs(contract[key])
    return {str(k): dict(v) if isinstance(v, dict) else {} for k, v in contract.items()}


def default_for_spec(spec: dict[str, Any]) -> Any:
    kind = str(spec.get("type", "")).lower()
    if kind in {"array", "list"}:
        return []
    if kind in {"object", "dict", "mapping"}:
        return {}
    if kind in {"boolean", "bool"}:
        return False
    return None


def expected_kind(spec: dict[str, Any]) -> str:
    return str(spec.get("type", "")).lower()


def initial_result(case_id: Any, specs: dict[str, dict[str, Any]]) -> dict[str, Any]:
    result: dict[str, Any] = {
        "case_id": case_id,
        "schema_version": SCHEMA_VERSION,
        "status": "partial",
        "partial": True,
        "summary": "Run initialized; recovery and indexing have not completed.",
        "documents": [],
        "searches": [],
        "operations": [],
        "input_inventory": [],
        "output_files": [],
        "administrative_notes": [],
        "alias_index": {},
        "warnings": [],
        "errors": [],
        "skipped": [],
        "uncertainties": [],
        "unresolved_contract_fields": [],
        "verification": {},
    }
    for name, spec in specs.items():
        if name not in result:
            result[name] = default_for_spec(spec)
    return result


def inventory_inputs(input_dir: Path, curated_path: Path | None = None) -> tuple[list[dict[str, Any]], list[Path]]:
    inventory: list[dict[str, Any]] = []
    documents: list[Path] = []
    for path in sorted(input_dir.rglob("*"), key=lambda p: p.relative_to(input_dir).as_posix()):
        if not path.is_file() and not path.is_symlink():
            continue
        relative = path.relative_to(input_dir).as_posix()
        role = "control" if relative in CONTROL_NAMES or (curated_path and path.resolve() == curated_path) else "document"
        record: dict[str, Any] = {"input": relative, "role": role, "accounted": True}
        if path.is_symlink():
            record.update({"status": "skipped", "reason": "symbolic links are not followed"})
        else:
            try:
                record.update({"bytes": path.stat().st_size, "sha256": sha256_file(path), "status": "read"})
            except OSError as exc:
                record.update({"status": "error", "reason": str(exc)})
        inventory.append(record)
        if role == "document" and not path.is_symlink() and record["status"] == "read":
            documents.append(path)
    return inventory, documents


def as_list(value: Any) -> list[Any]:
    if value is None:
        return []
    return value if isinstance(value, list) else [value]


def collect_notes(value: Any, key: str = "") -> list[Any]:
    notes: list[Any] = []
    if isinstance(value, dict):
        for child_key, child in value.items():
            if child_key in NOTE_KEYS:
                for note in as_list(child):
                    notes.append(note)
            else:
                notes.extend(collect_notes(child, child_key))
    elif isinstance(value, list):
        for child in value:
            notes.extend(collect_notes(child, key))
    return notes


def note_target(note: Any) -> str | None:
    if not isinstance(note, dict):
        return None
    for key in ("source", "path", "file", "document", "document_id", "doc_id", "target"):
        if note.get(key):
            return str(note[key])
    return None


def note_text(note: Any) -> str:
    if isinstance(note, str):
        return note
    if isinstance(note, dict):
        for key in ("note", "text", "description", "decision", "version_note"):
            if note.get(key):
                return str(note[key])
    return json.dumps(note, ensure_ascii=False, sort_keys=True)


def document_specs(case: dict[str, Any], curated: dict[str, Any]) -> list[dict[str, Any]]:
    specs: list[dict[str, Any]] = []
    for container in (case, curated):
        for key in ("documents", "files"):
            value = container.get(key)
            if isinstance(value, dict):
                for source, entry in value.items():
                    if isinstance(entry, dict):
                        merged = dict(entry)
                        merged.setdefault("source", source)
                        specs.append(merged)
            elif isinstance(value, list):
                specs.extend(dict(entry) for entry in value if isinstance(entry, dict))
    return specs


def spec_source(spec: dict[str, Any]) -> str | None:
    for key in ("source", "path", "file", "relative_path", "input"):
        if spec.get(key):
            return str(spec[key])
    return None


def merge_specs(specs: list[dict[str, Any]], doc_by_source: dict[str, dict[str, Any]], doc_by_id: dict[str, dict[str, Any]]) -> None:
    for spec in specs:
        source = spec_source(spec)
        doc = doc_by_source.get(source or "") if source else None
        if doc is None:
            identifier = spec.get("doc_id") or spec.get("id")
            doc = doc_by_id.get(str(identifier)) if identifier else None
        if doc is None:
            raise RecoveryError(f"Curated/document metadata source does not match an input document: {source or spec}")
        doc["_specs"].append(spec)


def aliases_from_case(case: dict[str, Any], documents: list[dict[str, Any]]) -> None:
    aliases = case.get("aliases")
    if aliases is None:
        return
    for doc in documents:
        doc["_match_names"] = {
            str(doc["doc_id"]).casefold(), doc["source"].casefold(),
            Path(doc["source"]).name.casefold(), Path(doc["source"]).stem.casefold(),
        }
    entries: list[tuple[str, Any]] = []
    if isinstance(aliases, dict):
        entries = [(str(k), v) for k, v in aliases.items()]
    elif isinstance(aliases, list):
        for entry in aliases:
            if isinstance(entry, dict):
                target = entry.get("document") or entry.get("doc_id") or entry.get("source") or entry.get("target")
                if target:
                    entries.append((str(target), entry.get("aliases") or entry.get("alias")))
    for target, values in entries:
        target_fold = target.casefold()
        matched = [doc for doc in documents if target_fold in doc["_match_names"]]
        if not matched:
            # Reverse alias mappings (alias -> document name) are also accepted.
            matched = [doc for doc in documents if any(str(v).casefold() in doc["_match_names"] for v in as_list(values))]
            if matched:
                values = target
        if not matched:
            raise RecoveryError(f"Alias target does not match an input document: {target}")
        for doc in matched:
            doc["aliases"].extend(str(v) for v in as_list(values) if str(v).strip())


def prepare_documents(input_dir: Path, paths: list[Path], case: dict[str, Any], curated: dict[str, Any]) -> list[dict[str, Any]]:
    documents: list[dict[str, Any]] = []
    used_ids: set[str] = set()
    preliminary_specs = document_specs(case, curated)
    specs_by_source: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for spec in preliminary_specs:
        source = spec_source(spec)
        if source:
            specs_by_source[source].append(spec)
    for index, path in enumerate(paths, 1):
        source = path.relative_to(input_dir).as_posix()
        requested_id = None
        for spec in specs_by_source.get(source, []):
            requested_id = requested_id or spec.get("doc_id") or spec.get("id")
        doc_id = slug(requested_id, f"doc-{index:04d}")
        if doc_id in used_ids:
            raise RecoveryError(f"Duplicate curated document id: {doc_id}")
        used_ids.add(doc_id)
        suffix = path.suffix.lower()
        documents.append({
            "doc_id": doc_id,
            "source": source,
            "original_name": path.name,
            "extension": suffix,
            "bytes": path.stat().st_size,
            "sha256": sha256_file(path),
            "aliases": [source, path.name, path.stem],
            "metadata": {},
            "_specs": [],
            "_path": path,
        })
    by_source = {doc["source"]: doc for doc in documents}
    by_id = {doc["doc_id"]: doc for doc in documents}
    merge_specs(preliminary_specs, by_source, by_id)
    aliases_from_case(case, documents)

    all_notes = collect_notes(case) + collect_notes(curated)
    for doc in documents:
        specs = doc["_specs"]
        merged_metadata: dict[str, Any] = {}
        for spec in specs:
            if isinstance(spec.get("metadata"), dict):
                merged_metadata.update(spec["metadata"])
            for key, value in spec.items():
                if key not in {"source", "path", "file", "relative_path", "input", "metadata", "aliases", "notes"} and not key.startswith("_"):
                    merged_metadata.setdefault(key, value)
        doc["metadata"] = merged_metadata
        canonical = next((spec.get("canonical_name") or spec.get("name") for spec in reversed(specs) if spec.get("canonical_name") or spec.get("name")), None)
        doc["canonical_name"] = clean_filename(canonical, doc["original_name"])
        doc["aliases"].append(doc["canonical_name"])
        doc["aliases"].append(doc["doc_id"])
        for spec in specs:
            doc["aliases"].extend(str(v) for v in as_list(spec.get("aliases")) if str(v).strip())
        doc["aliases"] = sorted(set(doc["aliases"]), key=lambda value: (value.casefold(), value))
        category = next((spec.get("category") or spec.get("classification") for spec in reversed(specs) if spec.get("category") or spec.get("classification")), None)
        doc["classification"] = classify_document(doc, category)
        matching_notes = []
        for note in all_notes:
            target = note_target(note)
            if not target or target.casefold() in {name.casefold() for name in doc["aliases"]} or target == doc["source"]:
                matching_notes.append(note)
        for spec in specs:
            matching_notes.extend(as_list(spec.get("notes")))
        doc["administrative_notes"] = [note_text(note) for note in matching_notes]
        doc["version_decision"] = version_decision(doc, specs, matching_notes)
        doc["curated_status"] = next((spec.get("status") for spec in reversed(specs) if spec.get("status")), None)
        doc["recovery_status"] = "pending"
        doc["extraction_status"] = "pending"
        doc["index_status"] = "pending"
        doc["duplicate_of"] = None
        doc.pop("_match_names", None)

    hash_groups: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for doc in documents:
        hash_groups[doc["sha256"]].append(doc)
    for group in hash_groups.values():
        if len(group) < 2:
            continue
        group.sort(key=lambda d: (0 if any(s.get("preferred") or s.get("canonical") for s in d["_specs"]) else 1, d["source"]))
        canonical = group[0]
        for doc in group:
            doc["duplicate_group"] = canonical["doc_id"]
            if doc is not canonical:
                doc["duplicate_of"] = canonical["doc_id"]
    for doc in documents:
        doc.pop("_specs", None)
        doc.pop("_path", None)
    return documents


def classify_document(doc: dict[str, Any], curated: Any) -> dict[str, str]:
    if curated:
        return {"category": str(curated), "basis": "curated metadata"}
    name = doc["original_name"].casefold()
    keyword_categories = (
        (("contract", "agreement"), "agreement"),
        (("policy", "handbook", "procedure"), "policy_or_procedure"),
        (("invoice", "receipt"), "financial_record"),
        (("report", "analysis"), "report"),
        (("letter", "memo", "correspondence"), "correspondence"),
    )
    for keywords, category in keyword_categories:
        if any(keyword in name for keyword in keywords):
            return {"category": category, "basis": "filename heuristic"}
    categories = {
        ".pdf": "pdf_document", ".docx": "word_processing", ".pptx": "presentation",
        ".md": "text", ".txt": "text", ".csv": "tabular", ".tsv": "tabular",
        ".json": "structured_data", ".html": "web_document", ".htm": "web_document",
    }
    return {"category": categories.get(doc["extension"], "other"), "basis": "extension heuristic"}


def version_decision(doc: dict[str, Any], specs: list[dict[str, Any]], notes: list[Any]) -> dict[str, Any]:
    declared = next((spec.get("version") for spec in reversed(specs) if spec.get("version") is not None), None)
    match = re.search(r"(?:^|[^a-z0-9])v(?:er(?:sion)?)?[ ._-]?(\d+(?:\.\d+)*)", doc["original_name"], re.I)
    detected = match.group(1) if match else None
    selected = declared if declared is not None else detected
    current = next((spec[key] for spec in reversed(specs) for key in ("current", "is_current", "preferred") if key in spec), None)
    basis = "curated metadata" if declared is not None else "filename pattern" if detected else "unavailable"
    return {
        "declared_version": str(declared) if declared is not None else None,
        "detected_version": detected,
        "selected_version": str(selected) if selected is not None else None,
        "current_flag": bool(current) if current is not None else None,
        "basis": basis,
        "administrative_note_count": len(notes),
        "scope": "descriptive library decision; not upstream evidence adjudication",
    }


class TextHTMLParser(HTMLParser):
    def __init__(self) -> None:
        super().__init__()
        self.parts: list[str] = []
        self.hidden = 0

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if tag in {"script", "style"}:
            self.hidden += 1
        if tag in {"p", "br", "div", "li", "tr", "h1", "h2", "h3", "section"}:
            self.parts.append("\n")

    def handle_endtag(self, tag: str) -> None:
        if tag in {"script", "style"} and self.hidden:
            self.hidden -= 1
        if tag in {"p", "div", "li", "tr", "h1", "h2", "h3", "section"}:
            self.parts.append("\n")

    def handle_data(self, data: str) -> None:
        if not self.hidden:
            self.parts.append(data)


def extract_docx(path: Path) -> str:
    with zipfile.ZipFile(path) as archive:
        xml = archive.read("word/document.xml")
    root = ET.fromstring(xml)
    namespace = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"
    paragraphs = []
    for paragraph in root.iter(namespace + "p"):
        text = "".join(node.text or "" for node in paragraph.iter(namespace + "t"))
        if text:
            paragraphs.append(text)
    return "\n".join(paragraphs)


def extract_pptx(path: Path) -> str:
    with zipfile.ZipFile(path) as archive:
        names = [name for name in archive.namelist() if re.fullmatch(r"ppt/slides/slide\d+\.xml", name)]
        names.sort(key=lambda name: int(re.search(r"\d+", Path(name).stem).group()))
        slides = []
        for index, name in enumerate(names, 1):
            root = ET.fromstring(archive.read(name))
            text = " ".join(node.text or "" for node in root.iter() if node.tag.endswith("}t"))
            slides.append(f"Slide {index}\n{text}")
    return "\n\n".join(slides)


def extract_text(path: Path) -> tuple[str | None, str, str | None]:
    suffix = path.suffix.lower()
    try:
        if suffix == ".pdf":
            executable = shutil.which("pdftotext")
            if not executable:
                return None, "skipped", "pdftotext is not installed"
            completed = subprocess.run(
                [executable, "-layout", str(path), "-"], capture_output=True, timeout=90, check=False
            )
            if completed.returncode != 0:
                return None, "error", completed.stderr.decode("utf-8", "replace").strip()
            return completed.stdout.decode("utf-8", "replace"), "extracted", "pdftotext -layout"
        if suffix == ".docx":
            return extract_docx(path), "extracted", "stdlib DOCX XML"
        if suffix == ".pptx":
            return extract_pptx(path), "extracted", "stdlib PPTX XML"
        data = path.read_bytes()
        if suffix in {".html", ".htm"}:
            parser = TextHTMLParser()
            parser.feed(data.decode("utf-8-sig"))
            return "".join(parser.parts), "extracted", "stdlib HTML parser"
        if suffix in TEXT_SUFFIXES or (b"\x00" not in data and data):
            try:
                return data.decode("utf-8-sig"), "extracted", "UTF-8 text"
            except UnicodeDecodeError as exc:
                if suffix in TEXT_SUFFIXES:
                    return None, "error", f"UTF-8 decode failed: {exc}"
        return None, "skipped", f"no stdlib extractor for {suffix or 'extensionless binary'}"
    except (OSError, UnicodeError, zipfile.BadZipFile, KeyError, ET.ParseError, subprocess.TimeoutExpired) as exc:
        return None, "error", str(exc)


def public_document(doc: dict[str, Any]) -> dict[str, Any]:
    return {key: value for key, value in doc.items() if not key.startswith("_")}


def recover_and_extract(input_dir: Path, work_dir: Path, output_dir: Path, documents: list[dict[str, Any]], result: dict[str, Any]) -> dict[str, str]:
    text_paths: dict[str, str] = {}
    for doc in documents:
        source = safe_path(input_dir, doc["source"])
        recovered_name = f"{doc['doc_id']}--{slug(Path(doc['original_name']).stem, 'document')}{doc['extension']}"
        recovered_rel = f"documents/{recovered_name}"
        destination = safe_path(output_dir, recovered_rel)
        destination.parent.mkdir(parents=True, exist_ok=True)
        try:
            shutil.copyfile(source, destination)
            if sha256_file(destination) != doc["sha256"]:
                raise RecoveryError(f"Recovered hash mismatch for {doc['source']}")
        except OSError as exc:
            raise RecoveryError(f"Could not recover {doc['source']}: {exc}") from exc
        doc["recovered_path"] = recovered_rel
        doc["recovered_sha256"] = sha256_file(destination)
        doc["recovery_status"] = "recovered"
        result["operations"].append({
            "operation": "recover_copy", "document_id": doc["doc_id"],
            "input": doc["source"], "output": recovered_rel, "status": "completed",
        })
        text, status, detail = extract_text(source)
        if text is not None:
            text = text.replace("\r\n", "\n").replace("\r", "\n")
        doc["extraction_status"] = status
        doc["extractor"] = detail if status == "extracted" else None
        if status != "extracted" or text is None or not text.strip():
            reason = detail or "extracted text is empty"
            if status == "extracted":
                status = "skipped"
                doc["extraction_status"] = status
                reason = "extracted text is empty"
            doc["index_status"] = "skipped"
            doc["extraction_note"] = reason
            add_once(result["skipped"], {"document_id": doc["doc_id"], "source": doc["source"], "stage": "text_extraction", "reason": reason})
            result["operations"].append({"operation": "extract_and_index", "document_id": doc["doc_id"], "status": status, "reason": reason})
            if status == "error":
                add_once(result["errors"], f"Text extraction failed for {doc['source']}: {reason}")
            continue
        work_text = safe_path(work_dir, f"text/{doc['doc_id']}.txt")
        write_text(work_dir, f"text/{doc['doc_id']}.txt", text)
        if work_text.read_text(encoding="utf-8") != text:
            raise RecoveryError(f"Work text verification failed for {doc['doc_id']}")
        text_rel = f"text/{doc['doc_id']}.txt"
        write_text(output_dir, text_rel, text)
        text_paths[doc["doc_id"]] = text_rel
        doc["text_path"] = text_rel
        doc["text_sha256"] = sha256_text(text)
        doc["text_characters"] = len(text)
        doc["index_status"] = "indexed"
        result["operations"].append({
            "operation": "extract_and_index", "document_id": doc["doc_id"],
            "input": doc["source"], "output": text_rel, "status": "completed",
            "extractor": detail, "text_sha256": doc["text_sha256"],
        })
    return text_paths


def collect_queries(value: Any) -> list[dict[str, str]]:
    found: list[dict[str, str]] = []

    def add_entry(entry: Any, fallback_id: str | None = None) -> None:
        if isinstance(entry, str):
            found.append({"id": fallback_id or f"q-{len(found) + 1:03d}", "query": entry})
        elif isinstance(entry, dict):
            query = next((entry.get(k) for k in QUERY_KEYS if isinstance(entry.get(k), str) and entry.get(k).strip()), None)
            if query:
                found.append({"id": str(entry.get("id") or entry.get("question_id") or entry.get("query_id") or fallback_id or f"q-{len(found) + 1:03d}"), "query": query})

    def visit(node: Any, parent_key: str = "") -> None:
        if isinstance(node, dict):
            for key, child in node.items():
                if key in QUESTION_CONTAINER_KEYS:
                    if isinstance(child, dict) and not any(child.get(k) for k in QUERY_KEYS):
                        for mapped_id, entry in child.items():
                            add_entry(entry, str(mapped_id))
                    else:
                        for entry in as_list(child):
                            add_entry(entry)
                elif key in {"question", "query", "q", "search", "prompt"} and isinstance(child, str) and parent_key not in QUESTION_CONTAINER_KEYS:
                    found.append({"id": f"q-{len(found) + 1:03d}", "query": child})
                else:
                    visit(child, key)
        elif isinstance(node, list):
            for child in node:
                visit(child, parent_key)

    visit(value)
    unique: list[dict[str, str]] = []
    seen: set[tuple[str, str]] = set()
    for item in found:
        marker = (item["id"], item["query"])
        if marker not in seen:
            seen.add(marker)
            unique.append(item)
    return unique


def query_tokens(query: str) -> list[str]:
    words = re.findall(r"[^\W_]+", query.casefold(), re.UNICODE)
    meaningful = [word for word in words if word not in STOPWORDS]
    return sorted(set(meaningful or words))


def first_match(text: str, query: str, terms: list[str]) -> tuple[int, int, str] | None:
    candidates = []
    normalized = " ".join(query.split())
    if normalized:
        candidates.append(normalized)
    candidates.extend(sorted(terms, key=lambda term: (-len(term), term)))
    matches = []
    for candidate in candidates:
        match = re.search(re.escape(candidate), text, re.IGNORECASE)
        if match:
            matches.append((match.start(), match.end(), candidate))
    return min(matches, key=lambda item: (item[0], -len(item[2]), item[2])) if matches else None


def make_snippet(text: str, match: tuple[int, int, str] | None, width: int = 360) -> dict[str, Any]:
    if match:
        start, end, matched = match
    else:
        start = end = 0
        matched = ""
    center = (start + end) // 2
    snippet_start = max(0, min(start, center - width // 3))
    snippet_end = min(len(text), max(end, snippet_start + width))
    if snippet_end - snippet_start > width:
        snippet_end = snippet_start + width
    snippet = text[snippet_start:snippet_end]
    return {
        "snippet": snippet,
        "matched_text": text[start:end],
        "matched_term": matched,
        "locator": {
            "char_start": snippet_start,
            "char_end": snippet_end,
            "line_start": text.count("\n", 0, snippet_start) + 1,
            "line_end": text.count("\n", 0, max(snippet_start, snippet_end - 1)) + 1,
            "page": text.count("\f", 0, snippet_start) + 1,
        },
    }


def search_library(documents: list[dict[str, Any]], output_dir: Path, queries: list[dict[str, str]], curated: dict[str, Any], result: dict[str, Any]) -> list[dict[str, Any]]:
    overrides = curated.get("answer_overrides", {})
    if isinstance(overrides, list):
        overrides = {str(entry.get("question_id") or entry.get("id")): entry for entry in overrides if isinstance(entry, dict)}
    if not isinstance(overrides, dict):
        raise RecoveryError("curated answer_overrides must be an object or list")
    doc_by_id = {doc["doc_id"]: doc for doc in documents}
    results = []
    for query_item in queries:
        query_id, query = query_item["id"], query_item["query"]
        terms = query_tokens(query)
        query_fold = " ".join(query.casefold().split())
        candidates = []
        for doc in documents:
            if doc["index_status"] != "indexed":
                continue
            text = safe_path(output_dir, doc["text_path"]).read_text(encoding="utf-8")
            text_fold = text.casefold()
            matched_terms = [term for term in terms if term in text_fold]
            metadata = " ".join([doc["canonical_name"], doc["source"], *doc["aliases"]]).casefold()
            metadata_terms = [term for term in terms if term in metadata]
            alias_hits = [alias for alias in doc["aliases"] if len(alias.strip()) >= 3 and alias.casefold() in query.casefold()]
            phrase_hit = bool(query_fold and query_fold in text_fold)
            coverage = len(matched_terms) / len(terms) if terms else 0.0
            frequency = sum(text_fold.count(term) for term in matched_terms)
            score = round(20 * coverage + min(frequency, 10) + (8 if phrase_hit else 0) + (15 if alias_hits else 0) + 2 * len(metadata_terms), 6)
            if score <= 0:
                continue
            match = first_match(text, query, matched_terms)
            snippet = make_snippet(text, match)
            snippet.update({
                "document_id": doc["doc_id"], "canonical_name": doc["canonical_name"],
                "source": doc["source"], "recovered_path": doc["recovered_path"],
                "text_path": doc["text_path"], "score": score,
                "query_coverage": round(coverage, 6), "matched_terms": matched_terms,
                "matched_metadata_terms": sorted(set(metadata_terms) - set(matched_terms)),
                "matched_aliases": sorted(alias_hits),
            })
            candidates.append(snippet)
        candidates.sort(key=lambda item: (
            -item["score"], -item["query_coverage"],
            1 if doc_by_id[item["document_id"]].get("duplicate_of") else 0,
            0 if doc_by_id[item["document_id"]]["version_decision"].get("current_flag") else 1,
            item["document_id"],
        ))
        passages = candidates[:5]
        grounded = [item for item in passages if item["matched_terms"] or item["matched_text"]]
        answer = None
        answer_status = "unanswered"
        citations = []
        if grounded:
            best_coverage = max(item["query_coverage"] for item in grounded)
            selected = []
            seen_answer_text = set()
            answer_pool = sorted(grounded, key=lambda item: (
                1 if doc_by_id[item["document_id"]].get("duplicate_of") else 0,
                -item["score"],
                0 if doc_by_id[item["document_id"]]["version_decision"].get("current_flag") else 1,
                item["document_id"],
            ))
            for item in answer_pool:
                if item["query_coverage"] < best_coverage:
                    continue
                text_hash = sha256_text(item["snippet"])
                if text_hash in seen_answer_text:
                    continue
                seen_answer_text.add(text_hash)
                selected.append(item)
                if len(selected) == 3:
                    break
            answer = "\n".join(f"[{item['document_id']}] {item['snippet'].strip()}" for item in selected)
            citations = [{"document_id": item["document_id"], "text_path": item["text_path"], "locator": item["locator"], "snippet": item["snippet"]} for item in selected]
            answer_status = "extractive"
        override = overrides.get(query_id)
        if override is not None:
            if not isinstance(override, dict) or not override.get("answer") or not override.get("document_id") or not isinstance(override.get("snippet"), str):
                raise RecoveryError(f"Answer override for {query_id} requires answer, document_id, and snippet")
            target = doc_by_id.get(str(override["document_id"]))
            if not target or target.get("index_status") != "indexed":
                raise RecoveryError(f"Answer override for {query_id} references an unindexed document")
            target_text = safe_path(output_dir, target["text_path"]).read_text(encoding="utf-8")
            start = target_text.find(override["snippet"])
            if start < 0:
                raise RecoveryError(f"Answer override snippet for {query_id} does not match extracted source text")
            passage = make_snippet(target_text, (start, start + len(override["snippet"]), "curated"))
            passage["snippet"] = override["snippet"]
            passage["locator"] = {"char_start": start, "char_end": start + len(override["snippet"]), "line_start": target_text.count("\n", 0, start) + 1, "line_end": target_text.count("\n", 0, max(start, start + len(override["snippet"]) - 1)) + 1, "page": target_text.count("\f", 0, start) + 1}
            passage.update({"document_id": target["doc_id"], "canonical_name": target["canonical_name"], "source": target["source"], "recovered_path": target["recovered_path"], "text_path": target["text_path"], "score": passages[0]["score"] if passages else 0, "query_coverage": passages[0]["query_coverage"] if passages else 0, "matched_terms": [], "matched_metadata_terms": [], "matched_aliases": []})
            passages = [passage] + [item for item in passages if item["document_id"] != target["doc_id"]]
            answer = str(override["answer"])
            answer_status = "curated_with_source_passage"
            citations = [{"document_id": target["doc_id"], "text_path": target["text_path"], "locator": passage["locator"], "snippet": passage["snippet"]}]
        if answer is None:
            add_once(result["uncertainties"], f"No source passage with query-term coverage was retrieved for {query_id}: {query}")
        results.append({
            "question_id": query_id, "query": query,
            "query_terms": terms, "retrieved_document_ids": [item["document_id"] for item in passages],
            "query_coverage": max((item["query_coverage"] for item in passages), default=0.0),
            "passages": passages, "answer_status": answer_status,
            "answer": answer, "citations": citations,
        })
        result["operations"].append({"operation": "deterministic_search", "question_id": query_id, "status": "completed" if answer is not None else "unanswered", "returned_passages": len(passages)})
    return results


def markdown_catalog(case_id: Any, documents: list[dict[str, Any]]) -> str:
    lines = ["# Document catalog", "", f"Case: `{case_id}`", "", "Generated by the synthetic-data-free recovery/index toolkit; source passages remain in the linked files.", "", "| ID | Canonical name | Classification | Version | Status | Recovered source | Extracted text |", "|---|---|---|---|---|---|---|"]
    for doc in documents:
        status = f"recovery={doc['recovery_status']}; index={doc['index_status']}"
        if doc.get("duplicate_of"):
            status += f"; duplicate_of={doc['duplicate_of']}"
        text_link = f"[text]({doc['text_path']})" if doc.get("text_path") else "not extracted"
        canonical_cell = doc["canonical_name"].replace("|", "\\|")
        version_cell = doc["version_decision"]["selected_version"] or "unknown"
        category_cell = doc["classification"]["category"]
        lines.append(f"| {doc['doc_id']} | {canonical_cell} | {category_cell} | {version_cell} | {status} | [source]({doc['recovered_path']}) | {text_link} |")
    lines.extend(["", "Administrative/version notes describe library handling only; they do not adjudicate evidence truth.", ""])
    return "\n".join(lines)


class LinkParser(HTMLParser):
    def __init__(self) -> None:
        super().__init__()
        self.links: list[str] = []

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        for key, value in attrs:
            if key in {"href", "src"} and value:
                self.links.append(value)


def html_catalog(case_id: Any, documents: list[dict[str, Any]], searches: list[dict[str, Any]]) -> str:
    rows = []
    for doc in documents:
        text_link = f'<a href="{html.escape(doc["text_path"], quote=True)}">extracted text</a>' if doc.get("text_path") else "not extracted"
        metadata = html.escape(json.dumps(public_document(doc), ensure_ascii=False, indent=2))
        rows.append(f'<tr class="document" data-search="{html.escape((doc["doc_id"] + " " + doc["canonical_name"] + " " + " ".join(doc["aliases"])).casefold(), quote=True)}"><td>{html.escape(doc["doc_id"])}</td><td>{html.escape(doc["canonical_name"])}<details><summary>metadata/status</summary><pre>{metadata}</pre></details></td><td>{html.escape(doc["classification"]["category"])}</td><td>{html.escape(str(doc["version_decision"]["selected_version"] or "unknown"))}</td><td>{html.escape(doc["index_status"])}</td><td><a href="{html.escape(doc["recovered_path"], quote=True)}">recovered source</a><br>{text_link}</td></tr>')
    search_blocks = []
    for item in searches:
        passages = "".join(f'<li><strong>{html.escape(passage["document_id"])}</strong> <a href="{html.escape(passage["text_path"], quote=True)}">source text</a><pre>{html.escape(passage["snippet"])}</pre><small>{html.escape(json.dumps(passage["locator"], sort_keys=True))}</small></li>' for passage in item["passages"])
        answer = html.escape(item["answer"]) if item["answer"] is not None else "No grounded answer; see uncertainties in result.json."
        search_blocks.append(f'<section class="question"><h2>{html.escape(item["question_id"])}: {html.escape(item["query"])}</h2><p>Status: {html.escape(item["answer_status"])}; query coverage: {item["query_coverage"]:.3f}</p><pre>{answer}</pre><ol>{passages}</ol></section>')
    return f'''<!doctype html>
<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>Recovered document catalog — {html.escape(str(case_id))}</title>
<style>body{{font:15px system-ui,sans-serif;max-width:1200px;margin:2rem auto;padding:0 1rem;color:#17202a}}table{{border-collapse:collapse;width:100%}}th,td{{border:1px solid #ccd;padding:.5rem;text-align:left;vertical-align:top}}input{{width:100%;padding:.7rem;font-size:1rem}}pre{{white-space:pre-wrap;overflow-wrap:anywhere;background:#f5f7fa;padding:.6rem}}details{{font-size:.85rem}}.question{{border-top:2px solid #678;margin-top:2rem}}small{{color:#456}}nav a{{margin-right:1rem}}</style></head>
<body><h1>Recovered document catalog</h1><p>Case: <strong>{html.escape(str(case_id))}</strong>. Static, self-contained rendering; no network assets.</p>
<nav><a href="catalog.json">JSON index</a><a href="catalog.csv">CSV index</a><a href="catalog.md">Markdown index</a><a href="result.json">Run result</a></nav>
<label for="filter">Filter documents and aliases</label><input id="filter" type="search" oninput="filterRows()" placeholder="Type a name or alias">
<table><thead><tr><th>ID</th><th>Canonical name and metadata</th><th>Classification</th><th>Version</th><th>Index status</th><th>Files</th></tr></thead><tbody>{''.join(rows)}</tbody></table>
<h1>Retrieval and grounded answers</h1>{''.join(search_blocks) if search_blocks else '<p>No questions were supplied.</p>'}
<script>function filterRows(){{const q=document.getElementById('filter').value.toLowerCase();document.querySelectorAll('tr.document').forEach(r=>r.hidden=!r.dataset.search.includes(q));}}</script>
</body></html>'''


def render_catalog(output_dir: Path, result: dict[str, Any], documents: list[dict[str, Any]], searches: list[dict[str, Any]]) -> None:
    public_docs = [public_document(doc) for doc in documents]
    write_json(output_dir, "catalog.json", {"schema_version": SCHEMA_VERSION, "case_id": result["case_id"], "documents": public_docs})
    csv_path = safe_path(output_dir, "catalog.csv")
    with csv_path.open("w", encoding="utf-8", newline="") as handle:
        fields = ["doc_id", "source", "canonical_name", "classification", "version", "aliases", "sha256", "recovery_status", "extraction_status", "index_status", "duplicate_of", "recovered_path", "text_path", "metadata"]
        writer = csv.DictWriter(handle, fieldnames=fields)
        writer.writeheader()
        for doc in documents:
            writer.writerow({
                "doc_id": doc["doc_id"], "source": doc["source"], "canonical_name": doc["canonical_name"],
                "classification": doc["classification"]["category"], "version": doc["version_decision"]["selected_version"],
                "aliases": json.dumps(doc["aliases"], ensure_ascii=False), "sha256": doc["sha256"],
                "recovery_status": doc["recovery_status"], "extraction_status": doc["extraction_status"],
                "index_status": doc["index_status"], "duplicate_of": doc.get("duplicate_of"),
                "recovered_path": doc["recovered_path"], "text_path": doc.get("text_path"),
                "metadata": json.dumps(doc["metadata"], ensure_ascii=False, sort_keys=True),
            })
    write_text(output_dir, "catalog.md", markdown_catalog(result["case_id"], documents))
    write_text(output_dir, "index.html", html_catalog(result["case_id"], documents, searches))
    for name in ("catalog.json", "catalog.csv", "catalog.md", "index.html"):
        result["operations"].append({"operation": "render_catalog", "output": name, "status": "completed"})


def verify_link(output_dir: Path, link: str) -> bool:
    if not link or link.startswith("#"):
        return True
    parsed = urllib.parse.urlparse(link)
    if parsed.scheme or parsed.netloc or not parsed.path:
        return False
    path = urllib.parse.unquote(parsed.path)
    try:
        target = safe_path(output_dir, path)
    except RecoveryError:
        return False
    return target.is_file()


def verify_artifacts(output_dir: Path, result: dict[str, Any], documents: list[dict[str, Any]], searches: list[dict[str, Any]], specs: dict[str, dict[str, Any]]) -> dict[str, Any]:
    broken_links = []
    parser = LinkParser()
    parser.feed(safe_path(output_dir, "index.html").read_text(encoding="utf-8"))
    for link in parser.links:
        if not verify_link(output_dir, link):
            broken_links.append(f"index.html: {link}")
    markdown = safe_path(output_dir, "catalog.md").read_text(encoding="utf-8")
    for link in re.findall(r"\[[^]]*\]\(([^)]+)\)", markdown):
        if not verify_link(output_dir, link):
            broken_links.append(f"catalog.md: {link}")
    for doc in documents:
        if not verify_link(output_dir, doc["recovered_path"]):
            broken_links.append(f"catalog.json: {doc['recovered_path']}")
        if doc.get("text_path") and not verify_link(output_dir, doc["text_path"]):
            broken_links.append(f"catalog.json: {doc['text_path']}")
    snippet_errors = []
    passage_count = 0
    for search in searches:
        for passage in search["passages"]:
            passage_count += 1
            text = safe_path(output_dir, passage["text_path"]).read_text(encoding="utf-8")
            locator = passage["locator"]
            if passage["snippet"] not in text or text[locator["char_start"]:locator["char_end"]] != passage["snippet"]:
                snippet_errors.append(f"{search['question_id']}:{passage['document_id']}")
        for citation in search["citations"]:
            if not any(citation["snippet"] == passage["snippet"] and citation["document_id"] == passage["document_id"] for passage in search["passages"]):
                snippet_errors.append(f"citation-not-returned:{search['question_id']}:{citation['document_id']}")
    missing_contract = [name for name in specs if name not in result]
    inventory_ok = bool(result["input_inventory"]) and all(item.get("accounted") and item.get("status") in {"read", "skipped"} for item in result["input_inventory"])
    recovered_ok = all(doc.get("recovery_status") == "recovered" and doc.get("recovered_sha256") == doc.get("sha256") for doc in documents)
    verification = {
        "inputs_accounted": inventory_ok,
        "input_file_count": len(result["input_inventory"]),
        "document_count": len(documents),
        "catalog_links_resolve": not broken_links,
        "broken_links": broken_links,
        "snippets_match_source": not snippet_errors,
        "snippet_errors": snippet_errors,
        "verified_passage_count": passage_count,
        "recovered_hashes_match": recovered_ok,
        "output_contract_keys_exist": not missing_contract,
        "missing_output_contract_keys": missing_contract,
    }
    verification["ok"] = all((inventory_ok, recovered_ok, not broken_links, not snippet_errors, not missing_contract))
    return verification


def mapped_contract_value(name: str, result: dict[str, Any]) -> Any:
    normalized = re.sub(r"[^a-z0-9]", "", name.casefold())
    direct = {
        "status": result["status"], "partial": result["partial"], "ispartial": result["partial"],
        "completed": result["status"] == "complete", "success": result["status"] == "complete",
        "summary": result["summary"], "message": result["summary"],
        "documents": result["documents"], "documentindex": result["documents"], "catalog": result["documents"],
        "libraryindex": result["documents"], "fileindex": result["documents"], "metadata": result["documents"],
        "files": result["documents"], "recoveredfiles": result["documents"],
        "searches": result["searches"], "searchresults": result["searches"], "retrieval": result["searches"],
        "questions": result["searches"], "answers": result["searches"],
        "operations": result["operations"], "recoveryoperations": result["operations"], "indexoperations": result["operations"],
        "operationslog": result["operations"], "changelog": result["operations"],
        "sources": result["input_inventory"], "sourceinventory": result["input_inventory"],
        "versionrelations": [
            {"source": doc["doc_id"], "target": doc["duplicate_of"], "relation": "duplicate_of", "basis": "exact_sha256"}
            for doc in result["documents"] if doc.get("duplicate_of")
        ],
        "verification": result["verification"], "validation": result["verification"],
        "warnings": result["warnings"], "errors": result["errors"], "skipped": result["skipped"],
        "uncertainties": result["uncertainties"], "outputfiles": result["output_files"], "deliverables": result["output_files"],
        "aliases": result["alias_index"], "aliasindex": result["alias_index"],
        "documentcount": len(result["documents"]), "questioncount": len(result["searches"]),
        "catalogpath": "catalog.json", "htmlpath": "index.html", "resultpath": "result.json",
        "caseid": result["case_id"],
    }
    return direct.get(normalized, result.get(name))


def adapt_type(value: Any, name: str, spec: dict[str, Any], result: dict[str, Any]) -> Any:
    kind = expected_kind(spec)
    if kind in {"object", "dict", "mapping"} and isinstance(value, list):
        normalized = re.sub(r"[^a-z0-9]", "", name.casefold())
        if normalized in {"documents", "documentindex", "catalog", "libraryindex", "fileindex", "files", "recoveredfiles"}:
            return {item["doc_id"]: item for item in value}
        if normalized in {"operationslog", "changelog"}:
            return {"events": value, "count": len(value)}
        if normalized in {"sources", "sourceinventory"}:
            return {"files": value, "count": len(value)}
        if normalized == "versionrelations":
            return {"relations": value, "count": len(value)}
        if normalized in {"searches", "searchresults", "retrieval", "questions", "answers"}:
            if normalized == "answers":
                return {item["question_id"]: item["answer"] for item in value}
            return {item["question_id"]: item for item in value}
    return value


def populate_contract(result: dict[str, Any], specs: dict[str, dict[str, Any]]) -> None:
    unresolved = []
    known_names = CORE_RESULT_FIELDS
    for name, spec in specs.items():
        value = adapt_type(mapped_contract_value(name, result), name, spec, result)
        if value is not None or name in known_names:
            result[name] = value
        kind = expected_kind(spec)
        if name not in known_names and (value is None or (kind in {"array", "list", "object", "dict", "mapping"} and not value) or (kind in {"boolean", "bool"} and value is False)):
            unresolved.append(name)
    result["unresolved_contract_fields"] = sorted(unresolved)


def run(args: argparse.Namespace) -> tuple[dict[str, Any], Path, dict[str, dict[str, Any]]]:
    input_dir = Path(args.input).expanduser().resolve()
    work_dir = Path(args.work).expanduser().resolve()
    output_dir = Path(args.output).expanduser().resolve()
    if not input_dir.is_dir():
        raise RecoveryError(f"Input directory does not exist: {input_dir}")
    for first, second, label in ((input_dir, output_dir, "input/output"), (output_dir, input_dir, "output/input"), (input_dir, work_dir, "input/work"), (work_dir, input_dir, "work/input"), (output_dir, work_dir, "output/work"), (work_dir, output_dir, "work/output")):
        if is_within(first, second):
            raise RecoveryError(f"Unsafe {label} directory relationship")
    work_dir.mkdir(parents=True, exist_ok=True)
    output_dir.mkdir(parents=True, exist_ok=True)
    case = read_json(input_dir / "case.json")
    if not isinstance(case, dict):
        raise RecoveryError("case.json must contain a JSON object")
    case_id = case.get("case_id", case.get("id"))
    if case_id is None:
        raise RecoveryError("case.json requires case_id (or id)")
    specs = contract_specs(case.get("output_contract"))
    result = initial_result(case_id, specs)
    args._result = result
    # This early file is deliberately useful even when a later input or render fails.
    write_json(output_dir, "result.json", result)
    # Agent-authored curation belongs in work, never in the read-only input tree.
    # An organizer-supplied INPUT/curated.json remains a supported control file.
    if args.curated:
        curated_path = Path(args.curated).expanduser().resolve()
    elif (work_dir / "curated.json").is_file():
        curated_path = work_dir / "curated.json"
    else:
        curated_path = input_dir / "curated.json"
    curated = read_json(curated_path) if curated_path.is_file() else {}
    if not isinstance(curated, dict):
        raise RecoveryError("curated.json must contain a JSON object")
    if args.curated and not (is_within(curated_path, work_dir) or is_within(curated_path, input_dir)):
        raise RecoveryError("--curated must name a file beneath --work or --input")
    if not (input_dir / "task.md").is_file():
        add_once(result["warnings"], "task.md was not present; case.json and real files were still processed")
    inventory, paths = inventory_inputs(input_dir, curated_path)
    result["input_inventory"] = inventory
    for item in inventory:
        if item["status"] == "error":
            add_once(result["errors"], f"Input could not be read: {item['input']}")
        elif item["status"] == "skipped":
            add_once(result["skipped"], {"source": item["input"], "stage": "inventory", "reason": item["reason"]})
    documents = prepare_documents(input_dir, paths, case, curated)
    text_paths = recover_and_extract(input_dir, work_dir, output_dir, documents, result)
    result["documents"] = [public_document(doc) for doc in documents]
    alias_index: dict[str, list[str]] = defaultdict(list)
    for doc in documents:
        for alias in doc["aliases"]:
            alias_index[alias].append(doc["doc_id"])
    result["alias_index"] = {key: sorted(value) for key, value in sorted(alias_index.items(), key=lambda item: item[0].casefold())}
    result["administrative_notes"] = [note_text(note) for note in collect_notes(case) + collect_notes(curated)]
    queries = collect_queries(case)
    searches = search_library(documents, output_dir, queries, curated, result)
    result["searches"] = searches
    render_catalog(output_dir, result, documents, searches)
    result["output_files"] = ["index.html", "catalog.json", "catalog.csv", "catalog.md", "result.json"] + sorted(doc["recovered_path"] for doc in documents) + sorted(text_paths.values())
    result["verification"] = {}
    populate_contract(result, specs)
    verification = verify_artifacts(output_dir, result, documents, searches, specs)
    result["verification"] = verification
    if not verification["ok"]:
        populate_contract(result, specs)
        write_json(output_dir, "result.json", result)
        raise VerificationError("Artifact verification failed: " + json.dumps(verification, ensure_ascii=False))
    partial_reasons = []
    if result["errors"]:
        partial_reasons.append("one or more inputs or extractors reported errors")
    if result["skipped"]:
        partial_reasons.append("one or more inputs or extraction stages were skipped")
    if any(item["answer"] is None for item in searches):
        partial_reasons.append("one or more questions have no grounded answer")
    if result["unresolved_contract_fields"]:
        partial_reasons.append("custom contract fields require task-specific population")
    result["partial"] = bool(partial_reasons)
    result["status"] = "partial" if partial_reasons else "complete"
    result["summary"] = ("Recovered and indexed the library with explicit limitations: " + "; ".join(partial_reasons)) if partial_reasons else "Recovered, indexed, searched, rendered, and verified the complete library."
    populate_contract(result, specs)
    write_json(output_dir, "result.json", result)
    if result["errors"]:
        raise RecoveryError("One or more input/extraction operations failed; see result.json errors")
    return result, output_dir, specs


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input", required=True, help="Directory containing case.json, task.md, and real files")
    parser.add_argument("--work", required=True, help="Separate directory for intermediate extracted text")
    parser.add_argument("--output", required=True, help="Directory for all recovered files and deliverables")
    parser.add_argument("--curated", help="Optional curated.json beneath WORK (preferred) or INPUT; defaults to WORK then INPUT")
    args = parser.parse_args()
    result: dict[str, Any] | None = None
    output_dir = Path(args.output).expanduser().resolve()
    try:
        result, _, _ = run(args)
        print(json.dumps({"status": result["status"], "partial": result["partial"], "documents": len(result["documents"]), "questions": len(result["searches"]), "output": str(output_dir)}, ensure_ascii=False))
        return 0
    except Exception as exc:
        try:
            if result is None:
                case_id = None
                try:
                    case = read_json(Path(args.input).expanduser().resolve() / "case.json")
                    case_id = case.get("case_id", case.get("id")) if isinstance(case, dict) else None
                    specs = contract_specs(case.get("output_contract")) if isinstance(case, dict) else {}
                except Exception:
                    specs = {}
                result = initial_result(case_id, specs)
            result = getattr(args, "_result", result)
            add_once(result["errors"], f"{type(exc).__name__}: {exc}")
            result["status"] = "error"
            result["partial"] = True
            result["summary"] = "Run failed; see errors and any completed operations. No unverified completion is claimed."
            input_dir = Path(args.input).expanduser().resolve()
            if is_within(output_dir, input_dir) or is_within(input_dir, output_dir):
                raise RecoveryError("Refusing to write an error result into an unsafe input/output relationship")
            output_dir.mkdir(parents=True, exist_ok=True)
            write_json(output_dir, "result.json", result)
        except Exception as report_exc:
            print(f"recovery-search-indexer: {exc}; additionally could not write result.json: {report_exc}", file=sys.stderr)
            return 2
        print(f"recovery-search-indexer: {type(exc).__name__}: {exc}", file=sys.stderr)
        return 3 if isinstance(exc, VerificationError) else 2


if __name__ == "__main__":
    sys.exit(main())
