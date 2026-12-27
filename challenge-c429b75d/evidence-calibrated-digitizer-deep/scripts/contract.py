#!/usr/bin/env python3
"""Dynamic result.json contract handling without hard-coding one case schema."""
from __future__ import annotations

from typing import Any


def first(mapping: dict[str, Any], keys: tuple[str, ...], default: Any = None) -> Any:
    for key in keys:
        if key in mapping and mapping[key] is not None:
            return mapping[key]
    return default


def descriptors(raw: Any) -> list[dict[str, Any]]:
    if isinstance(raw, dict):
        for key in ("fields", "outputs", "properties", "required"):
            if key in raw and isinstance(raw[key], (list, dict)):
                return descriptors(raw[key])
        if any(key in raw for key in ("name", "field", "key")) and "type" in raw:
            return [dict(raw)]
        result = []
        for name, value in raw.items():
            if name in ("required", "optional") and isinstance(value, list):
                result.extend(descriptors(value))
            elif isinstance(value, dict):
                result.append({"name": name, **value})
            else:
                result.append({"name": name, "type": value})
        return result
    if isinstance(raw, list):
        result = []
        for item in raw:
            if isinstance(item, str):
                result.append({"name": item, "type": "string"})
            elif isinstance(item, dict):
                name = first(item, ("name", "field", "key", "id"))
                if name:
                    result.append({**item, "name": str(name)})
        return result
    return []


def result_document(meta: dict[str, Any], status: str, error: str | None = None) -> dict[str, Any]:
    case_id = meta.get("case_id", meta.get("id", "standalone"))
    result: dict[str, Any] = {
        "case_id": case_id,
        "status": status,
        "data_csv": "data.csv",
        "figure_svg": "figure.svg",
        "calibration": "calibration.json",
        "quality_report": "recovery_qc.json",
        "uncertainty": "uncertainty.json",
    }
    raw_contract = meta.get("output_contract", meta.get("result_contract", {}))
    fields = descriptors(raw_contract)
    for field in fields:
        name = str(field["name"])
        lower = name.lower()
        expected = str(field.get("type", "string")).lower()
        is_list = expected in ("array", "list", "sequence")
        if lower in ("case_id", "id"):
            value = case_id
        elif "status" in lower or lower in ("state", "outcome"):
            value = status
        elif lower in ("artifacts", "outputs", "files", "result_paths", "output_files"):
            value = (["data.csv", "figure.svg", "calibration.json", "recovery_qc.json", "uncertainty.json"] if is_list
                     else {"data_csv": "data.csv", "figure_svg": "figure.svg", "calibration": "calibration.json",
                           "quality_report": "recovery_qc.json", "uncertainty": "uncertainty.json"})
        elif "data" in lower or "csv" in lower:
            value = ["data.csv"] if is_list else "data.csv"
        elif "figure" in lower or "svg" in lower:
            value = ["figure.svg"] if is_list else "figure.svg"
        elif "calibr" in lower:
            value = ["calibration.json"] if is_list else "calibration.json"
        elif "uncert" in lower or "error" in lower:
            value = ["uncertainty.json"] if is_list else "uncertainty.json"
        elif "quality" in lower or "qc" in lower or "report" in lower:
            value = ["recovery_qc.json"] if is_list else "recovery_qc.json"
        elif "style" in lower:
            value = ["style.json"] if is_list else "style.json"
        elif "manifest" in lower:
            value = ["svg_manifest.json"] if is_list else "svg_manifest.json"
        elif is_list:
            value = []
        elif expected in ("object", "dict", "map"):
            value = {}
        else:
            value = None
        result[name] = value
    missing = [str(field["name"]) for field in fields
               if field.get("required", True) and result.get(str(field["name"])) in (None, [], {})]
    if status == "complete" and missing:
        result["status"] = "partial"
        for field in fields:
            if "status" in str(field["name"]).lower():
                result[str(field["name"])] = "partial"
        error = "; ".join(filter(None, [error, "unpopulated required output_contract fields: " + ", ".join(missing)]))
    if error:
        result["message"] = error
    return result
