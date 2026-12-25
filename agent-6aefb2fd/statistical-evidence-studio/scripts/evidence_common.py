#!/usr/bin/env python3
"""Small, deterministic helpers shared by the evidence pipeline and verifier."""

import hashlib
import json
import math
from pathlib import Path


ARTIFACT_FILES = {
    "cleaned_data": "cleaned_data.csv",
    "cleaning_log": "cleaning_log.json",
    "outlier_flags": "outlier_flags.csv",
    "statistics": "statistics.json",
    "figures_manifest": "figures_manifest.json",
    "run_manifest": "run_manifest.json",
    "report": "report.md",
}


def sha256_file(path):
    digest = hashlib.sha256()
    with Path(path).open("rb") as handle:
        for block in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def clean_json(value):
    """Convert numpy/pandas scalars and non-finite floats to strict JSON values."""
    if hasattr(value, "item") and not isinstance(value, (str, bytes)):
        try:
            value = value.item()
        except (ValueError, AttributeError):
            pass
    if isinstance(value, dict):
        return {str(key): clean_json(item) for key, item in value.items()}
    if isinstance(value, (list, tuple)):
        return [clean_json(item) for item in value]
    if isinstance(value, float):
        return value if math.isfinite(value) else None
    if value is None or isinstance(value, (str, int, bool)):
        return value
    return str(value)


def write_json(path, value):
    Path(path).write_text(
        json.dumps(clean_json(value), ensure_ascii=False, indent=2, sort_keys=True, allow_nan=False) + "\n",
        encoding="utf-8",
    )


def contract_fields(case):
    """Return declared output names without changing their spelling."""
    contract = case.get("output_contract", {}) if isinstance(case, dict) else {}
    if isinstance(contract, dict):
        # Accept both a direct field mapping and JSON-Schema-like wrappers.
        if isinstance(contract.get("properties"), dict):
            return [str(key) for key in contract["properties"]]
        if isinstance(contract.get("fields"), (dict, list)):
            nested = contract["fields"]
            return [str(key) for key in nested] if isinstance(nested, dict) else _contract_list(nested)
        if isinstance(contract.get("required"), list) and set(contract).issubset({"required", "type", "description", "additionalProperties"}):
            return _contract_list(contract["required"])
        return [str(key) for key in contract]
    if isinstance(contract, list):
        return _contract_list(contract)
    if isinstance(contract, str):
        return [contract]
    return []


def _contract_list(items):
    fields = []
    for item in items:
        if isinstance(item, str):
            fields.append(item)
        elif isinstance(item, dict):
            for key in ("name", "field", "key", "path"):
                if key in item and isinstance(item[key], str):
                    fields.append(item[key])
                    break
    return fields


def resolve_output_field(field, status="success"):
    """Map common contract spellings to generated artifacts, honestly otherwise."""
    normalized = field.lower().replace("-", "_").replace(" ", "_").replace(".", "_").rstrip("/")
    aliases = {
        "cleaned_data": "cleaned_data.csv",
        "cleaned_data_csv": "cleaned_data.csv",
        "cleaned_table": "cleaned_data.csv",
        "cleaning_log": "cleaning_log.json",
        "cleaning_log_json": "cleaning_log.json",
        "outlier_flags": "outlier_flags.csv",
        "outlier_flags_csv": "outlier_flags.csv",
        "statistics": "statistics.json",
        "statistics_json": "statistics.json",
        "statistical_results": "statistics.json",
        "figures": "figures/",
        "figure": "figures/",
        "figures_manifest": "figures_manifest.json",
        "figures_manifest_json": "figures_manifest.json",
        "figure_data": "figure_data/",
        "report": "report.md",
        "report_md": "report.md",
        "analysis_report": "report.md",
        "result": "result.json",
        "result_json": "result.json",
        "run_manifest": "run_manifest.json",
        "reproducibility_manifest": "run_manifest.json",
        "code": "code/",
        "analysis_code": "code/",
        "source_code": "code/",
    }
    if normalized in aliases:
        return aliases[normalized]
    if normalized in {"quality", "quality_evidence", "reproducibility_evidence", "evidence_files"}:
        return [
            "cleaning_log.json",
            "outlier_flags.csv",
            "figures_manifest.json",
            "figure_data/",
            "run_manifest.json",
            "code/",
        ]
    if "figure" in normalized and "manifest" in normalized:
        return "figures_manifest.json"
    if "figure" in normalized and "data" in normalized:
        return "figure_data/"
    if "figure" in normalized or "plot" in normalized:
        return "figures/"
    if "clean" in normalized and "log" in normalized:
        return "cleaning_log.json"
    if "clean" in normalized:
        return "cleaned_data.csv"
    if "outlier" in normalized:
        return "outlier_flags.csv"
    if "statistic" in normalized or "analysis_results" in normalized:
        return "statistics.json"
    if "report" in normalized:
        return "report.md"
    return {
        "available": False,
        "reason": "unrecognized_output_contract_field",
        "field": field,
        "run_status": status,
    }
