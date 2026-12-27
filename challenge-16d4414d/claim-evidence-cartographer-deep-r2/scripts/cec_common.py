#!/usr/bin/env python3
"""Shared standard-library helpers for claim-evidence-cartographer."""

import json
import os
import tempfile
from datetime import datetime, timezone
from pathlib import Path

DEFAULT_FIELDS = [
    "case_id", "status", "review_report", "findings", "sources",
    "uncertainty", "change_log",
]
FACETS = [
    "fact_check", "citation_support", "method_design",
    "statistical_report", "reasoning", "academic_norms",
]
FACET_LABELS = {
    "fact_check": "事实核验",
    "citation_support": "引用支持",
    "method_design": "方法设计",
    "statistical_report": "统计报告",
    "reasoning": "论证链",
    "academic_norms": "学术规范",
}
CROSS_CHECKS = [
    "abstract_vs_body", "introduction_promises_vs_delivery",
    "methods_vs_results", "results_vs_discussion",
    "figures_tables_vs_text", "limitations_vs_claim_scope",
]


def utc_now(fixed=None):
    if fixed:
        parsed = datetime.fromisoformat(str(fixed).replace("Z", "+00:00"))
        if parsed.tzinfo is None:
            raise ValueError("--generated-at must include a timezone")
        return parsed.astimezone(timezone.utc).replace(microsecond=0).isoformat()
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


def read_json(path):
    with Path(path).open("r", encoding="utf-8") as handle:
        return json.load(handle)


def _atomic_write(path, text):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, temp_name = tempfile.mkstemp(prefix=".cec-", dir=str(path.parent))
    try:
        with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as handle:
            handle.write(text)
        os.replace(temp_name, path)
    except Exception:
        try:
            os.unlink(temp_name)
        except OSError:
            pass
        raise


def write_json(path, value):
    _atomic_write(path, json.dumps(value, ensure_ascii=False, indent=2) + "\n")


def write_text(path, text):
    _atomic_write(path, text)


def norm_text(value):
    return " ".join(str(value or "").split())


def quote_in_block(quote, block_text):
    """Basic correctness gate only; graph semantics are handled elsewhere."""
    needle = norm_text(quote)
    haystack = norm_text(block_text)
    return bool(needle) and needle in haystack


def _fields_from_list(raw, notes):
    fields = []
    for index, item in enumerate(raw):
        if isinstance(item, str) and item.strip():
            fields.append(item.strip())
        elif isinstance(item, dict):
            name = item.get("name", item.get("field", item.get("key")))
            if isinstance(name, str) and name.strip():
                fields.append(name.strip())
            else:
                notes.append("output_contract list item %d has no usable name/field/key" % index)
        else:
            notes.append("output_contract list item %d is not a field name" % index)
    return fields


def normalize_contract(raw):
    """Return ordered top-level result fields and honest fallback notes.

    Supports a field list, {field: schema}, {fields: ...}, and a JSON-Schema-like
    {properties: ..., required: ...}. Core runtime fields are always retained.
    """
    notes = []
    if raw is None:
        fields = list(DEFAULT_FIELDS)
        notes.append("output_contract missing or null; default fields used")
    elif isinstance(raw, list):
        fields = _fields_from_list(raw, notes)
    elif isinstance(raw, dict):
        if isinstance(raw.get("properties"), dict):
            fields = [str(key) for key in raw["properties"].keys()]
            required = raw.get("required", [])
            if isinstance(required, list):
                fields.extend(item for item in required if isinstance(item, str))
        elif "fields" in raw:
            nested = raw["fields"]
            if isinstance(nested, dict):
                fields = [str(key) for key in nested.keys()]
            elif isinstance(nested, list):
                fields = _fields_from_list(nested, notes)
            else:
                fields = []
                notes.append("output_contract.fields is neither list nor dict")
        else:
            fields = [str(key) for key in raw.keys()]
    else:
        fields = []
        notes.append("output_contract type unsupported; core defaults used")
    fields = list(dict.fromkeys(fields + DEFAULT_FIELDS))
    return fields, notes


def empty_value(field, case_id, report_path):
    if field == "case_id":
        return case_id
    if field == "status":
        return "partial"
    if field == "review_report":
        return str(report_path)
    if field in ("findings", "sources", "uncertainty", "change_log"):
        return []
    return None


def minimal_result(case_id, fields, report_path, uncertainty, change_log, generated_at=None):
    result = {field: empty_value(field, case_id, report_path) for field in fields}
    result["case_id"] = case_id
    result["status"] = "partial"
    result["review_report"] = str(report_path)
    result["uncertainty"] = list(uncertainty)
    result["change_log"] = list(change_log)
    result["null_reasons"] = {
        field: "not yet produced; partial initialization or unavailable input"
        for field, value in result.items() if value is None
    }
    result["generated_at"] = generated_at or utc_now()
    return result


def location_label(location, blocks):
    if not isinstance(location, dict):
        return "unresolved location"
    block = blocks.get(location.get("block_id"), {})
    bits = [str(location.get("block_id") or "unknown-block")]
    if block.get("source_id"):
        bits.append(str(block["source_id"]))
    if block.get("section"):
        bits.append(str(block["section"]))
    if block.get("page") is not None:
        bits.append("page %s" % block["page"])
    return ", ".join(bits)
