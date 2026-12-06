#!/usr/bin/env python3
"""Deterministically recompute an agent-authored numeric audit ledger.

The agent supplies semantic grouping and evidence. This program supplies Decimal
arithmetic, strict quote/locator validation, duplicate detection, and QC gates.
"""

from __future__ import annotations

import argparse
import copy
import datetime as dt
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP, getcontext
import hashlib
import json
import os
from pathlib import Path
import re
import sys
from typing import Any, Iterable

getcontext().prec = 40

SCHEMA_VERSION = "1.0"
FACETS = [
    "fact_checking",
    "citation_support",
    "methods_design",
    "statistical_reporting",
    "argument_chain",
    "academic_integrity",
]
NUMERIC_FACETS = {"fact_checking", "statistical_reporting"}
SEVERITIES = {"critical", "major", "minor", "info"}
ISSUE_TYPES = {"factual_error", "insufficient_evidence", "normative_issue", "advisory"}
PROTECTED_RESULT_KEYS = {
    "schema_version", "case_id", "status", "output_contract", "findings", "sources",
    "uncertainties", "unchecked_items", "coverage", "change_records", "run_log", "qc",
    "numeric_recompute", "executive_summary", "summary",
}


def utc_now() -> str:
    return dt.datetime.now(dt.timezone.utc).replace(microsecond=0).isoformat().replace("+00:00", "Z")


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for block in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def atomic_write_text(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name(path.name + f".tmp-{os.getpid()}")
    temporary.write_text(text, encoding="utf-8", newline="\n")
    os.replace(temporary, path)


def write_json(path: Path, value: Any) -> None:
    atomic_write_text(path, json.dumps(value, ensure_ascii=False, indent=2) + "\n")


def read_json(path: Path) -> Any:
    return json.loads(path.read_text(encoding="utf-8"))


def append_log(work_dir: Path, event: str, **fields: Any) -> None:
    record = {"timestamp": utc_now(), "event": event, **fields}
    path = work_dir / "run_log.jsonl"
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a", encoding="utf-8", newline="\n") as handle:
        handle.write(json.dumps(record, ensure_ascii=False, sort_keys=True) + "\n")


def read_log(work_dir: Path) -> list[dict[str, Any]]:
    path = work_dir / "run_log.jsonl"
    if not path.exists():
        return []
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]


def contract_default(specification: Any) -> Any:
    if isinstance(specification, dict):
        if "default" in specification:
            return copy.deepcopy(specification["default"])
        kind = specification.get("type", "null")
    elif isinstance(specification, str):
        kind = specification
    elif isinstance(specification, list):
        return []
    elif specification is None:
        return None
    else:
        kind = "null"
    return {
        "string": "", "array": [], "object": {}, "boolean": False,
        "number": None, "integer": None, "null": None,
    }.get(kind, None)


def base_result(case: dict[str, Any], status: str) -> dict[str, Any]:
    contract = copy.deepcopy(case.get("output_contract", {}))
    if not isinstance(contract, dict):
        contract = {}
    result: dict[str, Any] = {
        "schema_version": SCHEMA_VERSION,
        "case_id": str(case.get("case_id", "UNKNOWN")),
        "status": status,
        "output_contract": contract,
        "findings": [],
        "sources": [],
        "uncertainties": [],
        "unchecked_items": [],
        "coverage": {},
        "change_records": [],
        "run_log": [],
        "qc": {},
        "numeric_recompute": {"check_count": 0, "passed_count": 0, "failed_count": 0, "checks": []},
        "executive_summary": "",
        "recommendations": [],
        "summary": {},
    }
    for key, specification in contract.items():
        if key not in result:
            result[key] = contract_default(specification)
    return result


def decimal_value(value: Any, label: str) -> Decimal:
    if isinstance(value, bool) or not isinstance(value, (int, float, str, Decimal)):
        raise ValueError(f"{label} must be numeric")
    try:
        result = Decimal(str(value))
    except InvalidOperation as exc:
        raise ValueError(f"{label} is not a valid decimal") from exc
    if not result.is_finite():
        raise ValueError(f"{label} must be finite")
    return result


def decimal_text(value: Decimal) -> str:
    if value == 0:
        return "0"
    text = format(value, "f")
    if "." in text:
        text = text.rstrip("0").rstrip(".")
    return text


def half_ulp(decimals: int) -> Decimal:
    return Decimal("0.5") * (Decimal(10) ** (-decimals))


def reporting_tolerance(unit: str, decimals: int) -> Decimal:
    """Discrete participant/event/count values are exact unless explicitly reported otherwise."""
    if unit_info(unit)["family"] in {"participants", "events", "count"}:
        return Decimal(0)
    return half_ulp(decimals)


def rounded_text(value: Decimal, decimals: int) -> str:
    quantum = Decimal(1).scaleb(-decimals)
    return format(value.quantize(quantum, rounding=ROUND_HALF_UP), f".{decimals}f")


UNIT_ALIASES = {
    "%": "percent", "percent": "percent", "percentage": "percent", "pct": "percent",
    "proportion": "proportion", "fraction": "proportion",
    "percentage_point": "percentage_points", "percentage_points": "percentage_points", "pp": "percentage_points",
    "participant": "participants", "participants": "participants", "subject": "participants",
    "subjects": "participants", "people": "participants", "n": "participants",
    "event": "events", "events": "events", "count": "count", "counts": "count",
    "day": "days", "days": "days", "hour": "hours", "hours": "hours", "hr": "hours", "hrs": "hours",
}


def unit_info(unit: str) -> dict[str, Any]:
    normalized = UNIT_ALIASES.get(unit.strip().lower(), unit.strip().lower())
    if not normalized:
        raise ValueError("unit must be nonempty")
    if normalized == "percent":
        return {"unit": "percent", "family": "percent", "factor": Decimal(1)}
    if normalized == "proportion":
        return {"unit": "percent", "family": "percent", "factor": Decimal(100)}
    if normalized == "percentage_points":
        return {"unit": "percentage_points", "family": "percentage_points", "factor": Decimal(1)}
    if normalized == "participants":
        return {"unit": "participants", "family": "participants", "factor": Decimal(1)}
    if normalized == "events":
        return {"unit": "events", "family": "events", "factor": Decimal(1)}
    if normalized == "count":
        return {"unit": "count", "family": "count", "factor": Decimal(1)}
    if normalized == "days":
        return {"unit": "hours", "family": "time", "factor": Decimal(24)}
    if normalized == "hours":
        return {"unit": "hours", "family": "time", "factor": Decimal(1)}
    return {"unit": normalized, "family": f"unit:{normalized}", "factor": Decimal(1)}


def to_canonical(value: Decimal, unit: str) -> Decimal:
    return value * unit_info(unit)["factor"]


def valid_decimals(value: Any) -> bool:
    return isinstance(value, int) and not isinstance(value, bool) and value >= 0


def evidence_structure(evidence: Any, path: str, errors: list[str]) -> None:
    if not isinstance(evidence, dict):
        errors.append(f"{path} must be an evidence object")
        return
    if not isinstance(evidence.get("source_id"), str) or not evidence.get("source_id", "").strip():
        errors.append(f"{path}.source_id must be a nonempty string")
    if not isinstance(evidence.get("quote"), str) or not evidence.get("quote", "").strip():
        errors.append(f"{path}.quote must be a nonempty string")
    locator = evidence.get("locator")
    if not isinstance(locator, dict):
        errors.append(f"{path}.locator must be an object")
        return
    for key in ("line_start", "line_end", "column_start", "column_end", "page"):
        if key in locator and (not isinstance(locator[key], int) or isinstance(locator[key], bool) or locator[key] < 1):
            errors.append(f"{path}.locator.{key} must be a positive integer")
    if ("column_start" in locator) != ("column_end" in locator):
        errors.append(f"{path}.locator columns must be supplied as a pair")


def require_string(item: dict[str, Any], key: str, path: str, errors: list[str]) -> None:
    if not isinstance(item.get(key), str) or not item.get(key, "").strip():
        errors.append(f"{path}.{key} must be a nonempty string")


def validate_tolerance(
    owner: dict[str, Any], native_unit: str, default_native: Decimal, path: str, errors: list[str]
) -> tuple[Decimal, dict[str, Any]]:
    specification = owner.get("tolerance")
    if specification is None:
        return default_native, {
            "absolute": decimal_text(default_native), "unit": native_unit,
            "basis": "reported_precision_half_ulp_or_exact_discrete", "explicit": False,
        }
    if not isinstance(specification, dict):
        errors.append(f"{path}.tolerance must be an object")
        return default_native, {"absolute": decimal_text(default_native), "unit": native_unit, "explicit": False}
    try:
        absolute = decimal_value(specification.get("absolute"), f"{path}.tolerance.absolute")
        if absolute < 0:
            raise ValueError(f"{path}.tolerance.absolute cannot be negative")
        tolerance_unit = specification.get("unit", native_unit)
        if not isinstance(tolerance_unit, str):
            raise ValueError(f"{path}.tolerance.unit must be a string")
        source_info = unit_info(tolerance_unit)
        native_info = unit_info(native_unit)
        if source_info["family"] != native_info["family"]:
            raise ValueError(f"{path}.tolerance.unit is incompatible with {native_unit}")
        canonical = absolute * source_info["factor"]
        native = canonical / native_info["factor"]
        if native > default_native:
            raise ValueError(
                f"{path}.tolerance may not widen the default {decimal_text(default_native)} {native_unit}"
            )
        rationale = specification.get("rationale")
        if not isinstance(rationale, str) or not rationale.strip():
            raise ValueError(f"{path}.tolerance.rationale is required")
        return native, {
            "absolute": decimal_text(native), "unit": native_unit,
            "basis": "explicit_tolerance_capped_by_reported_precision", "explicit": True,
            "rationale": rationale,
        }
    except ValueError as exc:
        errors.append(str(exc))
        return default_native, {"absolute": decimal_text(default_native), "unit": native_unit, "explicit": False}


def validate_ledger(ledger: Any, case_id: str) -> list[str]:
    errors: list[str] = []
    if not isinstance(ledger, dict):
        return ["ledger.json root must be an object"]
    if ledger.get("case_id") != case_id:
        errors.append(f"ledger.case_id must equal {case_id!r}")
    for collection in ("measurements", "significance_assertions", "intervals", "sum_checks", "other_findings"):
        if not isinstance(ledger.get(collection, []), list):
            errors.append(f"ledger.{collection} must be an array")
    if errors:
        return errors

    entity_ids: set[str] = set()
    for index, item in enumerate(ledger.get("measurements", [])):
        path = f"measurements[{index}]"
        if not isinstance(item, dict):
            errors.append(f"{path} must be an object")
            continue
        for key in ("id", "metric", "population", "location", "unit"):
            require_string(item, key, path, errors)
        item_id = item.get("id")
        if isinstance(item_id, str):
            if item_id in entity_ids:
                errors.append(f"Duplicate ledger entity id: {item_id}")
            entity_ids.add(item_id)
        try:
            decimal_value(item.get("value"), f"{path}.value")
            unit_info(item.get("unit", ""))
        except ValueError as exc:
            errors.append(str(exc))
        if not valid_decimals(item.get("reported_decimals")):
            errors.append(f"{path}.reported_decimals must be a nonnegative integer")
        if "timepoint" in item and not isinstance(item["timepoint"], str):
            errors.append(f"{path}.timepoint must be a string")
        has_numerator = "numerator" in item
        has_denominator = "denominator" in item
        if has_numerator != has_denominator:
            errors.append(f"{path} numerator and denominator must be supplied together")
        if has_numerator and has_denominator:
            try:
                decimal_value(item.get("numerator"), f"{path}.numerator")
                denominator = decimal_value(item.get("denominator"), f"{path}.denominator")
                if denominator == 0:
                    errors.append(f"{path}.denominator cannot be zero")
                if unit_info(item.get("unit", ""))["family"] != "percent":
                    errors.append(f"{path} numerator/denominator derivation requires percent or proportion unit")
            except ValueError as exc:
                errors.append(str(exc))
        if valid_decimals(item.get("reported_decimals")) and isinstance(item.get("unit"), str):
            try:
                validate_tolerance(item, item["unit"], reporting_tolerance(item["unit"], item["reported_decimals"]), path, errors)
            except ValueError as exc:
                errors.append(str(exc))
        evidence_structure(item.get("evidence"), f"{path}.evidence", errors)

    for index, item in enumerate(ledger.get("significance_assertions", [])):
        path = f"significance_assertions[{index}]"
        if not isinstance(item, dict):
            errors.append(f"{path} must be an object")
            continue
        for key in ("id", "metric"):
            require_string(item, key, path, errors)
        item_id = item.get("id")
        if isinstance(item_id, str):
            if item_id in entity_ids:
                errors.append(f"Duplicate ledger entity id: {item_id}")
            entity_ids.add(item_id)
        try:
            p_value = decimal_value(item.get("p_value"), f"{path}.p_value")
            alpha = decimal_value(item.get("alpha"), f"{path}.alpha")
            if not Decimal(0) <= p_value <= Decimal(1):
                errors.append(f"{path}.p_value must be between 0 and 1")
            if not Decimal(0) < alpha < Decimal(1):
                errors.append(f"{path}.alpha must be strictly between 0 and 1")
        except ValueError as exc:
            errors.append(str(exc))
        if item.get("p_relation", "=") not in {"=", "<", "<=", ">", ">="}:
            errors.append(f"{path}.p_relation is invalid")
        if item.get("claim") not in {"significant", "not_significant", "indeterminate"}:
            errors.append(f"{path}.claim must be significant, not_significant, or indeterminate")
        evidence_structure(item.get("evidence"), f"{path}.evidence", errors)

    for index, item in enumerate(ledger.get("intervals", [])):
        path = f"intervals[{index}]"
        if not isinstance(item, dict):
            errors.append(f"{path} must be an object")
            continue
        for key in ("id", "metric", "unit"):
            require_string(item, key, path, errors)
        item_id = item.get("id")
        if isinstance(item_id, str):
            if item_id in entity_ids:
                errors.append(f"Duplicate ledger entity id: {item_id}")
            entity_ids.add(item_id)
        for key in ("estimate", "lower", "upper"):
            try:
                decimal_value(item.get(key), f"{path}.{key}")
            except ValueError as exc:
                errors.append(str(exc))
        decimals = item.get("reported_decimals")
        if valid_decimals(decimals):
            pass
        elif isinstance(decimals, dict) and all(valid_decimals(decimals.get(key)) for key in ("estimate", "lower", "upper")):
            pass
        else:
            errors.append(f"{path}.reported_decimals must be an integer or estimate/lower/upper object")
        if "confidence_level" in item:
            try:
                level = decimal_value(item["confidence_level"], f"{path}.confidence_level")
                if not Decimal(0) < level < Decimal(1):
                    errors.append(f"{path}.confidence_level must be strictly between 0 and 1")
            except ValueError as exc:
                errors.append(str(exc))
        evidence_structure(item.get("evidence"), f"{path}.evidence", errors)

    for index, item in enumerate(ledger.get("sum_checks", [])):
        path = f"sum_checks[{index}]"
        if not isinstance(item, dict):
            errors.append(f"{path} must be an object")
            continue
        for key in ("id", "metric", "unit"):
            require_string(item, key, path, errors)
        item_id = item.get("id")
        if isinstance(item_id, str):
            if item_id in entity_ids:
                errors.append(f"Duplicate ledger entity id: {item_id}")
            entity_ids.add(item_id)
        total = item.get("total")
        components = item.get("components")
        if not isinstance(total, dict):
            errors.append(f"{path}.total must be an object")
            total = {}
        if not isinstance(components, list) or not components:
            errors.append(f"{path}.components must be a nonempty array")
            components = []
        for role, entries in (("total", [total]), ("components", components)):
            for subindex, entry in enumerate(entries):
                subpath = f"{path}.{role}" if role == "total" else f"{path}.components[{subindex}]"
                if not isinstance(entry, dict):
                    errors.append(f"{subpath} must be an object")
                    continue
                require_string(entry, "id", subpath, errors)
                entry_id = entry.get("id")
                if isinstance(entry_id, str):
                    if entry_id in entity_ids:
                        errors.append(f"Duplicate ledger entity id: {entry_id}")
                    entity_ids.add(entry_id)
                try:
                    decimal_value(entry.get("value"), f"{subpath}.value")
                except ValueError as exc:
                    errors.append(str(exc))
                if not valid_decimals(entry.get("reported_decimals")):
                    errors.append(f"{subpath}.reported_decimals must be a nonnegative integer")
                evidence_structure(entry.get("evidence"), f"{subpath}.evidence", errors)
        if valid_decimals(total.get("reported_decimals")) and isinstance(item.get("unit"), str) and isinstance(components, list):
            try:
                default = reporting_tolerance(item["unit"], total["reported_decimals"])
                default += sum((reporting_tolerance(item["unit"], entry["reported_decimals"]) for entry in components if valid_decimals(entry.get("reported_decimals"))), Decimal(0))
                validate_tolerance(item, item["unit"], default, path, errors)
            except ValueError as exc:
                errors.append(str(exc))

    finding_ids: set[str] = set()
    for index, item in enumerate(ledger.get("other_findings", [])):
        path = f"other_findings[{index}]"
        if not isinstance(item, dict):
            errors.append(f"{path} must be an object")
            continue
        for key in ("id", "title", "description", "suggestion", "dedupe_key"):
            require_string(item, key, path, errors)
        if item.get("issue_type") not in ISSUE_TYPES:
            errors.append(f"{path}.issue_type must distinguish factual_error, insufficient_evidence, normative_issue, or advisory")
        if item.get("id") in finding_ids:
            errors.append(f"Duplicate agent finding id: {item.get('id')}")
        if isinstance(item.get("id"), str):
            finding_ids.add(item["id"])
        if item.get("facet") not in FACETS:
            errors.append(f"{path}.facet is not one of the six facets")
        if item.get("severity") not in SEVERITIES:
            errors.append(f"{path}.severity is invalid")
        evidence = item.get("evidence")
        if not isinstance(evidence, list) or not evidence:
            errors.append(f"{path}.evidence must be a nonempty array")
        else:
            for subindex, entry in enumerate(evidence):
                evidence_structure(entry, f"{path}.evidence[{subindex}]", errors)

    if not isinstance(ledger.get("coverage"), dict):
        errors.append("ledger.coverage must be an object")
    for key in ("uncertainties", "unchecked_items", "change_records", "recommendations"):
        if key in ledger and not isinstance(ledger[key], list):
            errors.append(f"ledger.{key} must be an array")
    for index, record in enumerate(ledger.get("change_records", []) if isinstance(ledger.get("change_records", []), list) else []):
        path = f"change_records[{index}]"
        if not isinstance(record, dict):
            errors.append(f"{path} must be an object")
            continue
        for key in ("record_id", "actor", "action", "details"):
            require_string(record, key, path, errors)
    return errors


def make_check(
    check_id: str,
    facet: str,
    check_type: str,
    passed: bool,
    formula: str,
    inputs: Any,
    tolerance: dict[str, Any],
    rounding: Any,
    evidence: list[dict[str, Any]],
    details: dict[str, Any],
) -> dict[str, Any]:
    return {
        "check_id": check_id,
        "facet": facet,
        "check_type": check_type,
        "status": "pass" if passed else "fail",
        "formula": formula,
        "inputs": inputs,
        "tolerance": tolerance,
        "rounding": rounding,
        "evidence": evidence,
        "details": details,
        "source_ids": sorted({entry.get("source_id", "") for entry in evidence if isinstance(entry, dict)}),
    }


def recompute_measurements(ledger: dict[str, Any], errors: list[str]) -> list[dict[str, Any]]:
    checks: list[dict[str, Any]] = []
    measurements = ledger.get("measurements", [])
    for item in measurements:
        if "numerator" not in item:
            continue
        value = decimal_value(item["value"], "measurement.value")
        numerator = decimal_value(item["numerator"], "measurement.numerator")
        denominator = decimal_value(item["denominator"], "measurement.denominator")
        unit = item["unit"]
        info = unit_info(unit)
        factor = Decimal(100) if info["family"] == "percent" and info["unit"] == "percent" and unit_info(unit)["factor"] == 1 else Decimal(1)
        # Aliased percent units have factor 1; proportion has canonical factor 100 but native factor 1.
        if unit.strip().lower() in {"proportion", "fraction"}:
            factor = Decimal(1)
            formula = "numerator / denominator"
        else:
            factor = Decimal(100)
            formula = "100 * numerator / denominator"
        recomputed = factor * numerator / denominator
        default_tolerance = reporting_tolerance(unit, item["reported_decimals"])
        tolerance_value, tolerance = validate_tolerance(item, unit, default_tolerance, f"measurement[{item['id']}]", errors)
        difference = abs(value - recomputed)
        passed = difference <= tolerance_value
        rounding = {
            "reported_decimals": item["reported_decimals"],
            "half_ulp": decimal_text(default_tolerance),
            "comparison": "unrounded_Decimal",
            "display_rule": "ROUND_HALF_UP",
        }
        details = {
            "measurement_id": item["id"], "location": item["location"],
            "metric": item["metric"], "population": item["population"], "timepoint": item.get("timepoint", ""),
            "reported_value": decimal_text(value), "recomputed_value": decimal_text(recomputed),
            "rounded_recomputed_value": rounded_text(recomputed, item["reported_decimals"]),
            "absolute_error": decimal_text(difference), "unit": unit,
        }
        checks.append(make_check(
            f"derive:{item['id']}", "statistical_reporting", "derived_percentage" if factor == 100 else "derived_proportion",
            passed, formula,
            {"numerator": item["numerator"], "denominator": item["denominator"], "reported": item["value"], "unit": unit},
            tolerance, rounding, [item["evidence"]], details,
        ))

    groups: dict[tuple[str, str, str], list[dict[str, Any]]] = {}
    for item in measurements:
        key = (item["metric"], item["population"], item.get("timepoint", ""))
        groups.setdefault(key, []).append(item)
    for key in sorted(groups):
        group = sorted(groups[key], key=lambda entry: entry["id"])
        for left_index in range(len(group)):
            for right_index in range(left_index + 1, len(group)):
                left = group[left_index]
                right = group[right_index]
                left_info = unit_info(left["unit"])
                right_info = unit_info(right["unit"])
                pair_id = f"cross:{left['id']}:{right['id']}"
                rounding = [
                    {"measurement_id": left["id"], "reported_decimals": left["reported_decimals"], "unit": left["unit"]},
                    {"measurement_id": right["id"], "reported_decimals": right["reported_decimals"], "unit": right["unit"]},
                ]
                inputs = {
                    "metric": key[0], "population": key[1], "timepoint": key[2],
                    "left": {"id": left["id"], "value": left["value"], "unit": left["unit"], "location": left["location"]},
                    "right": {"id": right["id"], "value": right["value"], "unit": right["unit"], "location": right["location"]},
                }
                if left_info["family"] != right_info["family"]:
                    details = {"left_family": left_info["family"], "right_family": right_info["family"], "reason": "incompatible_units"}
                    checks.append(make_check(
                        pair_id, "fact_checking", "cross_measurement_units", False,
                        "No comparison without a valid unit conversion", inputs,
                        {"absolute": "0", "unit": None, "basis": "not_applicable"}, rounding,
                        [left["evidence"], right["evidence"]], details,
                    ))
                    continue
                left_value = decimal_value(left["value"], "left.value") * left_info["factor"]
                right_value = decimal_value(right["value"], "right.value") * right_info["factor"]
                left_default = reporting_tolerance(left["unit"], left["reported_decimals"])
                right_default = reporting_tolerance(right["unit"], right["reported_decimals"])
                left_tolerance_native, left_tolerance_meta = validate_tolerance(left, left["unit"], left_default, f"measurement[{left['id']}]", errors)
                right_tolerance_native, right_tolerance_meta = validate_tolerance(right, right["unit"], right_default, f"measurement[{right['id']}]", errors)
                left_tolerance = left_tolerance_native * left_info["factor"]
                right_tolerance = right_tolerance_native * right_info["factor"]
                tolerance = left_tolerance + right_tolerance
                difference = abs(left_value - right_value)
                passed = difference <= tolerance
                inputs["left"]["canonical_value"] = decimal_text(left_value)
                inputs["right"]["canonical_value"] = decimal_text(right_value)
                details = {
                    "canonical_unit": left_info["unit"], "absolute_difference": decimal_text(difference),
                    "left_location": left["location"], "right_location": right["location"],
                }
                checks.append(make_check(
                    pair_id, "fact_checking", "cross_measurement", passed,
                    "abs(left_canonical - right_canonical) <= left_tolerance + right_tolerance",
                    inputs,
                    {
                        "absolute": decimal_text(tolerance), "unit": left_info["unit"],
                        "basis": "sum_of_converted_effective_rounding_tolerances",
                        "left": left_tolerance_meta, "right": right_tolerance_meta,
                    },
                    rounding, [left["evidence"], right["evidence"]], details,
                ))
    return checks


def expected_significance(p_value: Decimal, alpha: Decimal, relation: str) -> str:
    if relation == "=":
        return "significant" if p_value <= alpha else "not_significant"
    if relation in {"<", "<="}:
        if p_value <= alpha:
            return "significant"
        return "indeterminate"
    if relation in {">", ">="}:
        if p_value >= alpha:
            return "not_significant"
        return "indeterminate"
    raise ValueError(f"Unsupported p relation: {relation}")


def recompute_significance(ledger: dict[str, Any]) -> list[dict[str, Any]]:
    checks = []
    for item in ledger.get("significance_assertions", []):
        p_value = decimal_value(item["p_value"], "p_value")
        alpha = decimal_value(item["alpha"], "alpha")
        relation = item.get("p_relation", "=")
        expected = expected_significance(p_value, alpha, relation)
        passed = expected == item["claim"]
        details = {
            "assertion_id": item["id"], "metric": item["metric"], "asserted_claim": item["claim"],
            "expected_claim": expected, "p_value": decimal_text(p_value), "p_relation": relation,
            "alpha": decimal_text(alpha), "boundary_rule": "exact p <= alpha is significant",
        }
        checks.append(make_check(
            f"significance:{item['id']}", "statistical_reporting", "significance", passed,
            "Compare reported p relation and alpha; exact p <= alpha => significant; bounds must logically determine the claim",
            {"p_value": item["p_value"], "p_relation": relation, "alpha": item["alpha"], "claim": item["claim"]},
            {"absolute": "0", "unit": None, "basis": "exact_decimal_comparison_no_tolerance"},
            {"rule": "none; reported p and alpha are compared as decimal values"},
            [item["evidence"]], details,
        ))
    return checks


def interval_decimals(item: dict[str, Any], key: str) -> int:
    value = item["reported_decimals"]
    return value if isinstance(value, int) else value[key]


def recompute_intervals(ledger: dict[str, Any]) -> list[dict[str, Any]]:
    checks = []
    for item in ledger.get("intervals", []):
        estimate = decimal_value(item["estimate"], "estimate")
        lower = decimal_value(item["lower"], "lower")
        upper = decimal_value(item["upper"], "upper")
        estimate_decimals = interval_decimals(item, "estimate")
        lower_decimals = interval_decimals(item, "lower")
        upper_decimals = interval_decimals(item, "upper")
        estimate_tolerance = half_ulp(estimate_decimals)
        lower_tolerance = half_ulp(lower_decimals)
        upper_tolerance = half_ulp(upper_decimals)
        order_tolerance = lower_tolerance + upper_tolerance
        lower_containment_tolerance = estimate_tolerance + lower_tolerance
        upper_containment_tolerance = estimate_tolerance + upper_tolerance
        order_ok = lower <= upper + order_tolerance
        lower_ok = estimate >= lower - lower_containment_tolerance
        upper_ok = estimate <= upper + upper_containment_tolerance
        violations = []
        if not order_ok:
            violations.append("lower_bound_exceeds_upper_bound_beyond_rounding")
        if not lower_ok:
            violations.append("estimate_below_lower_bound_beyond_rounding")
        if not upper_ok:
            violations.append("estimate_above_upper_bound_beyond_rounding")
        passed = not violations
        details = {
            "interval_id": item["id"], "metric": item["metric"], "unit": item["unit"],
            "bound_order_ok": order_ok, "lower_containment_ok": lower_ok,
            "upper_containment_ok": upper_ok, "estimate_contained": lower_ok and upper_ok,
            "violations": violations,
        }
        checks.append(make_check(
            f"interval:{item['id']}", "statistical_reporting", "interval", passed,
            "lower <= upper + tol_lower + tol_upper AND estimate >= lower - tol_estimate - tol_lower AND estimate <= upper + tol_estimate + tol_upper",
            {"estimate": item["estimate"], "lower": item["lower"], "upper": item["upper"], "unit": item["unit"], "confidence_level": item.get("confidence_level")},
            {
                "unit": item["unit"], "bound_order_absolute": decimal_text(order_tolerance),
                "lower_containment_absolute": decimal_text(lower_containment_tolerance),
                "upper_containment_absolute": decimal_text(upper_containment_tolerance),
                "basis": "sum_of_relevant_reported_precision_half_ulp_budgets",
            },
            {"estimate": estimate_decimals, "lower": lower_decimals, "upper": upper_decimals, "comparison": "unrounded_Decimal"},
            [item["evidence"]], details,
        ))
    return checks


def recompute_sums(ledger: dict[str, Any], errors: list[str]) -> list[dict[str, Any]]:
    checks = []
    for item in ledger.get("sum_checks", []):
        unit = item["unit"]
        total = item["total"]
        components = item["components"]
        total_value = decimal_value(total["value"], "total.value")
        component_values = [decimal_value(entry["value"], "component.value") for entry in components]
        recomputed = sum(component_values, Decimal(0))
        default_tolerance = reporting_tolerance(unit, total["reported_decimals"]) + sum(
            (reporting_tolerance(unit, entry["reported_decimals"]) for entry in components), Decimal(0)
        )
        tolerance_value, tolerance = validate_tolerance(item, unit, default_tolerance, f"sum_check[{item['id']}]", errors)
        difference = abs(total_value - recomputed)
        passed = difference <= tolerance_value
        details = {
            "sum_check_id": item["id"], "metric": item["metric"],
            "reported_total": decimal_text(total_value), "recomputed_total": decimal_text(recomputed),
            "absolute_error": decimal_text(difference), "unit": unit,
        }
        checks.append(make_check(
            f"sum:{item['id']}", "statistical_reporting", "component_total_sum", passed,
            "abs(reported_total - sum(components)) <= effective_reporting_tolerance (exact zero for discrete counts; otherwise accumulated half-ULP)",
            {"total": {"id": total["id"], "value": total["value"]}, "components": [{"id": entry["id"], "value": entry["value"]} for entry in components], "unit": unit},
            tolerance,
            {
                "total_decimals": total["reported_decimals"],
                "component_decimals": {entry["id"]: entry["reported_decimals"] for entry in components},
                "default_accumulated_reporting_tolerance": decimal_text(default_tolerance), "comparison": "unrounded_Decimal",
            },
            [total["evidence"]] + [entry["evidence"] for entry in components], details,
        ))
    return checks


def finding_group_key(check: dict[str, Any]) -> tuple[Any, ...]:
    """Cluster repeated manifestations of one numeric root cause."""
    details = check["details"]
    if check["check_type"] in {"cross_measurement", "cross_measurement_units"}:
        inputs = check["inputs"]
        return ("cross_location", inputs.get("metric"), inputs.get("population"), inputs.get("timepoint"))
    if check["check_type"] in {"derived_percentage", "derived_proportion"}:
        return (
            "derivation", details.get("metric"), details.get("population"), details.get("timepoint"),
            details.get("reported_value"), details.get("recomputed_value"), details.get("unit"),
        )
    return ("single_check", check["check_id"])


def findings_from_checks(checks: list[dict[str, Any]]) -> list[dict[str, Any]]:
    titles = {
        "derived_percentage": "Reported percentage conflicts with numerator and denominator",
        "derived_proportion": "Reported proportion conflicts with numerator and denominator",
        "cross_measurement": "Same-metric values disagree across manuscript locations",
        "cross_measurement_units": "Same-metric values use incompatible units",
        "significance": "Significance wording conflicts with p-value and alpha",
        "interval": "Confidence interval fails ordering or estimate containment",
        "component_total_sum": "Component values do not sum to the reported total",
    }
    suggestions = {
        "derived_percentage": "Recompute the percentage from the stated numerator and denominator and harmonize all affected locations.",
        "derived_proportion": "Recompute the proportion from the stated numerator and denominator and harmonize all affected locations.",
        "cross_measurement": "Reconcile the analysis population, timepoint, and reported values; explain any genuinely different estimands.",
        "cross_measurement_units": "Correct the unit transcription or define a valid conversion before comparing these values.",
        "significance": "Correct the significance wording or the reported p-value/alpha after checking the original analysis output.",
        "interval": "Check the original estimate and interval bounds, then correct ordering or containment consistently.",
        "component_total_sum": "Reconcile the components and total against the source data and report any exclusions explicitly.",
    }
    groups: dict[tuple[Any, ...], list[dict[str, Any]]] = {}
    for check in checks:
        if check["status"] == "fail":
            groups.setdefault(finding_group_key(check), []).append(check)
    findings = []
    for group in groups.values():
        group.sort(key=lambda item: item["check_id"])
        first = group[0]
        check_ids = [item["check_id"] for item in group]
        evidence = []
        seen_evidence = set()
        for check in group:
            for entry in check["evidence"]:
                signature = json.dumps(entry, ensure_ascii=False, sort_keys=True)
                if signature not in seen_evidence:
                    seen_evidence.add(signature)
                    evidence.append(copy.deepcopy(entry))
        description = (
            "Related deterministic checks were consolidated into one root-cause finding: " + ", ".join(check_ids) + ". "
            + json.dumps(first["details"], ensure_ascii=False, sort_keys=True)
        )
        findings.append({
            "id": "NUM-" + re.sub(r"[^A-Za-z0-9_-]+", "-", first["check_id"]),
            "facet": first["facet"],
            "issue_type": "factual_error",
            "severity": "major",
            "confidence": "high",
            "verdict": "confirmed_inconsistency",
            "title": titles.get(first["check_type"], first["check_type"]),
            "description": description,
            "suggestion": suggestions.get(first["check_type"], "Resolve the failed deterministic check against the original analysis and source text."),
            "dedupe_key": "cluster:" + json.dumps(finding_group_key(first), ensure_ascii=False),
            "evidence": evidence,
            "recomputation": {"check_count": len(group), "checks": copy.deepcopy(group)},
        })
    return findings


def all_ledger_evidence(ledger: dict[str, Any]) -> Iterable[dict[str, Any]]:
    for item in ledger.get("measurements", []):
        yield item["evidence"]
    for item in ledger.get("significance_assertions", []):
        yield item["evidence"]
    for item in ledger.get("intervals", []):
        yield item["evidence"]
    for item in ledger.get("sum_checks", []):
        yield item["total"]["evidence"]
        for component in item["components"]:
            yield component["evidence"]
    for finding in ledger.get("other_findings", []):
        yield from finding["evidence"]


def line_offsets(text: str) -> tuple[list[str], list[int]]:
    lines = text.splitlines(keepends=True)
    if not lines:
        lines = [""]
    offsets = []
    offset = 0
    for line in lines:
        offsets.append(offset)
        offset += len(line)
    return lines, offsets


def validate_evidence(
    evidence: dict[str, Any], sources: dict[str, dict[str, Any]], work_dir: Path
) -> tuple[dict[str, Any], str | None, bool]:
    augmented = copy.deepcopy(evidence)
    source_id = evidence["source_id"]
    source = sources.get(source_id)
    if source is None:
        return augmented, f"Unknown evidence source_id: {source_id}", False
    if source.get("extraction_status") != "extracted" or not source.get("text_path"):
        page = evidence["locator"].get("page")
        augmented["verification"] = {
            "status": "unverified", "reason": "source_text_not_registered", "page_supplied": page is not None,
        }
        return augmented, None, True
    text_path = work_dir / source["text_path"]
    try:
        text = text_path.read_text(encoding="utf-8")
    except (OSError, UnicodeError) as exc:
        return augmented, f"Cannot read extracted text for {source_id}: {exc}", False
    locator = evidence["locator"]
    if "line_start" not in locator or "line_end" not in locator:
        return augmented, f"Extracted-text evidence requires line_start and line_end: {source_id}", False
    start = locator["line_start"]
    end = locator["line_end"]
    lines, offsets = line_offsets(text)
    if end < start or start > len(lines) or end > len(lines):
        return augmented, f"Invalid line range {start}-{end} for {source_id} with {len(lines)} lines", False
    quote = evidence["quote"]
    if "column_start" in locator:
        column_start = locator["column_start"]
        column_end = locator["column_end"]
        start_line = lines[start - 1].rstrip("\n")
        end_line = lines[end - 1].rstrip("\n")
        if column_start > len(start_line) or column_end > len(end_line):
            return augmented, f"Column range outside source line for {source_id}", False
        if start == end and column_end < column_start:
            return augmented, f"column_end precedes column_start for {source_id}", False
        absolute_start = offsets[start - 1] + column_start - 1
        absolute_end = offsets[end - 1] + column_end
        actual = text[absolute_start:absolute_end]
        if actual != quote:
            return augmented, f"Quote does not exactly match located substring for {source_id}", False
        method = "exact_line_and_inclusive_columns"
    else:
        segment = "".join(lines[start - 1:end])
        if quote not in segment:
            return augmented, f"Quote not found verbatim in lines {start}-{end} for {source_id}", False
        method = "verbatim_quote_within_line_range"
    augmented["verification"] = {"status": "verified", "method": method, "text_sha256": source.get("text_sha256")}
    return augmented, None, False


def replace_evidence(value: Any, replacements: dict[int, dict[str, Any]]) -> Any:
    if isinstance(value, dict):
        if id(value) in replacements:
            return copy.deepcopy(replacements[id(value)])
        return {key: replace_evidence(item, replacements) for key, item in value.items()}
    if isinstance(value, list):
        return [replace_evidence(item, replacements) for item in value]
    return value


def duplicate_findings(findings: list[dict[str, Any]]) -> list[dict[str, Any]]:
    duplicates = []
    seen_keys: dict[str, str] = {}
    seen_signatures: dict[tuple[Any, ...], str] = {}
    for finding in findings:
        key = finding.get("dedupe_key", "")
        if key in seen_keys:
            duplicates.append({"reason": "duplicate_dedupe_key", "first_id": seen_keys[key], "duplicate_id": finding["id"], "key": key})
        else:
            seen_keys[key] = finding["id"]
        signature = (
            finding.get("facet"),
            re.sub(r"\s+", " ", finding.get("title", "").strip().lower()),
            tuple(sorted(
                (
                    entry.get("source_id"), entry.get("quote"),
                    json.dumps(entry.get("locator", {}), ensure_ascii=False, sort_keys=True),
                )
                for entry in finding.get("evidence", [])
            )),
        )
        if signature in seen_signatures:
            duplicates.append({"reason": "duplicate_facet_title_evidence", "first_id": seen_signatures[signature], "duplicate_id": finding["id"]})
        else:
            seen_signatures[signature] = finding["id"]
    return duplicates


def normalize_descriptions(items: list[Any], prefix: str) -> list[dict[str, Any]]:
    result = []
    for index, item in enumerate(items, 1):
        if isinstance(item, str):
            result.append({"id": f"{prefix}-{index:03d}", "description": item})
        elif isinstance(item, dict):
            record = copy.deepcopy(item)
            record.setdefault("id", f"{prefix}-{index:03d}")
            if "description" not in record:
                record["description"] = json.dumps(item, ensure_ascii=False, sort_keys=True)
            result.append(record)
        else:
            result.append({"id": f"{prefix}-{index:03d}", "description": str(item)})
    return result


def evaluate_coverage(
    ledger_coverage: dict[str, Any], checks: list[dict[str, Any]], findings: list[dict[str, Any]], source_ids: set[str]
) -> tuple[dict[str, Any], list[str]]:
    coverage = copy.deepcopy(ledger_coverage)
    errors = []
    for facet in FACETS:
        entry = coverage.get(facet)
        if not isinstance(entry, dict):
            errors.append(f"Missing coverage entry for {facet}")
            coverage[facet] = {"status": "unchecked", "rationale": "No coverage entry supplied", "source_ids": []}
            entry = coverage[facet]
        status = entry.get("status")
        if status not in {"covered", "partial", "unchecked", "not_applicable"}:
            errors.append(f"Invalid coverage status for {facet}: {status}")
        rationale = entry.get("rationale")
        if not isinstance(rationale, str) or not rationale.strip():
            errors.append(f"Coverage rationale missing for {facet}")
        if status in {"partial", "unchecked"}:
            errors.append(f"Coverage for {facet} is {status}")
        if status in {"covered", "not_applicable"}:
            listed_sources = entry.get("source_ids")
            if not isinstance(listed_sources, list) or not listed_sources:
                errors.append(f"Coverage source_ids missing for {facet}")
            elif any(source not in source_ids for source in listed_sources):
                errors.append(f"Coverage for {facet} names an unknown source")
        facet_checks = [check["check_id"] for check in checks if check["facet"] == facet]
        if status == "covered" and facet in NUMERIC_FACETS and not facet_checks:
            errors.append(f"Numeric facet {facet} is marked covered but has no executed checks")
        entry["checks_executed"] = facet_checks
        entry["finding_ids"] = [finding["id"] for finding in findings if finding["facet"] == facet]
    return coverage, errors


def write_report(path: Path, result: dict[str, Any]) -> None:
    lines = [
        f"# Numeric consistency audit: {result['case_id']}", "",
        f"**Status:** `{result['status']}`  ", f"**QC overall pass:** `{result['qc']['overall_pass']}`", "",
        result.get("executive_summary", ""), "", "## Summary", "",
        f"- Findings: {len(result['findings'])}",
        f"- Numeric checks: {result['numeric_recompute']['check_count']} ({result['numeric_recompute']['passed_count']} pass; {result['numeric_recompute']['failed_count']} fail)",
        f"- Uncertainties: {len(result['uncertainties'])}; unchecked items: {len(result['unchecked_items'])}", "",
        "## QC gates", "",
    ]
    for gate in result["qc"]["gates"]:
        lines.append(f"- {'PASS' if gate['passed'] else 'FAIL'} — **{gate['id']}**: {gate['details']}")
    lines.extend(["", "## Findings", ""])
    if not result["findings"]:
        lines.append("No findings.")
    for finding in result["findings"]:
        lines.extend([
            f"### {finding['id']} — {finding['title']}", "",
            f"- Facet: `{finding['facet']}`; issue type: `{finding.get('issue_type', 'unspecified')}`; severity: `{finding['severity']}`",
            f"- Description: {finding['description']}",
            f"- Suggestion: {finding.get('suggestion', 'No finding-specific suggestion supplied')}",
            f"- Dedupe key: `{finding.get('dedupe_key', '')}`",
        ])
        for evidence in finding.get("evidence", []):
            locator = json.dumps(evidence.get("locator", {}), ensure_ascii=False, sort_keys=True)
            verification = evidence.get("verification", {}).get("status", "unverified")
            lines.append(f"- Evidence ({evidence['source_id']}, {locator}, {verification}): “{evidence['quote']}”")
        if "recomputation" in finding:
            lines.extend(["", "```json", json.dumps(finding["recomputation"], ensure_ascii=False, indent=2), "```"])
        lines.append("")
    lines.extend(["## Six-facet coverage", ""])
    for facet in FACETS:
        entry = result["coverage"].get(facet, {})
        lines.append(f"- **{facet}**: `{entry.get('status')}` — {entry.get('rationale', '')}; checks={len(entry.get('checks_executed', []))}; findings={len(entry.get('finding_ids', []))}")
    lines.extend(["", "## Uncertainties", ""])
    lines.extend([f"- {item['description']}" for item in result["uncertainties"]] or ["- None recorded."])
    lines.extend(["", "## Unchecked items", ""])
    lines.extend([f"- {item['description']}" for item in result["unchecked_items"]] or ["- None recorded."])
    lines.extend(["", "## Sources", ""])
    for source in result["sources"]:
        lines.append(f"- `{source['source_id']}`: {source.get('path')}; sha256=`{source.get('sha256')}`; extraction=`{source.get('extraction_status')}`")
    lines.extend(["", "## Change records", ""])
    for record in result["change_records"]:
        lines.append(f"- `{record.get('record_id')}` {record.get('timestamp')}: {record.get('actor')} / {record.get('action')} — {record.get('details')}")
    lines.append("")
    atomic_write_text(path, "\n".join(lines))


def finalize_outputs(
    args: argparse.Namespace,
    case: dict[str, Any],
    ledger: dict[str, Any],
    sources: list[dict[str, Any]],
    checks: list[dict[str, Any]],
    findings: list[dict[str, Any]],
    coverage: dict[str, Any],
    qc: dict[str, Any],
    status: str,
    uncertainties: list[dict[str, Any]],
    unchecked_items: list[dict[str, Any]],
    change_records: list[dict[str, Any]],
) -> dict[str, Any]:
    result = base_result(case, status)
    contract = result["output_contract"]
    for key in contract:
        if key not in PROTECTED_RESULT_KEYS and key in ledger:
            result[key] = copy.deepcopy(ledger[key])
    result["findings"] = findings
    result["sources"] = sources
    result["uncertainties"] = uncertainties
    result["unchecked_items"] = unchecked_items
    result["coverage"] = coverage
    result["change_records"] = change_records
    result["qc"] = qc
    passed_count = sum(check["status"] == "pass" for check in checks)
    result["numeric_recompute"] = {
        "check_count": len(checks), "passed_count": passed_count,
        "failed_count": len(checks) - passed_count, "checks": checks,
    }
    facet_counts = {facet: sum(finding["facet"] == facet for finding in findings) for facet in FACETS}
    severity_counts = {severity: sum(finding.get("severity") == severity for finding in findings) for severity in sorted(SEVERITIES)}
    result["summary"] = {"finding_count": len(findings), "by_facet": facet_counts, "by_severity": severity_counts}
    result["executive_summary"] = (
        f"{status.upper()}: {len(findings)} finding(s), {len(checks)} deterministic check(s) "
        f"({len(checks) - passed_count} failed), six-facet QC overall_pass={qc['overall_pass']}."
    )
    if isinstance(ledger.get("executive_summary"), str) and ledger["executive_summary"].strip():
        result["executive_summary"] = ledger["executive_summary"]
    result["recommendations"] = copy.deepcopy(ledger.get("recommendations", []))
    if not result["recommendations"] and findings:
        result["recommendations"] = ["Resolve each finding against the source and rerun with --new-attempt after editing the ledger."]
    result["run_log"] = read_log(Path(args.work_dir).resolve())
    write_json(Path(args.output_dir).resolve() / "result.json", result)
    write_json(Path(args.output_dir).resolve() / "qc.json", qc)
    write_report(Path(args.output_dir).resolve() / "report.md", result)
    atomic_write_text(
        Path(args.output_dir).resolve() / "run_log.jsonl",
        "".join(json.dumps(item, ensure_ascii=False, sort_keys=True) + "\n" for item in result["run_log"]),
    )
    return result


def fail(
    args: argparse.Namespace, case: dict[str, Any], message: str,
    sources: list[dict[str, Any]] | None = None, unchecked: list[dict[str, Any]] | None = None,
) -> int:
    work_dir = Path(args.work_dir).resolve()
    append_log(work_dir, "audit_blocked", message=message)
    qc = {
        "overall_pass": False,
        "gates": [{"id": "blocking_validation", "passed": False, "details": message}],
        "hard_errors": [message], "duplicate_findings": [], "unverified_evidence": [],
    }
    ledger: dict[str, Any] = {}
    result = finalize_outputs(args, case, ledger, sources or [], [], [], {}, qc, "blocked", [], unchecked or [], [])
    print(f"BLOCKED: {message}; wrote {Path(args.output_dir).resolve() / 'result.json'}", file=sys.stderr)
    return 2


def freshness_errors(input_dir: Path, work_dir: Path, manifest: dict[str, Any]) -> list[str]:
    errors = []
    for key, relative in (("case_sha256", "case.json"), ("task_sha256", "task.md")):
        path = input_dir / relative
        if not path.is_file() or sha256_file(path) != manifest.get(key):
            errors.append(f"Freshness mismatch for {relative}; rerun prepare_case.py --force")
    for source in manifest.get("sources", []):
        path = Path(source["path"])
        if source.get("sha256") is None or not path.is_file() or sha256_file(path) != source["sha256"]:
            errors.append(f"Freshness mismatch for material {source.get('source_id')}; rerun preparation")
        if source.get("extraction_status") == "extracted":
            text_path = work_dir / source.get("text_path", "")
            if not text_path.is_file() or sha256_file(text_path) != source.get("text_sha256"):
                errors.append(f"Freshness mismatch for extracted text {source.get('source_id')}; rerun preparation")
    return errors


def audit(args: argparse.Namespace) -> int:
    input_dir = Path(args.input_dir).expanduser().resolve()
    work_dir = Path(args.work_dir).expanduser().resolve()
    output_dir = Path(args.output_dir).expanduser().resolve()
    work_dir.mkdir(parents=True, exist_ok=True)
    output_dir.mkdir(parents=True, exist_ok=True)
    args.input_dir = str(input_dir)
    args.work_dir = str(work_dir)
    args.output_dir = str(output_dir)
    append_log(work_dir, "audit_started", resume=args.resume, new_attempt=args.new_attempt)

    case: dict[str, Any] = {}
    manifest: dict[str, Any] = {}
    try:
        case = read_json(input_dir / "case.json")
        if not isinstance(case, dict) or not isinstance(case.get("case_id"), str):
            raise ValueError("case.json must contain a case_id string")
        manifest = read_json(work_dir / "materials_manifest.json")
        checkpoint = read_json(work_dir / "checkpoint.json")
    except (OSError, UnicodeError, json.JSONDecodeError, ValueError) as exc:
        return fail(args, case, f"Cannot load prepared case/manifest/checkpoint: {exc}", manifest.get("sources", []))
    sources = manifest.get("sources", [])
    if not isinstance(sources, list):
        return fail(args, case, "materials_manifest.sources must be an array")

    fresh_errors = freshness_errors(input_dir, work_dir, manifest)
    if fresh_errors:
        return fail(args, case, "; ".join(fresh_errors), sources)
    if checkpoint.get("case_id") != case["case_id"]:
        return fail(args, case, "Checkpoint case_id does not match case.json", sources)

    ledger_path = Path(args.ledger).expanduser().resolve() if args.ledger else work_dir / "ledger.json"
    if not ledger_path.is_file():
        unchecked = [{"id": "UNCHECKED-LEDGER", "description": f"Agent ledger is missing: {ledger_path}"}]
        return fail(args, case, f"Missing agent ledger: {ledger_path}", sources, unchecked)
    try:
        ledger = read_json(ledger_path)
    except (OSError, UnicodeError, json.JSONDecodeError) as exc:
        return fail(args, case, f"Cannot parse agent ledger: {exc}", sources)
    ledger_hash = sha256_file(ledger_path)
    fingerprints = checkpoint.get("fingerprints", {})
    prior_ledger_hash = fingerprints.get("ledger_sha256")
    stage = checkpoint.get("stage")
    if args.resume:
        if prior_ledger_hash is not None and prior_ledger_hash != ledger_hash:
            return fail(args, case, "Ledger changed during --resume; use --new-attempt deliberately", sources)
        expected_materials = fingerprints.get("materials_sha256", {})
        current_materials = {item["source_id"]: item.get("sha256") for item in sources}
        if expected_materials != current_materials:
            return fail(args, case, "Material fingerprints changed during --resume", sources)
    elif not args.new_attempt and stage != "prepared":
        return fail(args, case, f"Checkpoint stage is {stage}; use --resume for unchanged inputs or --new-attempt after ledger edits", sources)

    attempt = int(checkpoint.get("attempt", 1)) + (1 if args.new_attempt else 0)
    checkpoint.update({
        "stage": "in_progress", "status": "in_progress", "attempt": attempt, "updated_at": utc_now(),
    })
    checkpoint.setdefault("completed_stages", ["prepare"])
    checkpoint["fingerprints"] = {
        "case_sha256": manifest["case_sha256"], "task_sha256": manifest["task_sha256"],
        "materials_sha256": {item["source_id"]: item.get("sha256") for item in sources},
        "ledger_sha256": ledger_hash,
    }
    write_json(work_dir / "checkpoint.json", checkpoint)
    append_log(work_dir, "ledger_loaded", ledger_path=str(ledger_path), ledger_sha256=ledger_hash, attempt=attempt)

    schema_errors = validate_ledger(ledger, case["case_id"])
    if schema_errors:
        checkpoint.update({"stage": "blocked", "status": "blocked", "updated_at": utc_now()})
        write_json(work_dir / "checkpoint.json", checkpoint)
        return fail(args, case, "Ledger schema validation failed: " + " | ".join(schema_errors), sources)

    checks: list[dict[str, Any]] = []
    arithmetic_errors: list[str] = []
    checks.extend(recompute_measurements(ledger, arithmetic_errors))
    checks.extend(recompute_significance(ledger))
    checks.extend(recompute_intervals(ledger))
    checks.extend(recompute_sums(ledger, arithmetic_errors))
    checks.sort(key=lambda check: check["check_id"])
    if arithmetic_errors:
        checkpoint.update({"stage": "blocked", "status": "blocked", "updated_at": utc_now()})
        write_json(work_dir / "checkpoint.json", checkpoint)
        return fail(args, case, "Numeric validation failed: " + " | ".join(sorted(set(arithmetic_errors))), sources)
    append_log(work_dir, "recompute_completed", check_count=len(checks), failed_count=sum(check["status"] == "fail" for check in checks))

    source_map = {source["source_id"]: source for source in sources}
    replacements: dict[int, dict[str, Any]] = {}
    evidence_errors: list[str] = []
    unverified: list[dict[str, Any]] = []
    for evidence in all_ledger_evidence(ledger):
        augmented, error, was_unverified = validate_evidence(evidence, source_map, work_dir)
        replacements[id(evidence)] = augmented
        if error:
            evidence_errors.append(error)
        if was_unverified:
            unverified.append({
                "source_id": evidence["source_id"], "quote": evidence["quote"],
                "locator": copy.deepcopy(evidence["locator"]), "reason": "source_text_not_registered",
            })
    checks = replace_evidence(checks, replacements)
    agent_findings = replace_evidence(ledger.get("other_findings", []), replacements)
    numeric_findings = findings_from_checks(checks)
    findings = sorted(numeric_findings + agent_findings, key=lambda finding: finding["id"])
    finding_ids = [finding["id"] for finding in findings]
    if len(finding_ids) != len(set(finding_ids)):
        evidence_errors.append("Duplicate finding IDs across numeric and agent findings")

    duplicates = duplicate_findings(findings)
    coverage, coverage_errors = evaluate_coverage(ledger["coverage"], checks, findings, set(source_map))
    unchecked_items = normalize_descriptions(ledger.get("unchecked_items", []), "UNCHECKED")
    for source in sources:
        if source.get("extraction_status") != "extracted":
            unchecked_items.append({
                "id": f"UNCHECKED-{source['source_id']}-EXTRACTION",
                "description": f"Source {source['source_id']} has extraction status {source.get('extraction_status')}.",
                "source_id": source["source_id"],
            })
    for item in unverified:
        unchecked_items.append({
            "id": f"UNCHECKED-EVIDENCE-{len(unchecked_items) + 1:03d}",
            "description": f"Unverified {item['source_id']} quote at {json.dumps(item['locator'], sort_keys=True)}",
        })
    for error in coverage_errors:
        unchecked_items.append({"id": f"UNCHECKED-COVERAGE-{len(unchecked_items) + 1:03d}", "description": error})
    if duplicates:
        unchecked_items.append({"id": "UNCHECKED-DUPLICATES", "description": "Duplicate findings must be resolved before completion."})

    traceable = all(
        all(key in check for key in ("formula", "inputs", "tolerance", "rounding")) for check in checks
    ) and all("recomputation" in finding for finding in numeric_findings)
    contract = case.get("output_contract", {})
    standard_fields = {"case_id", "status", "findings", "sources", "uncertainties", "unchecked_items", "coverage", "change_records", "run_log", "qc"}
    generated_fields = standard_fields | {"schema_version", "output_contract", "numeric_recompute", "executive_summary", "recommendations", "summary"}
    contract_keys = set(contract) if isinstance(contract, dict) else set()
    contract_required_errors = []
    if isinstance(contract, dict):
        for key, specification in contract.items():
            if key in generated_fields or not isinstance(specification, dict) or specification.get("required") is not True:
                continue
            value = ledger.get(key)
            if key not in ledger:
                contract_required_errors.append(f"Required custom output_contract field is absent: {key}")
            elif specification.get("type") != "array" and (value is None or value == "" or value == {}):
                contract_required_errors.append(f"Required custom output_contract scalar/object field is empty: {key}")
    else:
        contract_required_errors.append("case.output_contract must be an object")
    contract_complete = not contract_required_errors
    materials_ready = all(source.get("extraction_status") == "extracted" for source in sources) and bool(sources)
    gates = [
        {"id": "ledger_schema", "passed": True, "details": "Ledger and finding schemas validated"},
        {"id": "input_freshness", "passed": True, "details": "Case, task, and material hashes match the manifest"},
        {"id": "quote_locators", "passed": not evidence_errors, "details": evidence_errors or "All extracted-text quotes and locators match"},
        {"id": "evidence_fully_verified", "passed": not unverified, "details": f"{len(unverified)} unverified evidence occurrence(s)"},
        {"id": "six_facet_coverage", "passed": not coverage_errors, "details": coverage_errors or "All six facets covered or explicitly not applicable"},
        {"id": "no_duplicate_findings", "passed": not duplicates, "details": f"{len(duplicates)} duplicate finding(s) detected"},
        {"id": "recomputation_traceability", "passed": traceable and bool(checks), "details": "Every numeric check carries formula, inputs, tolerance, and rounding"},
        {"id": "materials_ready", "passed": materials_ready, "details": "All discovered materials have checkable UTF-8 text"},
        {"id": "honest_completion", "passed": not ledger.get("unchecked_items", []), "details": "Agent ledger declares no unchecked items" if not ledger.get("unchecked_items") else "Agent ledger declares unchecked items"},
        {"id": "output_contract", "passed": contract_complete, "details": contract_required_errors or f"{len(contract_keys)} original contract field(s) retained or filled; required custom fields satisfy presence/type-aware nonempty gates"},
    ]
    hard_errors = evidence_errors
    if hard_errors:
        status = "blocked"
    elif all(gate["passed"] for gate in gates):
        status = "complete"
    else:
        status = "partial"
    qc = {
        "overall_pass": all(gate["passed"] for gate in gates) and not hard_errors,
        "gates": gates, "hard_errors": hard_errors,
        "duplicate_findings": duplicates, "unverified_evidence": unverified,
        "required_facets": FACETS,
    }
    uncertainties = normalize_descriptions(ledger.get("uncertainties", []), "UNCERTAINTY")
    change_records = copy.deepcopy(ledger.get("change_records", []))
    previous_result_path = output_dir / "result.json"
    if previous_result_path.is_file():
        try:
            previous_result = read_json(previous_result_path)
            for record in previous_result.get("change_records", []):
                if record.get("actor") == "recompute_audit.py" and record.get("record_id") not in {item.get("record_id") for item in change_records}:
                    change_records.append(record)
        except (OSError, UnicodeError, json.JSONDecodeError, AttributeError):
            # The current validated ledger remains authoritative if an old result is unreadable.
            pass
    script_record = {
        "record_id": f"CR-RECOMPUTE-{attempt:03d}-{ledger_hash[:12]}",
        "timestamp": utc_now(), "actor": "recompute_audit.py", "action": "recomputed_validated_and_quality_gated",
        "details": f"{len(checks)} checks; {len(findings)} findings; status={status}",
        "input_fingerprints": checkpoint["fingerprints"],
    }
    for index, record in enumerate(change_records):
        if record.get("record_id") == script_record["record_id"]:
            change_records[index] = script_record
            break
    else:
        change_records.append(script_record)
    checkpoint.update({
        "stage": "completed", "status": status, "updated_at": utc_now(),
        "completed_stages": ["prepare", "ledger_validation", "recompute", "evidence_validation", "qc", "output"],
        "result_sha256": None,
    })
    write_json(work_dir / "checkpoint.json", checkpoint)
    append_log(work_dir, "qc_completed", status=status, overall_pass=qc["overall_pass"], finding_count=len(findings), duplicate_count=len(duplicates), unverified_count=len(unverified))
    append_log(work_dir, "audit_completed", status=status, attempt=attempt)
    result = finalize_outputs(args, case, ledger, sources, checks, findings, coverage, qc, status, uncertainties, unchecked_items, change_records)
    result_path = output_dir / "result.json"
    checkpoint["result_sha256"] = sha256_file(result_path)
    write_json(work_dir / "checkpoint.json", checkpoint)
    print(f"{status.upper()}: wrote {result_path}; findings={len(findings)}; checks={len(checks)}; qc={qc['overall_pass']}")
    return 0 if status == "complete" else (1 if status == "partial" else 2)


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input-dir", default="/input", help="Original case/material directory")
    parser.add_argument("--work-dir", default="/app/work", help="Prepared manifest, checkpoint, ledger, and log directory")
    parser.add_argument("--output-dir", default="/app/output", help="Result/report/QC output directory")
    parser.add_argument("--ledger", help="Agent ledger path; default WORK_DIR/ledger.json")
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--resume", action="store_true", help="Resume/replay only with unchanged case, materials, and prior ledger")
    mode.add_argument("--new-attempt", action="store_true", help="Explicitly accept an edited ledger as a new attempt")
    return parser


def main() -> int:
    args = build_parser().parse_args()
    try:
        return audit(args)
    except Exception as exc:  # Always leave an honest machine-readable failure.
        message = f"Audit failed unexpectedly: {type(exc).__name__}: {exc}"
        try:
            case_path = Path(args.input_dir).expanduser().resolve() / "case.json"
            case = read_json(case_path) if case_path.is_file() else {}
            if not isinstance(case, dict):
                case = {}
            return fail(args, case, message)
        except Exception as nested:
            print(message, file=sys.stderr)
            print(f"Additionally could not write blocked result: {nested}", file=sys.stderr)
            return 2


if __name__ == "__main__":
    sys.dont_write_bytecode = True
    raise SystemExit(main())
