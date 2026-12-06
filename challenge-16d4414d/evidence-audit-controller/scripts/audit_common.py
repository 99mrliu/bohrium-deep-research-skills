#!/usr/bin/env python3
"""Shared, dependency-free helpers for the adversarial evidence audit."""
from __future__ import annotations

import datetime as _dt
import json
import os
import tempfile
from pathlib import Path

DEFAULT_FIELDS = [
    "case_id", "status", "review_report", "findings", "sources",
    "uncertainty", "change_log",
]
FACETS = [
    "fact_check", "citation_support", "method_design",
    "statistical_reporting", "reasoning_chain", "academic_norms",
]
COVERAGE_KEYS = FACETS + ["cross_section"]
COVERAGE_STATES = {"pass", "issues", "pending", "not_checked"}
VERDICTS = {"confirmed", "rejected", "pending"}
AUTHOR_ROLES = {"author", "cited", "hypothesis", "control", "limitation"}
EVIDENCE_ROLES = {"accusation", "support", "comparison", "context", "counterevidence"}
REVISION_ACTIONS = {"replace", "add", "downgrade", "remove", "request_evidence"}
SYNTHETIC_BANNER = "SYNTHETIC / 合成示例：虚构计算材料与机器学习论文，仅验证裁决工作流，非正式审查结果。"


def utcnow() -> str:
    return _dt.datetime.now(_dt.timezone.utc).isoformat()


def read_text(path: Path) -> str:
    return path.read_text(encoding="utf-8", errors="replace")


def load_json(path: Path, default=None):
    try:
        return json.loads(read_text(path))
    except FileNotFoundError:
        if default is not None:
            return default
        raise


def atomic_text(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(prefix=path.name + ".", suffix=".tmp", dir=str(path.parent))
    try:
        with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as handle:
            handle.write(text)
        os.replace(tmp, path)
    finally:
        if os.path.exists(tmp):
            os.unlink(tmp)


def atomic_json(path: Path, value) -> None:
    atomic_text(path, json.dumps(value, ensure_ascii=False, indent=2) + "\n")


def case_root(raw):
    """Tolerate a case object or a one/many-case list without inventing identifiers."""
    if isinstance(raw, dict):
        if isinstance(raw.get("case"), dict):
            return raw["case"]
        return raw
    if isinstance(raw, list) and raw and isinstance(raw[0], dict):
        return raw[0]
    return {}


def get_case_id(raw):
    root = case_root(raw)
    value = root.get("case_id", root.get("id", "unknown"))
    return value if isinstance(value, (str, int, float)) else "unknown"


def _field_names(contract):
    if isinstance(contract, list):
        answer = []
        for item in contract:
            if isinstance(item, str):
                answer.append(item)
            elif isinstance(item, dict):
                name = item.get("name", item.get("field", item.get("key")))
                if isinstance(name, str):
                    answer.append(name)
        return answer
    if isinstance(contract, dict):
        if "fields" in contract:
            return _field_names(contract["fields"])
        if isinstance(contract.get("properties"), dict):
            fields = list(contract["properties"])
            required = contract.get("required", [])
            if isinstance(required, list):
                fields.extend(item for item in required if isinstance(item, str))
            return list(dict.fromkeys(fields))
        metadata = {"$schema", "type", "required", "additionalProperties", "description", "title"}
        return [key for key in contract if key not in metadata]
    return []


def contract_fields(raw):
    root = case_root(raw)
    fields = _field_names(root.get("output_contract"))
    # Always retain the safe baseline as well as every original contract field.
    return list(dict.fromkeys(DEFAULT_FIELDS + fields))


def contract_specs(raw):
    root = case_root(raw)
    contract = root.get("output_contract")
    if isinstance(contract, dict) and isinstance(contract.get("properties"), dict):
        return contract["properties"]
    if isinstance(contract, dict) and "fields" not in contract:
        return contract
    if isinstance(contract, list):
        return {x.get("name", x.get("field", x.get("key"))): x
                for x in contract if isinstance(x, dict)
                and isinstance(x.get("name", x.get("field", x.get("key"))), str)}
    return {}


def empty_value(spec):
    if not isinstance(spec, dict):
        return None
    if "default" in spec:
        return spec["default"]
    # A schema type is not evidence for a value. Unknown custom fields stay null
    # until contract_values.json supplies them; only an explicit default is safe.
    return None


def base_result(raw, status="partial"):
    fields = contract_fields(raw)
    specs = contract_specs(raw)
    values = {
        "case_id": get_case_id(raw), "status": status, "review_report": "",
        "findings": [], "sources": [], "uncertainty": [], "change_log": [],
    }
    result = {}
    null_reasons = {}
    for field in fields:
        if field in values:
            result[field] = values[field]
        else:
            result[field] = empty_value(specs.get(field))
            if result[field] is None:
                null_reasons[field] = "该自定义契约字段尚无可靠填充来源；可用 contract_values.json 提供。"
    result["null_reasons"] = null_reasons
    return result


def items_from_json(value, key):
    if isinstance(value, list):
        return value
    if isinstance(value, dict) and isinstance(value.get(key), list):
        return value[key]
    raise ValueError(f"应为 JSON 数组或含 {key} 数组的对象")


def passage_index(passages):
    return {p["passage_id"]: p for p in passages if isinstance(p, dict) and p.get("passage_id")}


def location_for(passage):
    return {
        "source": passage.get("source"),
        "section": passage.get("section") or "未识别章节",
        "page": passage.get("page"),
        "passage_id": passage.get("passage_id"),
    }


def public_location(location):
    loc = location or {}
    page = f"，第 {loc['page']} 页" if loc.get("page") is not None else ""
    return f"{loc.get('source', '未知来源')} / {loc.get('section', '未知章节')}{page} / {loc.get('passage_id', '无 passage_id')}"


def severity_level(severity):
    main = severity.get("main_conclusion_impact")
    repro = severity.get("reproducibility_impact")
    fix = severity.get("fixability")
    if main == "high" or repro == "high":
        return "high"
    if main == "moderate" or repro == "moderate" or fix == "structural":
        return "medium"
    return "low"


def is_synthetic(context):
    return bool(context.get("synthetic_example"))
