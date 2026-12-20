#!/usr/bin/env python3
"""Stdlib helpers for provenance preparation and structural evidence audits.

This module deliberately does not extract scientific assertions. An agent must read
source text and author assertions semantically. Numeric/term checks below are
retention diagnostics, not entailment tests.
"""
from __future__ import annotations

import copy
import datetime as _dt
import hashlib
import json
import os
import re
import shutil
import subprocess
import tempfile
from decimal import Decimal, InvalidOperation
from pathlib import Path
from typing import Any

SCHEMA_VERSION = "nano-provenance-auditor/1.0"
CORE_FIELDS = {
    "case_id", "status", "assertions", "sources", "uncertainties",
    "change_records", "warnings", "errors", "audit_summary",
}
TEXT_EXTENSIONS = {".txt", ".md", ".csv", ".tsv", ".json", ".xml", ".yaml", ".yml"}
NUMBER_RE = re.compile(r"(?<![\w])[-+]?\d[\d,]*(?:\.\d+)?")
UNITS = sorted(
    ["% w/v", "mg/mL", "mM", "nm", "mV", "min", "days", "day", "h", "°C", "× g", "%"],
    key=len,
    reverse=True,
)
HEDGES = [
    "approximately", "about", "around", "nearly", "may", "might", "could",
    "suggests", "suggest", "appears", "potential", "up to", "at least", "at most",
]


def utc_now() -> str:
    return _dt.datetime.now(_dt.timezone.utc).replace(microsecond=0).isoformat()


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def sha256_text(text: str) -> str:
    return sha256_bytes(text.encode("utf-8"))


def load_json(path: Path) -> Any:
    with path.open("r", encoding="utf-8") as handle:
        return json.load(handle)


def atomic_write_text(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp_name = tempfile.mkstemp(prefix=f".{path.name}.", suffix=".tmp", dir=path.parent)
    try:
        with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as handle:
            handle.write(text)
        os.replace(tmp_name, path)
    finally:
        if os.path.exists(tmp_name):
            os.unlink(tmp_name)


def write_json(path: Path, value: Any) -> None:
    atomic_write_text(path, json.dumps(value, ensure_ascii=False, indent=2) + "\n")


def change_record(action: str, details: str) -> dict[str, str]:
    return {"timestamp_utc": utc_now(), "action": action, "details": details}


def _unwrap_contract(contract: Any) -> Any:
    if isinstance(contract, str):
        try:
            return json.loads(contract)
        except json.JSONDecodeError:
            return [contract]
    if isinstance(contract, dict):
        for key in ("json_schema", "schema"):
            if key in contract and isinstance(contract[key], (dict, list)) and "properties" not in contract:
                return contract[key]
    return contract


def normalize_contract(contract: Any) -> tuple[dict[str, Any], dict[str, Any]]:
    """Return an object schema and a template for common contract representations."""
    contract = _unwrap_contract(contract)
    if contract is None:
        return {"type": "object", "properties": {}}, {}
    if isinstance(contract, list):
        properties: dict[str, Any] = {}
        for item in contract:
            if isinstance(item, str):
                properties[item] = {}
            elif isinstance(item, dict):
                name = item.get("name", item.get("key", item.get("field")))
                if isinstance(name, str) and name:
                    spec = {k: copy.deepcopy(v) for k, v in item.items() if k not in {"name", "key", "field"}}
                    properties[name] = spec
        schema = {"type": "object", "properties": properties}
        return schema, default_for_schema(schema)
    if isinstance(contract, dict) and "fields" in contract and "properties" not in contract:
        schema, template = normalize_contract(contract["fields"])
        if isinstance(contract.get("required"), list):
            schema["required"] = copy.deepcopy(contract["required"])
        return schema, template
    if isinstance(contract, dict) and isinstance(contract.get("properties"), dict):
        schema = copy.deepcopy(contract)
        schema.setdefault("type", "object")
        return schema, default_for_schema(schema)
    if isinstance(contract, dict):
        properties = {}
        for name, spec in contract.items():
            if isinstance(spec, str):
                properties[name] = {"type": spec}
            elif isinstance(spec, dict):
                properties[name] = copy.deepcopy(spec)
            else:
                properties[name] = {"default": copy.deepcopy(spec)}
        schema = {"type": "object", "properties": properties}
        return schema, default_for_schema(schema)
    return {"type": "object", "properties": {}}, {}


def default_for_schema(schema: Any) -> Any:
    if not isinstance(schema, dict):
        return None
    if "default" in schema:
        return copy.deepcopy(schema["default"])
    if "const" in schema:
        return copy.deepcopy(schema["const"])
    schema_type = schema.get("type")
    if isinstance(schema_type, list):
        non_null = [item for item in schema_type if item != "null"]
        schema_type = non_null[0] if non_null else "null"
    if schema_type == "object" or isinstance(schema.get("properties"), dict):
        return {
            key: default_for_schema(spec)
            for key, spec in schema.get("properties", {}).items()
        }
    if schema_type == "array":
        return []
    # Null is an honest unpopulated value. The contract validator will identify
    # a non-nullable field that still requires agent-authored content.
    return None


def initial_result(case: dict[str, Any], contract: Any, task_text: str) -> tuple[dict[str, Any], dict[str, Any]]:
    schema, template = normalize_contract(contract)
    if not isinstance(template, dict):
        template = {}
    result = template
    case_id = case.get("case_id", case.get("id", "unknown-case"))
    result["case_id"] = case_id
    result["status"] = "partial"
    for field in ("assertions", "sources", "uncertainties", "change_records", "warnings", "errors"):
        if not isinstance(result.get(field), list):
            result[field] = []
    if not isinstance(result.get("audit_summary"), dict):
        result["audit_summary"] = {"semantic_verification": "not_performed"}
    result["uncertainties"].append("Preparation complete only; agent semantic assertion authoring is still required.")
    result["change_records"].append(change_record("initialized", "Wrote result.json before material extraction and semantic analysis."))
    result["task_digest"] = sha256_text(task_text)
    return result, schema


def validate_json_schema(value: Any, schema: Any, path: str = "$") -> list[str]:
    """Small, explicit JSON-schema subset validator; unsupported keywords are ignored."""
    if not isinstance(schema, dict):
        return []
    issues: list[str] = []
    if "type" in schema:
        expected = schema["type"]
        expected_types = expected if isinstance(expected, list) else [expected]
        if not any(_matches_type(value, item) for item in expected_types):
            issues.append(f"{path}: expected type {expected_types}, got {type(value).__name__}")
            return issues
    if "enum" in schema and value not in schema["enum"]:
        issues.append(f"{path}: value is not in enum")
    if "const" in schema and value != schema["const"]:
        issues.append(f"{path}: value does not equal const")
    if isinstance(value, dict):
        for name in schema.get("required", []):
            if name not in value:
                issues.append(f"{path}: missing required field {name!r}")
        properties = schema.get("properties", {})
        for name, subschema in properties.items():
            if name in value:
                issues.extend(validate_json_schema(value[name], subschema, f"{path}.{name}"))
        if schema.get("additionalProperties") is False:
            for name in value:
                if name not in properties:
                    issues.append(f"{path}: additional field {name!r} is disallowed")
    if isinstance(value, list):
        if "minItems" in schema and len(value) < schema["minItems"]:
            issues.append(f"{path}: fewer than minItems {schema['minItems']}")
        if "maxItems" in schema and len(value) > schema["maxItems"]:
            issues.append(f"{path}: more than maxItems {schema['maxItems']}")
        if isinstance(schema.get("items"), dict):
            for index, item in enumerate(value):
                issues.extend(validate_json_schema(item, schema["items"], f"{path}[{index}]"))
    if isinstance(value, str) and "minLength" in schema and len(value) < schema["minLength"]:
        issues.append(f"{path}: shorter than minLength {schema['minLength']}")
    return issues


def _matches_type(value: Any, expected: Any) -> bool:
    return {
        "object": isinstance(value, dict),
        "array": isinstance(value, list),
        "string": isinstance(value, str),
        "number": isinstance(value, (int, float)) and not isinstance(value, bool),
        "integer": isinstance(value, int) and not isinstance(value, bool),
        "boolean": isinstance(value, bool),
        "null": value is None,
    }.get(expected, True)


def declared_source_records(case: dict[str, Any]) -> dict[str, dict[str, Any]]:
    records: dict[str, dict[str, Any]] = {}
    for container in (case.get("sources"), case.get("materials")):
        items = container if isinstance(container, list) else []
        for item in items:
            if not isinstance(item, dict):
                continue
            raw_path = item.get("path", item.get("file", item.get("filename")))
            if isinstance(raw_path, str):
                key = str(Path(raw_path).as_posix()).lstrip("./")
                records[key] = copy.deepcopy(item)
    return records


def _decode_text(raw: bytes) -> tuple[str, str | None]:
    try:
        return raw.decode("utf-8"), None
    except UnicodeDecodeError:
        return raw.decode("utf-8", errors="replace"), "Non-UTF-8 bytes were replaced; affected quotations require manual review."


def extract_pdf(path: Path) -> tuple[str, str | None]:
    executable = shutil.which("pdftotext")
    if not executable:
        return "", "pdftotext is unavailable; PDF text was not extracted."
    try:
        completed = subprocess.run(
            [executable, "-layout", str(path), "-"],
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            timeout=120,
            check=False,
        )
    except (OSError, subprocess.TimeoutExpired) as exc:
        return "", f"pdftotext failed: {type(exc).__name__}: {exc}"
    if completed.returncode != 0:
        detail = completed.stderr.decode("utf-8", errors="replace").strip()
        return "", f"pdftotext exited {completed.returncode}: {detail}"
    text, warning = _decode_text(completed.stdout)
    if not text.strip():
        warning = "No text layer was extracted; the PDF may be scanned and needs OCR/manual reading."
    return text, warning


def paragraphs_for_page(source_id: str, page_number: int, text: str) -> list[dict[str, Any]]:
    spans: list[tuple[int, int]] = []
    start = 0
    delimiter = re.compile(r"(?:\r?\n[ \t]*){2,}")
    for match in delimiter.finditer(text):
        spans.append((start, match.start()))
        start = match.end()
    spans.append((start, len(text)))
    paragraphs = []
    for left, right in spans:
        while left < right and text[left].isspace():
            left += 1
        while right > left and text[right - 1].isspace():
            right -= 1
        if left == right:
            continue
        paragraph_text = text[left:right]
        index = len(paragraphs) + 1
        paragraphs.append({
            "paragraph_id": f"{source_id}:p{page_number:04d}:q{index:04d}",
            "source_id": source_id,
            "page": page_number,
            "paragraph_on_page": index,
            "char_start": left,
            "char_end": right,
            "text_sha256": sha256_text(paragraph_text),
            "text": paragraph_text,
        })
    return paragraphs


def prepare_corpus(case: dict[str, Any], input_dir: Path, task_text: str) -> dict[str, Any]:
    declared = declared_source_records(case)
    sources: list[dict[str, Any]] = []
    warnings: list[str] = []
    used_ids: set[str] = set()
    files = sorted(path for path in input_dir.rglob("*") if path.is_file() and not path.is_symlink())
    for path in files:
        relative = path.relative_to(input_dir).as_posix()
        if relative in {"case.json", "task.md"}:
            continue
        suffix = path.suffix.lower()
        if suffix not in TEXT_EXTENSIONS and suffix != ".pdf":
            warnings.append(f"Unsupported material skipped: {relative}")
            continue
        raw = path.read_bytes()
        content_digest = sha256_bytes(raw)
        record = declared.get(relative, {})
        candidate_id = record.get("source_id", record.get("id"))
        source_id = candidate_id if isinstance(candidate_id, str) and candidate_id else f"src-{content_digest[:16]}"
        if source_id in used_ids:
            warnings.append(f"Duplicate declared source ID {source_id!r}; content-derived ID used for {relative}.")
            source_id = f"src-{content_digest[:16]}"
        used_ids.add(source_id)
        extraction_warning = None
        if suffix == ".pdf":
            text, extraction_warning = extract_pdf(path)
            media_type = "application/pdf"
        else:
            text, extraction_warning = _decode_text(raw)
            media_type = "text/plain" if suffix != ".json" else "application/json"
        if extraction_warning:
            warnings.append(f"{relative}: {extraction_warning}")
        pages_raw = text.split("\f") if suffix == ".pdf" else [text]
        if suffix == ".pdf" and len(pages_raw) > 1 and not pages_raw[-1].strip():
            pages_raw.pop()
        paragraphs: list[dict[str, Any]] = []
        pages: list[dict[str, Any]] = []
        for page_number, page_text in enumerate(pages_raw, start=1):
            page_paragraphs = paragraphs_for_page(source_id, page_number, page_text)
            paragraphs.extend(page_paragraphs)
            pages.append({
                "page": page_number,
                "text_sha256": sha256_text(page_text),
                "char_count": len(page_text),
                "paragraph_ids": [item["paragraph_id"] for item in page_paragraphs],
            })
        metadata = {
            key: copy.deepcopy(record[key])
            for key in ("title", "authors", "year", "version", "identifier", "doi", "url")
            if key in record
        }
        sources.append({
            "source_id": source_id,
            "relative_path": relative,
            "media_type": media_type,
            "sha256": content_digest,
            "extraction": "pdftotext -layout" if suffix == ".pdf" else "direct UTF-8 text read",
            "extraction_warning": extraction_warning,
            "metadata": metadata,
            "metadata_origin": "case.json declared source record" if metadata else "not_declared",
            "pages": pages,
            "paragraphs": paragraphs,
        })
    if not sources:
        warnings.append("No supported source materials were available.")
    return {
        "schema_version": SCHEMA_VERSION,
        "case_id": case.get("case_id", case.get("id", "unknown-case")),
        "created_utc": utc_now(),
        "task_sha256": sha256_text(task_text),
        "sources": sources,
        "extraction_warnings": warnings,
        "assertion_extraction": "not_automated_agent_must_read_and_author",
    }


def public_source(source: dict[str, Any]) -> dict[str, Any]:
    return {key: copy.deepcopy(value) for key, value in source.items() if key != "paragraphs"}


def collapse_whitespace(text: str) -> tuple[str, list[int]]:
    chars: list[str] = []
    index_map: list[int] = []
    for index, char in enumerate(text):
        if char.isspace():
            if chars and chars[-1] != " ":
                chars.append(" ")
                index_map.append(index)
        else:
            chars.append(char)
            index_map.append(index)
    while chars and chars[0] == " ":
        chars.pop(0)
        index_map.pop(0)
    while chars and chars[-1] == " ":
        chars.pop()
        index_map.pop()
    return "".join(chars), index_map


def normalized(text: str) -> str:
    return collapse_whitespace(text)[0]


def _all_occurrences(haystack: str, needle: str) -> list[int]:
    if not needle:
        return []
    positions = []
    start = 0
    while True:
        found = haystack.find(needle, start)
        if found < 0:
            return positions
        positions.append(found)
        start = found + 1


def verify_quote(evidence: dict[str, Any], paragraph: dict[str, Any]) -> tuple[dict[str, Any], list[str]]:
    errors: list[str] = []
    quote = evidence.get("quote")
    if not isinstance(quote, str) or not quote.strip():
        return {"verified": False}, ["quote must be a non-empty string"]
    text = paragraph["text"]
    mode = evidence.get("match_mode", "exact")
    if mode not in {"exact", "whitespace_normalized"}:
        return {"verified": False}, ["match_mode must be 'exact' or 'whitespace_normalized'"]
    if mode == "exact":
        positions = _all_occurrences(text, quote)
        if not positions:
            normalized_text, _ = collapse_whitespace(text)
            normalized_quote, _ = collapse_whitespace(quote)
            hint = " A whitespace-only match exists; set match_mode explicitly." if normalized_quote in normalized_text else ""
            return {"verified": False, "match_mode": mode}, ["exact quote not found in the declared paragraph." + hint]
        occurrence = evidence.get("occurrence")
        if len(positions) > 1 and occurrence is None:
            return {"verified": False, "match_mode": mode, "occurrence_count": len(positions)}, ["quote occurs more than once; provide 1-based occurrence"]
        occurrence = 1 if occurrence is None else occurrence
        if not isinstance(occurrence, int) or occurrence < 1 or occurrence > len(positions):
            return {"verified": False, "match_mode": mode}, ["occurrence is outside the available exact matches"]
        start = positions[occurrence - 1]
        end = start + len(quote)
    else:
        normalized_text, index_map = collapse_whitespace(text)
        normalized_quote, _ = collapse_whitespace(quote)
        positions = _all_occurrences(normalized_text, normalized_quote)
        if not positions:
            return {"verified": False, "match_mode": mode}, ["whitespace-normalized quote not found in the declared paragraph"]
        occurrence = evidence.get("occurrence")
        if len(positions) > 1 and occurrence is None:
            return {"verified": False, "match_mode": mode, "occurrence_count": len(positions)}, ["normalized quote occurs more than once; provide 1-based occurrence"]
        occurrence = 1 if occurrence is None else occurrence
        if not isinstance(occurrence, int) or occurrence < 1 or occurrence > len(positions):
            return {"verified": False, "match_mode": mode}, ["occurrence is outside the available normalized matches"]
        normalized_start = positions[occurrence - 1]
        normalized_end = normalized_start + len(normalized_quote)
        start = index_map[normalized_start]
        end = index_map[normalized_end - 1] + 1
    return {
        "verified": True,
        "match_mode": mode,
        "whitespace_normalized_only": mode == "whitespace_normalized",
        "occurrence": occurrence,
        "source_id": paragraph["source_id"],
        "page": paragraph["page"],
        "paragraph_id": paragraph["paragraph_id"],
        "paragraph_text_sha256": paragraph["text_sha256"],
        "char_start_in_paragraph": start,
        "char_end_in_paragraph": end,
        "quote_sha256": sha256_text(quote),
        "quote_char_count": len(quote),
        "scope_note": "Literal span verification only; semantic support still requires review.",
    }, errors


def _decimal(token: str) -> Decimal | None:
    try:
        return Decimal(token.replace(",", "").lstrip("+"))
    except InvalidOperation:
        return None


def number_tokens(text: str) -> list[str]:
    return [match.group(0) for match in NUMBER_RE.finditer(text)]


def missing_numbers(statement: str, evidence_text: str) -> list[str]:
    evidence_values = {_decimal(token) for token in number_tokens(evidence_text)}
    missing = []
    for token in number_tokens(statement):
        value = _decimal(token)
        if value not in evidence_values:
            missing.append(token)
    return missing


def unit_tokens(text: str) -> list[str]:
    units = []
    for unit in UNITS:
        pattern = re.escape(unit).replace(r"\ ", r"\s+")
        if re.search(r"\d\s*" + pattern, text):
            units.append(unit)
    return units


def missing_units(statement: str, evidence_text: str) -> list[str]:
    evidence_normalized = normalized(evidence_text)
    return [unit for unit in unit_tokens(statement) if not re.search(r"\d\s*" + re.escape(unit).replace(r"\ ", r"\s+"), evidence_normalized)]


def statement_hedges(statement: str) -> list[str]:
    found = []
    lowered = statement.casefold()
    for hedge in HEDGES:
        if re.search(r"(?<!\w)" + re.escape(hedge) + r"(?!\w)", lowered):
            found.append(hedge)
    return found


def qualifier_strings(value: Any) -> list[str]:
    if isinstance(value, str):
        return [value]
    if isinstance(value, list):
        return [item for entry in value for item in qualifier_strings(entry)]
    if isinstance(value, dict):
        return [item for entry in value.values() for item in qualifier_strings(entry)]
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        return [str(value)]
    return []


def _issue(code: str, message: str) -> dict[str, str]:
    return {"code": code, "message": message}


def _sentence_count(text: str) -> int:
    stripped = text.strip()
    if not stripped:
        return 0
    count = len(re.findall(r"[.!?](?:\s|$)", stripped))
    return max(1, count)


def audit_assertion(
    assertion: dict[str, Any],
    source_map: dict[str, dict[str, Any]],
    paragraph_map: dict[str, dict[str, Any]],
    predicates: set[str],
) -> dict[str, Any]:
    result = copy.deepcopy(assertion)
    errors: list[dict[str, str]] = []
    warnings: list[dict[str, str]] = []
    assertion_id = assertion.get("assertion_id")
    if not isinstance(assertion_id, str) or not assertion_id.strip():
        errors.append(_issue("missing_assertion_id", "A stable non-empty assertion_id is required."))
    statement = assertion.get("statement")
    if not isinstance(statement, str) or not statement.strip():
        errors.append(_issue("missing_statement", "A self-contained assertion statement is required."))
        statement = ""
    for field in ("subject", "object"):
        if not isinstance(assertion.get(field), (str, int, float)) or isinstance(assertion.get(field), bool) or not str(assertion.get(field)).strip():
            errors.append(_issue(f"invalid_{field}", f"{field} must be a non-empty scalar."))
    predicate = assertion.get("predicate")
    if predicate not in predicates:
        errors.append(_issue("uncontrolled_predicate", f"predicate {predicate!r} is absent from the controlled vocabulary."))
    if predicate == "other":
        warnings.append(_issue("unmapped_predicate", "The fallback predicate 'other' requires manual relation review."))
    if isinstance(assertion.get("object"), list):
        errors.append(_issue("non_atomic_object", "A list-valued object must be split into separate assertions."))
    atomic_patterns = [r";", r"\bwhereas\b", r"\bwhile\b", r"\bplus\b", r"\band\s+(?:also|then)\b"]
    for pattern in atomic_patterns:
        if re.search(pattern, statement, flags=re.IGNORECASE):
            warnings.append(_issue("atomicity_review", f"Potential compound assertion matched /{pattern}/; confirm only one independently falsifiable relation remains."))
            break
    evidence_items = assertion.get("evidence")
    if not isinstance(evidence_items, list) or not evidence_items:
        errors.append(_issue("missing_evidence", "At least one evidence span is required."))
        evidence_items = []
    verified_evidence: list[dict[str, Any]] = []
    evidence_texts: list[str] = []
    for index, evidence in enumerate(evidence_items):
        if not isinstance(evidence, dict):
            errors.append(_issue("invalid_evidence", f"Evidence item {index + 1} is not an object."))
            continue
        checked = copy.deepcopy(evidence)
        source_id = evidence.get("source_id")
        paragraph_id = evidence.get("paragraph_id")
        paragraph = paragraph_map.get(paragraph_id)
        if source_id not in source_map:
            errors.append(_issue("unknown_source", f"Evidence {index + 1} names unknown source_id {source_id!r}."))
            paragraph = None
        elif not isinstance(paragraph_id, str) or paragraph is None:
            errors.append(_issue("unknown_paragraph", f"Evidence {index + 1} names unknown paragraph_id {paragraph_id!r}."))
            paragraph = None
        elif paragraph["source_id"] != source_id:
            errors.append(_issue("source_anchor_mismatch", f"Evidence {index + 1} paragraph belongs to a different source."))
            paragraph = None
        verification = {"verified": False}
        if paragraph is not None:
            verification, quote_errors = verify_quote(evidence, paragraph)
            errors.extend(_issue("quote_verification_failed", f"Evidence {index + 1}: {message}") for message in quote_errors)
            if verification.get("verified"):
                evidence_texts.append(paragraph["text"] and evidence["quote"])
        checked["verification"] = verification
        evidence_type = evidence.get("evidence_type")
        if evidence_type not in {"direct", "indirect"}:
            errors.append(_issue("invalid_evidence_type", f"Evidence {index + 1} must be direct or indirect."))
        if not isinstance(evidence.get("rationale"), str) or not evidence.get("rationale", "").strip():
            errors.append(_issue("missing_evidence_rationale", f"Evidence {index + 1} needs an agent-authored support rationale."))
        if not isinstance(evidence.get("minimal_rationale"), str) or not evidence.get("minimal_rationale", "").strip():
            warnings.append(_issue("missing_minimality_rationale", f"Evidence {index + 1} does not explain why its span is minimally sufficient."))
        quote = evidence.get("quote", "")
        if isinstance(quote, str) and quote:
            if len(quote) > 1200:
                warnings.append(_issue("span_too_long", f"Evidence {index + 1} exceeds 1200 characters; narrow it or justify the breadth."))
            if _sentence_count(quote) > 3:
                warnings.append(_issue("span_multiple_sentences", f"Evidence {index + 1} contains more than three sentences; review minimality."))
        if paragraph is not None and evidence.get("quote") == paragraph.get("text") and _sentence_count(paragraph["text"]) > 2:
            warnings.append(_issue("whole_paragraph_span", f"Evidence {index + 1} uses a multi-sentence whole paragraph; test whether a smaller span suffices."))
        verified_evidence.append(checked)
    result["evidence"] = verified_evidence
    combined_evidence = normalized(" ".join(evidence_texts))
    required_terms = assertion.get("required_terms")
    if not isinstance(required_terms, list) or not required_terms or not all(isinstance(term, str) and term.strip() for term in required_terms):
        errors.append(_issue("invalid_required_terms", "required_terms must be a non-empty list of distinctive literal strings."))
        required_terms = []
    for term in required_terms:
        if normalized(term).casefold() not in combined_evidence.casefold():
            errors.append(_issue("required_term_missing", f"Required evidence term {term!r} is absent from verified quotes."))
    for token in missing_numbers(statement, combined_evidence):
        errors.append(_issue("numeric_retention_failed", f"Numeric value {token!r} from the assertion is absent from verified evidence."))
    for unit in missing_units(statement, combined_evidence):
        errors.append(_issue("unit_retention_failed", f"Unit {unit!r} from the assertion is absent from verified evidence."))
    evidence_casefold = combined_evidence.casefold()
    for hedge in statement_hedges(statement):
        if not re.search(r"(?<!\w)" + re.escape(hedge) + r"(?!\w)", evidence_casefold):
            warnings.append(_issue("hedge_retention_review", f"Hedge {hedge!r} is not literal in evidence; confirm the qualified interpretation."))
    qualifiers = assertion.get("qualifiers", {})
    if not isinstance(qualifiers, dict):
        errors.append(_issue("invalid_qualifiers", "qualifiers must be an object, using an empty object when none apply."))
        qualifiers = {}
    for qualifier in qualifier_strings(qualifiers):
        if normalized(qualifier).casefold() not in evidence_casefold:
            warnings.append(_issue("qualifier_retention_review", f"Qualifier value {qualifier!r} is not literal in verified evidence; check scope fidelity."))
    evidence_types = {item.get("evidence_type") for item in evidence_items if isinstance(item, dict)}
    if "indirect" in evidence_types:
        if not isinstance(assertion.get("inference_rationale"), str) or not assertion.get("inference_rationale", "").strip():
            errors.append(_issue("missing_inference_rationale", "Indirect evidence requires an explicit inference_rationale."))
        confidence = assertion.get("confidence", {})
        if isinstance(confidence, dict) and confidence.get("level") == "high":
            warnings.append(_issue("indirect_high_confidence", "High confidence on indirect evidence requires manual calibration."))
    confidence = assertion.get("confidence")
    if not isinstance(confidence, dict) or confidence.get("level") not in {"high", "moderate", "low"} or not isinstance(confidence.get("rationale"), str) or not confidence.get("rationale", "").strip():
        errors.append(_issue("invalid_confidence", "confidence needs level high/moderate/low and a non-empty rationale."))
    result["audit"] = {
        "errors": errors,
        "warnings": warnings,
        "evidence_status": "structurally_sufficient" if not errors and evidence_texts else "insufficient",
        "semantic_entailment": "not_proven_by_this_audit",
    }
    return result


def _canonical(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":")).casefold()


def duplicate_conflict_candidates(assertions: list[dict[str, Any]]) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    duplicates = []
    conflicts = []
    oppositions = {"increases": "decreases", "decreases": "increases", "activates": "inhibits", "inhibits": "activates", "associated_with": "not_associated_with", "not_associated_with": "associated_with"}
    for left_index, left in enumerate(assertions):
        for right in assertions[left_index + 1:]:
            left_id = left.get("assertion_id", "<missing>")
            right_id = right.get("assertion_id", "<missing>")
            same_statement = normalized(str(left.get("statement", ""))).casefold() == normalized(str(right.get("statement", ""))).casefold()
            same_triple = all(_canonical(left.get(key)) == _canonical(right.get(key)) for key in ("subject", "predicate", "object", "qualifiers"))
            if left_id == right_id or same_statement or same_triple:
                duplicates.append({"assertion_ids": [left_id, right_id], "reason": "same ID, normalized statement, or subject/predicate/object/qualifier key"})
                continue
            same_subject_scope = all(_canonical(left.get(key)) == _canonical(right.get(key)) for key in ("subject", "qualifiers"))
            same_predicate = left.get("predicate") == right.get("predicate")
            different_object = _canonical(left.get("object")) != _canonical(right.get("object"))
            opposite = oppositions.get(left.get("predicate")) == right.get("predicate") and _canonical(left.get("object")) == _canonical(right.get("object"))
            if same_subject_scope and ((same_predicate and different_object) or opposite):
                conflicts.append({"assertion_ids": [left_id, right_id], "reason": "same normalized subject/scope with incompatible predicate/object; candidate only, not a scientific adjudication"})
    return duplicates, conflicts


def provenance_quality(source: dict[str, Any]) -> dict[str, Any]:
    metadata = source.get("metadata", {})
    missing = []
    for field in ("title", "authors", "year", "version", "identifier"):
        value = metadata.get(field)
        if value is None or value == "" or value == []:
            if field == "identifier" and (metadata.get("doi") or metadata.get("url")):
                continue
            missing.append(field)
    return {
        "missing_fields": missing,
        "quality": "review_required" if missing else "fields_present",
        "note": "Presence of metadata fields is not independent verification of their truth.",
    }


def predicates_from_file(path: Path) -> set[str]:
    data = load_json(path)
    values = data.get("predicates", data)
    return set(values) if isinstance(values, dict) else {item["predicate"] if isinstance(item, dict) else str(item) for item in values}
