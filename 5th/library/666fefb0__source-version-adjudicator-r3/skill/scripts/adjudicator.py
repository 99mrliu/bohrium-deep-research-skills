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
import unicodedata
import zipfile
import xml.etree.ElementTree as ET

RELATIONS = {
    "duplicate_of", "same_doi_as", "preprint_of", "published_version_of", "revision_of",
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


def is_answer_container_key(key) -> bool:
    folded = str(key).casefold()
    return (
        any(token in folded for token in ("quer", "answer", "search"))
        and not any(token in folded for token in ("log", "status", "contract", "definition"))
    )


def contains_query_answer(value, query_id: str, in_answer_container=False) -> bool:
    """Find an answer only in an answer context or an explicit answer object."""
    if isinstance(value, dict):
        if in_answer_container and query_id in value and value[query_id] is not None:
            return True
        item_id = str(value.get("id", value.get("query_id", "")))
        if item_id == query_id:
            if any(value.get(key) is not None for key in ("answer", "results")):
                return True
            if in_answer_container and value.get("value") is not None:
                return True
        return any(
            contains_query_answer(child, query_id, in_answer_container or is_answer_container_key(key))
            for key, child in value.items()
        )
    if isinstance(value, list):
        return any(contains_query_answer(child, query_id, in_answer_container) for child in value)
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


def normalize_doi(value):
    if not isinstance(value, str):
        return value
    text = unicodedata.normalize("NFKC", norm(value)).casefold()
    text = re.sub(r"^(?:doi\s*:\s*|(?:https?://)?(?:dx\.)?doi\.org/)", "", text)
    return text.rstrip(".")


def extract_dois(quote) -> set[str]:
    if not isinstance(quote, str):
        return set()
    text = unicodedata.normalize("NFKC", quote)
    answer = set()
    for match in re.finditer(r"(?<![\d.])10\.\d{4,9}/[^\s<>\"']+", text, flags=re.IGNORECASE):
        candidate = match.group(0).rstrip(".,;")
        while candidate.endswith(")") and candidate.count(")") > candidate.count("("):
            candidate = candidate[:-1]
        answer.add(normalize_doi(candidate))
    return answer


RELATION_LANGUAGE = {
    "duplicate_of": r"\bduplicate\b|\bbyte-identical\b|\bidentical cop|\bsame file\b",
    "preprint_of": r"\bpre[- ]?print\b",
    "published_version_of": r"\bpublished\b|\bversion of record\b|\bjournal version\b",
    "revision_of": r"\brevis(?:ed|ion)\b|\bv[0-9]+\b",
    "supplement_of": r"\bsupplement(?:ary|al|s)?\b",
    "alias_of": r"\balias\b|\balso known as\b|\brenamed\b",
}


ADMIN_RELATION_LANGUAGE = {
    "duplicate_of": r"\bduplicate\s+of\b|\bbyte-identical\s+to\b|\bidentical\s+copy\s+of\b|\bsame\s+file\s+as\b",
    "preprint_of": r"\bpre[- ]?print\s+(?:of|for)\b",
    "published_version_of": r"\bpublished\s+(?:version|article|paper)\s+(?:of|for)\b|\bversion\s+of\s+record\s+(?:of|for)\b|\bjournal\s+version\s+(?:of|for)\b",
    "revision_of": r"\b(?:revision|revised\s+version|v[0-9]+)\s+(?:of|for)\b",
    "supplement_of": r"\bsupplement(?:ary\s+material|s)?\s+(?:of|for)\b",
    "alias_of": r"\balias\s+(?:of|for)\b|\balso\s+known\s+as\b|\brenamed\s+(?:from|to)\b",
}


def endpoint_in_quote(path, quote) -> bool:
    folded = unicodedata.normalize("NFKC", quote).casefold()
    full = unicodedata.normalize("NFKC", path).casefold()
    basename = unicodedata.normalize("NFKC", PurePosixPath(path).name).casefold()
    return full in folded or basename in folded


def validate_relation_language(relation, evidence, label, errors):
    kind = relation.get("relation")
    status = relation.get("status")
    if kind == "same_doi_as" or status not in {"observed_content", "administrative_assertion"}:
        return
    pattern = RELATION_LANGUAGE.get(kind)
    quotes = [item.get("quote", "") for item in evidence if isinstance(item, dict)]
    if not pattern or not any(re.search(pattern, quote, flags=re.IGNORECASE) for quote in quotes):
        errors.append(f"{label}: relation evidence does not state the claimed relation {kind}")
        return
    if status == "administrative_assertion":
        source, target = relation.get("source_path"), relation.get("target_path")
        admin_pattern = ADMIN_RELATION_LANGUAGE.get(kind)
        if not admin_pattern or not any(
            endpoint_in_quote(source, quote) and endpoint_in_quote(target, quote)
            and re.search(admin_pattern, quote, flags=re.IGNORECASE)
            for quote in quotes
        ):
            errors.append(f"{label}: administrative relation evidence must explicitly relate both endpoints with {kind}")


def validate_same_doi(relation, evidence, label, errors):
    if relation.get("status") != "inference":
        errors.append(f"{label}: same_doi_as is an inference and requires a rationale")
        return
    source, target = relation.get("source_path"), relation.get("target_path")
    source_dois = set().union(*(extract_dois(item.get("quote")) for item in evidence if isinstance(item, dict) and item.get("source_path") == source))
    target_dois = set().union(*(extract_dois(item.get("quote")) for item in evidence if isinstance(item, dict) and item.get("source_path") == target))
    if not source_dois.intersection(target_dois):
        errors.append(f"{label}: source and target evidence must contain the same normalized DOI")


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
        validate_relation_language(relation, evidence, label, errors)
        if kind == "same_doi_as":
            validate_same_doi(relation, evidence, label, errors)
        if kind == "duplicate_of" and caches[source][0]["sha256"] != caches[target][0]["sha256"]:
            errors.append(f"{label}: duplicate_of requires byte-identical SHA-256 hashes")
        if kind != "duplicate_of" and all(e.get("locator") == "file-metadata sha256" for e in evidence if isinstance(e, dict)):
            errors.append(f"{label}: byte hashes alone cannot establish {kind}")
    return relations


def normalized_value(value, field=None):
    if field == "doi":
        return normalize_doi(value)
    if field == "year" and isinstance(value, (str, int)) and not isinstance(value, bool):
        return norm(str(value)).casefold().rstrip(".")
    if isinstance(value, str):
        return unicodedata.normalize("NFKC", norm(value)).casefold().rstrip(".")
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
            groups.setdefault(key, set()).add(json.dumps(normalized_value(claim.get("value"), claim.get("field")), sort_keys=True))
    for key, values in groups.items():
        if len(values) > 1 and key not in declared:
            errors.append(f"contradictory {key[0]} {key[1]} observations must be surfaced in contradictions")
    pairs = {}
    valid_relations = []
    for rel in relations:
        if isinstance(rel, dict) and isinstance(rel.get("source_path"), str) and isinstance(rel.get("target_path"), str) and isinstance(rel.get("relation"), str) and rel.get("relation") != "unknown":
            source, target, kind = rel.get("source_path"), rel.get("target_path"), rel.get("relation")
            pairs.setdefault((source, target), set()).add(kind)
            valid_relations.append((source, target, kind))
    for (source, target), kinds in pairs.items():
        compatible = len(kinds) == 1 or kinds <= {"duplicate_of", "same_doi_as"}
        if not compatible and (source, "version_relation") not in declared and (target, "version_relation") not in declared:
            errors.append(f"conflicting version relations for {source} must be surfaced in contradictions")
    reverse_checked = set()
    for source, target, kind in valid_relations:
        for other_source, other_target, other_kind in valid_relations:
            if source != other_target or target != other_source:
                continue
            pair_key = tuple(sorted((source, target))) + tuple(sorted((kind, other_kind)))
            if pair_key in reverse_checked:
                continue
            reverse_checked.add(pair_key)
            symmetric_same = kind == other_kind and kind in {"duplicate_of", "same_doi_as", "alias_of"}
            bibliographic_pair = {kind, other_kind} <= {"duplicate_of", "same_doi_as"}
            consistent_inverse = {kind, other_kind} == {"preprint_of", "published_version_of"}
            if not (symmetric_same or bibliographic_pair or consistent_inverse):
                if (source, "version_relation") not in declared and (target, "version_relation") not in declared:
                    errors.append(f"conflicting version relations for {source} and {target} must be surfaced in contradictions")
    return contradictions


def validate_operations(decisions, caches, errors):
    operations = decisions.get("operations", [])
    if not isinstance(operations, list):
        errors.append("decisions.operations must be a list")
        return []
    destinations = {}
    for index, op in enumerate(operations):
        label = f"operations[{index}]"
        if not isinstance(op, dict) or not isinstance(op.get("op"), str) or op.get("op") not in {"recover_file", "organize_copy", "write_text", "write_json"}:
            errors.append(f"{label}: unsupported operation")
            continue
        try:
            destination = safe_relative(op.get("destination"))
            if destination == "result.json":
                raise ToolError("operations may not replace result.json")
            portable_name = unicodedata.normalize("NFC", destination).casefold()
            if portable_name in destinations:
                errors.append(f"{label}: destination collision with operations[{destinations[portable_name]}]; use unique NFC/case-insensitive output names")
            else:
                destinations[portable_name] = index
        except ToolError as exc:
            errors.append(f"{label}: {exc}")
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
    missing, unknown = coverage(decisions, case)
    warnings = []
    if missing:
        warnings.append("Missing field-level evidence or required output fields: " + ", ".join(missing))
    if unknown:
        warnings.append("Unknown fields keep the result partial: " + ", ".join(unknown))
    report = {
        "valid": not errors, "decisions_sha256": canonical_hash(decisions),
        "errors": errors, "warnings": warnings, "missing_evidence": missing, "unknown_fields": unknown,
        "counts": {"evidence": len(evidence), "observations": len(observations), "relations": len(relations), "contradictions": len(contradictions), "operations": len(operations)},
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


def command_execute(args) -> int:
    input_root, work, output = Path(args.input).resolve(), Path(args.work).resolve(), Path(args.output).resolve()
    _, _, caches = load_context(input_root, work)
    decisions = read_json(Path(args.decisions).resolve())
    validation = read_json(Path(args.validation).resolve()) if args.validation else read_json(work / "validation.json")
    if not validation.get("valid") or validation.get("decisions_sha256") != canonical_hash(decisions):
        raise ToolError("validation is invalid or stale; validate these decisions first")
    errors = []
    operations = validate_operations(decisions, caches, errors)
    if errors:
        raise ToolError("; ".join(errors))
    output.mkdir(parents=True, exist_ok=True)
    receipts = []
    receipt = {
        "decisions_sha256": canonical_hash(decisions), "operations": receipts,
        "errors": [], "status": "running",
    }
    dump_json(work / "execution.json", receipt)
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
            if destination.exists():
                if destination.is_symlink() or not destination.is_file():
                    raise ToolError(f"operation {index}: destination is not a regular file")
                if destination.read_bytes() != data and not op.get("overwrite"):
                    raise ToolError(f"operation {index}: destination differs; set overwrite=true explicitly")
            destination.write_bytes(data)
            receipts.append({"op": op["op"], "destination": op["destination"], "sha256": sha256_bytes(data), "bytes": len(data), "status": "completed"})
            dump_json(work / "execution.json", receipt)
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
            dump_json(work / "execution.json", receipt)
            print(json.dumps({"execution": str(work / "execution.json"), "completed": index, "failed": 1, "skipped": len(operations) - index - 1}, ensure_ascii=False))
            return 2
    receipt["status"] = "complete"
    dump_json(work / "execution.json", receipt)
    print(json.dumps({"execution": str(work / "execution.json"), "completed": len(receipts)}, ensure_ascii=False))
    return 0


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
    missing, unknown = coverage(decisions, case)
    status = "complete" if not errors and not missing and not unknown else "partial"
    warnings = list(validation.get("warnings", []))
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
        result["operations_log"] = {"operations": receipts, "count": len(receipts), "validation": validation}
    if "change_log" in required_fields(case) and "change_log" not in decisions["output"]:
        result["change_log"] = receipts
    if "version_relations" in required_fields(case) and "version_relations" not in decisions["output"]:
        result["version_relations"] = decisions.get("relations", [])
    prior_uncertainties = result.get("uncertainties", [])
    if not isinstance(prior_uncertainties, list):
        prior_uncertainties = [prior_uncertainties] if prior_uncertainties else []
    result["uncertainties"] = list(dict.fromkeys(str(item) for item in prior_uncertainties + warnings))
    result["errors"] = errors
    result[metadata_field(case, decisions["output"])] = {
        "status": status, "evidence": decisions.get("evidence", []),
        "observations": decisions.get("observations", []), "relations": decisions.get("relations", []),
        "contradictions": decisions.get("contradictions", []), "operations": receipts,
        "warnings": warnings, "errors": errors,
    }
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
    execute.set_defaults(func=command_execute)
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
