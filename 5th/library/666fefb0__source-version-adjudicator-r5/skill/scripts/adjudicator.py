#!/usr/bin/env python3
"""Evidence-first document-library inspection, validation, recovery, and finalization.

Python standard library only. PDF text extraction uses optional pdftotext.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import mimetypes
import os
from pathlib import Path, PurePosixPath
import re
import shutil
import stat
import subprocess
import sys
import tempfile
import zipfile
import xml.etree.ElementTree as ET

RELATIONS = {
    "duplicate_of", "preprint_of", "published_version_of", "revision_of",
    "supplement_of", "alias_of", "unknown",
}
STATUSES = {"observed_content", "administrative_assertion", "inference", "unknown"}
RUNTIME_FIELDS = {"case_id", "status", "partial", "sources", "operations_log", "change_log", "version_relations", "uncertainties", "errors"}
TEXT_SUFFIXES = {".txt", ".md", ".markdown", ".json", ".csv", ".tsv", ".yaml", ".yml", ".xml", ".html", ".htm"}


class ToolError(Exception):
    pass


def read_json(path: Path):
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, UnicodeError, json.JSONDecodeError) as exc:
        raise ToolError(f"cannot read JSON {path}: {exc}") from exc


def dump_json(path: Path, value) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    data = json.dumps(value, ensure_ascii=False, indent=2, sort_keys=True) + "\n"
    # Atomic replacement protects the latest honest partial result.
    fd, tmp = tempfile.mkstemp(prefix=".tmp-", dir=str(path.parent))
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            handle.write(data)
        os.replace(tmp, path)
    finally:
        if os.path.exists(tmp):
            os.unlink(tmp)


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def canonical_hash(value) -> str:
    return sha256_bytes(json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode("utf-8"))


def norm(text) -> str:
    return re.sub(r"\s+", " ", str(text)).strip()


def scalar_text(value) -> str:
    if value is True:
        return "true"
    if value is False:
        return "false"
    if value is None:
        return "null"
    return str(value)


def safe_relative(value: str) -> str:
    if not isinstance(value, str) or not value or "\\" in value:
        raise ToolError(f"unsafe relative path: {value!r}")
    pure = PurePosixPath(value)
    if pure.is_absolute() or ".." in pure.parts or "." in pure.parts or not pure.parts:
        raise ToolError(f"unsafe relative path: {value!r}")
    return str(pure)


def input_files(root: Path):
    files = []
    for path in root.rglob("*"):
        if path.is_symlink():
            continue
        if path.is_file():
            files.append(path)
    return sorted(files, key=lambda p: p.relative_to(root).as_posix())


def field_names(items) -> list[str]:
    if isinstance(items, str):
        return [items]
    if isinstance(items, dict):
        return [str(key) for key in items]
    answer = []
    if not isinstance(items, list):
        return answer
    for item in items:
        if isinstance(item, str):
            answer.append(item)
        elif isinstance(item, dict):
            for key in ("name", "field", "key", "path"):
                if isinstance(item.get(key), str):
                    answer.append(item[key])
                    break
    return answer


def required_fields(case: dict) -> list[str]:
    """Accept common list/dict contracts without assuming an official schema."""
    names = []
    contract = case.get("output_contract", {})
    if isinstance(contract, list):
        names.extend(field_names(contract))
    elif isinstance(contract, dict):
        for key in ("required_fields", "required", "fields"):
            names.extend(field_names(contract.get(key)))
        properties = contract.get("properties")
        if isinstance(properties, dict):
            # Preserve every declared property, including optional/custom ones.
            names.extend(str(k) for k in properties)
        known = {
            "required_fields", "required", "fields", "properties", "description", "title",
            "type", "additionalProperties", "$schema", "$id", "$defs", "definitions",
            "items", "examples", "default", "enum", "const",
        }
        # A direct field map may use any JSON value as its field specification.
        # Schema keywords are metadata, not spurious required output fields.
        names.extend(str(k) for k in contract if k not in known)
    names.extend(field_names(case.get("required_fields")))
    # Some cases put custom required fields beside, rather than inside, the contract.
    names.extend(field_names(case.get("custom_required_fields")))
    return list(dict.fromkeys(name for name in names if name and name != "case_id"))


def normalize_queries(case: dict) -> list[dict]:
    queries = case.get("queries", case.get("questions", case.get("searches", [])))
    if isinstance(queries, dict):
        queries = [{"id": str(k), "question": v} for k, v in queries.items()]
    answer = []
    if isinstance(queries, list):
        for index, query in enumerate(queries):
            if isinstance(query, str):
                answer.append({"id": f"q{index + 1}", "question": query})
            elif isinstance(query, dict):
                item = dict(query)
                item["id"] = str(item.get("id", item.get("query_id", f"q{index + 1}")))
                item["question"] = item.get("question", item.get("query", item.get("text", "")))
                answer.append(item)
    return answer


def contains_query_answer(value, query_id: str) -> bool:
    """Find an explicit query ID and a non-null answer at any output depth."""
    if isinstance(value, dict):
        if query_id in value and value[query_id] is not None:
            return True
        item_id = str(value.get("id", value.get("query_id", "")))
        if item_id == query_id and any(value.get(key) is not None for key in ("answer", "value", "results")):
            return True
        return any(contains_query_answer(child, query_id) for child in value.values())
    if isinstance(value, list):
        return any(contains_query_answer(child, query_id) for child in value)
    return False


def unanswered_queries(case: dict, output: dict) -> list[str]:
    queries = normalize_queries(case)
    if not queries:
        return []
    missing = []
    for query in queries:
        query_id = str(query["id"])
        answered = contains_query_answer(output, query_id)
        if not answered and len(queries) == 1:
            # A single scalar answer/search field is a supported compact contract.
            # Logs and status fields never count as an answer to the query.
            for key, value in output.items():
                folded = key.casefold()
                if (
                    any(token in folded for token in ("quer", "answer", "search"))
                    and not any(token in folded for token in ("log", "status", "contract", "definition"))
                    and not isinstance(value, (dict, list))
                    and value is not None
                ):
                    answered = True
                    break
        if not answered:
            missing.append(query_id)
    return missing


def extract_pdf(path: Path):
    executable = shutil.which("pdftotext")
    if not executable:
        return "pdftotext_unavailable", []
    try:
        proc = subprocess.run([executable, "-layout", str(path), "-"], capture_output=True, timeout=45, check=False)
    except (OSError, subprocess.TimeoutExpired):
        return "extraction_failed", []
    if proc.returncode:
        return "extraction_failed", []
    text = proc.stdout.decode("utf-8", errors="replace")
    pages = text.split("\f")
    if pages and not pages[-1].strip():
        pages.pop()
    if not any(page.strip() for page in pages):
        return "no_text_extracted", []
    return "ok", [{"locator": f"page {i + 1}", "text": page} for i, page in enumerate(pages)]


def extract_docx(path: Path):
    try:
        with zipfile.ZipFile(path) as archive:
            xml = archive.read("word/document.xml")
        root = ET.fromstring(xml)
        paragraphs = []
        for para in root.iter("{http://schemas.openxmlformats.org/wordprocessingml/2006/main}p"):
            text = "".join(node.text or "" for node in para.iter("{http://schemas.openxmlformats.org/wordprocessingml/2006/main}t"))
            if text:
                paragraphs.append(text)
        if not any(norm(paragraph) for paragraph in paragraphs):
            return "no_text_extracted", []
        return "ok", [{"locator": "document", "text": "\n".join(paragraphs)}]
    except (OSError, KeyError, zipfile.BadZipFile, ET.ParseError):
        return "extraction_failed", []


def extract_text(path: Path):
    suffix = path.suffix.lower()
    if suffix == ".pdf":
        return extract_pdf(path)
    if suffix == ".docx":
        return extract_docx(path)
    if suffix not in TEXT_SUFFIXES:
        return "unsupported_type", []
    try:
        if path.stat().st_size > 25 * 1024 * 1024:
            return "too_large", []
        raw = path.read_bytes()
        if b"\x00" in raw:
            return "binary_not_extracted", []
        text = raw.decode("utf-8-sig", errors="replace")
        if not text.strip():
            return "no_text_extracted", []
        status = "ok_with_replacement" if "\ufffd" in text else "ok"
        return status, [{"locator": "document", "text": text}]
    except PermissionError:
        return "permission_denied", []
    except OSError:
        return "extraction_failed", []


def metadata_field(case: dict, output=None) -> str:
    # Never overwrite a contract field that happens to be named adjudication.
    collision = "adjudication" in required_fields(case) or (isinstance(output, dict) and "adjudication" in output)
    return "source_version_adjudication" if collision else "adjudication"


def initial_result(case: dict, errors=None) -> dict:
    result = {
        "case_id": case["case_id"],
        "status": "partial",
        "partial": True,
        "uncertainties": ["Awaiting evidence-backed decisions."],
        "errors": errors or [],
    }
    for field in required_fields(case):
        if field not in result:
            result[field] = None
    result[metadata_field(case)] = {
        "status": "partial", "evidence": [], "observations": [], "relations": [],
        "contradictions": [], "operations": [], "warnings": ["Awaiting evidence-backed decisions."],
        "errors": errors or [],
    }
    return result


def permission_record(path: Path, stat_result=None) -> dict:
    stat_result = stat_result if stat_result is not None else path.stat()
    return {
        "mode": oct(stat.S_IMODE(stat_result.st_mode)),
        "readable": os.access(path, os.R_OK),
        "writable": os.access(path, os.W_OK),
        "executable": os.access(path, os.X_OK),
    }


def command_inspect(args) -> int:
    input_root = Path(args.input).resolve()
    work = Path(args.work).resolve()
    output = Path(args.output).resolve()
    case_path = input_root / "case.json"
    case = read_json(case_path)
    if not isinstance(case, dict) or "case_id" not in case:
        raise ToolError("case.json must be an object containing the original case_id")
    output.mkdir(parents=True, exist_ok=True)
    dump_json(output / "result.json", initial_result(case))  # early honest partial
    work.mkdir(parents=True, exist_ok=True)
    evidence_dir = work / "evidence"
    evidence_dir.mkdir(parents=True, exist_ok=True)
    inventory = []
    directories = []
    skipped_symlinks = []
    hash_groups = {}
    warnings = [
        "Duplicate hashes are duplicate candidates only, never revision or publication evidence.",
        "Filenames and administrative notes are assertions/leads, not observed publication truth.",
        "Only extracted text with an exact quote can support observed content or administrative assertions.",
    ]
    scan_errors = []
    for index, path in enumerate(input_files(input_root)):
        relative = path.relative_to(input_root).as_posix()
        digest = None
        segments = []
        status = "not_inspected"
        error_message = None
        permissions = None
        size = None
        try:
            stat_result = path.stat()
            size = stat_result.st_size
            permissions = permission_record(path, stat_result)
        except OSError as exc:
            error_message = f"{type(exc).__name__}: {exc}"
            status = "permission_denied" if isinstance(exc, PermissionError) else "stat_failed"
        try:
            digest = sha256_file(path)
        except PermissionError as exc:
            error_message = f"{type(exc).__name__}: {exc}"
            status = "permission_denied"
        except OSError as exc:
            error_message = f"{type(exc).__name__}: {exc}"
            status = "read_failed"
        if digest is not None:
            status, segments = extract_text(path)
            hash_groups.setdefault(digest, []).append(relative)
        cache = evidence_dir / f"{index:04d}.json"
        dump_json(cache, {"source_path": relative, "sha256": digest, "segments": segments})
        role = "case" if relative == "case.json" else "task" if relative == "task.md" else "library_file"
        item = {
            "path": relative, "role": role, "size": size, "sha256": digest,
            "media_type": mimetypes.guess_type(relative)[0] or "unknown",
            "permissions": permissions,
            "extraction_status": status, "evidence_cache": cache.relative_to(work).as_posix(),
        }
        if error_message:
            item["error"] = error_message
        inventory.append(item)
        if status not in {"ok", "unsupported_type"}:
            warnings.append(f"{relative}: {status}")
        if status in {"permission_denied", "read_failed", "stat_failed", "extraction_failed"}:
            scan_errors.append(f"{relative}: {status}")
    for path in sorted(input_root.rglob("*"), key=lambda p: p.relative_to(input_root).as_posix()):
        relative = path.relative_to(input_root).as_posix()
        if path.is_symlink():
            skipped_symlinks.append({"path": relative, "reason": "symlink_not_followed"})
        elif path.is_dir():
            try:
                directories.append({"path": relative, "permissions": permission_record(path)})
            except OSError as exc:
                directories.append({"path": relative, "permissions": None, "error": f"{type(exc).__name__}: {exc}"})
                scan_errors.append(f"{relative}: directory_stat_failed")
    for relative in skipped_symlinks:
        warnings.append(f"{relative['path']}: symlink_not_followed")
    inspection = {
        "case_id": case["case_id"], "required_output_fields": required_fields(case),
        "queries": normalize_queries(case), "task_path": "task.md", "inventory": inventory,
        "directories": directories, "skipped_symlinks": skipped_symlinks,
        "duplicate_hash_groups": [paths for paths in hash_groups.values() if len(paths) > 1],
        "warnings": warnings,
        "errors": scan_errors,
    }
    dump_json(work / "inspection.json", inspection)
    early = initial_result(case, scan_errors)
    early["uncertainties"] = warnings + ["Awaiting evidence-backed decisions."]
    early[metadata_field(case)]["warnings"] = early["uncertainties"]
    dump_json(output / "result.json", early)
    print(json.dumps({"inspection": str(work / "inspection.json"), "files": len(inventory), "errors": len(scan_errors), "early_result": str(output / "result.json")}, ensure_ascii=False))
    return 0


def load_context(input_root: Path, work: Path):
    case = read_json(input_root / "case.json")
    inspection = read_json(work / "inspection.json")
    if case.get("case_id") != inspection.get("case_id"):
        raise ToolError("case_id differs between case.json and inspection.json")
    caches = {}
    for item in inspection.get("inventory", []):
        cache_path = work / item["evidence_cache"]
        caches[item["path"]] = (item, read_json(cache_path))
    return case, inspection, caches


def pointer_get(document, pointer: str):
    if pointer == "":
        return document
    if not isinstance(pointer, str) or not pointer.startswith("/"):
        raise ToolError(f"invalid JSON pointer {pointer!r}")
    current = document
    for raw in pointer[1:].split("/"):
        token = raw.replace("~1", "/").replace("~0", "~")
        if isinstance(current, list):
            if not token.isdigit() or int(token) >= len(current):
                raise ToolError(f"JSON pointer does not exist: {pointer}")
            current = current[int(token)]
        elif isinstance(current, dict) and token in current:
            current = current[token]
        else:
            raise ToolError(f"JSON pointer does not exist: {pointer}")
    return current


def locate_quote(cache: dict, locator: str, quote: str) -> bool:
    if locator == "file-metadata sha256":
        return quote == cache.get("sha256")
    segments = cache.get("segments", [])
    if locator == "document":
        text = "\n".join(segment.get("text", "") for segment in segments)
    elif re.fullmatch(r"page [1-9][0-9]*", locator or ""):
        matches = [s.get("text", "") for s in segments if s.get("locator") == locator]
        text = matches[0] if matches else ""
    elif re.fullmatch(r"line [1-9][0-9]*", locator or ""):
        lines = "\n".join(s.get("text", "") for s in segments).splitlines()
        number = int(locator.split()[1])
        text = lines[number - 1] if number <= len(lines) else ""
    else:
        return False
    return bool(norm(quote)) and norm(quote) in norm(text)


def validate_source_claim(claim: dict, caches: dict, errors: list[str], label: str, value=None, check_value=False):
    status = claim.get("status")
    if not isinstance(status, str) or status not in STATUSES:
        errors.append(f"{label}: invalid/missing status {status!r}")
        return
    if status == "unknown":
        if check_value and value is not None:
            errors.append(f"{label}: unknown evidence requires a null output value")
        if not norm(claim.get("reason", "")):
            errors.append(f"{label}: unknown requires a reason")
        return
    for key in ("source_path", "locator", "quote"):
        if not isinstance(claim.get(key), str) or not claim.get(key):
            errors.append(f"{label}: {key} is required for {status}")
            return
    source = claim["source_path"]
    if source not in caches:
        errors.append(f"{label}: source_path is not in the inspected input: {source}")
        return
    if not locate_quote(caches[source][1], claim["locator"], claim["quote"]):
        errors.append(f"{label}: quote/locator not found in {source}")
        return
    if status == "inference":
        if not norm(claim.get("rationale", "")):
            errors.append(f"{label}: inference requires a rationale")
    elif check_value:
        if isinstance(value, (dict, list)):
            errors.append(f"{label}: {status} must cite scalar leaves, not a container")
        elif norm(scalar_text(value)) not in norm(claim["quote"]):
            errors.append(f"{label}: value is not present in its supporting quote")


def validate_output_evidence(decisions: dict, caches: dict, errors: list[str]):
    output = decisions.get("output")
    if not isinstance(output, dict):
        errors.append("decisions.output must be an object")
        return []
    evidence = decisions.get("evidence", [])
    if not isinstance(evidence, list):
        errors.append("decisions.evidence must be a list")
        return []
    for index, claim in enumerate(evidence):
        label = f"evidence[{index}]"
        if not isinstance(claim, dict):
            errors.append(f"{label}: must be an object")
            continue
        try:
            actual = pointer_get(output, claim.get("field"))
        except ToolError as exc:
            errors.append(f"{label}: {exc}")
            continue
        if "value" not in claim or claim["value"] != actual:
            errors.append(f"{label}: value must exactly equal output at {claim.get('field')}")
            continue
        validate_source_claim(claim, caches, errors, label, actual, True)
    return evidence


def validate_observations(decisions: dict, caches: dict, errors: list[str]):
    observations = decisions.get("observations", [])
    if not isinstance(observations, list):
        errors.append("decisions.observations must be a list")
        return []
    for index, claim in enumerate(observations):
        label = f"observations[{index}]"
        if not isinstance(claim, dict) or not isinstance(claim.get("document_path"), str) or claim.get("document_path") not in caches:
            errors.append(f"{label}: document_path must identify an inspected input")
            continue
        if not isinstance(claim.get("field"), str) or "value" not in claim:
            errors.append(f"{label}: field and value are required")
            continue
        validate_source_claim(claim, caches, errors, label, claim["value"], True)
    return observations


def validate_relations(decisions: dict, caches: dict, errors: list[str]):
    relations = decisions.get("relations", [])
    if not isinstance(relations, list):
        errors.append("decisions.relations must be a list")
        return []
    for index, relation in enumerate(relations):
        label = f"relations[{index}]"
        if not isinstance(relation, dict):
            errors.append(f"{label}: must be an object")
            continue
        kind = relation.get("relation")
        source, target = relation.get("source_path"), relation.get("target_path")
        if not isinstance(kind, str) or kind not in RELATIONS:
            errors.append(f"{label}: unsupported relation {kind!r}")
            continue
        if not isinstance(source, str) or not isinstance(target, str) or source not in caches or target not in caches or source == target:
            errors.append(f"{label}: source/target must be distinct inspected inputs")
            continue
        status = relation.get("status")
        evidence = relation.get("evidence", [])
        if kind == "unknown" or status == "unknown":
            if kind != "unknown" or status != "unknown" or not norm(relation.get("reason", "")):
                errors.append(f"{label}: unknown relation and status must occur together with a reason")
            continue
        if not isinstance(status, str) or status not in {"observed_content", "administrative_assertion", "inference"}:
            errors.append(f"{label}: invalid relation status")
            continue
        if not isinstance(evidence, list) or not evidence:
            errors.append(f"{label}: non-unknown relation needs evidence")
            continue
        for j, base in enumerate(evidence):
            claim = dict(base) if isinstance(base, dict) else {}
            claim["status"] = status
            if status == "inference":
                claim["rationale"] = relation.get("rationale", "")
            validate_source_claim(claim, caches, errors, f"{label}.evidence[{j}]", kind, False)
        if kind == "duplicate_of" and caches[source][0]["sha256"] != caches[target][0]["sha256"]:
            errors.append(f"{label}: duplicate_of requires byte-identical SHA-256 hashes")
        if kind != "duplicate_of" and all(e.get("locator") == "file-metadata sha256" for e in evidence if isinstance(e, dict)):
            errors.append(f"{label}: byte hashes alone cannot establish {kind}")
    return relations


def normalized_value(value):
    if isinstance(value, str):
        return norm(value).casefold().rstrip(".")
    return value


def validate_contradictions(decisions, observations, relations, errors):
    contradictions = decisions.get("contradictions", [])
    if not isinstance(contradictions, list):
        errors.append("decisions.contradictions must be a list")
        return []
    declared = set()
    for index, item in enumerate(contradictions):
        if not isinstance(item, dict) or not isinstance(item.get("document_path"), str) or not item.get("document_path") or not isinstance(item.get("field"), str) or not item.get("field") or not isinstance(item.get("values"), list):
            errors.append(f"contradictions[{index}]: document_path, field, and values are required")
            continue
        declared.add((item["document_path"], item["field"]))
    groups = {}
    for claim in observations:
        if isinstance(claim, dict) and isinstance(claim.get("field"), str) and claim.get("field") in {"doi", "title", "year", "admin_note", "administrative_note", "version_note"}:
            key = (claim.get("document_path"), claim.get("field"))
            groups.setdefault(key, set()).add(json.dumps(normalized_value(claim.get("value")), sort_keys=True))
    for key, values in groups.items():
        if len(values) > 1 and key not in declared:
            errors.append(f"contradictory {key[0]} {key[1]} observations must be surfaced in contradictions")
    pairs = {}
    for rel in relations:
        if isinstance(rel, dict) and isinstance(rel.get("source_path"), str) and isinstance(rel.get("target_path"), str) and isinstance(rel.get("relation"), str) and rel.get("relation") != "unknown":
            pairs.setdefault((rel.get("source_path"), rel.get("target_path")), set()).add(rel.get("relation"))
    for (source, target), kinds in pairs.items():
        if len(kinds) > 1 and (source, "version_relation") not in declared:
            errors.append(f"conflicting version relations for {source} must be surfaced in contradictions")
    return contradictions


def validate_operations(decisions, caches, errors):
    operations = decisions.get("operations", [])
    if not isinstance(operations, list):
        errors.append("decisions.operations must be a list")
        return []
    for index, op in enumerate(operations):
        label = f"operations[{index}]"
        if not isinstance(op, dict) or not isinstance(op.get("op"), str) or op.get("op") not in {"recover_file", "organize_copy", "write_text", "write_json"}:
            errors.append(f"{label}: unsupported operation")
            continue
        try:
            destination = safe_relative(op.get("destination"))
            if destination == "result.json":
                raise ToolError("operations may not replace result.json")
        except ToolError as exc:
            errors.append(f"{label}: {exc}")
        if op.get("on_conflict") not in {None, "error", "rename"}:
            errors.append(f"{label}: on_conflict must be 'error' or 'rename'")
        if op.get("on_conflict") == "rename" and op.get("overwrite"):
            errors.append(f"{label}: on_conflict=rename and overwrite are mutually exclusive")
        if op["op"] in {"recover_file", "organize_copy"}:
            source = op.get("source_path")
            if not isinstance(source, str) or source not in caches:
                errors.append(f"{label}: source_path is not in inspected input")
            elif not isinstance(caches[source][0].get("sha256"), str) or op.get("expected_sha256") != caches[source][0]["sha256"]:
                errors.append(f"{label}: expected_sha256 must match a readable inspected source")
        elif op["op"] == "write_text" and not isinstance(op.get("text"), str):
            errors.append(f"{label}: text must be a string")
        elif op["op"] == "write_json":
            try:
                json.dumps(op.get("value"), allow_nan=False)
            except (TypeError, ValueError) as exc:
                errors.append(f"{label}: invalid JSON value: {exc}")
    return operations


def validate_planned_skipped(decisions, caches, operations, errors):
    planned = decisions.get("planned_skipped", [])
    if not isinstance(planned, list):
        errors.append("decisions.planned_skipped must be a list")
        return []
    operation_sources = {
        op.get("source_path") for op in operations
        if isinstance(op, dict) and op.get("op") in {"recover_file", "organize_copy"}
    }
    seen = set()
    for index, item in enumerate(planned):
        label = f"planned_skipped[{index}]"
        if not isinstance(item, dict):
            errors.append(f"{label}: must be an object")
            continue
        source = item.get("source_path")
        if not isinstance(source, str) or source not in caches:
            errors.append(f"{label}: source_path is not in inspected input")
        elif source in operation_sources:
            errors.append(f"{label}: source also has a requested copy operation")
        elif source in seen:
            errors.append(f"{label}: duplicate source_path")
        else:
            seen.add(source)
        for field in ("reason", "recovery"):
            if not isinstance(item.get(field), str) or not item.get(field).strip():
                errors.append(f"{label}: {field} must be a nonempty string")
    return [item for item in planned if isinstance(item, dict)]


def leaves(value, pointer=""):
    if isinstance(value, dict) and value:
        for key, child in value.items():
            token = str(key).replace("~", "~0").replace("/", "~1")
            yield from leaves(child, pointer + "/" + token)
    elif isinstance(value, list) and value:
        for index, child in enumerate(value):
            yield from leaves(child, pointer + "/" + str(index))
    else:
        yield pointer, value


def coverage(decisions, case):
    required = required_fields(case)
    output = decisions.get("output", {}) if isinstance(decisions.get("output"), dict) else {}
    evidence = decisions.get("evidence", []) if isinstance(decisions.get("evidence"), list) else []
    claims = {item.get("field"): item for item in evidence if isinstance(item, dict) and isinstance(item.get("field"), str)}
    missing, unknown = [], []
    for pointer, value in leaves(output):
        if pointer == "" and output == {}:
            continue  # An operations-only case may legitimately have an empty output object.
        root_field = pointer[1:].split("/", 1)[0].replace("~1", "/").replace("~0", "~") if pointer else ""
        if root_field in RUNTIME_FIELDS:
            continue
        covered = None
        current = pointer
        while True:
            if current in claims:
                covered = claims[current]
                break
            if not current:
                break
            current = current.rsplit("/", 1)[0]
        if covered is None:
            missing.append(pointer)
        elif covered.get("status") == "unknown":
            unknown.append(pointer)
    for field in required:
        if field not in output and field not in RUNTIME_FIELDS:
            missing.append("/" + field.replace("~", "~0").replace("/", "~1"))
    missing.extend("/queries/" + query_id for query_id in unanswered_queries(case, output))
    return sorted(set(missing)), sorted(set(unknown))


def command_validate(args) -> int:
    input_root, work = Path(args.input).resolve(), Path(args.work).resolve()
    case, inspection, caches = load_context(input_root, work)
    decisions_path = Path(args.decisions).resolve()
    decisions = read_json(decisions_path)
    if not isinstance(decisions, dict):
        raise ToolError("decisions must be a JSON object")
    errors = []
    evidence = validate_output_evidence(decisions, caches, errors)
    observations = validate_observations(decisions, caches, errors)
    relations = validate_relations(decisions, caches, errors)
    contradictions = validate_contradictions(decisions, observations, relations, errors)
    operations = validate_operations(decisions, caches, errors)
    planned_skipped = validate_planned_skipped(decisions, caches, operations, errors)
    missing, unknown = coverage(decisions, case)
    warnings = []
    if missing:
        warnings.append("Missing field-level evidence or required output fields: " + ", ".join(missing))
    if unknown:
        warnings.append("Unknown fields keep the result partial: " + ", ".join(unknown))
    report = {
        "valid": not errors, "decisions_sha256": canonical_hash(decisions),
        "errors": errors, "warnings": warnings, "missing_evidence": missing, "unknown_fields": unknown,
        "counts": {"evidence": len(evidence), "observations": len(observations), "relations": len(relations), "contradictions": len(contradictions), "operations": len(operations), "planned_skipped": len(planned_skipped)},
    }
    destination = Path(args.report).resolve() if args.report else work / "validation.json"
    dump_json(destination, report)
    print(json.dumps({"validation": str(destination), "valid": report["valid"], "errors": len(errors), "warnings": len(warnings)}, ensure_ascii=False))
    return 0 if not errors else 2


def safe_output_path(output: Path, relative: str):
    relative = safe_relative(relative)
    if relative == "result.json":
        raise ToolError("operations may not replace result.json")
    destination = (output / relative).resolve()
    if output != destination and output not in destination.parents:
        raise ToolError(f"destination escapes output: {relative}")
    return destination


def dump_jsonl(path: Path, rows) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    data = "".join(json.dumps(row, ensure_ascii=False, sort_keys=True) + "\n" for row in rows)
    fd, tmp = tempfile.mkstemp(prefix=".tmp-", dir=str(path.parent))
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            handle.write(data)
        os.replace(tmp, path)
    finally:
        if os.path.exists(tmp):
            os.unlink(tmp)


def operation_fingerprint(output: Path, receipts) -> dict:
    entries = []
    for item in receipts:
        if item.get("status") not in {"completed", "verified_skip", "conflict_renamed"}:
            continue
        relative = item.get("actual_destination", item.get("destination"))
        path = safe_output_path(output, relative)
        digest = sha256_file(path) if path.is_file() else "missing"
        entries.append(f"{relative}:{digest}")
    blob = "\n".join(sorted(entries))
    return {"file_count": len(entries), "fingerprint": sha256_bytes(blob.encode("utf-8"))}


def conflict_destination(output: Path, relative: str) -> tuple[str, Path]:
    pure = PurePosixPath(relative)
    number = 2
    while True:
        candidate = str(pure.with_name(f"{pure.stem}-{number}{pure.suffix}"))
        path = safe_output_path(output, candidate)
        if not path.exists():
            return candidate, path
        number += 1


def command_execute(args) -> int:
    input_root, work, output = Path(args.input).resolve(), Path(args.work).resolve(), Path(args.output).resolve()
    _, _, caches = load_context(input_root, work)
    decisions = read_json(Path(args.decisions).resolve())
    validation = read_json(Path(args.validation).resolve()) if args.validation else read_json(work / "validation.json")
    plan_hash = canonical_hash(decisions)
    if not validation.get("valid") or validation.get("decisions_sha256") != plan_hash:
        raise ToolError("validation is invalid or stale; validate these decisions first")
    errors = []
    operations = validate_operations(decisions, caches, errors)
    planned_skipped = validate_planned_skipped(decisions, caches, operations, errors)
    if errors:
        raise ToolError("; ".join(errors))
    stop_after = getattr(args, "stop_after", None)
    if stop_after is not None and stop_after < 1:
        raise ToolError("stop_after must be positive")
    output.mkdir(parents=True, exist_ok=True)
    dump_json(output / "ops_plan.json", {"plan_hash": plan_hash, "operations": operations, "planned_skipped": planned_skipped})
    previous_operations = []
    execution_path = work / "execution.json"
    if execution_path.is_file():
        try:
            previous = read_json(execution_path)
            if previous.get("decisions_sha256") == plan_hash:
                previous_operations = previous.get("operations", [])
        except ToolError:
            previous_operations = []
    receipts = []
    receipt = {
        "decisions_sha256": plan_hash, "plan_hash": plan_hash, "operations": receipts,
        "errors": [], "status": "running", "new_executions": 0,
    }

    def checkpoint():
        dump_json(execution_path, receipt)
        dump_jsonl(output / "operations.jsonl", receipts)

    checkpoint()
    for index, op in enumerate(operations):
        try:
            destination = safe_output_path(output, op["destination"])
            destination.parent.mkdir(parents=True, exist_ok=True)
            if op["op"] in {"recover_file", "organize_copy"}:
                source = (input_root / op["source_path"]).resolve()
                if input_root not in source.parents or sha256_file(source) != op["expected_sha256"]:
                    raise ToolError(f"operation {index}: source changed or escaped input")
                data = source.read_bytes()
            elif op["op"] == "write_text":
                data = op["text"].encode("utf-8")
            else:
                data = (json.dumps(op["value"], ensure_ascii=False, indent=2, sort_keys=True) + "\n").encode("utf-8")
            digest = sha256_bytes(data)
            previous = previous_operations[index] if index < len(previous_operations) else None
            if isinstance(previous, dict) and previous.get("status") in {"completed", "verified_skip", "conflict_renamed"}:
                previous_relative = previous.get("actual_destination", previous.get("destination"))
                if previous.get("op") == op["op"] and previous.get("destination") == op["destination"] and previous.get("sha256") == digest:
                    previous_path = safe_output_path(output, previous_relative)
                    if previous_path.is_file() and not previous_path.is_symlink() and sha256_file(previous_path) == digest:
                        resumed = dict(previous)
                        resumed["status"] = "verified_skip"
                        receipts.append(resumed)
                        checkpoint()
                        continue
            actual_relative = op["destination"]
            actual_path = destination
            status = "completed"
            created = False
            overwritten = False
            should_write = True
            if destination.exists():
                if destination.is_symlink() or not destination.is_file():
                    raise ToolError(f"operation {index}: destination is not a regular file")
                if destination.read_bytes() == data:
                    should_write = False
                elif op.get("on_conflict") == "rename":
                    actual_relative, actual_path = conflict_destination(output, op["destination"])
                    actual_path.parent.mkdir(parents=True, exist_ok=True)
                    status = "conflict_renamed"
                    created = True
                elif op.get("overwrite"):
                    overwritten = True
                else:
                    raise ToolError(f"operation {index}: destination differs; set overwrite=true or on_conflict=rename explicitly")
            else:
                created = True
            if should_write:
                actual_path.write_bytes(data)
            operation_receipt = {
                "op": op["op"], "destination": op["destination"], "sha256": digest,
                "bytes": len(data), "status": status, "created": created,
            }
            if actual_relative != op["destination"]:
                operation_receipt["actual_destination"] = actual_relative
            if overwritten:
                operation_receipt["overwritten"] = True
            if not should_write:
                operation_receipt["note"] = "already present, identical; no write"
            receipts.append(operation_receipt)
            receipt["new_executions"] += 1
            checkpoint()
            if stop_after is not None and receipt["new_executions"] >= stop_after:
                receipt["status"] = "interrupted"
                receipt["errors"] = [f"Injected interruption after {stop_after} new operation(s)."]
                checkpoint()
                print(json.dumps({"execution": str(execution_path), "interrupted": True, "completed": len(receipts)}, ensure_ascii=False))
                return 3
        except (ToolError, OSError) as exc:
            receipts.append({
                "op": op["op"], "destination": op.get("destination"),
                "status": "failed", "error": str(exc),
            })
            for skipped in operations[index + 1:]:
                receipts.append({
                    "op": skipped["op"], "destination": skipped.get("destination"),
                    "status": "skipped", "reason": "An earlier operation failed; no later operation was attempted.",
                })
            message = str(exc)
            if not message.startswith(f"operation {index}:"):
                message = f"operation {index}: {message}"
            receipt["errors"] = [message]
            receipt["status"] = "failed"
            checkpoint()
            print(json.dumps({"execution": str(execution_path), "completed": index, "failed": 1, "skipped": len(operations) - index - 1}, ensure_ascii=False))
            return 2
    receipt["status"] = "complete"
    receipt["errors"] = []
    checkpoint()
    print(json.dumps({"execution": str(execution_path), "completed": len(receipts), "new_executions": receipt["new_executions"], "verified_skips": sum(op.get("status") == "verified_skip" for op in receipts)}, ensure_ascii=False))
    return 0


def command_verify(args) -> int:
    input_root, work, output = Path(args.input).resolve(), Path(args.work).resolve(), Path(args.output).resolve()
    _, inspection, caches = load_context(input_root, work)
    decisions = read_json(Path(args.decisions).resolve())
    plan_hash = canonical_hash(decisions)
    validation = read_json(Path(args.validation).resolve()) if args.validation else read_json(work / "validation.json")
    problems = []
    if not validation.get("valid") or validation.get("decisions_sha256") != plan_hash:
        problems.append("validation is invalid or stale")
    validation_errors = []
    operations = validate_operations(decisions, caches, validation_errors)
    planned_skipped = validate_planned_skipped(decisions, caches, operations, validation_errors)
    problems.extend(validation_errors)
    try:
        plan = read_json(output / "ops_plan.json")
        if plan.get("plan_hash") != plan_hash:
            problems.append("ops_plan.json is stale for these decisions")
        if plan.get("operations") != operations or plan.get("planned_skipped", []) != planned_skipped:
            problems.append("ops_plan.json payload differs from validated decisions")
    except ToolError as exc:
        problems.append(str(exc))
    receipts = []
    try:
        execution = read_json(work / "execution.json")
        if execution.get("decisions_sha256") != plan_hash or execution.get("status") != "complete":
            problems.append("a complete current execution is required")
        receipts = execution.get("operations", [])
        if not isinstance(receipts, list) or len(receipts) != len(operations):
            problems.append("execution receipt count differs from the operation plan")
            receipts = receipts if isinstance(receipts, list) else []
        for error in execution.get("errors", []):
            if error not in problems:
                problems.append(error)
    except ToolError as exc:
        problems.append(str(exc))
    success_statuses = {"completed", "verified_skip", "conflict_renamed"}
    checked = 0
    for index, op in enumerate(operations):
        if index >= len(receipts) or not isinstance(receipts[index], dict):
            problems.append(f"operation {index}: receipt missing")
            continue
        item = receipts[index]
        if item.get("status") not in success_statuses:
            problems.append(f"operation {index}: status is {item.get('status')}")
            continue
        if item.get("op") != op.get("op") or item.get("destination") != op.get("destination"):
            problems.append(f"operation {index}: receipt does not match planned operation")
            continue
        if op["op"] in {"recover_file", "organize_copy"}:
            expected_digest = op.get("expected_sha256")
        elif op["op"] == "write_text":
            expected_digest = sha256_bytes(op["text"].encode("utf-8"))
        else:
            expected_digest = sha256_bytes((json.dumps(op["value"], ensure_ascii=False, indent=2, sort_keys=True) + "\n").encode("utf-8"))
        relative = item.get("actual_destination", item.get("destination"))
        path = safe_output_path(output, relative)
        if item.get("sha256") != expected_digest:
            problems.append(f"operation {index}: receipt hash does not match planned content")
        elif not path.is_file() or path.is_symlink():
            problems.append(f"operation {index}: destination missing or not a regular file: {relative}")
        elif sha256_file(path) != expected_digest:
            problems.append(f"operation {index}: destination hash mismatch: {relative}")
        else:
            checked += 1
    library_files = sorted(
        item["path"] for item in inspection.get("inventory", [])
        if item.get("role") == "library_file" and isinstance(item.get("path"), str)
    )
    library_set = set(library_files)
    operated = {op.get("source_path") for op in operations if op.get("source_path") in library_set}
    reviewed = set()

    def add_reviewed(value):
        if isinstance(value, str) and value in library_set:
            reviewed.add(value)

    for section in ("evidence", "observations", "relations"):
        entries = decisions.get(section, [])
        if not isinstance(entries, list):
            continue
        for item in entries:
            if not isinstance(item, dict):
                continue
            for key in ("source_path", "target_path", "document_path"):
                add_reviewed(item.get(key))
            nested = item.get("evidence", [])
            if isinstance(nested, list):
                for claim in nested:
                    if isinstance(claim, dict):
                        add_reviewed(claim.get("source_path"))
    skipped = {item.get("source_path") for item in planned_skipped if item.get("source_path") in library_set}
    unaccounted = sorted(library_set - operated - reviewed - skipped)
    if unaccounted:
        problems.append("unaccounted input library files: " + ", ".join(unaccounted))
    report = {
        "plan_hash": plan_hash,
        "ok": not problems,
        "problems": problems,
        "checked_operations": checked,
        "planned_skipped": planned_skipped,
        "input_library_files": len(library_files),
        "operated_library_files": sorted(operated),
        "reviewed_only": sorted((reviewed - operated) & library_set),
        "unaccounted_library_files": unaccounted,
        "statement": "Every requested operation has a current hash-matching receipt, and every input library file is operated, reviewed, or explicitly skipped." if not problems else "Verification failed; inspect problems before certification or finalization.",
    }
    dump_json(output / "verify_report.json", report)
    print(json.dumps({"verification": str(output / "verify_report.json"), "ok": report["ok"], "checked_operations": checked, "unaccounted": len(unaccounted)}, ensure_ascii=False))
    return 0 if report["ok"] else 2


def command_certify(args) -> int:
    work, output = Path(args.work).resolve(), Path(args.output).resolve()
    decisions = read_json(Path(args.decisions).resolve())
    plan_hash = canonical_hash(decisions)
    try:
        first_verify = command_verify(args)
        first_execution = read_json(work / "execution.json")
        if first_execution.get("decisions_sha256") != plan_hash or first_execution.get("status") != "complete":
            raise ToolError("a complete current execution is required before certification")
        first = operation_fingerprint(output, first_execution.get("operations", []))
        execute_code = command_execute(args)
        second_execution = read_json(work / "execution.json")
        second = operation_fingerprint(output, second_execution.get("operations", []))
        second_verify = command_verify(args)
        granted = first_verify == 0 and execute_code == 0 and second_verify == 0 and second_execution.get("new_executions") == 0 and first == second
        certificate = {
            "plan_hash": plan_hash, "granted": granted,
            "first_run": first, "second_run": second,
            "second_run_new_executions": second_execution.get("new_executions"),
            "verification": {"report": "verify_report.json", "first_run_ok": first_verify == 0, "second_run_ok": second_verify == 0},
            "statement": "identical plan rerun produced the same operation-artifact fingerprint with zero new executions and passing verification" if granted else "verification failed, operation artifacts changed, or the rerun required new executions; certification denied",
        }
    except (ToolError, OSError) as exc:
        certificate = {"plan_hash": plan_hash, "granted": False, "errors": [str(exc)]}
    dump_json(output / "idempotency_certificate.json", certificate)
    print(json.dumps({"certificate": str(output / "idempotency_certificate.json"), "granted": certificate["granted"]}, ensure_ascii=False))
    return 0 if certificate["granted"] else 2


def command_undo(args) -> int:
    work, output = Path(args.work).resolve(), Path(args.output).resolve()
    execution = read_json(work / "execution.json")
    removed, missing, modified_preserved, non_created = [], [], [], []
    for item in reversed(execution.get("operations", [])):
        if item.get("status") not in {"completed", "verified_skip", "conflict_renamed"}:
            continue
        relative = item.get("actual_destination", item.get("destination"))
        if not item.get("created"):
            non_created.append(relative)
            continue
        path = safe_output_path(output, relative)
        if not path.exists():
            missing.append(relative)
        elif path.is_symlink() or not path.is_file() or sha256_file(path) != item.get("sha256"):
            modified_preserved.append(relative)
        else:
            path.unlink()
            removed.append(relative)
            parent = path.parent
            while parent != output and parent.is_dir() and not any(parent.iterdir()):
                parent.rmdir()
                parent = parent.parent
    rolled_back = not missing and not modified_preserved and not any(item.get("overwritten") for item in execution.get("operations", []))
    log = {
        "plan_hash": execution.get("plan_hash", execution.get("decisions_sha256")),
        "removed": removed, "missing": missing, "modified_preserved": modified_preserved,
        "non_created_preserved": non_created, "rolled_back": rolled_back,
        "note": "Only plan-created, hash-matching files were removed; inputs and pre-existing or modified outputs were preserved.",
    }
    dump_json(output / "undo_log.json", log)
    execution["status"] = "undone" if rolled_back else "undo_partial"
    dump_json(work / "execution.json", execution)
    journal = output / "operations.jsonl"
    if journal.is_file():
        os.replace(journal, output / "operations.jsonl.undone")
    print(json.dumps({"undo": str(output / "undo_log.json"), "removed": len(removed), "rolled_back": rolled_back}, ensure_ascii=False))
    return 0 if rolled_back else 2


def command_finalize(args) -> int:
    input_root, work, output = Path(args.input).resolve(), Path(args.work).resolve(), Path(args.output).resolve()
    case = read_json(input_root / "case.json")
    decisions = read_json(Path(args.decisions).resolve())
    validation = read_json(Path(args.validation).resolve()) if args.validation else read_json(work / "validation.json")
    stale = validation.get("decisions_sha256") != canonical_hash(decisions)
    errors = list(validation.get("errors", []))
    inspection = read_json(work / "inspection.json")
    for error in inspection.get("errors", []):
        if error not in errors:
            errors.append(error)
    if stale:
        errors.append("Validation is stale for these decisions.")
    output.mkdir(parents=True, exist_ok=True)
    if not isinstance(decisions.get("output"), dict):
        result = initial_result(case, errors + ["decisions.output is missing or invalid."])
        dump_json(output / "result.json", result)
        print(json.dumps({"result": str(output / "result.json"), "status": "partial", "errors": len(result[metadata_field(case)]["errors"])}))
        return 2
    result = dict(decisions["output"])
    result["case_id"] = case["case_id"]  # original ID always wins
    for field in required_fields(case):
        result.setdefault(field, None)
    operations = decisions.get("operations", [])
    receipts = []
    certificate = None
    verification = None
    if operations:
        try:
            execution = read_json(work / "execution.json")
            if execution.get("decisions_sha256") != canonical_hash(decisions):
                errors.append("Execution receipt is stale.")
            else:
                receipts = execution.get("operations", [])
                if execution.get("status", "complete") != "complete":
                    errors.append("Execution did not complete; inspect failed and skipped operation receipts.")
                for error in execution.get("errors", []):
                    if error not in errors:
                        errors.append(error)
            if not errors and len(receipts) != len(operations):
                errors.append("Not all requested operations have execution receipts.")
        except ToolError as exc:
            errors.append(str(exc))
        try:
            verification = read_json(output / "verify_report.json")
            if verification.get("plan_hash") != canonical_hash(decisions):
                errors.append("Verification report is stale for these decisions.")
            elif not verification.get("ok"):
                errors.append("Verification failed; inspect verify_report.json problems.")
        except ToolError:
            errors.append("Verification report missing; run verify after execute and before certify.")
        try:
            certificate = read_json(output / "idempotency_certificate.json")
            if certificate.get("plan_hash") != canonical_hash(decisions):
                errors.append("Idempotency certificate is stale for these decisions.")
            elif not certificate.get("granted"):
                errors.append("Idempotency certificate was not granted.")
        except ToolError:
            errors.append("Idempotency certificate missing; run certify after a complete execute.")
    missing, unknown = coverage(decisions, case)
    planned_skipped = decisions.get("planned_skipped", [])
    if not isinstance(planned_skipped, list):
        planned_skipped = []
    status = "complete" if not errors and not missing and not unknown and not planned_skipped else "partial"
    warnings = list(validation.get("warnings", []))
    for item in planned_skipped:
        if isinstance(item, dict):
            note = f"Planned skip: {item.get('source_path')} — {item.get('reason')}; recovery: {item.get('recovery')}"
            if note not in warnings:
                warnings.append(note)
    for field in required_fields(case):
        if field not in decisions["output"] and field not in RUNTIME_FIELDS:
            note = "Required field was absent; finalized as null: " + field
            if note not in warnings:
                warnings.append(note)
    # Runtime fields are derived from receipts/validation, never invented as evidence.
    result["status"] = status
    result["partial"] = status != "complete"
    if "sources" in required_fields(case) and "sources" not in decisions["output"]:
        result["sources"] = inspection.get("inventory", [])
    if "operations_log" in required_fields(case) and "operations_log" not in decisions["output"]:
        result["operations_log"] = {"operations": receipts, "count": len(receipts), "planned_skipped": planned_skipped, "validation": validation}
    if "change_log" in required_fields(case) and "change_log" not in decisions["output"]:
        result["change_log"] = receipts
    if "version_relations" in required_fields(case) and "version_relations" not in decisions["output"]:
        result["version_relations"] = decisions.get("relations", [])
    prior_uncertainties = result.get("uncertainties", [])
    if not isinstance(prior_uncertainties, list):
        prior_uncertainties = [prior_uncertainties] if prior_uncertainties else []
    result["uncertainties"] = list(dict.fromkeys(str(item) for item in prior_uncertainties + warnings))
    result["errors"] = errors
    metadata = {
        "status": status, "evidence": decisions.get("evidence", []),
        "observations": decisions.get("observations", []), "relations": decisions.get("relations", []),
        "contradictions": decisions.get("contradictions", []), "operations": receipts,
        "warnings": warnings, "errors": errors, "planned_skipped": planned_skipped,
    }
    if operations:
        metadata["plan_hash"] = canonical_hash(decisions)
        metadata["verification"] = verification
        metadata["idempotency_certificate"] = certificate
    result[metadata_field(case, decisions["output"])] = metadata
    dump_json(output / "result.json", result)
    print(json.dumps({"result": str(output / "result.json"), "status": status, "errors": len(errors), "warnings": len(warnings)}, ensure_ascii=False))
    return 2 if errors else 0


def command_search(args) -> int:
    work = Path(args.work).resolve()
    inspection = read_json(work / "inspection.json")
    needle = norm(args.query).casefold()
    if not needle:
        raise ToolError("search query may not be empty")
    if args.limit < 1:
        raise ToolError("search limit must be positive")
    matches = []
    for item in inspection.get("inventory", []):
        cache = read_json(work / item["evidence_cache"])
        for segment in cache.get("segments", []):
            text = segment.get("text", "")
            for line_number, line in enumerate(text.splitlines(), 1):
                if needle in norm(line).casefold():
                    matches.append({"source_path": item["path"], "locator": segment.get("locator"), "line_in_segment": line_number, "quote": line.strip()})
                    if len(matches) >= args.limit:
                        break
            if len(matches) >= args.limit:
                break
        if len(matches) >= args.limit:
            break
    destination = Path(args.output).resolve() if args.output else work / "search_results.json"
    dump_json(destination, {"query": args.query, "matches": matches, "note": "Search hits are leads; validate exact quotes before using them as evidence."})
    print(json.dumps({"search": str(destination), "matches": len(matches)}, ensure_ascii=False))
    return 0


def parser():
    result = argparse.ArgumentParser(description=__doc__)
    sub = result.add_subparsers(dest="command", required=True)
    inspect = sub.add_parser("inspect", help="Scan real inputs and write an early partial result")
    for name in ("input", "work", "output"):
        inspect.add_argument("--" + name, required=True)
    inspect.set_defaults(func=command_inspect)
    validate = sub.add_parser("validate", help="Validate decisions, quotes, relations, and operations")
    validate.add_argument("--input", required=True)
    validate.add_argument("--work", required=True)
    validate.add_argument("--decisions", required=True)
    validate.add_argument("--report")
    validate.set_defaults(func=command_validate)
    execute = sub.add_parser("execute", help="Execute explicit output-only operations")
    for name in ("input", "work", "output", "decisions"):
        execute.add_argument("--" + name, required=True)
    execute.add_argument("--validation")
    execute.add_argument("--stop-after", type=int)
    execute.set_defaults(func=command_execute)
    verify = sub.add_parser("verify", help="Verify operation receipts, artifact hashes, and input-library coverage")
    for name in ("input", "work", "output", "decisions"):
        verify.add_argument("--" + name, required=True)
    verify.add_argument("--validation")
    verify.set_defaults(func=command_verify)
    certify = sub.add_parser("certify", help="Verify and rerun the hashed plan, then certify operation-artifact idempotency")
    for name in ("input", "work", "output", "decisions"):
        certify.add_argument("--" + name, required=True)
    certify.add_argument("--validation")
    certify.set_defaults(func=command_certify)
    undo = sub.add_parser("undo", help="Remove only plan-created, hash-matching output files")
    undo.add_argument("--work", required=True)
    undo.add_argument("--output", required=True)
    undo.set_defaults(func=command_undo)
    finalize = sub.add_parser("finalize", help="Write generic result.json with original contract fields")
    for name in ("input", "work", "output", "decisions"):
        finalize.add_argument("--" + name, required=True)
    finalize.add_argument("--validation")
    finalize.set_defaults(func=command_finalize)
    search = sub.add_parser("search", help="Search inspected extraction caches")
    search.add_argument("--work", required=True)
    search.add_argument("--query", required=True)
    search.add_argument("--limit", type=int, default=50)
    search.add_argument("--output")
    search.set_defaults(func=command_search)
    return result


def main(argv=None) -> int:
    args = parser().parse_args(argv)
    try:
        return args.func(args)
    except ToolError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2
    except OSError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
