#!/usr/bin/env python3
"""Small dynamic result-contract adapter; no fixed case-specific field list."""
from __future__ import annotations

from typing import Any


def descriptors(contract: Any) -> list[dict[str, Any]]:
    if isinstance(contract, dict):
        for container in ("fields", "outputs", "properties"):
            if container in contract:
                return descriptors(contract[container])
        if "name" in contract and "type" in contract:
            return [contract]
        items = []
        for key, value in contract.items():
            if key in ("required", "optional") and isinstance(value, list):
                items.extend(descriptors(value))
            elif isinstance(value, dict):
                items.append({"name": key, **value})
            else:
                items.append({"name": key, "type": value if value in ("string", "array", "object", "number", "boolean") else "string"})
        return items
    if isinstance(contract, list):
        items = []
        for value in contract:
            if isinstance(value, str):
                items.append({"name": value, "type": "string"})
            elif isinstance(value, dict):
                name = next((value[k] for k in ("name", "field", "key", "id") if value.get(k)), None)
                if name is not None:
                    items.append({**value, "name": name})
        return items
    return []


def make_result(case: dict[str, Any], status: str, message: str | None = None) -> dict[str, Any]:
    case_id = case.get("case_id", case.get("id", "standalone"))
    known = {
        "data_csv": "data.csv", "figure_svg": "figure.svg", "style": "style.json",
        "style_json": "style.json", "svg_manifest": "svg_manifest.json",
        "audit_report": "svg_audit.json", "status": status,
    }
    result: dict[str, Any] = {"case_id": case_id, **known}
    raw_contract = case.get("output_contract", case.get("result_contract", {}))
    for item in descriptors(raw_contract):
        name = str(item["name"])
        key = name.lower()
        kind = str(item.get("type", "string")).lower()
        if name == "case_id":
            value = case_id
        elif "status" in key or "state" in key:
            value = status
        elif key in ("artifacts", "outputs", "files", "result_paths"):
            value = (["data.csv", "figure.svg", "style.json", "svg_manifest.json", "svg_audit.json"] if kind in ("array", "list")
                     else {"data_csv": "data.csv", "figure_svg": "figure.svg", "style": "style.json", "svg_manifest": "svg_manifest.json", "audit_report": "svg_audit.json"})
        elif "csv" in key or (key == "data"):
            value = ["data.csv"] if kind in ("array", "list") else "data.csv"
        elif "svg" in key and "manifest" not in key and "audit" not in key:
            value = ["figure.svg"] if kind in ("array", "list") else "figure.svg"
        elif "figure" in key:
            value = ["figure.svg"] if kind in ("array", "list") else "figure.svg"
        elif "style" in key:
            value = "style.json"
        elif "manifest" in key:
            value = "svg_manifest.json"
        elif "audit" in key or "report" in key:
            value = "svg_audit.json"
        elif kind in ("array", "list"):
            value = []
        elif kind in ("object", "dict"):
            value = {}
        elif kind == "boolean":
            value = False
        else:
            value = None
        result[name] = value
    contract_items = descriptors(raw_contract)
    missing = [str(item["name"]) for item in contract_items
               if item.get("required", True) and result.get(str(item["name"])) in (None, [], {})]
    if status == "complete" and missing:
        status = "partial"
        result["status"] = "partial"
        for item in contract_items:
            if "status" in str(item["name"]).lower() or "state" in str(item["name"]).lower():
                result[str(item["name"])] = "partial"
        message = "unpopulated required output_contract fields: " + ", ".join(missing)
    if message:
        result["message"] = message
    return result
