#!/usr/bin/env python3
"""Evidence-gated, row-preserving literature extraction reconciliation.

Python 3 standard library only. No network access and no scientific auto-adjudication.
Exit 0: every input row has a usable evidence-backed adjudication (conflict and
unreported are valid adjudications). Exit 2: partial outputs were written but
operational/validation issues remain. Exit 1: fatal input or processing error.
"""

from __future__ import annotations

import argparse
import csv
import hashlib
import json
import re
import sys
from decimal import Decimal, InvalidOperation
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional, Tuple

STATUSES = {"confirmed", "corrected", "conflict", "unreported"}
UNREPORTED_REASONS = {"absent_in_scope", "unknown_unit", "illegible", "not_determinable", "other"}
ID_KEYS = ("row_id", "record_id", "extraction_id", "id")
VALUE_KEYS = ("raw_value", "extracted_value", "reported_value", "value", "observation")
RECORD_LIST_KEYS = {"records", "rows", "extractions", "observations", "items", "data"}
SOURCE_KEYS = ("sources", "materials", "documents", "evidence_sources")
ARTIFACT_NAMES = [
    "reconciled_rows.csv",
    "reconciled_rows.json",
    "evidence_ledger.jsonl",
    "conflict_register.json",
    "review_queue.json",
    "change_records.jsonl",
    "evidence_report.md",
    "validation.json",
    "result.json",
]


class InputError(Exception):
    pass


def canonical(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"))


def sha256_text(value: str) -> str:
    return hashlib.sha256(value.encode("utf-8")).hexdigest()


def normalize_space(value: str) -> str:
    return re.sub(r"\s+", " ", value).strip()


def no_duplicate_keys(pairs: Iterable[Tuple[str, Any]]) -> Dict[str, Any]:
    result: Dict[str, Any] = {}
    for key, value in pairs:
        if key in result:
            raise InputError("duplicate JSON key: " + key)
        result[key] = value
    return result


def load_json(path: Path) -> Any:
    try:
        with path.open("r", encoding="utf-8-sig") as handle:
            return json.load(handle, object_pairs_hook=no_duplicate_keys)
    except FileNotFoundError:
        raise InputError("file not found: " + str(path))
    except (json.JSONDecodeError, UnicodeError) as exc:
        raise InputError("cannot parse JSON %s: %s" % (path, exc))


def load_table(path: Path) -> List[Dict[str, Any]]:
    delimiter = "\t" if path.suffix.lower() == ".tsv" else ","
    try:
        with path.open("r", encoding="utf-8-sig", newline="") as handle:
            reader = csv.DictReader(handle, delimiter=delimiter)
            if not reader.fieldnames:
                raise InputError("table has no header: " + str(path))
            if len(set(reader.fieldnames)) != len(reader.fieldnames):
                raise InputError("table has duplicate columns: " + str(path))
            return [dict(row) for row in reader]
    except (UnicodeError, csv.Error) as exc:
        raise InputError("cannot parse table %s: %s" % (path, exc))


def load_case(path: Path) -> Tuple[Any, List[Dict[str, Any]]]:
    suffix = path.suffix.lower()
    if suffix == ".json":
        data = load_json(path)
        if isinstance(data, list):
            return {"case_id": None, "records": data}, data
        if not isinstance(data, dict):
            raise InputError("case JSON must be an object or an array of row objects")
        return data, discover_rows(data)
    if suffix in {".csv", ".tsv"}:
        rows = load_table(path)
        return {"case_id": None, "records": rows}, rows
    raise InputError("case must be JSON, CSV, or TSV: " + str(path))


def looks_like_row(node: Dict[str, Any]) -> bool:
    return any(key in node for key in ID_KEYS) and any(
        key in node for key in VALUE_KEYS + ("field", "metric", "target_field", "unit", "raw_unit")
    )


def discover_rows(case: Dict[str, Any]) -> List[Dict[str, Any]]:
    found: List[Dict[str, Any]] = []

    def walk(node: Any, pointer: str, record_context: bool = False) -> None:
        if isinstance(node, list):
            for index, item in enumerate(node):
                child = "%s/%d" % (pointer, index)
                if isinstance(item, dict) and (record_context or looks_like_row(item)):
                    found.append({"record": item, "json_pointer": child})
                else:
                    walk(item, child, False)
            return
        if isinstance(node, dict):
            if record_context or looks_like_row(node):
                found.append({"record": node, "json_pointer": pointer})
                return
            for key, value in node.items():
                if key in SOURCE_KEYS or key in {"rules", "output_contract"}:
                    continue
                escaped = key.replace("~", "~0").replace("/", "~1")
                walk(value, pointer + "/" + escaped, key in RECORD_LIST_KEYS)

    walk(case, "")
    return found


def prepare_rows(raw_rows: List[Dict[str, Any]], table_input: bool = False) -> List[Dict[str, Any]]:
    prepared: List[Dict[str, Any]] = []
    seen = set()
    for index, item in enumerate(raw_rows, 1):
        if "record" in item and "json_pointer" in item:
            record = item["record"]
            pointer = item["json_pointer"]
        else:
            record = item
            pointer = "/records/%d" % (index - 1)
        if not isinstance(record, dict):
            raise InputError("input row %d is not an object" % index)
        row_id = next((record[key] for key in ID_KEYS if key in record), None)
        if row_id is None or str(row_id).strip() == "":
            row_id = ("row_%06d" % index) if table_input else "row_" + sha256_text(pointer + canonical(record))[:12]
        row_id = str(row_id)
        if row_id in seen:
            raise InputError("duplicate input row identity: " + row_id)
        seen.add(row_id)
        raw_value = next((record[key] for key in VALUE_KEYS if key in record), None)
        source = next((record[key] for key in ("source_id", "source", "document_id", "paper_id") if key in record), None)
        if isinstance(source, dict):
            source = next((source[key] for key in ("source_id", "id") if key in source), None)
        prepared.append({
            "row_id": row_id,
            "input_row_sha256": sha256_text(canonical(record)),
            "json_pointer": pointer,
            "source_id": None if source is None else str(source),
            "raw_value": raw_value,
            "raw_record": record,
        })
    return prepared


def parse_source_entries(data: Any) -> List[Tuple[Optional[str], Any]]:
    if data is None:
        return []
    if isinstance(data, list):
        return [(None, item) for item in data]
    if isinstance(data, dict):
        if "sources" in data:
            return parse_source_entries(data["sources"])
        source_markers = {"source_id", "id", "content", "text", "path", "file", "sha256", "source_sha256"}
        if source_markers.intersection(data):
            return [(None, data)]
        return [(str(key), value) for key, value in data.items()]
    raise InputError("source registry must be an object or array")


def collect_sources(case: Any, external: Any, case_path: Path, source_root: Optional[Path]) -> Tuple[Dict[str, Dict[str, Any]], List[Dict[str, Any]]]:
    entries: List[Tuple[Optional[str], Any]] = []
    if isinstance(case, dict):
        for key in SOURCE_KEYS:
            if key in case:
                entries.extend(parse_source_entries(case[key]))
    if external is not None:
        entries.extend(parse_source_entries(external))
    sources: Dict[str, Dict[str, Any]] = {}
    issues: List[Dict[str, Any]] = []
    for index, (mapping_id, item) in enumerate(entries, 1):
        if isinstance(item, str):
            item = {"content": item}
        if not isinstance(item, dict):
            issues.append(issue("invalid_source_entry", None, "source entry %d is not an object/string" % index))
            continue
        source_id = mapping_id or next((item[key] for key in ("source_id", "id") if key in item), None)
        if source_id is None or str(source_id).strip() == "":
            issues.append(issue("missing_source_id", None, "source entry %d has no source_id" % index))
            continue
        source_id = str(source_id)
        text = next((item[key] for key in ("content", "text", "extracted_text") if key in item), None)
        if text is not None and not isinstance(text, str):
            issues.append(issue("invalid_source_text", None, "source %s text is not a string" % source_id))
            text = None
        declared = next((item[key] for key in ("sha256", "source_sha256", "hash") if key in item), None)
        path_value = next((item[key] for key in ("path", "file") if key in item), None)
        original_hash = None
        hash_basis = None
        if path_value:
            path = Path(str(path_value))
            candidates = [path] if path.is_absolute() else [((source_root or case_path.parent) / path), case_path.parent / path]
            existing = next((candidate for candidate in candidates if candidate.is_file()), None)
            if existing is not None:
                try:
                    original_hash = hashlib.sha256(existing.read_bytes()).hexdigest()
                    hash_basis = "original_file"
                except OSError as exc:
                    issues.append(issue("source_read_error", None, "source %s: %s" % (source_id, exc)))
        if original_hash is None and text is not None and not path_value:
            original_hash = sha256_text(text)
            hash_basis = "provided_text"
        if original_hash is None and declared:
            original_hash = str(declared)
            hash_basis = "declared_hash_original_file_unavailable"
        if declared and original_hash and str(declared) != original_hash:
            issues.append(issue("source_hash_mismatch", None, "source %s declared hash does not match readable original/text" % source_id))
        if original_hash is not None and not re.fullmatch(r"[0-9a-f]{64}", str(original_hash)):
            issues.append(issue("invalid_source_hash", None, "source %s sha256 must be lowercase hexadecimal" % source_id))
            original_hash = None
        current = {
            "source_id": source_id,
            "text": text,
            "sha256": original_hash,
            "declared_sha256": None if declared is None else str(declared),
            "hash_basis": hash_basis,
            "locator": item.get("locator"),
        }
        if source_id in sources:
            previous = sources[source_id]
            if canonical(previous) == canonical(current):
                continue
            compatible_hash = (previous["sha256"] is None or current["sha256"] is None or
                               previous["sha256"] == current["sha256"])
            if compatible_hash and previous["text"] is None and current["text"] is not None:
                sources[source_id] = current  # external exact text enriches case source metadata
            elif not (compatible_hash and current["text"] is None and previous["text"] is not None):
                issues.append(issue("duplicate_source_definition", None, "conflicting definitions for source " + source_id))
            continue
        sources[source_id] = current
    for source_id, source in sources.items():
        if source["sha256"] is None:
            issues.append(issue("source_hash_unavailable", None, "source %s has no verifiable or declared sha256" % source_id))
        if source.get("text") is None:
            issues.append(issue("source_text_unavailable", None, "source %s has no exact extracted text for quote validation" % source_id))
    return sources, issues


def issue(code: str, row_id: Optional[str], message: str) -> Dict[str, Any]:
    return {"code": code, "row_id": row_id, "message": message}


def valid_locator(locator: Any) -> bool:
    if isinstance(locator, str):
        return bool(locator.strip())
    if not isinstance(locator, dict) or not locator:
        return False
    allowed = {"page", "pages", "paragraph", "section", "table", "figure", "field", "cell", "line", "lines", "json_pointer", "quote_context"}
    return any(key in locator and locator[key] not in (None, "", [], {}) for key in allowed)


def rule_ids(case: Any) -> Optional[set]:
    if not isinstance(case, dict) or "rules" not in case:
        return None
    rules = case["rules"]
    if isinstance(rules, dict):
        return {str(key) for key in rules}
    if isinstance(rules, list):
        result = set()
        for item in rules:
            if isinstance(item, str):
                result.add(item)
            elif isinstance(item, dict) and item.get("rule_id") is not None:
                result.add(str(item["rule_id"]))
        return result
    return set()


def validate_conversion(raw: Any, normalized: Any, conversion: Any) -> Optional[str]:
    if conversion is None:
        return None
    if not isinstance(conversion, dict):
        return "conversion must be an object"
    required = ("from_unit", "to_unit", "factor", "formula", "precision")
    if any(key not in conversion or conversion[key] in (None, "") for key in required):
        return "conversion requires from_unit, to_unit, factor, formula, precision"
    number = normalized.get("value") if isinstance(normalized, dict) and "value" in normalized else normalized
    try:
        expected = Decimal(str(raw)) * Decimal(str(conversion["factor"]))
        actual = Decimal(str(number))
    except (InvalidOperation, ValueError):
        return "conversion numeric check requires numeric raw_value, factor and normalized value"
    if not expected.is_finite() or not actual.is_finite() or expected != actual:
        return "conversion mismatch: raw_value * factor must exactly equal normalized value"
    return None


def reconciliation_rows(data: Any) -> List[Dict[str, Any]]:
    if isinstance(data, list):
        rows = data
    elif isinstance(data, dict):
        rows = next((data[key] for key in ("rows", "reconciliations", "records") if key in data), None)
        if rows is None:
            raise InputError("reconciliation object must contain rows, reconciliations, or records")
    else:
        raise InputError("reconciliation must be an object or array")
    if not isinstance(rows, list) or any(not isinstance(row, dict) for row in rows):
        raise InputError("reconciliation rows must be an array of objects")
    return rows


def validate_evidence(row: Dict[str, Any], row_id: str, sources: Dict[str, Dict[str, Any]]) -> Tuple[List[Dict[str, Any]], List[Dict[str, Any]], List[str]]:
    entries = row.get("evidence")
    issues: List[Dict[str, Any]] = []
    ledger: List[Dict[str, Any]] = []
    evidence_ids: List[str] = []
    if not isinstance(entries, list) or not entries:
        return ledger, [issue("missing_evidence", row_id, "evidence must be a non-empty array")], evidence_ids
    for index, evidence in enumerate(entries, 1):
        evidence_id = "EV-%s-%03d" % (row_id, index)
        evidence_ids.append(evidence_id)
        item = {"evidence_id": evidence_id, "row_id": row_id, "valid": False, "quote_matched": False}
        if not isinstance(evidence, dict):
            issues.append(issue("invalid_evidence", row_id, evidence_id + " is not an object"))
            item["error"] = "not an object"
            ledger.append(item)
            continue
        item.update({key: evidence.get(key) for key in ("source_id", "quote", "locator", "source_sha256")})
        source_id = evidence.get("source_id")
        source = sources.get(str(source_id)) if source_id is not None else None
        local_valid = True
        if source is None:
            issues.append(issue("unknown_evidence_source", row_id, evidence_id + " has unknown source_id"))
            local_valid = False
        quote = evidence.get("quote")
        if not isinstance(quote, str) or not normalize_space(quote):
            issues.append(issue("missing_quote", row_id, evidence_id + " quote must be non-empty"))
            local_valid = False
        elif source is not None and source.get("text") is not None:
            matched = normalize_space(quote) in normalize_space(source["text"])
            item["quote_matched"] = matched
            if not matched:
                issues.append(issue("quote_not_found", row_id, evidence_id + " quote is not in cited source text"))
                local_valid = False
        elif source is not None:
            issues.append(issue("quote_unverifiable", row_id, evidence_id + " source has no validation text"))
            local_valid = False
        if not valid_locator(evidence.get("locator")):
            issues.append(issue("invalid_locator", row_id, evidence_id + " needs a non-empty page/paragraph/table/field/etc locator"))
            local_valid = False
        supplied_hash = evidence.get("source_sha256")
        if not isinstance(supplied_hash, str) or not re.fullmatch(r"[0-9a-f]{64}", supplied_hash):
            issues.append(issue("missing_evidence_hash", row_id, evidence_id + " source_sha256 must be lowercase hexadecimal"))
            local_valid = False
        elif source is not None and source.get("sha256") != supplied_hash:
            issues.append(issue("evidence_hash_mismatch", row_id, evidence_id + " hash differs from source registry"))
            local_valid = False
        if evidence.get("row_id") is not None and str(evidence["row_id"]) != row_id:
            issues.append(issue("evidence_row_mismatch", row_id, evidence_id + " names a different row_id"))
            local_valid = False
        item["valid"] = local_valid
        ledger.append(item)
    return ledger, issues, evidence_ids


def reconcile(case: Any, rows: List[Dict[str, Any]], recon_data: Any, recon_missing: bool,
              sources: Dict[str, Dict[str, Any]], source_issues: List[Dict[str, Any]]) -> Dict[str, Any]:
    issues = list(source_issues)
    if recon_missing:
        issues.append(issue("missing_reconciliation", None, "reconciliation file is absent; all rows remain unadjudicated"))
    try:
        proposed = reconciliation_rows(recon_data)
    except InputError:
        raise
    by_id: Dict[str, Dict[str, Any]] = {}
    for index, row in enumerate(proposed, 1):
        rid = row.get("row_id")
        if rid is None or not str(rid).strip():
            issues.append(issue("missing_row_id", None, "reconciliation row %d has no row_id" % index))
            continue
        rid = str(rid)
        if rid in by_id:
            issues.append(issue("duplicate_reconciliation_row", rid, "duplicate reconciliation for row"))
            continue
        by_id[rid] = row
    known_ids = {row["row_id"] for row in rows}
    for rid in sorted(set(by_id) - known_ids):
        issues.append(issue("unknown_reconciliation_row", rid, "reconciliation does not match any input row"))
    known_rules = rule_ids(case)
    output_rows: List[Dict[str, Any]] = []
    ledger: List[Dict[str, Any]] = []
    conflicts: List[Dict[str, Any]] = []
    review: List[Dict[str, Any]] = []
    changes: List[Dict[str, Any]] = []
    for position, input_row in enumerate(rows, 1):
        rid = input_row["row_id"]
        row = by_id.get(rid)
        base = {
            "row_id": rid,
            "input_row_sha256": input_row["input_row_sha256"],
            "input_row_locator": input_row["json_pointer"],
            "source_id": input_row["source_id"],
            "raw_value": input_row["raw_value"],
            "raw_record": input_row["raw_record"],
        }
        if row is None:
            output_rows.append(dict(base, status=None, normalized_value=None, proposed_normalized_value=None,
                                    normalized_unit=None, rule_id=None, evidence_ids=[], include_in_statistics=False,
                                    adjudication="missing_reconciliation"))
            review.append({"row_id": rid, "reason": "missing_reconciliation", "action": "Agent must read the source and adjudicate this exact row"})
            issues.append(issue("row_not_reconciled", rid, "input row has no reconciliation"))
            continue
        before = len(issues)
        status = row.get("status")
        if status not in STATUSES:
            issues.append(issue("invalid_status", rid, "status must be confirmed/corrected/conflict/unreported"))
        if "input_row_sha256" not in row or row.get("input_row_sha256") != input_row["input_row_sha256"]:
            issues.append(issue("row_identity_hash_mismatch", rid, "input_row_sha256 is absent or does not match the complete raw input row"))
        if "source_id" not in row or row.get("source_id") in (None, ""):
            issues.append(issue("missing_row_source", rid, "reconciliation source_id is required"))
        elif input_row["source_id"] is not None and str(row.get("source_id")) != input_row["source_id"]:
            issues.append(issue("row_source_mismatch", rid, "reconciliation source_id differs from raw row"))
        if "raw_value" not in row or canonical(row.get("raw_value")) != canonical(input_row["raw_value"]):
            issues.append(issue("raw_value_mismatch", rid, "raw_value must exactly match the raw input value, including null and type"))
        if "normalized_value" not in row:
            issues.append(issue("missing_normalized_field", rid, "normalized_value key is required; use null when not determinable"))
        rule_id = row.get("rule_id")
        if not isinstance(rule_id, str) or not rule_id.strip():
            issues.append(issue("missing_rule_id", rid, "a non-empty rule_id is required for every decision"))
        elif known_rules is not None and rule_id not in known_rules:
            issues.append(issue("unknown_rule_id", rid, "rule_id is absent from the case rule registry"))
        row_ledger, evidence_issues, evidence_ids = validate_evidence(row, rid, sources)
        ledger.extend(row_ledger)
        issues.extend(evidence_issues)
        if status in {"confirmed", "corrected", "unreported"} and input_row["source_id"] is not None:
            if not any(item.get("source_id") == input_row["source_id"] and item.get("valid") for item in row_ledger):
                issues.append(issue("own_source_evidence_missing", rid, "decision needs valid evidence from the raw row source"))
        normalized = row.get("normalized_value")
        if status in {"confirmed", "corrected"} and normalized is None:
            issues.append(issue("normalized_value_required", rid, "confirmed/corrected requires a non-null normalized_value"))
        if status in {"conflict", "unreported"} and normalized is not None:
            issues.append(issue("conflicting_normalized_value", rid, "conflict/unreported requires normalized_value=null"))
        if status == "corrected":
            if canonical(normalized) == canonical(input_row["raw_value"]):
                issues.append(issue("correction_without_change", rid, "corrected requires normalized_value different from raw_value"))
            if not str(row.get("reason", "")).strip():
                issues.append(issue("correction_reason_missing", rid, "corrected requires a scientific/mechanical reason"))
            conversion_error = validate_conversion(input_row["raw_value"], normalized, row.get("conversion"))
            if conversion_error:
                issues.append(issue("invalid_conversion", rid, conversion_error))
        if status == "conflict":
            valid_evidence = [item for item in row_ledger if item.get("valid")]
            if len(valid_evidence) < 2:
                issues.append(issue("conflict_needs_two_evidence", rid, "conflict requires at least two valid source quotes; do not merge contexts"))
        if status == "unreported" and row.get("unreported_reason") not in UNREPORTED_REASONS:
            issues.append(issue("unreported_reason_invalid", rid, "unreported requires absent_in_scope, unknown_unit, illegible, not_determinable, or other"))
        if status == "unreported" and row.get("unreported_reason") == "other" and not str(row.get("reason", "")).strip():
            issues.append(issue("unreported_other_reason_missing", rid, "unreported_reason=other requires an explanatory reason"))
        row_valid = len(issues) == before
        include = bool(row_valid and status in {"confirmed", "corrected"})
        output_rows.append(dict(base,
                                status=status if status in STATUSES else None,
                                normalized_value=normalized if include else None,
                                proposed_normalized_value=normalized,
                                normalized_unit=row.get("normalized_unit"),
                                rule_id=rule_id,
                                evidence_ids=evidence_ids,
                                include_in_statistics=include,
                                adjudication="validated" if row_valid else "validation_failed",
                                reason=row.get("reason"),
                                unreported_reason=row.get("unreported_reason")))
        if status == "conflict":
            conflicts.append({"row_id": rid, "source_id": row.get("source_id"), "raw_value": input_row["raw_value"],
                              "raw_context": input_row["raw_record"].get("context"),
                              "candidates": row.get("candidates", []), "evidence_ids": evidence_ids,
                              "resolution": None, "reason": row.get("reason") or "incompatible source/condition contexts retained without adjudication"})
            review.append({"row_id": rid, "reason": "scientific_or_context_conflict", "evidence_ids": evidence_ids,
                           "action": "human domain review; unit conversion cannot adjudicate"})
        if status == "unreported":
            review.append({"row_id": rid, "reason": row.get("unreported_reason"), "evidence_ids": evidence_ids,
                           "action": "retain null; do not impute or infer a unit"})
        if not row_valid:
            review.append({"row_id": rid, "reason": "validation_failed", "evidence_ids": evidence_ids,
                           "action": "repair identity/evidence/rule fields and rerun"})
        if status == "corrected":
            changes.append({"row_id": rid, "input_row_sha256": input_row["input_row_sha256"],
                            "before": input_row["raw_value"], "after": normalized if row_valid else None,
                            "proposed_after": normalized, "applied": row_valid, "rule_id": rule_id,
                            "reason": row.get("reason"), "conversion": row.get("conversion"),
                            "evidence_ids": evidence_ids})
    return {"rows": output_rows, "ledger": ledger, "conflicts": conflicts, "review": review,
            "changes": changes, "issues": issues}


def contract_fields(contract: Any) -> List[Dict[str, Any]]:
    if contract is None:
        return []
    if isinstance(contract, str):
        stripped = contract.strip()
        if not stripped:
            return []
        if stripped[0] in "[{":
            try:
                return contract_fields(json.loads(stripped))
            except json.JSONDecodeError:
                pass
        names = [part.strip().lstrip("-*").strip() for part in re.split(r"[\n,;]+", stripped)]
        return [{"name": name, "spec": None} for name in names if name]
    if isinstance(contract, list):
        result = []
        for item in contract:
            if isinstance(item, str):
                result.append({"name": item, "spec": None})
            elif isinstance(item, dict):
                name = next((item[key] for key in ("name", "field", "key", "id") if key in item), None)
                if name is not None:
                    result.append({"name": str(name), "spec": item})
        return result
    if isinstance(contract, dict):
        for wrapper in ("fields", "properties", "required_fields"):
            if wrapper in contract:
                return contract_fields(contract[wrapper])
        return [{"name": str(name), "spec": spec} for name, spec in contract.items()]
    return []


def expected_kind(spec: Any) -> str:
    if isinstance(spec, str):
        lowered = spec.lower()
        if lowered in {"dict", "object", "mapping"}:
            return "dict"
        if lowered in {"list", "array"}:
            return "list"
        if lowered in {"str", "string", "path"}:
            return "string"
    if isinstance(spec, dict):
        return expected_kind(str(spec.get("type", spec.get("kind", ""))))
    return "default"


def coerce_kind(value: Any, kind: str, default: Any, string_form: str) -> Any:
    if kind == "dict":
        if isinstance(value, dict):
            return value
        return {"items": value if isinstance(value, list) else [value]}
    if kind == "list":
        if isinstance(value, list):
            return value
        if isinstance(value, dict):
            return [value]
        return [value]
    if kind == "string":
        return string_form
    return default


def make_result(case: Any, case_id: Any, contract: Any, processed: Dict[str, Any],
                source_summary: List[Dict[str, Any]], status: str, unresolved: List[Dict[str, Any]]) -> Dict[str, Any]:
    values: Dict[str, Any] = {
        "case_id": case_id,
        "status": status,
        "sources": source_summary,
        "uncertainty": processed["review"],
        "change_records": processed["changes"],
        "artifacts": {name: name for name in ARTIFACT_NAMES},
        "reconciled_rows": processed["rows"],
        "evidence_ledger": processed["ledger"],
        "conflict_register": processed["conflicts"],
        "review_queue": processed["review"],
        "evidence_report": "evidence_report.md",
        "validation": {"status": status, "issues": processed["issues"]},
        "unresolved": unresolved,
        "notice": case.get("notice") if isinstance(case, dict) else None,
    }
    aliases = {
        "status": {"status", "run_status", "state"},
        "sources": {"sources", "source_list", "evidence_sources"},
        "uncertainty": {"uncertainty", "uncertainties", "limitations", "open_questions"},
        "change_records": {"change_records", "changes", "changelog", "audit_trail"},
        "artifacts": {"artifacts", "output_files", "outputs"},
        "reconciled_rows": {"reconciled_rows", "cleaned_rows", "cleaned_data", "data_table", "records", "rows", "results", "data", "result"},
        "evidence_ledger": {"evidence", "evidence_ledger", "evidence_chain", "source_trace"},
        "conflict_register": {"conflicts", "conflict_register", "conflict_table"},
        "review_queue": {"review_queue", "review_items", "pending_review"},
        "evidence_report": {"evidence_report", "coverage_report", "report"},
        "validation": {"validation", "validation_report"},
        "unresolved": {"unresolved", "unresolved_fields"},
        "notice": {"notice", "example_notice", "synthetic_notice"},
    }
    name_to_semantic = {alias: semantic for semantic, names in aliases.items() for alias in names}
    string_forms = {
        "sources": "evidence_ledger.jsonl", "uncertainty": "review_queue.json",
        "change_records": "change_records.jsonl", "artifacts": "result.json",
        "reconciled_rows": "reconciled_rows.json", "evidence_ledger": "evidence_ledger.jsonl",
        "conflict_register": "conflict_register.json", "review_queue": "review_queue.json",
        "evidence_report": "evidence_report.md", "validation": "validation.json",
        "unresolved": "review_queue.json", "notice": str(values["notice"] or ""),
    }
    result: Dict[str, Any] = {"case_id": case_id}
    seen = {"case_id"}
    fields = contract_fields(contract)
    for field in fields:
        name = field["name"]
        if name in seen:
            continue
        seen.add(name)
        semantic = name_to_semantic.get(name)
        kind = expected_kind(field["spec"])
        if semantic is None:
            result[name] = None
            unresolved.append({"field": name, "reason": "unknown output_contract field; deliberately null"})
            continue
        value = values[semantic]
        if semantic == "status" and kind == "dict":
            value = {"state": status, "issues": processed["issues"]}
        result[name] = coerce_kind(value, kind, value, string_forms.get(semantic, str(value)))
    for required in ("status", "sources", "uncertainty", "change_records", "artifacts"):
        if required not in result:
            result[required] = values[required]
    if "unresolved" not in result:
        result["unresolved"] = unresolved
    return result


def write_json(path: Path, value: Any) -> None:
    path.write_text(json.dumps(value, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")


def write_jsonl(path: Path, rows: List[Dict[str, Any]]) -> None:
    path.write_text("".join(canonical(row) + "\n" for row in rows), encoding="utf-8")


def write_csv(path: Path, rows: List[Dict[str, Any]]) -> None:
    columns = ["row_id", "input_row_sha256", "input_row_locator", "source_id", "status", "raw_value",
               "normalized_value", "proposed_normalized_value", "normalized_unit", "rule_id",
               "include_in_statistics", "adjudication", "unreported_reason", "reason", "evidence_ids", "raw_record"]
    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=columns)
        writer.writeheader()
        for row in rows:
            flat = {}
            for column in columns:
                value = row.get(column)
                flat[column] = canonical(value) if isinstance(value, (dict, list)) else value
            writer.writerow(flat)


def report_markdown(case_id: Any, notice: Any, status: str, processed: Dict[str, Any], sources: List[Dict[str, Any]]) -> str:
    rows = processed["rows"]
    counts = {state: sum(row.get("status") == state for row in rows) for state in sorted(STATUSES)}
    counts["missing"] = sum(row.get("adjudication") == "missing_reconciliation" for row in rows)
    covered = sum(bool(row.get("evidence_ids")) and row.get("adjudication") == "validated" for row in rows)
    lines = ["# Evidence coverage report", ""]
    if notice:
        lines.extend(["> " + str(notice), ""])
    lines.extend(["- case_id: `" + str(case_id) + "`", "- run status: **" + status + "**",
                  "- input rows: %d" % len(rows), "- fully evidence-validated rows: %d" % covered,
                  "- evidence coverage: %.2f%%" % ((100.0 * covered / len(rows)) if rows else 0.0),
                  "- statistically usable confirmed/corrected rows: %d" % sum(bool(row["include_in_statistics"]) for row in rows),
                  "", "## Decisions", ""])
    for state, count in counts.items():
        lines.append("- %s: %d" % (state, count))
    lines.extend(["", "## Sources", "", "| source_id | sha256 | hash basis | quote text available |", "|---|---|---|---|"])
    for source in sources:
        lines.append("| %s | `%s` | %s | %s |" % (source["source_id"], source["sha256"], source["hash_basis"], source["text_available"]))
    lines.extend(["", "## Boundary", "", "Rows are never merged by value or unit. Different conditions and source contexts remain distinct. Unit conversion is arithmetic only and cannot adjudicate scientific conflicts. Null normalized values remain null; no imputation is performed.", ""])
    return "\n".join(lines)


def write_emergency_outputs(output_dir: Path, work_dir: Path, case_path: Path, message: str) -> None:
    """Write a complete partial envelope before input parsing or reconciliation."""
    output_dir.mkdir(parents=True, exist_ok=True)
    work_dir.mkdir(parents=True, exist_ok=True)
    case_id = None
    contract = None
    try:
        if case_path.is_file() and case_path.suffix.lower() == ".json":
            candidate = load_json(case_path)
            if isinstance(candidate, dict):
                case_id = candidate.get("case_id", candidate.get("id"))
                contract = candidate.get("output_contract")
    except (InputError, OSError, UnicodeError):
        pass
    problem = {"row_id": None, "reason": "incomplete_run", "action": message}
    write_csv(output_dir / "reconciled_rows.csv", [])
    write_json(output_dir / "reconciled_rows.json", [])
    write_jsonl(output_dir / "evidence_ledger.jsonl", [])
    write_json(output_dir / "conflict_register.json", [])
    write_json(output_dir / "review_queue.json", [problem])
    write_jsonl(output_dir / "change_records.jsonl", [])
    (output_dir / "evidence_report.md").write_text(
        "# Evidence coverage report\n\n- run status: **partial**\n- " + message + "\n",
        encoding="utf-8",
    )
    validation = {"case_id": case_id, "status": "partial", "valid": False,
                  "input_row_count": 0, "reconciliation_row_count": 0,
                  "issue_count": 1, "issues": [issue("incomplete_run", None, message)],
                  "scientific_conflicts": 0, "review_count": 1}
    write_json(output_dir / "validation.json", validation)
    result = {"case_id": case_id, "status": "partial", "sources": [],
              "uncertainty": [problem], "change_records": [],
              "artifacts": {name: name for name in ARTIFACT_NAMES},
              "reconciled_rows": [], "evidence_ledger": [], "conflict_register": [],
              "review_queue": [problem], "evidence_report": "evidence_report.md",
              "validation": validation, "unresolved": [problem]}
    for field in contract_fields(contract):
        result.setdefault(field["name"], None)
    write_json(output_dir / "result.json", result)


def discover_external_tables(case_path: Path, discovered: List[Dict[str, Any]], work_dir: Path, output_dir: Path) -> List[Dict[str, Any]]:
    """Add CSV/TSV rows while retaining case.json metadata and output_contract."""
    if case_path.suffix.lower() != ".json":
        return discovered
    combined = list(discovered)
    for path in sorted(case_path.parent.rglob("*"), key=lambda item: str(item)):
        if not path.is_file() or path.suffix.lower() not in {".csv", ".tsv"}:
            continue
        resolved = path.resolve()
        if work_dir.resolve() in resolved.parents or output_dir.resolve() in resolved.parents:
            continue
        for index, record in enumerate(load_table(path), 1):
            combined.append({"record": record,
                             "json_pointer": "/" + path.name + "/rows/" + str(index - 1)})
    return combined


def run(args: argparse.Namespace) -> int:
    case_path = Path(args.case)
    reconciliation_path = Path(args.reconciliation)
    output_dir = Path(args.output_dir)
    work_dir = Path(args.work_dir)
    write_emergency_outputs(output_dir, work_dir, case_path,
                            "processing has not completed; inspect validation.json and supply valid inputs")
    if not case_path.is_file():
        raise InputError("case not found: " + str(case_path))
    if args.task and not Path(args.task).is_file():
        raise InputError("task.md not found: " + args.task)
    case, discovered = load_case(case_path)
    discovered = discover_external_tables(case_path, discovered, work_dir, output_dir)
    table_input = case_path.suffix.lower() in {".csv", ".tsv"}
    rows = prepare_rows(discovered, table_input)
    if not rows:
        raise InputError("no input extraction rows discovered; refusing to invent rows")
    external_path = Path(args.sources) if args.sources else work_dir / "sources.json"
    external = load_json(external_path) if external_path.is_file() else None
    sources, source_issues = collect_sources(case, external, case_path, Path(args.source_root) if args.source_root else case_path.parent)
    recon_missing = not reconciliation_path.is_file()
    recon_data = [] if recon_missing else load_json(reconciliation_path)
    processed = reconcile(case, rows, recon_data, recon_missing, sources, source_issues)
    case_id = args.case_id if args.case_id is not None else (case.get("case_id") if isinstance(case, dict) else None)
    if case_id in (None, ""):
        processed["issues"].append(issue("missing_case_id", None, "case_id missing; use --case-id for CSV/TSV or add it to case JSON"))
    contract = case.get("output_contract") if isinstance(case, dict) else None
    if contract is None:
        processed["issues"].append(issue("missing_output_contract", None, "case has no output_contract; required generic fields are still emitted"))
    unresolved: List[Dict[str, Any]] = []
    preliminary_status = "complete" if not processed["issues"] else "partial"
    result = make_result(case, case_id, contract, processed, [], preliminary_status, unresolved)
    if unresolved:
        processed["issues"].extend(issue("unknown_output_field", item["field"], item["reason"]) for item in unresolved)
    status = "complete" if not processed["issues"] else "partial"
    # Rebuild after unknown fields have been added so status and validation agree.
    source_summary = [{"source_id": source["source_id"], "sha256": source["sha256"], "hash_basis": source["hash_basis"],
                       "text_available": source.get("text") is not None}
                      for source in sorted(sources.values(), key=lambda item: item["source_id"])]
    result = make_result(case, case_id, contract, processed, source_summary, status, [])
    output_dir.mkdir(parents=True, exist_ok=True)
    work_dir.mkdir(parents=True, exist_ok=True)
    write_csv(output_dir / "reconciled_rows.csv", processed["rows"])
    write_json(output_dir / "reconciled_rows.json", processed["rows"])
    write_jsonl(output_dir / "evidence_ledger.jsonl", processed["ledger"])
    write_json(output_dir / "conflict_register.json", processed["conflicts"])
    write_json(output_dir / "review_queue.json", processed["review"])
    write_jsonl(output_dir / "change_records.jsonl", processed["changes"])
    (output_dir / "evidence_report.md").write_text(report_markdown(case_id, case.get("notice") if isinstance(case, dict) else None,
                                                                    status, processed, source_summary), encoding="utf-8")
    validation = {"case_id": case_id, "status": status, "valid": not processed["issues"],
                  "input_row_count": len(rows), "reconciliation_row_count": len(rows) - sum(row.get("adjudication") == "missing_reconciliation" for row in processed["rows"]),
                  "issue_count": len(processed["issues"]), "issues": processed["issues"],
                  "scientific_conflicts": len(processed["conflicts"]), "review_count": len(processed["review"])}
    write_json(output_dir / "validation.json", validation)
    write_json(output_dir / "result.json", result)
    if args.manifest:
        manifest_path = Path(args.manifest)
        manifest_path.parent.mkdir(parents=True, exist_ok=True)
        write_json(manifest_path, [{"row_id": row["row_id"], "input_row_sha256": row["input_row_sha256"],
                                    "json_pointer": row["json_pointer"], "source_id": row["source_id"],
                                    "raw_value": row["raw_value"]} for row in rows])
    print(json.dumps({"case_id": case_id, "status": status, "rows": len(rows),
                      "issues": len(processed["issues"]), "output_dir": str(output_dir)}, ensure_ascii=False, sort_keys=True))
    return 0 if status == "complete" else 2


def parser() -> argparse.ArgumentParser:
    result = argparse.ArgumentParser(description=__doc__)
    result.add_argument("--case", default="/input/case.json", help="raw nested JSON or CSV/TSV extraction records")
    result.add_argument("--task", default="/input/task.md", help="original task contract (must exist when supplied)")
    result.add_argument("--reconciliation", default="/app/work/reconciliation.json", help="Agent-authored row decisions")
    result.add_argument("--sources", default=None, help="optional source text/hash registry; defaults to work_dir/sources.json when present")
    result.add_argument("--source-root", default=None, help="base for resolving original source paths")
    result.add_argument("--work-dir", default="/app/work")
    result.add_argument("--output-dir", default="/app/output")
    result.add_argument("--case-id", default=None, help="case id for CSV/TSV or a JSON case missing case_id")
    result.add_argument("--manifest", default=None, help="optional path for deterministic input row identity manifest")
    return result


def main() -> int:
    try:
        return run(parser().parse_args())
    except InputError as exc:
        print("fatal: " + str(exc), file=sys.stderr)
        return 1
    except (OSError, UnicodeError) as exc:
        print("fatal I/O: " + str(exc), file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
