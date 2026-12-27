#!/usr/bin/env python3
"""Offline, explainable evidence search workbench. Python 3.9+ stdlib only.

The engine retrieves evidence; it never turns a keyword hit into an answer.
"""
from __future__ import annotations

import argparse
import csv
import hashlib
import json
import math
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import unicodedata
from html.parser import HTMLParser
from typing import Any, Dict, Iterable, List, Optional, Sequence, Tuple

ENGINE_VERSION = "annotation-search-workbench/2.0.0-r2"
SCHEMA_VERSION = "1.0"
SUPPORTED = {".md", ".txt", ".csv", ".json", ".jsonl", ".html", ".htm"}
FIELDS = ("body", "title", "path", "metadata", "tags")
TOKEN_PATTERN = r"[a-z0-9]+(?:[_-][a-z0-9]+)*|[\u3400-\u4dbf\u4e00-\u9fff]"
TOKEN_RE = re.compile(TOKEN_PATTERN)
CJK_RE = re.compile(r"[\u3400-\u4dbf\u4e00-\u9fff]+")
VERSION_RE = re.compile(
    r"^(?P<prefix>.*?)(?:[_\-.\s](?:v|ver|version)[_\-.\s]?(?P<num>\d+(?:\.\d+)*))(?P<ext>\.[^.]+)$",
    re.IGNORECASE,
)
EN_STOP = {
    "a", "an", "and", "are", "as", "at", "be", "been", "by", "can", "could",
    "did", "do", "does", "for", "from", "had", "has", "have", "how", "i", "in",
    "into", "is", "it", "its", "may", "of", "on", "or", "our", "should", "that",
    "the", "their", "them", "there", "these", "they", "this", "to", "was", "were",
    "what", "when", "where", "which", "who", "why", "will", "with", "would",
}
CJK_STOP_CHARS = set("的了是在和与或有什么哪吗呢请如何为")
CJK_STOP_BIGRAMS = {
    "什么", "怎么", "怎样", "哪一", "哪个", "哪些", "的是", "了吗", "请问", "如何",
    "为何", "可以", "是否", "一下", "我们", "他们", "这个", "那个",
}
FIELD_WEIGHT = {"body": 10.0, "title": 14.0, "path": 4.0, "metadata": 5.0, "tags": 8.0}
CONFIG_NAMES = {
    "case.json", "task.md", "questions.json", "questions.jsonl", "questions.txt",
    "questions.md", "synonyms.json", "relations.json", "agent_answers.json",
    "result_draft.json", "annotations.json", "annotations.jsonl",
}


class WorkbenchError(Exception):
    """A user-facing command or validation failure."""


def canonical_json(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"))


def write_json(path: Path, value: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value, ensure_ascii=False, sort_keys=True, indent=2) + "\n", encoding="utf-8")


def write_jsonl(path: Path, rows: Iterable[Dict[str, Any]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8", newline="\n") as handle:
        for row in rows:
            handle.write(canonical_json(row) + "\n")


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def normalize(text: Any) -> str:
    value = unicodedata.normalize("NFKC", str(text or "")).casefold()
    return re.sub(r"\s+", " ", value).strip()


def normalized_source_map(text: str) -> Tuple[str, List[Tuple[int, int]]]:
    """Normalize while retaining each output character's source-body span."""
    chars: List[str] = []
    spans: List[Tuple[int, int]] = []
    pending_space: Optional[Tuple[int, int]] = None
    for index, char in enumerate(text):
        if char.isspace():
            if chars and pending_space is None:
                pending_space = (index, index + 1)
            continue
        if pending_space is not None:
            chars.append(" ")
            spans.append(pending_space)
            pending_space = None
        folded = unicodedata.normalize("NFKC", char).casefold()
        for folded_char in folded:
            chars.append(folded_char)
            spans.append((index, index + 1))
    return "".join(chars), spans


def pointer_token(value: Any) -> str:
    return str(value).replace("~", "~0").replace("/", "~1")


def normalize_declared_hash(value: Any) -> Optional[str]:
    if value is None or not str(value).strip():
        return None
    text = str(value).strip().lower()
    for prefix in ("sha256:", "sha-256:"):
        if text.startswith(prefix):
            text = text[len(prefix):].strip()
            break
    return text or None


def json_quote_pointers(value: Any, quote: str, pointer: str = "$", output: Optional[List[str]] = None) -> List[str]:
    output = [] if output is None else output
    wanted = normalize(quote)
    if len(output) >= 20 or not wanted:
        return output
    if isinstance(value, dict):
        for key, child in value.items():
            json_quote_pointers(child, quote, pointer + "." + pointer_token(key), output)
    elif isinstance(value, list):
        for index, child in enumerate(value):
            json_quote_pointers(child, quote, f"{pointer}[{index}]", output)
    elif wanted in normalize(value):
        output.append(pointer)
    return output


def locate_annotation(doc: Dict[str, Any], quote: str, field: str = "body", declared_locator: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    """Return useful source offsets; unresolved/stale data remains an annotation."""
    declared_locator = declared_locator if isinstance(declared_locator, dict) else {}
    text = doc.get("source_body", doc["fields"].get(field, ""))
    result: Dict[str, Any] = {
        "field": field, "offset_basis": "extracted_body_utf8_characters_not_pdf_coordinates",
        "status": "unresolved", "raw_character_start": None, "raw_character_end": None,
        "line_start": None, "line_end": None, "column_start": None,
        "normalized_character_start": None, "normalized_character_end": None,
        "json_pointers": list(declared_locator.get("json_pointers", []))[:20],
        "excerpt": "", "declared": declared_locator,
    }
    if not quote:
        result["hint"] = "No quote supplied; inspect the declared locator in the original document."
        return result
    raw_start = text.find(quote)
    method = "exact_extracted_body"
    if raw_start < 0:
        normalized, spans = normalized_source_map(text)
        wanted = normalize(quote)
        normalized_start = normalized.find(wanted) if wanted else -1
        if normalized_start >= 0 and spans:
            raw_start = spans[normalized_start][0]
            raw_end = spans[normalized_start + len(wanted) - 1][1]
            result["normalized_character_start"] = normalized_start
            result["normalized_character_end"] = normalized_start + len(wanted)
            method = "normalized_nfkc_casefold_whitespace"
        else:
            result["hint"] = "Quote was not found in the current extracted body; retained for manual review, not treated as verified evidence."
            if doc.get("source_path") and Path(doc["source_path"]).suffix.lower() == ".json":
                try:
                    result["json_pointers"] = sorted(set(result["json_pointers"] + json_quote_pointers(load_json(Path(doc["source_path"])), quote)))
                except WorkbenchError:
                    pass
            return result
    else:
        raw_end = raw_start + len(quote)
    result.update({
        "status": "located", "method": method, "raw_character_start": raw_start, "raw_character_end": raw_end,
        "line_start": text.count("\n", 0, raw_start) + 1, "line_end": text.count("\n", 0, raw_end) + 1,
        "column_start": raw_start - (text.rfind("\n", 0, raw_start) + 1) + 1,
        "excerpt": text[max(0, raw_start - 80):min(len(text), raw_end + 120)],
    })
    if doc.get("source_path") and Path(doc["source_path"]).suffix.lower() == ".json":
        try:
            result["json_pointers"] = sorted(set(result["json_pointers"] + json_quote_pointers(load_json(Path(doc["source_path"])), quote)))
        except WorkbenchError:
            pass
    return result


def annotation_candidates(value: Any, pointer: str = "$") -> List[Tuple[Dict[str, Any], str]]:
    if isinstance(value, dict):
        note = value.get("note", value.get("comment", value.get("annotation", value.get("margin_note"))))
        quote = value.get("quote", value.get("target_text", value.get("highlight", "")))
        has_quote = any(key in value for key in ("quote", "target_text", "highlight"))
        if isinstance(note, str) and isinstance(quote, str) and (quote.strip() or isinstance(value.get("locator"), dict)):
            return [(value, pointer)]
        found: List[Tuple[Dict[str, Any], str]] = []
        for key in ("annotations", "notes", "highlights", "records", "items"):
            if key in value:
                found.extend(annotation_candidates(value[key], pointer + "." + pointer_token(key)))
        for key, child in value.items():
            if key not in {"annotations", "notes", "highlights", "records", "items"}:
                found.extend(annotation_candidates(child, pointer + "." + pointer_token(key)))
        return found
    if isinstance(value, list):
        found = []
        for index, child in enumerate(value):
            found.extend(annotation_candidates(child, f"{pointer}[{index}]"))
        return found
    return []


def link_annotations(documents: List[Dict[str, Any]], external: List[Tuple[Dict[str, Any], str, str]]) -> Tuple[List[Dict[str, Any]], List[Dict[str, Any]], List[Dict[str, Any]]]:
    """Build permissive annotation/card backlinks; warnings never suppress a card."""
    by_path = {doc["path"]: doc for doc in documents}
    by_id = {doc["document_id"]: doc for doc in documents}
    rows: List[Tuple[Dict[str, Any], str, str]] = []
    for doc in documents:
        for record, pointer in doc.get("_annotation_records", []):
            rows.append((record, pointer, doc["path"]))
    rows.extend(external)
    annotations: List[Dict[str, Any]] = []
    cards: List[Dict[str, Any]] = []
    issues: List[Dict[str, Any]] = []

    def resolve_doc(record: Dict[str, Any], source_path: str, declared_path: str) -> Optional[Dict[str, Any]]:
        for identifier in (record.get("document_id"), source_path, declared_path):
            value = str(identifier or "").strip()
            if not value:
                continue
            if value in by_id:
                return by_id[value]
            for variant in (value, value.replace("\\", "/").removeprefix("./")):
                if variant in by_path:
                    return by_path[variant]
            for candidate in documents:
                if str(candidate.get("source_path", "")) == value:
                    return candidate
        for identifier in (declared_path, source_path):
            name = Path(str(identifier or "").replace("\\", "/")).name
            matches = [doc for doc in documents if Path(doc["path"]).name == name]
            if name and len(matches) == 1:
                return matches[0]
        return None

    for record, pointer, source_path in rows:
        declared_path = str(record.get("path") or record.get("source_path") or record.get("document") or source_path or "")
        doc = by_id.get(str(record.get("document_id", ""))) or by_path.get(source_path)
        if doc is None:
            doc = resolve_doc(record, source_path, declared_path)
        quote = str(record.get("quote", record.get("target_text", record.get("highlight", ""))))
        note = str(record.get("note", record.get("comment", record.get("annotation", record.get("margin_note", "")))))
        field = str(record.get("field", "body"))
        if field not in FIELDS:
            field = "body"
        declared_locator = record.get("locator") if isinstance(record.get("locator"), dict) else None
        if doc is None:
            # A missing PDF/text layer must not make its annotations disappear.
            # Keep the record and card as explicit review material, but never
            # invent source offsets or a verified source hash for it.
            locator = {
                "field": field, "offset_basis": "extracted_body_utf8_characters_not_pdf_coordinates",
                "status": "unresolved", "raw_character_start": None, "raw_character_end": None,
                "line_start": None, "line_end": None, "column_start": None,
                "normalized_character_start": None, "normalized_character_end": None,
                "json_pointers": list((declared_locator or {}).get("json_pointers", []))[:20],
                "excerpt": "", "declared": declared_locator or {},
                "hint": "Source document was not extracted; declared locator retained for manual review.",
            }
            doc_id = str(record.get("document_id") or "") or None
            declared_hash = normalize_declared_hash(record.get("source_sha256", record.get("sha256")))
            identity = f"{doc_id or 'unextracted:' + declared_path}|{pointer}|{quote}|{note}"
            annotation_id = str(record.get("annotation_id") or ("ann_" + sha256_bytes(identity.encode("utf-8"))[:16]))
            hash_status = "source_not_extracted" if declared_hash else "not_declared"
            annotation = {
                "annotation_id": annotation_id, "source_document": doc_id, "path": declared_path or "<source not extracted>",
                "source_sha256": None, "declared_source_sha256": declared_hash, "source_hash_status": hash_status,
                "container_pointer": pointer, "quote": quote, "note": note, "field": field, "locator": locator,
                "annotation_type": str(record.get("type", record.get("annotation_type", "note"))),
                "color": record.get("color"), "tags": [str(x) for x in record.get("tags", [])] if isinstance(record.get("tags", []), list) else [],
                "verification": {"status": "needs_review", "issues": ["source_not_extracted"]},
            }
            annotations.append(annotation)
            issues.append({
                "annotation_id": annotation_id, "path": annotation["path"], "reason": "source_not_extracted",
                "recovery": "Extract or open the original source at the declared locator; the record and card are retained but remain unresolved.",
            })
            if note.strip():
                card_id = str(record.get("card_id") or ("card_" + sha256_bytes((annotation_id + "|" + note).encode("utf-8"))[:16]))
                cards.append({
                    "card_id": card_id, "claim": note.strip(), "annotation_id": annotation_id,
                    "source_document": doc_id, "path": annotation["path"], "sha256": None,
                    "declared_source_sha256": declared_hash, "source_hash_status": hash_status,
                    "quote": quote, "locator": locator, "verification": annotation["verification"],
                    "tags": annotation["tags"],
                })
            continue
        declared_path = doc["path"]
        locator = locate_annotation(doc, quote, field, declared_locator)
        declared_hash = normalize_declared_hash(record.get("source_sha256", record.get("sha256")))
        hash_status = "not_declared" if not declared_hash else ("verified" if declared_hash == doc["sha256"] else "mismatch")
        issues_here = []
        if locator["status"] != "located":
            issues_here.append("quote_unresolved")
        if hash_status == "mismatch":
            issues_here.append("declared_source_hash_mismatch")
        identity = f"{doc['document_id']}|{pointer}|{quote}|{note}"
        annotation_id = str(record.get("annotation_id") or ("ann_" + sha256_bytes(identity.encode("utf-8"))[:16]))
        annotation = {
            "annotation_id": annotation_id, "source_document": doc["document_id"], "path": doc["path"],
            "source_sha256": doc["sha256"], "declared_source_sha256": declared_hash, "source_hash_status": hash_status,
            "container_pointer": pointer, "quote": quote, "note": note, "field": field, "locator": locator,
            "annotation_type": str(record.get("type", record.get("annotation_type", "note"))),
            "color": record.get("color"), "tags": [str(x) for x in record.get("tags", [])] if isinstance(record.get("tags", []), list) else [],
            "verification": {"status": "needs_review" if issues_here else "located", "issues": issues_here},
        }
        annotations.append(annotation)
        for issue in issues_here:
            issues.append({"annotation_id": annotation_id, "path": doc["path"], "reason": issue, "recovery": "Open the original at the declared locator; the record and card are retained, but do not call the quote verified."})
        if note.strip():
            card_id = str(record.get("card_id") or ("card_" + sha256_bytes((annotation_id + "|" + note).encode("utf-8"))[:16]))
            cards.append({
                "card_id": card_id, "claim": note.strip(), "annotation_id": annotation_id,
                "source_document": doc["document_id"], "path": doc["path"], "sha256": doc["sha256"],
                "declared_source_sha256": declared_hash, "source_hash_status": hash_status,
                "quote": quote, "locator": locator, "verification": annotation["verification"],
                "tags": annotation["tags"],
            })
    annotations.sort(key=lambda row: row["annotation_id"])
    cards.sort(key=lambda row: row["card_id"])
    for doc in documents:
        doc["annotation_ids"] = [row["annotation_id"] for row in annotations if row["source_document"] == doc["document_id"]]
        doc["knowledge_card_ids"] = [row["card_id"] for row in cards if row["source_document"] == doc["document_id"]]
        doc.pop("_annotation_records", None)
    return annotations, cards, issues


def seal_change_records(records: List[Dict[str, Any]], previous_hash: str = "", start_sequence: int = 1) -> List[Dict[str, Any]]:
    """Assign a deterministic, auditable hash chain after replacing/adding events."""
    sealed = []
    previous = previous_hash
    for sequence, original in enumerate(records, start=start_sequence):
        row = {key: value for key, value in original.items() if key not in {"sequence", "previous_hash", "event_hash"}}
        row["sequence"] = sequence
        row["previous_hash"] = previous
        row["event_hash"] = sha256_bytes(canonical_json(row).encode("utf-8"))
        previous = row["event_hash"]
        sealed.append(row)
    return sealed


def verify_change_chain(records: List[Dict[str, Any]]) -> Dict[str, Any]:
    """Verify sequence, previous_hash and event_hash without mutating records."""
    previous = ""
    problems = []
    for sequence, row in enumerate(records, start=1):
        if row.get("sequence") != sequence:
            problems.append(f"sequence {sequence}: got {row.get('sequence')}")
        if row.get("previous_hash") != previous:
            problems.append(f"sequence {sequence}: previous_hash does not match")
        unsigned = {key: value for key, value in row.items() if key not in {"sequence", "previous_hash", "event_hash"}}
        unsigned["sequence"] = sequence
        unsigned["previous_hash"] = previous
        expected = sha256_bytes(canonical_json(unsigned).encode("utf-8"))
        if row.get("event_hash") != expected:
            problems.append(f"sequence {sequence}: event_hash does not match")
        previous = expected
    return {
        "valid": not problems, "events": len(records), "head_event_hash": previous if records else "",
        "problems": problems[:20],
    }


def lexical_tokens(text: str, remove_stopwords: bool = True) -> List[str]:
    result = []
    for match in TOKEN_RE.finditer(text):
        term = match.group(0)
        if remove_stopwords and (term in EN_STOP or (len(term) == 1 and term in CJK_STOP_CHARS)):
            continue
        result.append(term)
    return result


def cjk_bigrams(text: str, remove_stopwords: bool = True) -> List[str]:
    result = []
    for sequence in CJK_RE.findall(text):
        if len(sequence) == 1:
            continue
        for index in range(len(sequence) - 1):
            term = sequence[index:index + 2]
            if remove_stopwords and term in CJK_STOP_BIGRAMS:
                continue
            result.append(term)
    return result


def document_id(relative_path: str) -> str:
    return "doc_" + sha256_bytes(relative_path.encode("utf-8"))[:16]


def safe_relative(path: Path, root: Path) -> str:
    try:
        return path.resolve().relative_to(root.resolve()).as_posix()
    except ValueError as exc:
        raise WorkbenchError(f"Material is outside input root: {path}") from exc


def load_json(path: Path) -> Any:
    try:
        return json.loads(path.read_text(encoding="utf-8-sig"))
    except (OSError, UnicodeError, json.JSONDecodeError) as exc:
        raise WorkbenchError(f"Cannot parse JSON {path}: {exc}") from exc


def load_case(path: Optional[Path]) -> Dict[str, Any]:
    if path is None:
        return {}
    value = load_json(path)
    if not isinstance(value, dict):
        raise WorkbenchError(f"Case file must contain a JSON object: {path}")
    return value


class VisibleHTMLParser(HTMLParser):
    """Extract visible HTML text; scripts/styles and tag attributes are not evidence."""

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.parts: List[str] = []
        self.title_parts: List[str] = []
        self.ignored = 0
        self.in_title = False

    def handle_starttag(self, tag: str, attrs: List[Tuple[str, Optional[str]]]) -> None:
        tag = tag.lower()
        if tag in {"script", "style", "noscript", "template"}:
            self.ignored += 1
        if tag == "title":
            self.in_title = True
        if tag in {"p", "div", "section", "article", "li", "tr", "br", "h1", "h2", "h3"}:
            self.parts.append("\n")

    def handle_endtag(self, tag: str) -> None:
        tag = tag.lower()
        if tag in {"script", "style", "noscript", "template"} and self.ignored:
            self.ignored -= 1
        if tag == "title":
            self.in_title = False
        if tag in {"p", "div", "section", "article", "li", "tr", "h1", "h2", "h3"}:
            self.parts.append("\n")

    def handle_data(self, data: str) -> None:
        if self.ignored:
            return
        if self.in_title:
            self.title_parts.append(data)
        self.parts.append(data)


def flatten_json(value: Any, pointer: str = "$") -> List[str]:
    lines: List[str] = []
    if isinstance(value, dict):
        if not value:
            lines.append(f"{pointer}: {{}}")
        for key in sorted(value):
            child = pointer + "." + str(key).replace(".", "\\.")
            lines.extend(flatten_json(value[key], child))
    elif isinstance(value, list):
        if not value:
            lines.append(f"{pointer}: []")
        for index, child_value in enumerate(value):
            lines.extend(flatten_json(child_value, f"{pointer}[{index}]"))
    else:
        lines.append(f"{pointer}: {canonical_json(value)}")
    return lines


def extract_csv(text: str) -> Tuple[str, Dict[str, Any]]:
    rows = list(csv.reader(text.splitlines()))
    if not rows:
        return "", {"rows": 0, "columns": []}
    headers = rows[0]
    lines = []
    for row_number, row in enumerate(rows[1:], start=2):
        pairs = [f"{headers[i] if i < len(headers) else 'column_' + str(i + 1)}={cell}" for i, cell in enumerate(row)]
        lines.append(f"source_row={row_number} | " + " | ".join(pairs))
    return "\n".join(lines), {"rows": max(0, len(rows) - 1), "columns": headers}


def extract_text(path: Path, raw: bytes, pdf_mode: str, pdftotext: Optional[str]) -> Dict[str, Any]:
    suffix = path.suffix.lower()
    if suffix == ".pdf":
        if pdf_mode != "pdftotext":
            raise WorkbenchError("PDF not extracted; explicitly use --pdf-mode pdftotext")
        if not pdftotext:
            raise WorkbenchError("pdftotext was requested but is unavailable")
        try:
            completed = subprocess.run(
                [pdftotext, "-layout", str(path), "-"],
                stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=60, check=False,
            )
        except (OSError, subprocess.TimeoutExpired) as exc:
            raise WorkbenchError(f"pdftotext failed: {exc}") from exc
        if completed.returncode != 0:
            detail = completed.stderr.decode("utf-8", errors="replace").strip()[:500]
            raise WorkbenchError(f"pdftotext exited {completed.returncode}: {detail}")
        try:
            text = completed.stdout.decode("utf-8")
        except UnicodeDecodeError as exc:
            raise WorkbenchError(f"pdftotext output is not UTF-8: {exc}") from exc
        return {
            "title": path.stem, "body": text, "tags": [], "metadata": {"pages_by_formfeed": text.count("\f") + 1},
            "method": "pdftotext -layout", "warning": "Plain text only; page coordinates and visual annotations are not recovered.",
        }
    try:
        text = raw.decode("utf-8-sig")
    except UnicodeDecodeError as exc:
        raise WorkbenchError(f"Not valid UTF-8 text: {exc}") from exc
    if suffix == ".html" or suffix == ".htm":
        parser = VisibleHTMLParser()
        try:
            parser.feed(text)
            parser.close()
        except Exception as exc:
            raise WorkbenchError(f"HTML parsing failed: {exc}") from exc
        body = "\n".join(line.strip() for line in "".join(parser.parts).splitlines() if line.strip())
        title = " ".join("".join(parser.title_parts).split()) or path.stem
        return {"title": title, "body": body, "tags": [], "metadata": {"visible_text_only": True}, "method": "stdlib HTMLParser"}
    if suffix == ".csv":
        body, metadata = extract_csv(text)
        return {"title": path.stem, "body": body, "tags": [], "metadata": metadata, "method": "stdlib csv; source_row retained"}
    if suffix == ".json":
        try:
            value = json.loads(text)
        except json.JSONDecodeError as exc:
            raise WorkbenchError(f"JSON source parsing failed: {exc}") from exc
        title = value.get("title") if isinstance(value, dict) else None
        tags = value.get("tags", []) if isinstance(value, dict) else []
        if not isinstance(tags, list):
            tags = [tags]
        return {
            "title": str(title or path.stem), "body": "\n".join(flatten_json(value)),
            "tags": [str(item) for item in tags], "metadata": {"json_paths_retained": True}, "method": "stdlib json flattening",
        }
    if suffix == ".jsonl":
        values = []
        for line_number, line in enumerate(text.splitlines(), start=1):
            if not line.strip():
                continue
            try:
                values.append(json.loads(line))
            except json.JSONDecodeError as exc:
                raise WorkbenchError(f"JSONL line {line_number} failed: {exc}") from exc
        return {
            "title": path.stem, "body": "\n".join(f"line={i + 1} | " + " | ".join(flatten_json(value)) for i, value in enumerate(values)),
            "tags": [], "metadata": {"jsonl_records": len(values)}, "method": "stdlib JSONL flattening",
        }
    heading = re.search(r"^\s*#\s+(.+?)\s*$", text, flags=re.MULTILINE)
    return {
        "title": heading.group(1) if heading else path.stem, "body": text, "tags": [],
        "metadata": {"line_count": len(text.splitlines())}, "method": "UTF-8 plain text/Markdown",
    }


def normalize_questions(value: Any, source: str) -> List[Dict[str, Any]]:
    if isinstance(value, dict):
        for key in ("questions", "queries", "searches"):
            if key in value:
                value = value[key]
                break
    if isinstance(value, str):
        rows = [line.strip() for line in value.splitlines() if line.strip()]
    elif isinstance(value, list):
        rows = value
    else:
        raise WorkbenchError(f"Questions must be a list, object, or text: {source}")
    questions = []
    seen = set()
    for index, row in enumerate(rows, start=1):
        if isinstance(row, str):
            item = {"question_id": f"q{index:03d}", "query": row}
        elif isinstance(row, dict):
            item = dict(row)
            query = item.get("query", item.get("question", item.get("text")))
            if not isinstance(query, str) or not query.strip():
                raise WorkbenchError(f"Question {index} has no non-empty query/question/text: {source}")
            item["query"] = query.strip()
            item["question_id"] = str(item.get("question_id", item.get("id", f"q{index:03d}")))
        else:
            raise WorkbenchError(f"Question {index} is neither text nor object: {source}")
        if item["question_id"] in seen:
            raise WorkbenchError(f"Duplicate question_id {item['question_id']}: {source}")
        seen.add(item["question_id"])
        fields = item.get("fields", list(FIELDS))
        if not isinstance(fields, list) or not fields or any(field not in FIELDS for field in fields):
            raise WorkbenchError(f"Question {item['question_id']} has invalid fields; choose from {list(FIELDS)}")
        item["fields"] = fields
        mode = item.get("mode", "auto")
        if mode not in {"auto", "exact", "token", "cjk_bigram"}:
            raise WorkbenchError(f"Question {item['question_id']} has invalid mode {mode}")
        item["mode"] = mode
        item["include_duplicates"] = bool(item.get("include_duplicates", False))
        item["include_superseded"] = bool(item.get("include_superseded", False))
        item["min_score"] = float(item.get("min_score", 2.0))
        questions.append(item)
    return questions


def questions_from_task(path: Path) -> List[Dict[str, Any]]:
    text = path.read_text(encoding="utf-8-sig")
    candidates = []
    for line in text.splitlines():
        stripped = line.strip()
        match = re.match(r"^(?:[-*+]\s+|\d+[.)]\s+|Q\d*[:：]\s*)(.+?[?？])\s*$", stripped, re.IGNORECASE)
        if match:
            candidates.append(match.group(1))
    return normalize_questions(candidates, str(path))


def discover_questions(input_dir: Path, case: Dict[str, Any], explicit: Optional[Path]) -> Tuple[List[Dict[str, Any]], str]:
    if explicit:
        path = explicit.resolve()
        if not path.is_file():
            raise WorkbenchError(f"Questions file does not exist: {path}")
        if path.suffix.lower() == ".jsonl":
            values = [json.loads(line) for line in path.read_text(encoding="utf-8-sig").splitlines() if line.strip()]
            return normalize_questions(values, str(path)), str(path)
        if path.suffix.lower() == ".json":
            return normalize_questions(load_json(path), str(path)), str(path)
        return normalize_questions(path.read_text(encoding="utf-8-sig"), str(path)), str(path)
    for key in ("questions", "queries", "searches"):
        if key in case:
            if isinstance(case[key], str) and (input_dir / case[key]).is_file():
                return discover_questions(input_dir, case, input_dir / case[key])
            if isinstance(case[key], str) and (Path(case[key]).suffix.lower() in {".json", ".jsonl", ".txt", ".md"} or "/" in case[key]):
                raise WorkbenchError(f"Case {key} points to a missing questions file: {input_dir / case[key]}")
            return normalize_questions(case[key], f"case.{key}"), f"case.{key}"
    for name in ("questions.json", "questions.jsonl", "questions.txt", "questions.md"):
        candidate = input_dir / name
        if candidate.is_file():
            return discover_questions(input_dir, case, candidate)
    task = input_dir / "task.md"
    if task.is_file():
        questions = questions_from_task(task)
        if questions:
            return questions, str(task)
    return [], "not_found"


def inventory(materials_dir: Path, max_file_bytes: int) -> Tuple[List[Dict[str, Any]], List[Dict[str, Any]]]:
    entries: List[Dict[str, Any]] = []
    skipped: List[Dict[str, Any]] = []
    for root, dirs, files in os.walk(materials_dir, followlinks=False):
        symlink_dirs = [d for d in dirs if (Path(root) / d).is_symlink()]
        for name in symlink_dirs:
            skipped.append({"path": (Path(root) / name).relative_to(materials_dir).as_posix(), "reason": "symlink_directory_not_followed"})
        dirs[:] = sorted(d for d in dirs if not (Path(root) / d).is_symlink())
        for name in sorted(files):
            path = Path(root) / name
            if path.is_symlink():
                skipped.append({"path": path.relative_to(materials_dir).as_posix(), "reason": "symlink_not_followed"})
                continue
            relative = safe_relative(path, materials_dir)
            try:
                stat = path.stat()
                digest = sha256_file(path)
                readable = os.access(path, os.R_OK)
                entries.append({
                    "path": relative, "source_path": str(path.resolve()), "sha256": digest, "bytes": stat.st_size,
                    "extension": path.suffix.lower(), "readable": readable,
                    "supported": path.suffix.lower() in SUPPORTED or path.suffix.lower() == ".pdf",
                    "oversized": stat.st_size > max_file_bytes,
                })
            except OSError as exc:
                skipped.append({"path": relative, "reason": "inventory_failed", "detail": str(exc)})
    return entries, skipped


def load_synonyms(path: Optional[Path]) -> Tuple[List[List[str]], Dict[str, set]]:
    if path is None:
        return [], {}
    value = load_json(path)
    if isinstance(value, dict):
        value = value.get("synonyms", value.get("groups", []))
    if not isinstance(value, list):
        raise WorkbenchError("Synonyms must be a list of groups or an object with synonyms/groups")
    groups: List[List[str]] = []
    mapping: Dict[str, set] = {}
    for group in value:
        if not isinstance(group, list) or len(group) < 2 or not all(isinstance(x, str) and x.strip() for x in group):
            raise WorkbenchError("Each synonym group needs at least two non-empty strings")
        normalized = sorted(set(normalize(item) for item in group))
        groups.append(normalized)
        for item in normalized:
            mapping.setdefault(item, set()).update(x for x in normalized if x != item)
    return groups, mapping


def make_query_plan(query: str, mode: str, synonyms: Dict[str, set]) -> Dict[str, Any]:
    original = normalize(query)
    exact = [original] if original else []
    tokens = lexical_tokens(original)
    bigrams = cjk_bigrams(original)
    expansions: List[Dict[str, Any]] = []
    extra_tokens: List[str] = []
    extra_bigrams: List[str] = []
    for form in list(exact) + list(tokens):
        for equivalent in sorted(synonyms.get(form, set())):
            expansions.append({"from": form, "to": equivalent})
            if " " in equivalent or CJK_RE.search(equivalent):
                if equivalent not in exact:
                    exact.append(equivalent)
            extra_tokens.extend(lexical_tokens(equivalent))
            extra_bigrams.extend(cjk_bigrams(equivalent))
    tokens = sorted(set(tokens + extra_tokens))[:32]
    bigrams = sorted(set(bigrams + extra_bigrams))[:48]
    exact = exact[:12]
    if mode == "exact":
        tokens, bigrams = [], []
    elif mode == "token":
        exact, bigrams = [], []
    elif mode == "cjk_bigram":
        exact, tokens = [], []
    return {
        "original": original, "mode": mode, "exact": exact, "tokens": tokens, "cjk_bigrams": bigrams,
        "expansions": expansions,
        "tried_forms": ([{"mode": "exact", "forms": exact}] if exact else [])
        + ([{"mode": "token", "forms": tokens}] if tokens else [])
        + ([{"mode": "cjk_bigram", "forms": bigrams}] if bigrams else []),
    }


def build_index(documents: List[Dict[str, Any]]) -> Dict[str, Any]:
    postings: Dict[str, Dict[str, List[List[Any]]]] = {"token": {}, "cjk_bigram": {}}
    counts: Dict[Tuple[str, str, str, str], int] = {}
    for doc in documents:
        for field in FIELDS:
            text = normalize(doc["fields"].get(field, ""))
            for kind, terms in (("token", lexical_tokens(text)), ("cjk_bigram", cjk_bigrams(text))):
                for term in terms:
                    key = (kind, term, doc["document_id"], field)
                    counts[key] = counts.get(key, 0) + 1
    for (kind, term, doc_id, field), count in sorted(counts.items()):
        postings[kind].setdefault(term, []).append([doc_id, field, count])
    return {"schema_version": SCHEMA_VERSION, "normalization": "NFKC+casefold+whitespace-collapse", "postings": postings}


def term_df(index: Dict[str, Any], kind: str, term: str) -> int:
    return len({entry[0] for entry in index["postings"].get(kind, {}).get(term, [])})


def idf(index: Dict[str, Any], kind: str, term: str, total_docs: int) -> float:
    return 1.0 + math.log((total_docs + 1.0) / (term_df(index, kind, term) + 1.0))


def positions_for(text: str, term: str, kind: str) -> List[Tuple[int, int]]:
    if kind == "token":
        return [(m.start(), m.end()) for m in TOKEN_RE.finditer(text) if m.group(0) == term]
    positions = []
    start = 0
    while term:
        found = text.find(term, start)
        if found < 0:
            break
        positions.append((found, found + len(term)))
        start = found + max(1, len(term))
    return positions


def make_snippet(doc: Dict[str, Any], field: str, term_kinds: Dict[str, str], question_id: str) -> Dict[str, Any]:
    normalized = normalize(doc["fields"].get(field, ""))
    positions: List[Tuple[int, int]] = []
    matched_terms = []
    for term, kind in sorted(term_kinds.items()):
        found = positions_for(normalized, term, kind)
        if found:
            positions.extend(found)
            matched_terms.append(term)
    if not positions:
        raise WorkbenchError("Internal error: cannot locate a reported match")
    first = min(start for start, _ in positions)
    last = max(end for _, end in positions if end <= first + 220) if positions else first
    start = max(0, first - 100)
    end = min(len(normalized), max(first + 1, last) + 140)
    if end - start > 420:
        end = start + 420
    snippet = ("…" if start else "") + normalized[start:end] + ("…" if end < len(normalized) else "")
    seed = f"{question_id}|{doc['document_id']}|{field}|{start}|{end}|{snippet}"
    return {
        "snippet_id": "snp_" + sha256_bytes(seed.encode("utf-8"))[:16],
        "field": field, "snippet": snippet, "matched_terms": matched_terms,
        "locator": {
            "field": field, "normalized_character_start": start, "normalized_character_end": end,
            "extracted_line_start": normalized.count("\n", 0, start) + 1,
            "note": "Characters/lines refer to normalized extracted field text; use path+sha256 to verify source.",
        },
    }


def execute_search(
    question: Dict[str, Any], documents: List[Dict[str, Any]], index: Dict[str, Any], synonyms: Dict[str, set],
) -> Dict[str, Any]:
    plan = make_query_plan(question["query"], question["mode"], synonyms)
    selected_fields = question["fields"]
    by_doc: Dict[str, Dict[str, Any]] = {}
    doc_map = {doc["document_id"]: doc for doc in documents}

    def ensure(doc_id: str) -> Dict[str, Any]:
        return by_doc.setdefault(doc_id, {"fields": {}, "score": 0.0})

    for kind in ("token", "cjk_bigram"):
        terms = plan["tokens"] if kind == "token" else plan["cjk_bigrams"]
        for term in terms:
            entries = index["postings"][kind].get(term, [])
            term_idf = idf(index, kind, term, len(documents))
            for doc_id, field, frequency in entries:
                if field not in selected_fields:
                    continue
                field_data = ensure(doc_id)["fields"].setdefault(field, {"terms": {}, "score": 0.0})
                field_data["terms"][term] = kind
                contribution = FIELD_WEIGHT[field] * term_idf * (1.0 + math.log(frequency))
                field_data["score"] += contribution
                by_doc[doc_id]["score"] += contribution
    for term in plan["exact"]:
        if not term:
            continue
        for doc in documents:
            for field in selected_fields:
                text = normalize(doc["fields"].get(field, ""))
                count = text.count(term)
                if count:
                    field_data = ensure(doc["document_id"])["fields"].setdefault(field, {"terms": {}, "score": 0.0})
                    field_data["terms"][term] = "exact"
                    contribution = FIELD_WEIGHT[field] * 3.0 * count
                    field_data["score"] += contribution
                    by_doc[doc["document_id"]]["score"] += contribution
    candidates = []
    for doc_id, match in by_doc.items():
        query_terms = set(plan["tokens"]) | set(plan["cjk_bigrams"])
        matched_query_terms = {term for data in match["fields"].values() for term in data["terms"] if term in query_terms}
        coverage = len(matched_query_terms) / len(query_terms) if query_terms else 0.0
        match["score"] += coverage * 5.0
        if match["score"] < question["min_score"]:
            continue
        best_field = min(match["fields"], key=lambda f: (-match["fields"][f]["score"], FIELDS.index(f)))
        doc = doc_map[doc_id]
        snippet = make_snippet(doc, best_field, match["fields"][best_field]["terms"], question["question_id"])
        reasons = []
        if doc.get("duplicate_of") and not question["include_duplicates"]:
            reasons.append("duplicate")
        if doc.get("superseded_by") and not question["include_superseded"]:
            reasons.append("superseded")
        base = {
            "document_id": doc_id, "path": doc["path"], "source_path": doc["source_path"], "sha256": doc["sha256"],
            "score": round(match["score"], 6), "matched_terms": sorted(
                f"{kind}:{term}" for data in match["fields"].values() for term, kind in data["terms"].items()
            ),
            "version": doc.get("version"), "duplicate_of": doc.get("duplicate_of"),
            "superseded_by": doc.get("superseded_by"),
            "annotation_ids": list(doc.get("annotation_ids", [])),
            "knowledge_card_ids": list(doc.get("knowledge_card_ids", [])),
        }
        if reasons:
            base["suppressed_reasons"] = reasons
            candidates.append(("suppressed", base))
        else:
            base.update(snippet)
            base["field_scores"] = {field: round(data["score"], 6) for field, data in sorted(match["fields"].items())}
            candidates.append(("hit", base))
    hits = sorted((item for kind, item in candidates if kind == "hit"), key=lambda x: (-x["score"], x["path"]))
    suppressed = sorted((item for kind, item in candidates if kind == "suppressed"), key=lambda x: (-x["score"], x["path"]))
    broadening = []
    if not hits:
        if suppressed:
            broadening.append("A match was hidden by version/duplicate policy; enable include_duplicates or include_superseded after reviewing the relation.")
        broadening.extend([
            "Search all fields and try auto mode (exact + lexical tokens + CJK bigrams).",
            "Remove interrogative/stop words and retry distinctive entities, numbers, or quoted exact phrases.",
            "Review tried_forms and add a documented synonym group only when the equivalence is appropriate; no hit is not evidence of absence.",
            "Check extraction limits and source inventory, especially skipped or failed PDF/scanned material.",
        ])
    return {
        "question_id": question["question_id"], "query": question["query"], "mode": question["mode"],
        "fields": selected_fields,
        "filters": {
            "include_duplicates": question["include_duplicates"], "include_superseded": question["include_superseded"],
            "min_score": question["min_score"],
        },
        "query_plan": plan, "tried_forms": plan["tried_forms"], "hits": hits,
        "suppressed_hits": suppressed, "retrieval_status": "hits" if hits else "zero_hits",
        "broadening": broadening, "status": "unanswered", "answer": "", "evidence": [],
        "answer_policy": "Awaiting Agent review of returned snippets; retrieval does not establish a semantic answer.",
    }


def version_number(value: str) -> Tuple[int, ...]:
    return tuple(int(part) for part in value.split("."))


def apply_relations(documents: List[Dict[str, Any]], declared: Dict[str, Any]) -> Tuple[List[Dict[str, Any]], List[Dict[str, Any]]]:
    by_path = {doc["path"]: doc for doc in documents}
    hash_groups: Dict[str, List[Dict[str, Any]]] = {}
    for doc in documents:
        hash_groups.setdefault(doc["sha256"], []).append(doc)
    duplicate_groups = []
    for digest, group in sorted(hash_groups.items()):
        if len(group) < 2:
            continue
        ordered = sorted(group, key=lambda d: d["path"])
        canonical = min(group, key=lambda d: (len(Path(d["path"]).parts), d["path"]))
        for doc in ordered:
            if doc is not canonical:
                doc["duplicate_of"] = canonical["document_id"]
        duplicate_groups.append({"sha256": digest, "canonical": canonical["path"], "duplicates": [d["path"] for d in ordered if d is not canonical], "basis": "identical source bytes"})

    version_groups: Dict[str, List[Dict[str, Any]]] = {}
    for doc in documents:
        match = VERSION_RE.match(Path(doc["path"]).name)
        if match:
            group = str(Path(doc["path"]).parent / (match.group("prefix") + match.group("ext")))
            doc["version"] = {"group": group, "label": "v" + match.group("num"), "relation_source": "conservative_filename_vN_inference"}
            version_groups.setdefault(group, []).append(doc)
    declared_groups = declared.get("versions", []) if isinstance(declared, dict) else []
    for group_index, group in enumerate(declared_groups, start=1):
        if not isinstance(group, dict) or not isinstance(group.get("paths"), list) or not isinstance(group.get("current"), str):
            raise WorkbenchError("relations.versions entries require paths:list and current:string")
        current_path = group["current"]
        if current_path not in by_path:
            raise WorkbenchError(f"Declared current version not found: {current_path}")
        if current_path not in group["paths"]:
            raise WorkbenchError(f"Declared current version must also occur in paths: {current_path}")
        group_name = str(group.get("group", f"declared_{group_index}"))
        for path in group["paths"]:
            if path not in by_path:
                raise WorkbenchError(f"Declared version path not found: {path}")
            by_path[path]["version"] = {"group": group_name, "label": Path(path).stem, "relation_source": "relations.json declaration"}
        for path in group["paths"]:
            doc = by_path[path]
            doc["superseded_by"] = None if path == current_path else by_path[current_path]["document_id"]
            doc["version"]["is_current"] = path == current_path
        version_groups[group_name] = [by_path[path] for path in group["paths"]]

    relation_rows = []
    for group, members in sorted(version_groups.items()):
        if any(doc["version"].get("group") != group for doc in members):
            continue  # A declared relation replaced this inferred group label.
        declared_member = any(doc["version"].get("relation_source") == "relations.json declaration" for doc in members)
        if not declared_member:
            current = max(members, key=lambda d: version_number(d["version"]["label"][1:]))
            for doc in members:
                doc["superseded_by"] = None if doc is current else current["document_id"]
                doc["version"]["is_current"] = doc is current
        if len(members) > 1:
            relation_rows.append({
                "group": group, "current": next((d["path"] for d in members if not d.get("superseded_by")), None),
                "members": [{"path": d["path"], "superseded_by": d.get("superseded_by"), "source": d["version"]["relation_source"]} for d in sorted(members, key=lambda d: d["path"])],
            })
    # Re-select a current-version canonical after versions are known. Otherwise
    # identical v1/v2 bytes could make the old and current copies both invisible.
    for group in duplicate_groups:
        members = [doc for doc in documents if doc["sha256"] == group["sha256"]]
        canonical = min(members, key=lambda d: (bool(d.get("superseded_by")), len(Path(d["path"]).parts), d["path"]))
        for doc in members:
            doc["duplicate_of"] = None if doc is canonical else canonical["document_id"]
        group["canonical"] = canonical["path"]
        group["duplicates"] = [doc["path"] for doc in sorted(members, key=lambda d: d["path"]) if doc is not canonical]
    for doc in documents:
        doc["visible_default"] = not (doc.get("duplicate_of") or doc.get("superseded_by"))
    return duplicate_groups, relation_rows


def partial_result(case: Dict[str, Any], limits: List[str]) -> Dict[str, Any]:
    def empty_contract(value: Any) -> Any:
        if isinstance(value, dict):
            return {key: empty_contract(child) for key, child in value.items()}
        if isinstance(value, list):
            return []
        return None

    case_id = case.get("case_id", case.get("id"))
    result: Dict[str, Any] = {"case_id": case_id, "status": "partial", "limits": limits}
    contract = case.get("output_contract")
    if isinstance(contract, dict):
        for key, value in contract.items():
            if key not in result:
                result[key] = empty_contract(value)
    elif isinstance(contract, list):
        for item in contract:
            key = item if isinstance(item, str) else (item.get("field", item.get("name")) if isinstance(item, dict) else None)
            if isinstance(key, str) and key not in result:
                result[key] = empty_contract(item.get("value", item.get("template"))) if isinstance(item, dict) else None
    return result


def inspect_command(args: argparse.Namespace) -> int:
    input_dir = Path(args.input_dir).resolve()
    work_dir = Path(args.output_dir).resolve()
    if not input_dir.is_dir():
        raise WorkbenchError(f"Input directory does not exist: {input_dir}")
    materials_dir = Path(args.materials_dir).resolve() if args.materials_dir else (input_dir / "materials" if (input_dir / "materials").is_dir() else input_dir)
    if not materials_dir.is_dir():
        raise WorkbenchError(f"Materials directory does not exist: {materials_dir}")
    if work_dir == materials_dir or materials_dir in work_dir.parents:
        raise WorkbenchError("Inspection output must not be the materials directory or its descendant")
    case_path = Path(args.case_file).resolve() if args.case_file else (input_dir / "case.json" if (input_dir / "case.json").is_file() else None)
    case = load_case(case_path)
    entries, skipped = inventory(materials_dir, args.max_file_bytes)
    questions, question_source = discover_questions(input_dir, case, Path(args.questions).resolve() if args.questions else None)
    inspection = {
        "schema_version": SCHEMA_VERSION, "engine_version": ENGINE_VERSION, "input_dir": str(input_dir),
        "materials_dir": str(materials_dir), "case_file": str(case_path) if case_path else None,
        "case_id": case.get("case_id", case.get("id")), "question_source": question_source,
        "question_count": len(questions), "files": entries, "skipped": skipped,
        "policy": "Inventory only; no source file is modified. PDF text is not claimed by inspection.",
    }
    write_json(work_dir / "inspection.json", inspection)
    write_json(work_dir / "questions.json", {"source": question_source, "questions": questions})
    print(canonical_json({"status": "ok", "files": len(entries), "questions": len(questions), "output_dir": str(work_dir)}))
    return 0


def load_external_annotations(path: Optional[Path]) -> List[Tuple[Dict[str, Any], str, str]]:
    if path is None:
        return []
    try:
        text = path.read_text(encoding="utf-8-sig")
        if path.suffix.lower() == ".jsonl":
            values = [json.loads(line) for line in text.splitlines() if line.strip()]
            rows = []
            for index, value in enumerate(values, start=1):
                rows.extend((record, f"$line[{index}]" + pointer[1:], str(record.get("path", ""))) for record, pointer in annotation_candidates(value))
            return rows
        value = json.loads(text)
        if isinstance(value, dict) and "annotations" in value:
            value = value["annotations"]
        rows = []
        for index, record in enumerate(value if isinstance(value, list) else [value]):
            if isinstance(record, dict):
                rows.append((record, f"$[{index}]", str(record.get("path", ""))))
        return rows
    except (OSError, UnicodeError, json.JSONDecodeError) as exc:
        raise WorkbenchError(f"Cannot parse annotations file {path}: {exc}") from exc


def context_value(key: str, context: Dict[str, Any]) -> Tuple[bool, Any]:
    normalized = re.sub(r"[^a-z0-9]", "", key.lower())
    aliases = {
        "caseid": "case_id", "status": "status", "runstatus": "status", "summary": "summary",
        "result": "results", "results": "results", "answers": "results", "questionresults": "results",
        "questions": "results", "sources": "sources", "documents": "sources", "files": "sources",
        "fileinventory": "sources", "coveragematrix": "coverage_matrix", "coverage": "coverage_matrix",
        "changerecords": "change_records", "changes": "change_records", "changelog": "change_records",
        "failures": "failures", "errors": "failures", "skipped": "skipped", "uncertainties": "limits",
        "uncertainty": "limits", "limits": "limits", "limitations": "limits", "warnings": "limits",
        "duplicates": "duplicates", "duplicaterelations": "duplicates",
        "versions": "version_relations", "versionrelations": "version_relations", "relations": "version_relations",
        "workbench": "workbench", "artifacts": "artifacts", "artifactpaths": "artifacts",
        "annotations": "annotations", "knowledgecards": "knowledge_cards", "cards": "knowledge_cards",
        "indexmanifest": "index_manifest", "searchreport": "search_report", "manifest": "index_manifest",
        "metadata": "metadata", "extraction": "extraction",
    }
    target = aliases.get(normalized)
    if target is None:
        return False, None
    if target == "workbench":
        return True, context["artifacts"].get("workbench")
    return True, context.get(target)


def materialize(contract: Any, draft: Any, context: Dict[str, Any], key: str = "") -> Any:
    has_known, known = context_value(key, context) if key else (False, None)
    if draft is not None:
        if isinstance(contract, dict) and isinstance(draft, dict):
            output = dict(draft)
            for child_key, child_contract in contract.items():
                child_draft = draft.get(child_key)
                if child_key in draft and not isinstance(child_contract, (dict, list)):
                    output[child_key] = child_draft
                else:
                    output[child_key] = materialize(child_contract, child_draft, context, child_key)
            return output
        if isinstance(contract, list) and isinstance(draft, list):
            return draft
        if not isinstance(contract, (dict, list)):
            return draft
    if has_known:
        return known
    if isinstance(contract, dict):
        return {child_key: materialize(child, None, context, child_key) for child_key, child in contract.items()}
    if isinstance(contract, list):
        template = contract[0] if contract else None
        if template is None:
            return []
        return [materialize(template, None, context, key)]
    return None


def assemble_result(case: Dict[str, Any], draft: Optional[Dict[str, Any]], context: Dict[str, Any]) -> Dict[str, Any]:
    contract = case.get("output_contract")
    base_draft: Dict[str, Any] = dict(draft or {})
    if contract is None:
        contract = {key: None for key in context}
    if isinstance(contract, list):
        fields: Dict[str, Any] = {}
        for item in contract:
            if isinstance(item, str):
                fields[item] = None
            elif isinstance(item, dict) and isinstance(item.get("field", item.get("name")), str):
                key = item.get("field", item.get("name"))
                fields[key] = item.get("value", item.get("template"))
            else:
                raise WorkbenchError("List output_contract entries must be field names or objects with field/name")
        contract = fields
    if not isinstance(contract, dict):
        raise WorkbenchError("output_contract must be an object or a list")
    result = materialize(contract, base_draft, context)
    if not isinstance(result, dict):
        raise WorkbenchError("Internal error: result root is not an object")
    for key, value in base_draft.items():
        if key not in result:
            result[key] = value
    result["case_id"] = case.get("case_id", case.get("id"))
    return result


def render_workbench(output_dir: Path, case_id: Any, documents: List[Dict[str, Any]], report: Dict[str, Any], manifest: Dict[str, Any], annotations: List[Dict[str, Any]], cards: List[Dict[str, Any]]) -> str:
    payload = {
        "documents": documents, "report": report,
        "annotations": annotations, "knowledgeCards": cards,
        "manifest": {k: v for k, v in manifest.items() if k not in {"artifacts"}},
        "fields": list(FIELDS), "engineVersion": ENGINE_VERSION,
    }
    data = canonical_json(payload).replace("&", "\\u0026").replace("<", "\\u003c").replace(">", "\\u003e")
    data = data.replace("\u2028", "\\u2028").replace("\u2029", "\\u2029")
    template = r'''<!doctype html>
<html lang="zh-CN">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; style-src 'unsafe-inline'; script-src 'unsafe-inline'; connect-src 'none'; img-src data:; base-uri 'none'; form-action 'none'">
<title>Evidence search workbench</title>
<style>
:root{color-scheme:light;--bg:#f4f6f8;--panel:#fff;--ink:#17212b;--muted:#536171;--accent:#075f63;--accent2:#e6f4f2;--line:#c8d1da;--warn:#8a4b00;--danger:#a12622;--focus:#9c4b00}*{box-sizing:border-box}body{margin:0;background:var(--bg);color:var(--ink);font:16px/1.55 system-ui,-apple-system,BlinkMacSystemFont,"Segoe UI",sans-serif}a{color:var(--accent)}.skip{position:absolute;left:.5rem;top:-5rem;background:#fff;padding:.7rem;z-index:5}.skip:focus{top:.5rem}header{background:#123c46;color:#fff;padding:1.4rem max(1rem,calc((100% - 1200px)/2))}header h1{margin:0 0 .3rem;font-size:1.65rem}header p{margin:.2rem 0;max-width:80ch}main{max-width:1200px;margin:auto;padding:1rem}.panel{background:var(--panel);border:1px solid var(--line);border-radius:.6rem;padding:1rem;margin:0 0 1rem}h2{margin-top:0;font-size:1.25rem}h3{font-size:1.05rem}.notice{border-left:.3rem solid var(--warn);padding:.6rem .8rem;background:#fff7e8}.grid{display:grid;grid-template-columns:minmax(0,1fr) minmax(15rem,.35fr);gap:1rem}.row{display:flex;gap:.7rem;align-items:end;flex-wrap:wrap}label{font-weight:650}input[type=text],select{width:100%;padding:.65rem;border:1px solid #71808f;border-radius:.35rem;background:#fff;color:var(--ink);font:inherit}button{min-height:44px;padding:.55rem .85rem;border:1px solid #064e52;border-radius:.35rem;background:var(--accent);color:#fff;font:inherit;font-weight:650;cursor:pointer}button.secondary{background:#fff;color:var(--accent)}button:focus-visible,input:focus-visible,select:focus-visible,a:focus-visible,summary:focus-visible{outline:3px solid var(--focus);outline-offset:3px}fieldset{border:1px solid var(--line);border-radius:.35rem;margin:.8rem 0;padding:.6rem}.checks{display:flex;gap:.8rem;flex-wrap:wrap}.checks label,.toggle{font-weight:500}.checks input,.toggle input{width:1.2rem;height:1.2rem;vertical-align:middle}.grow{flex:1;min-width:15rem}.status{padding:.7rem;border-radius:.35rem;background:#e9eef2;min-height:2rem}.hit{border:1px solid var(--line);border-radius:.45rem;padding:1rem;margin:.8rem 0;background:#fff}.hit h3{margin:.1rem 0}.meta{font-family:ui-monospace,SFMono-Regular,Consolas,monospace;font-size:.85rem;overflow-wrap:anywhere;color:#344454}.snippet{white-space:pre-wrap;overflow-wrap:anywhere;background:#f2f7f6;border-left:3px solid var(--accent);padding:.8rem}.badge{display:inline-block;padding:.15rem .45rem;border-radius:1rem;background:var(--accent2);color:#164c4e;font-size:.85rem;font-weight:700}.zero{border-left:.3rem solid var(--danger);padding-left:.8rem}details{margin:.6rem 0}summary{cursor:pointer;font-weight:650}table{width:100%;border-collapse:collapse;font-size:.92rem}th,td{text-align:left;border-bottom:1px solid var(--line);padding:.55rem;vertical-align:top}th{background:#eaf0f3}caption{text-align:left;font-weight:700;margin-bottom:.5rem}.table-wrap{overflow-x:auto}.muted{color:var(--muted)}ul{padding-left:1.3rem}.small{font-size:.9rem}@media(max-width:800px){.grid{grid-template-columns:1fr}.panel{padding:.8rem}}@media(prefers-reduced-motion:reduce){*{scroll-behavior:auto!important}}
</style>
</head>
<body>
<a class="skip" href="#search-input">跳到问题检索</a>
<header><h1>Evidence search workbench</h1><p>案例：<span id="case-id">载入中</span> · 离线、可解释检索；命中不等于答案。</p><p>所有状态均须由 Agent 审读 snippet 后定稿。无网络请求，无自动语义结论。</p></header>
<main>
<section class="panel notice" aria-labelledby="limits-title"><h2 id="limits-title">运行边界</h2><div id="limits"></div></section>
<div class="grid">
<section class="panel" aria-labelledby="search-title">
<h2 id="search-title">问题检索</h2>
<div class="row"><div class="grow"><label for="question-picker">载入已运行问题</label><select id="question-picker"></select></div><button type="button" id="load-question" class="secondary">载入问题与过滤条件</button></div>
<form id="search-form">
<div class="row"><div class="grow"><label for="search-input">查询</label><input id="search-input" type="text" autocomplete="off" required></div><div><label for="mode">匹配模式</label><select id="mode"><option value="auto">自动：精确 + 分词 + CJK bigram</option><option value="exact">精确短语</option><option value="token">分词</option><option value="cjk_bigram">CJK bigram</option></select></div></div>
<fieldset><legend>字段过滤</legend><div class="checks" id="field-checks"></div></fieldset>
<div class="checks"><label class="toggle"><input type="checkbox" id="show-duplicates"> 显示重复文件</label><label class="toggle"><input type="checkbox" id="show-superseded"> 显示被取代版本</label><button type="submit">检索本地证据</button></div>
</form>
<div id="query-explanation"></div>
<p id="result-status" class="status" role="status" aria-live="polite"></p>
<div id="results"></div>
</section>
<aside class="panel" aria-labelledby="trail-title"><h2 id="trail-title">查询轨迹</h2><p class="small">轨迹仅存于当前页面；导出不会上传。</p><button type="button" class="secondary" id="export-trail">导出查询轨迹 JSON</button><ol id="trail"></ol></aside>
</div>
<section class="panel" aria-labelledby="coverage-title"><h2 id="coverage-title">问题覆盖矩阵</h2><p class="small">这是定稿时快照。浏览器内的新查询只进入轨迹，不会自动修改答案状态。</p><div class="table-wrap" id="coverage"></div></section>
<section class="panel" aria-labelledby="cards-title"><h2 id="cards-title">知识卡片与原文回链</h2><p class="small">卡片保留原始批注；定位或来源哈希有疑问时明确标记 needs_review，不丢弃可用记录。</p><div id="cards"></div></section>
<section class="panel" aria-labelledby="manifest-title"><h2 id="manifest-title">索引清单</h2><div id="manifest"></div></section>
</main>
<script id="workbench-data" type="application/json">__DATA__</script>
<script>
'use strict';
const DATA=JSON.parse(document.getElementById('workbench-data').textContent);
const DOCS=DATA.documents, FIELDS=DATA.fields, REPORT=DATA.report;
const TOKEN_RE=/[a-z0-9]+(?:[_-][a-z0-9]+)*|[\u3400-\u4dbf\u4e00-\u9fff]/g;
const CJK_RE=/[\u3400-\u4dbf\u4e00-\u9fff]+/g;
const CJK_TEST_RE=/[\u3400-\u4dbf\u4e00-\u9fff]/;
const EN_STOP=new Set(['a','an','and','are','as','at','be','been','by','can','could','did','do','does','for','from','had','has','have','how','i','in','into','is','it','its','may','of','on','or','our','should','that','the','their','them','there','these','they','this','to','was','were','what','when','where','which','who','why','will','with','would']);
const CJK_STOP=new Set(Array.from('的了是在和与或有什么哪吗呢请如何为'));
const CJK_BI_STOP=new Set(['什么','怎么','怎样','哪一','哪个','哪些','的是','了吗','请问','如何','为何','可以','是否','一下','我们','他们','这个','那个']);
const WEIGHT={body:10,title:14,path:4,metadata:5,tags:8};
const INDEX={token:{},cjk_bigram:{}};
const TRAIL=[];
function norm(value){return String(value||'').normalize('NFKC').toLowerCase().replace(/\s+/g,' ').trim();}
function tokens(text,stop=true){return Array.from(text.matchAll(TOKEN_RE),m=>m[0]).filter(x=>!stop||(!EN_STOP.has(x)&&!(Array.from(x).length===1&&CJK_STOP.has(x))));}
function bigrams(text,stop=true){const out=[];for(const seq of text.match(CJK_RE)||[]){const chars=Array.from(seq);for(let i=0;i<chars.length-1;i++){const x=chars[i]+chars[i+1];if(!stop||!CJK_BI_STOP.has(x))out.push(x);}}return out;}
function buildIndex(){const counts={};for(const doc of DOCS){for(const field of FIELDS){const text=norm(doc.fields[field]||'');for(const [kind,terms] of [['token',tokens(text)],['cjk_bigram',bigrams(text)]]){for(const term of terms){const key=JSON.stringify([kind,term,doc.document_id,field]);counts[key]=(counts[key]||0)+1;}}}}for(const [key,count] of Object.entries(counts).sort((a,b)=>a[0]<b[0]?-1:1)){const [kind,term,docId,field]=JSON.parse(key);(INDEX[kind][term]||(INDEX[kind][term]=[])).push([docId,field,count]);}}
buildIndex();
function el(tag,text,className){const node=document.createElement(tag);if(text!==undefined)node.textContent=String(text);if(className)node.className=className;return node;}
function clear(node){while(node.firstChild)node.removeChild(node.firstChild);}
function synonymMap(){const map=new Map();for(const group of DATA.manifest.synonym_groups||[]){for(const form of group){if(!map.has(form))map.set(form,new Set());for(const other of group)if(other!==form)map.get(form).add(other);}}return map;}
const SYNONYMS=synonymMap();
function planFor(query,mode){const original=norm(query),exact=original?[original]:[];let ts=tokens(original),bs=bigrams(original),extraT=[],extraB=[],exp=[];for(const form of [...exact,...ts]){for(const eq of Array.from(SYNONYMS.get(form)||[]).sort()){exp.push({from:form,to:eq});if(eq.includes(' ')||CJK_TEST_RE.test(eq)){if(!exact.includes(eq))exact.push(eq);}extraT.push(...tokens(eq));extraB.push(...bigrams(eq));}}ts=Array.from(new Set([...ts,...extraT])).sort().slice(0,32);bs=Array.from(new Set([...bs,...extraB])).sort().slice(0,48);if(mode==='exact'){ts=[];bs=[];}if(mode==='token'){exact.length=0;bs=[];}if(mode==='cjk_bigram'){exact.length=0;ts=[];}return{original,mode,exact,tokens:ts,cjk_bigrams:bs,expansions:exp};}
function positions(text,term,kind){if(kind==='token')return Array.from(text.matchAll(TOKEN_RE)).filter(m=>m[0]===term).map(m=>[m.index,m.index+term.length]);const out=[];let start=0;while(term){const found=text.indexOf(term,start);if(found<0)break;out.push([found,found+term.length]);start=found+Math.max(1,term.length);}return out;}
function snippetFor(doc,field,terms,qid){const text=norm(doc.fields[field]||'');let pos=[],matched=[];for(const [term,kind] of Object.entries(terms).sort()){const found=positions(text,term,kind);if(found.length){pos.push(...found);matched.push(term);}}if(!pos.length)throw new Error('Reported match has no position');const first=Math.min(...pos.map(x=>x[0]));const last=Math.max(...pos.filter(x=>x[1]<=first+220).map(x=>x[1]));let start=Math.max(0,first-100),end=Math.min(text.length,Math.max(first+1,last)+140);if(end-start>420)end=start+420;return{field,snippet:(start?'…':'')+text.slice(start,end)+(end<text.length?'…':''),matched_terms:matched,locator:{normalized_character_start:start,normalized_character_end:end}};}
function execute(query,mode,fields,includeDuplicates,includeSuperseded){const plan=planFor(query,mode),byDoc=new Map(),docMap=new Map(DOCS.map(d=>[d.document_id,d]));function ensure(id){if(!byDoc.has(id))byDoc.set(id,{fields:{},score:0});return byDoc.get(id);}for(const kind of ['token','cjk_bigram']){const terms=kind==='token'?plan.tokens:plan.cjk_bigrams;for(const term of terms){const entries=INDEX[kind][term]||[];const df=new Set(entries.map(x=>x[0])).size,idf=1+Math.log((DOCS.length+1)/(df+1));for(const [docId,field,frequency] of entries){if(!fields.includes(field))continue;const match=ensure(docId),fd=match.fields[field]||(match.fields[field]={terms:{},score:0});fd.terms[term]=kind;const part=WEIGHT[field]*idf*(1+Math.log(frequency));fd.score+=part;match.score+=part;}}}for(const term of plan.exact){for(const doc of DOCS){for(const field of fields){const text=norm(doc.fields[field]||'');const count=term?text.split(term).length-1:0;if(count){const match=ensure(doc.document_id),fd=match.fields[field]||(match.fields[field]={terms:{},score:0});fd.terms[term]='exact';const part=WEIGHT[field]*3*count;fd.score+=part;match.score+=part;}}}}
const hits=[],suppressed=[];for(const [docId,match] of byDoc){const queryTerms=new Set([...plan.tokens,...plan.cjk_bigrams]),matched=new Set();for(const fd of Object.values(match.fields))for(const term of Object.keys(fd.terms))if(queryTerms.has(term))matched.add(term);match.score+=queryTerms.size?5*matched.size/queryTerms.size:0;if(match.score<2)continue;const doc=docMap.get(docId),best=Object.keys(match.fields).sort((a,b)=>match.fields[b].score-match.fields[a].score||FIELDS.indexOf(a)-FIELDS.indexOf(b))[0];const reasons=[];if(doc.duplicate_of&&!includeDuplicates)reasons.push('duplicate');if(doc.superseded_by&&!includeSuperseded)reasons.push('superseded');const base={document_id:docId,path:doc.path,source_path:doc.source_path,sha256:doc.sha256,score:match.score,version:doc.version,duplicate_of:doc.duplicate_of,superseded_by:doc.superseded_by,annotation_ids:doc.annotation_ids||[],knowledge_card_ids:doc.knowledge_card_ids||[],matched_terms:Object.values(match.fields).flatMap(fd=>Object.entries(fd.terms).map(([t,k])=>k+':'+t)).sort()};if(reasons.length){base.suppressed_reasons=reasons;suppressed.push(base);}else hits.push(Object.assign(base,snippetFor(doc,best,match.fields[best].terms,'browser')));}
hits.sort((a,b)=>b.score-a.score||a.path.localeCompare(b.path));suppressed.sort((a,b)=>b.score-a.score||a.path.localeCompare(b.path));return{query,plan,hits,suppressed,filters:{fields,mode,include_duplicates:includeDuplicates,include_superseded:includeSuperseded,min_score:2}};}
function showPlan(plan){const box=document.getElementById('query-explanation');clear(box);const detail=el('details');detail.append(el('summary','查看 tried_forms / 同义词扩展'));const pre=el('pre',JSON.stringify(plan,null,2));pre.style.whiteSpace='pre-wrap';detail.append(pre);box.append(detail);}
function renderHits(run){const results=document.getElementById('results'),status=document.getElementById('result-status');clear(results);status.textContent=`可见命中 ${run.hits.length}；版本/重复屏蔽 ${run.suppressed.length}。请打开 snippet 审读，不能将命中自动写成答案。`;showPlan(run.plan);if(!run.hits.length){const zero=el('div','', 'zero');zero.append(el('h3','零可见命中'));zero.append(el('p','零命中不证明原文不存在。请检查 tried_forms、字段过滤、版本开关和抽取限制。'));const suggestions=['启用全部字段与 auto 模式','使用有辨识度的实体、数字或精确短语','审阅屏蔽命中与 PDF/扫描件限制','仅在有依据时扩展同义词'];const ul=el('ul');for(const text of suggestions)ul.append(el('li',text));zero.append(ul);results.append(zero);}for(const hit of run.hits){const card=el('article','','hit');card.append(el('span',`score ${hit.score.toFixed(3)} · ${hit.field}`,'badge'));card.append(el('h3',hit.path));card.append(el('p',`SHA-256 ${hit.sha256}`,'meta'));card.append(el('p',hit.snippet,'snippet'));card.append(el('p',`字段：${hit.field}；matched terms：${hit.matched_terms.join(', ')}`));card.append(el('p',`定位：normalized characters ${hit.locator.normalized_character_start}–${hit.locator.normalized_character_end}。来源路径与哈希须一并引用。`,'small muted'));const anns=DATA.annotations.filter(a=>hit.annotation_ids.includes(a.annotation_id));if(anns.length){const detail=el('details');detail.append(el('summary',`批注与原文定位 ${anns.length}`));for(const a of anns){const loc=a.locator;detail.append(el('p',`${a.annotation_id} · ${a.annotation_type} · ${a.verification.status}`,'meta'));detail.append(el('p',`quote：${a.quote||'（未提供）'}`));detail.append(el('p',`note：${a.note||'（空）'}`));detail.append(el('p',loc.status==='located'?`原文偏移 ${loc.raw_character_start}–${loc.raw_character_end} · 行 ${loc.line_start}–${loc.line_end} · 列 ${loc.column_start}${loc.json_pointers.length?' · '+loc.json_pointers.join(', '):''}`:`定位待核：${loc.hint||'请查看声明定位'}`,'small'));if(loc.excerpt)detail.append(el('p',`原文上下文：${loc.excerpt}`,'small muted'));if(a.verification.issues.length)detail.append(el('p',`needs_review：${a.verification.issues.join(', ')}`,'notice'));}card.append(detail);}if(hit.knowledge_card_ids.length){const detail=el('details');detail.append(el('summary',`知识卡片回链 ${hit.knowledge_card_ids.length}`));for(const id of hit.knowledge_card_ids){const a=el('a',id);a.href='#'+id;detail.append(a);}card.append(detail);}results.append(card);}if(run.suppressed.length){const d=el('details');d.append(el('summary',`查看 ${run.suppressed.length} 条屏蔽命中`));for(const hit of run.suppressed){const p=el('p',`${hit.path} — ${hit.suppressed_reasons.join(', ')}`,'meta');d.append(p);}results.append(d);}}
function selectedFields(){return Array.from(document.querySelectorAll('#field-checks input:checked')).map(x=>x.value);}
function runSearch(){const query=document.getElementById('search-input').value,mode=document.getElementById('mode').value,fields=selectedFields();if(!fields.length){document.getElementById('result-status').textContent='至少选择一个检索字段。';return;}const run=execute(query,mode,fields,document.getElementById('show-duplicates').checked,document.getElementById('show-superseded').checked);for(const hit of run.hits){hit.annotation_ids=hit.annotation_ids||[];hit.knowledge_card_ids=hit.knowledge_card_ids||[];}renderHits(run);TRAIL.push({sequence:TRAIL.length+1,query,filters:run.filters,tried_forms:[...run.plan.exact,...run.plan.tokens,...run.plan.cjk_bigrams],hits:run.hits.map(h=>({path:h.path,sha256:h.sha256,field:h.field,snippet:h.snippet,annotation_ids:h.annotation_ids,knowledge_card_ids:h.knowledge_card_ids})),suppressed:run.suppressed.map(h=>({path:h.path,reasons:h.suppressed_reasons}))});renderTrail();}
function renderCards(){const root=document.getElementById('cards');clear(root);if(!DATA.knowledgeCards.length){root.append(el('p','本案例没有带 note 的结构化批注；普通全文仍可正常检索。'));return;}for(const c of DATA.knowledgeCards){const a=DATA.annotations.find(x=>x.annotation_id===c.annotation_id),loc=c.locator,article=el('article','','hit');article.id=c.card_id;article.append(el('h3',c.card_id));article.append(el('p',c.claim,'snippet'));article.append(el('p',`原文 quote：${c.quote||'（未提供）'}`));article.append(el('p',`${c.path} · SHA-256 ${c.sha256||'未取得（来源未抽取）'}`,'meta'));article.append(el('p',loc.status==='located'?`原文偏移 ${loc.raw_character_start}–${loc.raw_character_end} · 行 ${loc.line_start}–${loc.line_end}${loc.json_pointers.length?' · '+loc.json_pointers.join(', '):''}`:`定位待核：${loc.hint||'请查看声明定位'}`,'small'));if(loc.excerpt)article.append(el('p',`原文上下文：${loc.excerpt}`,'small muted'));article.append(el('p',`批注 ${c.annotation_id} · 来源哈希 ${c.source_hash_status} · ${c.verification.status}`,'meta'));const back=el('a',`回到 ${c.path} 检索`);back.href='#search-input';back.addEventListener('click',()=>{document.getElementById('search-input').value=c.quote||c.path;document.getElementById('search-form').requestSubmit();});article.append(back);if(a&&a.verification.issues.length)article.append(el('p',`needs_review：${a.verification.issues.join(', ')}。记录保留，但不能把 quote 称为已核验。`,'notice'));root.append(article);}}
function renderTrail(){const list=document.getElementById('trail');clear(list);for(const row of TRAIL){const li=el('li',`#${row.sequence} ${row.query} — ${row.hits.length} hits`);list.append(li);}}
function loadQuestion(){const id=document.getElementById('question-picker').value,q=REPORT.questions.find(x=>x.question_id===id);if(!q)return;document.getElementById('search-input').value=q.query;document.getElementById('mode').value=q.mode;document.getElementById('show-duplicates').checked=q.filters.include_duplicates;document.getElementById('show-superseded').checked=q.filters.include_superseded;for(const box of document.querySelectorAll('#field-checks input'))box.checked=q.fields.includes(box.value);runSearch();}
function staticSections(){document.getElementById('case-id').textContent=REPORT.case_id===null?'未提供':REPORT.case_id;const limits=document.getElementById('limits');clear(limits);limits.append(el('p',REPORT.partial?'本次为 honest partial：存在抽取限制、零命中或未答问题。':'检索流程已运行；仍须人工核对证据。'));const ul=el('ul');for(const text of REPORT.limits.length?REPORT.limits:['无额外抽取限制记录。'])ul.append(el('li',text));limits.append(ul);const picker=document.getElementById('question-picker');for(const q of REPORT.questions){const option=el('option',`${q.question_id} · ${q.query}`);option.value=q.question_id;picker.append(option);}const checks=document.getElementById('field-checks');for(const field of FIELDS){const label=el('label'),box=document.createElement('input');box.type='checkbox';box.value=field;box.checked=true;label.append(box,document.createTextNode(' '+field));checks.append(label);}const table=el('table'),caption=el('caption','覆盖、答案状态与证据数');table.append(caption);const thead=el('thead'),head=el('tr');for(const name of ['问题','查询','可见命中','屏蔽','答案状态','证据数']){const th=el('th',name);th.scope='col';head.append(th);}thead.append(head);table.append(thead);const tbody=el('tbody');for(const row of REPORT.coverage_matrix){const tr=el('tr');for(const value of [row.question_id,row.query,row.visible_hits,row.suppressed_hits,row.status,row.evidence_count])tr.append(el('td',value));tbody.append(tr);}table.append(tbody);document.getElementById('coverage').append(table);const manifest=document.getElementById('manifest');manifest.append(el('p',`${DATA.manifest.document_count} documents；${DATA.manifest.token_count} token terms；${DATA.manifest.cjk_bigram_count} CJK bigram terms；${DATA.manifest.posting_count} postings。`));manifest.append(el('p',`索引 SHA-256：${DATA.manifest.index_sha256}`,'meta'));manifest.append(el('p','浏览器已从 documents 全文与 metadata/path/tags 字段重建索引；未使用 SQLite。','small'));renderCards();}
document.getElementById('search-form').addEventListener('submit',event=>{event.preventDefault();runSearch();});document.getElementById('load-question').addEventListener('click',loadQuestion);document.getElementById('export-trail').addEventListener('click',()=>{const blob=new Blob([JSON.stringify({case_id:REPORT.case_id,trail:TRAIL},null,2)],{type:'application/json'});const url=URL.createObjectURL(blob),a=document.createElement('a');a.href=url;a.download='query-trail.json';a.click();setTimeout(()=>URL.revokeObjectURL(url),0);});staticSections();if(REPORT.questions.length)loadQuestion();
</script>
</body></html>
'''
    rendered = template.replace("__DATA__", data)
    (output_dir / "workbench.html").write_text(rendered, encoding="utf-8", newline="\n")
    return sha256_file(output_dir / "workbench.html")


def build_command(args: argparse.Namespace) -> int:
    started_limits = ["Run started; artifacts may be incomplete until build/finalize completes."]
    input_dir = Path(args.input_dir).resolve()
    output_dir = Path(args.output_dir).resolve()
    work_dir = Path(args.work_dir).resolve()
    output_dir.mkdir(parents=True, exist_ok=True)
    work_dir.mkdir(parents=True, exist_ok=True)
    if not input_dir.is_dir():
        raise WorkbenchError(f"Input directory does not exist: {input_dir}")
    materials_dir = Path(args.materials_dir).resolve() if args.materials_dir else (input_dir / "materials" if (input_dir / "materials").is_dir() else input_dir)
    if not materials_dir.is_dir():
        raise WorkbenchError(f"Materials directory does not exist: {materials_dir}")
    if output_dir == materials_dir or materials_dir in output_dir.parents:
        raise WorkbenchError("Output directory must not be the materials directory or its descendant")
    if work_dir == materials_dir or materials_dir in work_dir.parents:
        raise WorkbenchError("Work directory must not be the materials directory or its descendant")
    case_path = Path(args.case_file).resolve() if args.case_file else (input_dir / "case.json" if (input_dir / "case.json").is_file() else None)
    case = load_case(case_path)
    write_json(output_dir / "result.json", partial_result(case, started_limits))
    records: List[Dict[str, Any]] = seal_change_records([
        {"action": "build_started", "status": "partial", "detail": "Early result.json written; no answer inferred."}
    ])
    write_jsonl(output_dir / "change_records.jsonl", records)
    entries, inventory_skipped = inventory(materials_dir, args.max_file_bytes)
    before = {entry["path"]: entry["sha256"] for entry in entries}
    material_entries = []
    config_excluded = []
    for entry in entries:
        if materials_dir == input_dir and "/" not in entry["path"] and entry["path"] in CONFIG_NAMES:
            config_excluded.append(entry["path"])
        else:
            material_entries.append(entry)
    questions, question_source = discover_questions(input_dir, case, Path(args.questions).resolve() if args.questions else None)
    inspection = {
        "schema_version": SCHEMA_VERSION, "engine_version": ENGINE_VERSION, "input_dir": str(input_dir),
        "materials_dir": str(materials_dir), "case_file": str(case_path) if case_path else None,
        "case_id": case.get("case_id", case.get("id")), "question_source": question_source,
        "question_count": len(questions), "files": entries, "skipped": inventory_skipped,
        "configuration_files_excluded_from_evidence": config_excluded,
        "pdf_mode": args.pdf_mode, "policy": "Source files are read-only inputs; PDF extraction is explicit and fallible.",
    }
    write_json(work_dir / "inspection.json", inspection)
    write_json(work_dir / "questions.json", {"source": question_source, "questions": questions})
    documents: List[Dict[str, Any]] = []
    failures: List[Dict[str, Any]] = []
    skipped: List[Dict[str, Any]] = list(inventory_skipped)
    for entry in sorted(material_entries, key=lambda x: x["path"]):
        path = Path(entry["source_path"])
        suffix = path.suffix.lower()
        if entry["oversized"]:
            skipped.append({"path": entry["path"], "sha256": entry["sha256"], "reason": "file_exceeds_max_file_bytes", "limit": args.max_file_bytes})
            continue
        if suffix not in SUPPORTED and suffix != ".pdf":
            skipped.append({"path": entry["path"], "sha256": entry["sha256"], "reason": "unsupported_extension"})
            continue
        if suffix == ".pdf" and args.pdf_mode == "skip":
            skipped.append({"path": entry["path"], "sha256": entry["sha256"], "reason": "pdf_not_extracted", "recovery": "Re-run with --pdf-mode pdftotext and an available pdftotext; scanned images may still have no text."})
            continue
        if not entry["readable"]:
            failures.append({"path": entry["path"], "sha256": entry["sha256"], "reason": "not_readable"})
            continue
        try:
            raw = path.read_bytes()
            extracted = extract_text(path, raw, args.pdf_mode, args.pdftotext)
            parsed_records: List[Tuple[Dict[str, Any], str]] = []
            if suffix in {".json", ".jsonl"}:
                try:
                    if suffix == ".json":
                        parsed_records = annotation_candidates(json.loads(raw.decode("utf-8-sig")))
                    else:
                        for line_number, line in enumerate(raw.decode("utf-8-sig").splitlines(), start=1):
                            if line.strip():
                                parsed_records.extend((record, f"$line[{line_number}]" + pointer[1:]) for record, pointer in annotation_candidates(json.loads(line)))
                except (UnicodeError, json.JSONDecodeError):
                    parsed_records = []  # Extraction already records malformed input.
            rel = entry["path"]
            tags = [str(x) for x in extracted.get("tags", [])]
            metadata = dict(extracted.get("metadata", {}))
            metadata.update({"extension": suffix, "bytes": entry["bytes"], "extraction_method": extracted["method"]})
            doc = {
                "document_id": document_id(rel), "path": rel, "source_path": entry["source_path"], "sha256": entry["sha256"],
                "bytes": entry["bytes"], "format": suffix.lstrip("."),
                "fields": {
                    "body": extracted.get("body", ""), "title": extracted.get("title", path.stem), "path": rel,
                    "metadata": canonical_json(metadata), "tags": " ".join(tags),
                },
                "metadata": metadata, "extraction": {"status": "extracted", "method": extracted["method"]},
                "source_body": extracted.get("body", ""),
                "duplicate_of": None, "superseded_by": None, "version": None,
                "_annotation_records": parsed_records,
            }
            if extracted.get("warning"):
                doc["extraction"]["warning"] = extracted["warning"]
            documents.append(doc)
        except (OSError, WorkbenchError) as exc:
            failures.append({"path": entry["path"], "sha256": entry["sha256"], "reason": "extraction_failed", "detail": str(exc), "recovery": "Inspect the original; do not claim its text was indexed."})
    documents.sort(key=lambda d: d["path"])
    annotations_path = Path(args.annotations).resolve() if args.annotations else None
    if annotations_path is None:
        for key in ("annotations", "annotation_file", "annotations_file"):
            declared_annotations = case.get(key)
            if isinstance(declared_annotations, str) and declared_annotations.strip():
                candidate = (input_dir / declared_annotations).resolve()
                if candidate.is_file():
                    annotations_path = candidate
                    break
    if annotations_path is None:
        for name in ("annotations.jsonl", "annotations.json"):
            candidate = input_dir / name
            if candidate.is_file():
                annotations_path = candidate
                break
    annotations, knowledge_cards, annotation_issues = link_annotations(documents, load_external_annotations(annotations_path))
    declared = load_json(Path(args.relations).resolve()) if args.relations else (load_json(input_dir / "relations.json") if (input_dir / "relations.json").is_file() else {})
    duplicate_groups, version_relations = apply_relations(documents, declared)
    synonym_path = Path(args.synonyms).resolve() if args.synonyms else (input_dir / "synonyms.json" if (input_dir / "synonyms.json").is_file() else None)
    synonym_groups, synonyms = load_synonyms(synonym_path)
    if not documents:
        limits = ["No document was extracted; search cannot establish content coverage."] + [x.get("reason", "failure") for x in failures + skipped]
        write_json(output_dir / "result.json", partial_result(case, limits))
        records.append({"action": "build_failed", "status": "failed", "detail": "No extracted documents"})
        records = seal_change_records(records)
        write_jsonl(output_dir / "change_records.jsonl", records)
        raise WorkbenchError("No documents could be extracted; honest partial result.json and change_records.jsonl were written")
    write_jsonl(output_dir / "documents.jsonl", documents)
    write_jsonl(output_dir / "annotations.jsonl", annotations)
    write_jsonl(output_dir / "knowledge_cards.jsonl", knowledge_cards)
    index = build_index(documents)
    write_json(output_dir / "index.json", index)
    limits = []
    for row in failures:
        limits.append(f"Extraction failed: {row['path']} — {row.get('detail', row['reason'])}")
    for row in skipped:
        limits.append(f"Skipped: {row['path']} — {row['reason']}")
    if not questions:
        limits.append("No questions were discovered; supply --questions or case.questions for question-level acceptance.")
    for doc in documents:
        if doc["extraction"].get("warning"):
            limits.append(f"{doc['path']}: {doc['extraction']['warning']}")
    for issue in annotation_issues:
        limits.append(f"Annotation needs review: {issue.get('path', issue.get('annotation_id', 'unknown'))} — {issue['reason']}")
    question_results = [execute_search(question, documents, index, synonyms) for question in questions]
    coverage = [{
        "question_id": q["question_id"], "query": q["query"], "visible_hits": len(q["hits"]), "suppressed_hits": len(q["suppressed_hits"]),
        "status": q["status"], "evidence_count": 0, "retrieval_status": q["retrieval_status"],
    } for q in question_results]
    report = {
        "schema_version": SCHEMA_VERSION, "engine_version": ENGINE_VERSION, "case_id": case.get("case_id", case.get("id")),
        "synthetic_example": bool(case.get("synthetic_example", False)), "source_root": str(materials_dir),
        "questions_source": question_source, "partial": bool(limits) or any(not q["hits"] for q in question_results),
        "pdf_mode": args.pdf_mode, "configuration_files_excluded_from_evidence": config_excluded,
        "limits": limits, "failures": failures, "skipped": skipped,
        "search_policy": {
            "semantic_answers_generated": False, "answer_statuses": ["supported", "unanswered"],
            "normalization": "NFKC+casefold+whitespace-collapse", "default_min_score": 2.0,
            "default_visibility": "Exact-byte duplicates and superseded versions are matched but suppressed unless enabled.",
            "snippet_policy": "Snippets are normalized extracted text with concrete source path/hash/field; no relevance hit is a factual conclusion.",
            "annotation_policy": "Structured and external annotations are retained with source offsets/JSON pointers. Unresolved quotes or hash mismatches are needs_review warnings, not build/finalize gates.",
            "card_policy": "Cards preserve the original note and link back to annotation, source hash, quote and locator; retrieval scores are not confidence.",
        },
        "annotations": annotations, "knowledge_cards": knowledge_cards, "annotation_issues": annotation_issues,
        "questions": question_results, "coverage_matrix": coverage,
    }
    write_json(output_dir / "search_report.json", report)
    manifest = {
        "schema_version": SCHEMA_VERSION, "engine_version": ENGINE_VERSION, "source_root": str(materials_dir),
        "document_count": len(documents), "visible_default_count": sum(1 for d in documents if d["visible_default"]),
        "fields": list(FIELDS), "normalization": "NFKC+casefold+whitespace-collapse", "token_pattern": TOKEN_PATTERN,
        "token_count": len(index["postings"]["token"]), "cjk_bigram_count": len(index["postings"]["cjk_bigram"]),
        "posting_count": sum(len(entries) for kind in index["postings"].values() for entries in kind.values()),
        "index_file": "index.json", "index_sha256": sha256_file(output_dir / "index.json"),
        "documents_file": "documents.jsonl", "documents_sha256": sha256_file(output_dir / "documents.jsonl"),
        "synonym_groups": synonym_groups, "duplicate_groups": duplicate_groups, "version_relations": version_relations,
        "documents_detail": [{"document_id": d["document_id"], "path": d["path"], "sha256": d["sha256"], "visible_default": d["visible_default"], "field_characters": {f: len(normalize(d["fields"][f])) for f in FIELDS}} for d in documents],
        "artifacts": {"documents.jsonl": sha256_file(output_dir / "documents.jsonl"), "index.json": sha256_file(output_dir / "index.json"), "annotations.jsonl": sha256_file(output_dir / "annotations.jsonl"), "knowledge_cards.jsonl": sha256_file(output_dir / "knowledge_cards.jsonl")},
    }
    write_json(output_dir / "index_manifest.json", manifest)
    workbench_hash = render_workbench(output_dir, report["case_id"], documents, report, manifest, annotations, knowledge_cards)
    after_entries, _ = inventory(materials_dir, args.max_file_bytes)
    after = {entry["path"]: entry["sha256"] for entry in after_entries}
    if before != after:
        records.append({"action": "source_verification", "status": "failed", "detail": "Source inventory or hashes changed during run"})
        records = seal_change_records(records)
        write_jsonl(output_dir / "change_records.jsonl", records)
        raise WorkbenchError("Source files changed during the run; outputs are not certified as source-preserving")
    records.extend([
        {"action": "inspect_extract_index", "status": "partial" if failures or skipped else "complete", "documents": len(documents), "failures": len(failures), "skipped": len(skipped)},
        {"action": "run_questions", "status": "complete", "questions": len(question_results), "zero_hit_questions": [q["question_id"] for q in question_results if not q["hits"]]},
        {"action": "source_verification", "status": "complete", "detail": "All source paths and SHA-256 hashes unchanged"},
        {"action": "render_workbench", "status": "complete", "path": "workbench.html", "sha256": workbench_hash},
    ])
    records = seal_change_records(records)
    write_jsonl(output_dir / "change_records.jsonl", records)
    context = {
        "case_id": report["case_id"], "status": "partial", "summary": "Build completed; Agent snippet review and finalize are required.",
        "results": question_results, "sources": documents, "coverage_matrix": coverage, "change_records": records,
        "annotations": annotations, "knowledge_cards": knowledge_cards,
        "failures": failures, "skipped": skipped, "limits": limits + ["Answers are pending Agent review."],
        "duplicates": duplicate_groups, "version_relations": version_relations,
        "artifacts": {"workbench": "workbench.html", "documents": "documents.jsonl", "annotations": "annotations.jsonl", "knowledge_cards": "knowledge_cards.jsonl", "search_report": "search_report.json", "index_manifest": "index_manifest.json", "change_records": "change_records.jsonl"},
        "index_manifest": "index_manifest.json", "search_report": "search_report.json",
        "metadata": {"engine_version": ENGINE_VERSION, "document_count": len(documents), "question_count": len(questions), "annotation_count": len(annotations), "knowledge_card_count": len(knowledge_cards), "change_chain": verify_change_chain(records)},
        "extraction": {"failures": failures, "skipped": skipped, "pdf_mode": args.pdf_mode},
    }
    write_json(output_dir / "result.json", assemble_result(case, None, context))
    print(canonical_json({"status": "partial", "documents": len(documents), "questions": len(questions), "zero_hits": sum(not q["hits"] for q in question_results), "output_dir": str(output_dir)}))
    return 0


def load_answers(path: Optional[Path]) -> Dict[str, Dict[str, Any]]:
    if path is None:
        return {}
    if path.suffix.lower() == ".jsonl":
        try:
            value = [json.loads(line) for line in path.read_text(encoding="utf-8-sig").splitlines() if line.strip()]
        except json.JSONDecodeError as exc:
            raise WorkbenchError(f"Cannot parse answers JSONL: {exc}") from exc
    else:
        value = load_json(path)
    if isinstance(value, dict) and "answers" in value:
        value = value["answers"]
    if isinstance(value, dict):
        value = [dict(item, question_id=key) if isinstance(item, dict) else {"answer": item, "question_id": key} for key, item in value.items()]
    if not isinstance(value, list):
        raise WorkbenchError("Answers must be a list, an answers object, or JSONL")
    output = {}
    for item in value:
        if not isinstance(item, dict) or not isinstance(item.get("question_id"), str):
            raise WorkbenchError("Each answer needs question_id")
        if item["question_id"] in output:
            raise WorkbenchError(f"Duplicate answer for {item['question_id']}")
        output[item["question_id"]] = item
    return output


def read_jsonl(path: Path) -> List[Dict[str, Any]]:
    try:
        return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]
    except (OSError, json.JSONDecodeError) as exc:
        raise WorkbenchError(f"Cannot read JSONL {path}: {exc}") from exc


def finalize_command(args: argparse.Namespace) -> int:
    output_dir = Path(args.output_dir).resolve()
    case = load_case(Path(args.case_file).resolve())
    required = ["documents.jsonl", "search_report.json", "index.json", "index_manifest.json"]
    for name in required:
        if not (output_dir / name).is_file():
            raise WorkbenchError(f"Cannot finalize; required artifact missing: {output_dir / name}")
    manifest = load_json(output_dir / "index_manifest.json")
    for name, expected in manifest.get("artifacts", {}).items():
        actual = sha256_file(output_dir / name)
        if actual != expected:
            raise WorkbenchError(f"Artifact hash mismatch for {name}: expected {expected}, got {actual}")
    documents = read_jsonl(output_dir / "documents.jsonl")
    report = load_json(output_dir / "search_report.json")
    annotations = read_jsonl(output_dir / "annotations.jsonl") if (output_dir / "annotations.jsonl").is_file() else report.get("annotations", [])
    knowledge_cards = read_jsonl(output_dir / "knowledge_cards.jsonl") if (output_dir / "knowledge_cards.jsonl").is_file() else report.get("knowledge_cards", [])
    answers = load_answers(Path(args.answers).resolve() if args.answers else None)
    known_questions = {q["question_id"]: q for q in report.get("questions", [])}
    unknown = sorted(set(answers) - set(known_questions))
    if unknown:
        raise WorkbenchError(f"Answers reference unknown question IDs: {unknown}")
    for qid, question in known_questions.items():
        supplied = answers.get(qid)
        if supplied is None:
            question.update({"status": "unanswered", "answer": "", "evidence": []})
            continue
        status = supplied.get("status")
        if status not in {"supported", "unanswered"}:
            raise WorkbenchError(f"Answer {qid} status must be supported or unanswered")
        answer = supplied.get("answer", "")
        if not isinstance(answer, str):
            raise WorkbenchError(f"Answer {qid} must be text")
        hit_map = {hit["snippet_id"]: hit for hit in question.get("hits", [])}
        evidence_refs = supplied.get("evidence", [])
        if not isinstance(evidence_refs, list):
            raise WorkbenchError(f"Answer {qid} evidence must be a list of snippet IDs")
        evidence = []
        for ref in evidence_refs:
            snippet_id = ref.get("snippet_id") if isinstance(ref, dict) else ref
            if snippet_id not in hit_map:
                raise WorkbenchError(f"Answer {qid} cites non-retrieved or suppressed snippet: {snippet_id}")
            hit = hit_map[snippet_id]
            evidence.append({key: hit.get(key) for key in ("snippet_id", "document_id", "path", "source_path", "sha256", "field", "snippet", "locator", "annotation_ids", "knowledge_card_ids")})
        if status == "supported" and (not answer.strip() or not evidence):
            raise WorkbenchError(f"Supported answer {qid} requires non-empty answer and at least one retrieved snippet")
        if status == "unanswered" and evidence:
            raise WorkbenchError(f"Unanswered {qid} cannot claim supporting evidence")
        question.update({
            "status": status, "answer": answer.strip(), "evidence": evidence,
            "answer_policy": "Agent-attested after snippet review; the engine verifies citation membership, not semantic truth.",
        })
    report["coverage_matrix"] = [{
        "question_id": q["question_id"], "query": q["query"], "visible_hits": len(q["hits"]), "suppressed_hits": len(q["suppressed_hits"]),
        "status": q["status"], "evidence_count": len(q["evidence"]), "retrieval_status": q["retrieval_status"],
    } for q in report["questions"]]
    unanswered = [q["question_id"] for q in report["questions"] if q["status"] != "supported"]
    limits = [
        item for item in report.get("limits", [])
        if not str(item).startswith("Unanswered questions after Agent review:")
    ]
    if unanswered:
        limits.append("Unanswered questions after Agent review: " + ", ".join(unanswered))
    report["limits"] = list(dict.fromkeys(limits))
    report["partial"] = bool(report["limits"])
    write_json(output_dir / "search_report.json", report)
    workbench_hash = render_workbench(output_dir, report.get("case_id"), documents, report, manifest, annotations, knowledge_cards)
    records_path = output_dir / "change_records.jsonl"
    records = read_jsonl(records_path) if records_path.is_file() else []
    records = [row for row in records if row.get("action") != "agent_answer_finalize"]
    records.append({
        "action": "agent_answer_finalize", "status": "partial" if report["partial"] else "complete",
        "supported": sum(q["status"] == "supported" for q in report["questions"]), "unanswered": unanswered,
        "answers_sha256": sha256_file(Path(args.answers).resolve()) if args.answers else None,
        "artifact_sha256": {name: sha256_file(output_dir / name) for name in ("documents.jsonl", "index.json", "search_report.json", "workbench.html")},
        "evidence_backlinks": sum(len(hit.get("annotation_ids", [])) for q in report["questions"] for hit in q["hits"]),
        "workbench_sha256": workbench_hash, "note": "Citation membership validated; annotation needs_review warnings remain visible; semantic correctness remains Agent-reviewed.",
    })
    records = seal_change_records(records)
    write_jsonl(records_path, records)
    status = "partial" if report["partial"] else "complete"
    context = {
        "case_id": case.get("case_id", case.get("id")), "status": status,
        "summary": "Agent-reviewed evidence answers assembled; unanswered items and extraction limits remain explicit.",
        "results": report["questions"], "sources": documents, "coverage_matrix": report["coverage_matrix"],
        "annotations": annotations, "knowledge_cards": knowledge_cards,
        "change_records": records, "failures": report.get("failures", []), "skipped": report.get("skipped", []),
        "limits": report["limits"], "duplicates": manifest.get("duplicate_groups", []),
        "version_relations": manifest.get("version_relations", []),
        "artifacts": {"workbench": "workbench.html", "documents": "documents.jsonl", "annotations": "annotations.jsonl", "knowledge_cards": "knowledge_cards.jsonl", "search_report": "search_report.json", "index_manifest": "index_manifest.json", "change_records": "change_records.jsonl"},
        "index_manifest": "index_manifest.json", "search_report": "search_report.json",
        "metadata": {"engine_version": ENGINE_VERSION, "document_count": len(documents), "question_count": len(report["questions"]), "annotation_count": len(annotations), "knowledge_card_count": len(knowledge_cards), "change_chain": verify_change_chain(records)},
        "extraction": {"failures": report.get("failures", []), "skipped": report.get("skipped", []), "pdf_mode": report.get("pdf_mode", "unknown")},
    }
    draft = load_json(Path(args.result_draft).resolve()) if args.result_draft else None
    if draft is not None and not isinstance(draft, dict):
        raise WorkbenchError("Result draft must be a JSON object")
    result = assemble_result(case, draft, context)
    write_json(output_dir / "result.json", result)
    print(canonical_json({"status": status, "supported": len(report["questions"]) - len(unanswered), "unanswered": unanswered, "output_dir": str(output_dir)}))
    return 0


def query_command(args: argparse.Namespace) -> int:
    library = Path(args.library_dir).resolve()
    manifest = load_json(library / "index_manifest.json")
    for name, expected in manifest.get("artifacts", {}).items():
        path = library / name
        if not path.is_file() or sha256_file(path) != expected:
            raise WorkbenchError(f"Saved library artifact is missing or changed: {name}")
    documents = read_jsonl(library / "documents.jsonl")
    index = load_json(library / "index.json")
    groups, synonyms = load_synonyms_from_groups(manifest.get("synonym_groups", []))
    filters: Dict[str, Any] = {"tag": args.tag, "entity": args.entity, "path_prefix": args.path_prefix, "since": args.since, "until": args.until}
    selected = []
    filter_notes = []
    for doc in documents:
        reasons = []
        haystack = normalize(" ".join(doc["fields"].get(field, "") for field in FIELDS))
        tags = {token for token in lexical_tokens(normalize(doc["fields"].get("tags", ""))) }
        if args.tag and normalize(args.tag) not in tags:
            reasons.append("tag")
        if args.entity and normalize(args.entity) not in haystack:
            reasons.append("entity")
        if args.path_prefix and not doc["path"].startswith(args.path_prefix):
            reasons.append("path_prefix")
        dates = re.findall(r"\b(?:19|20)\d{2}(?:-\d{2}(?:-\d{2})?)?\b", haystack)
        date_keys = [value if len(value) == 10 else (value + "-12-31" if len(value) == 4 else value + "-01") for value in dates]
        if args.since and (not date_keys or max(date_keys) < args.since):
            reasons.append("since")
        if args.until and (not date_keys or min(date_keys) > args.until):
            reasons.append("until")
        if reasons:
            filter_notes.append({"path": doc["path"], "reasons": sorted(set(reasons))})
        else:
            selected.append(doc)
    selected_ids = {doc["document_id"] for doc in selected}
    index = {"postings": {kind: {term: [entry for entry in entries if entry[0] in selected_ids] for term, entries in terms.items()} for kind, terms in index["postings"].items()}}
    fields = args.field or list(FIELDS)
    question = normalize_questions([{
        "question_id": "saved-library-query", "query": args.query, "mode": args.mode, "fields": fields,
        "include_duplicates": args.include_duplicates, "include_superseded": args.include_superseded, "min_score": args.min_score,
    }], "query")[0]
    run = execute_search(question, selected, index, synonyms)
    report_path = library / "search_report.json"
    report = load_json(report_path) if report_path.is_file() else {}
    annotations = read_jsonl(library / "annotations.jsonl") if (library / "annotations.jsonl").is_file() else report.get("annotations", [])
    cards = read_jsonl(library / "knowledge_cards.jsonl") if (library / "knowledge_cards.jsonl").is_file() else report.get("knowledge_cards", [])
    hit_docs = {hit["document_id"] for hit in run["hits"]}
    records_path = library / "change_records.jsonl"
    library_records = read_jsonl(records_path) if records_path.is_file() else []
    chain = verify_change_chain(library_records)
    query_event = {
        "action": "library_query", "status": "complete", "query": args.query, "filters": filters,
        "visible_hits": len(run["hits"]), "suppressed_hits": len(run["suppressed_hits"]),
    }
    if chain["valid"] and library_records:
        query_change = seal_change_records(
            [query_event], previous_hash=chain["head_event_hash"], start_sequence=len(library_records) + 1,
        )[0]
    else:
        query_change = seal_change_records([query_event])[0]
    output = {
        "engine_version": ENGINE_VERSION, "library_dir": str(library), "case_id": report.get("case_id"),
        "query": args.query, "filters": filters, "fields": fields, "selected_documents": [d["path"] for d in selected],
        "filtered_out": filter_notes, "result": run,
        "annotations": [a for a in annotations if a["source_document"] in hit_docs],
        "knowledge_cards": [c for c in cards if c["source_document"] in hit_docs],
        "reuse_policy": "Read-only saved-library retrieval. Source files need not be present; documents/index/annotation/card hashes were verified.",
        "change_record_integrity": chain,
        "change_record": query_change,
    }
    if args.output:
        destination = Path(args.output).resolve()
        if destination == library or library in destination.parents:
            raise WorkbenchError("Query output must be outside the read-only library directory")
        write_json(destination, output)
    print(canonical_json(output))
    return 0


def load_synonyms_from_groups(groups: Any) -> Tuple[List[List[str]], Dict[str, set]]:
    mapping: Dict[str, set] = {}
    normalized_groups = []
    for group in groups if isinstance(groups, list) else []:
        if not isinstance(group, list) or len(group) < 2:
            continue
        normalized_group = sorted(set(normalize(item) for item in group if isinstance(item, str)))
        normalized_groups.append(normalized_group)
        for item in normalized_group:
            mapping.setdefault(item, set()).update(x for x in normalized_group if x != item)
    return normalized_groups, mapping


def resolve_pdftotext(args: argparse.Namespace) -> Optional[str]:
    if args.pdf_mode != "pdftotext":
        return None
    if args.pdftotext:
        candidate = Path(args.pdftotext)
        if candidate.parent != Path(".") or candidate.is_absolute():
            return str(candidate) if candidate.is_file() and os.access(candidate, os.X_OK) else None
        return shutil.which(str(candidate))
    return shutil.which("pdftotext")


def parser() -> argparse.ArgumentParser:
    root = argparse.ArgumentParser(description=__doc__)
    root.add_argument("--version", action="version", version=ENGINE_VERSION)
    commands = root.add_subparsers(dest="command", required=True)
    inspect_parser = commands.add_parser("inspect", help="Inventory sources and questions without extraction")
    inspect_parser.add_argument("--input-dir", required=True)
    inspect_parser.add_argument("--output-dir", required=True, help="Explicit inspection output directory (normally /app/work)")
    inspect_parser.add_argument("--materials-dir")
    inspect_parser.add_argument("--case-file")
    inspect_parser.add_argument("--questions")
    inspect_parser.add_argument("--max-file-bytes", type=int, default=20_000_000)
    inspect_parser.set_defaults(func=inspect_command)
    build = commands.add_parser("build", help="Extract, index, run questions, and render offline HTML")
    build.add_argument("--input-dir", required=True)
    build.add_argument("--output-dir", required=True, help="Final artifacts directory (normally /app/output)")
    build.add_argument("--work-dir", required=True, help="Inspection/traces directory (normally /app/work)")
    build.add_argument("--materials-dir")
    build.add_argument("--case-file")
    build.add_argument("--questions")
    build.add_argument("--synonyms")
    build.add_argument("--relations")
    build.add_argument("--annotations", help="Optional annotations JSON/JSONL with path/document_id, quote, note and locator")
    build.add_argument("--pdf-mode", choices=("skip", "pdftotext"), default="skip")
    build.add_argument("--pdftotext", help="Explicit executable name/path; no automatic OCR")
    build.add_argument("--max-file-bytes", type=int, default=20_000_000)
    build.set_defaults(func=build_command)
    finalize = commands.add_parser("finalize", help="Validate Agent answers and dynamically assemble result.json")
    finalize.add_argument("--case-file", required=True)
    finalize.add_argument("--output-dir", required=True)
    finalize.add_argument("--answers", help="Agent-written JSON/JSONL; supported answers must cite returned snippet IDs")
    finalize.add_argument("--result-draft", help="Optional draft object; explicit draft values and extra keys are retained")
    finalize.set_defaults(func=finalize_command)
    query = commands.add_parser("query", help="Read-only filtered reuse of a saved evidence library")
    query.add_argument("--library-dir", required=True)
    query.add_argument("--query", required=True)
    query.add_argument("--mode", choices=("auto", "exact", "token", "cjk_bigram"), default="auto")
    query.add_argument("--field", action="append", choices=FIELDS)
    query.add_argument("--tag")
    query.add_argument("--entity")
    query.add_argument("--path-prefix")
    query.add_argument("--since")
    query.add_argument("--until")
    query.add_argument("--include-duplicates", action="store_true")
    query.add_argument("--include-superseded", action="store_true")
    query.add_argument("--min-score", type=float, default=2.0)
    query.add_argument("--output", help="Optional query report outside the read-only library")
    query.set_defaults(func=query_command)
    return root


def main(argv: Optional[Sequence[str]] = None) -> int:
    args = parser().parse_args(argv)
    if getattr(args, "max_file_bytes", 1) <= 0:
        print("error: --max-file-bytes must be positive", file=sys.stderr)
        return 2
    if getattr(args, "command", None) == "build":
        args.pdftotext = resolve_pdftotext(args)
    try:
        return int(args.func(args))
    except WorkbenchError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2
    except Exception as exc:
        print(f"unexpected error: {type(exc).__name__}: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
