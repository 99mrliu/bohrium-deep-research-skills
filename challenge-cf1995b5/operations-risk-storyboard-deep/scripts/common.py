#!/usr/bin/env python3
"""Shared stdlib helpers for operations-risk-storyboard."""
from __future__ import annotations

import copy
import decimal
import hashlib
import json
import os
import re
import shutil
import subprocess
from datetime import datetime, timezone
from fractions import Fraction
from pathlib import Path
from typing import Any, Iterable

ZERO = decimal.Decimal("0")
TEXT_SUFFIXES = {".txt", ".md", ".csv", ".tsv", ".json", ".yaml", ".yml", ".xml", ".html", ".htm"}


def dec(value: Any, field: str = "value", *, minimum: decimal.Decimal | None = None) -> decimal.Decimal:
    """Parse a JSON number/string exactly; reject bool, NaN and infinity."""
    if isinstance(value, bool) or value is None:
        raise ValueError(f"{field}: expected a decimal number, got {value!r}")
    try:
        result = decimal.Decimal(str(value))
    except (decimal.InvalidOperation, ValueError) as exc:
        raise ValueError(f"{field}: invalid decimal {value!r}") from exc
    if not result.is_finite():
        raise ValueError(f"{field}: number must be finite")
    if minimum is not None and result < minimum:
        raise ValueError(f"{field}: must be >= {minimum}")
    return result


def dstr(value: decimal.Decimal | int | str) -> str:
    value = dec(value)
    text = format(value, "f")
    if "." in text:
        text = text.rstrip("0").rstrip(".")
    return text or "0"


def fraction_to_decimal(value: Fraction) -> decimal.Decimal:
    """Convert a rational with a finite base-10 denominator without context rounding."""
    numerator, denominator = value.numerator, value.denominator
    twos = fives = 0
    while denominator % 2 == 0:
        denominator //= 2
        twos += 1
    while denominator % 5 == 0:
        denominator //= 5
        fives += 1
    if denominator != 1:
        raise ValueError("Rational value has no finite decimal representation")
    scale = max(twos, fives)
    numerator *= (2 ** (scale - twos)) * (5 ** (scale - fives))
    sign = 1 if numerator < 0 else 0
    digits = tuple(int(char) for char in str(abs(numerator)))
    return decimal.Decimal((sign, digits or (0,), -scale))


def exact_product(left: decimal.Decimal, right: decimal.Decimal) -> decimal.Decimal:
    return fraction_to_decimal(Fraction(left) * Fraction(right))


def exact_sum(values: Iterable[decimal.Decimal]) -> decimal.Decimal:
    return fraction_to_decimal(sum((Fraction(value) for value in values), Fraction(0)))


def exact_ratio(value: decimal.Decimal, minimum: decimal.Decimal, step: decimal.Decimal) -> Fraction:
    return (Fraction(value) - Fraction(minimum)) / Fraction(step)


def resource_limits(case: dict[str, Any]) -> dict[str, Any]:
    """Canonical resource caps take precedence; top-level planning aliases remain supported."""
    planning = case.get("planning") if isinstance(case.get("planning"), dict) else {}
    contract = case.get("resource_contract") if isinstance(case.get("resource_contract"), dict) else {}
    return {
        "deadline_days": contract.get("deadline_days", planning.get("deadline_days", case.get("deadline_days"))),
        "budget_cap": contract.get("budget_cap", planning.get("budget_cap", case.get("budget_cap"))),
        "currency": contract.get("currency", planning.get("currency", case.get("currency"))),
        "source": "resource_contract" if any(k in contract for k in ("deadline_days", "budget_cap")) else "planning_aliases",
    }


def money(value: decimal.Decimal | int | str) -> str:
    return format(dec(value), ".2f")


def jsonable(value: Any) -> Any:
    if isinstance(value, decimal.Decimal):
        return dstr(value)
    if isinstance(value, Path):
        return str(value)
    if isinstance(value, dict):
        return {str(k): jsonable(v) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [jsonable(v) for v in value]
    return value


def write_json(path: Path, value: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(jsonable(value), ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def read_json(path: Path) -> Any:
    return json.loads(path.read_text(encoding="utf-8"), parse_float=decimal.Decimal)


def required_fields(case: dict[str, Any]) -> list[str]:
    contract = case.get("output_contract", {})
    fields: Any = contract.get("required_fields", []) if isinstance(contract, dict) else []
    if isinstance(fields, dict):
        fields = list(fields)
    if not isinstance(fields, list):
        return []
    return [str(item) for item in fields if isinstance(item, (str, int))]


def case_identifier(case: dict[str, Any]) -> str:
    for key in ("case_id", "id", "caseId"):
        value = case.get(key)
        if value is not None and str(value).strip():
            return str(value)
    return "unknown_case"


def _walk_dicts(value: Any, path: str = "$") -> Iterable[tuple[str, dict[str, Any]]]:
    if isinstance(value, dict):
        yield path, value
        for key, child in value.items():
            yield from _walk_dicts(child, f"{path}.{key}")
    elif isinstance(value, list):
        for index, child in enumerate(value):
            yield from _walk_dicts(child, f"{path}[{index}]")


def find_candidates(case: dict[str, Any]) -> list[tuple[str, dict[str, Any]]]:
    """Find the canonical three-plan list, while tolerating common wrappers."""
    preferred = ("candidate_plans", "candidates", "plans")
    for key in preferred:
        value = case.get(key)
        if isinstance(value, list) and all(isinstance(item, dict) for item in value):
            return [(f"$.{key}[{i}]", item) for i, item in enumerate(value)]
    for path, obj in _walk_dicts(case):
        for key in preferred:
            value = obj.get(key)
            if isinstance(value, list) and len(value) == 3 and all(isinstance(item, dict) for item in value):
                return [(f"{path}.{key}[{i}]", item) for i, item in enumerate(value)]
    return []


def candidate_items(candidate: dict[str, Any]) -> list[tuple[str, Any]]:
    for key in ("cost_items", "items", "materials", "line_items"):
        value = candidate.get(key)
        if isinstance(value, list):
            return [(f"$.{key}[{i}]", item) for i, item in enumerate(value)]
    return []


def candidate_parameters(candidate: dict[str, Any]) -> dict[str, Any]:
    result: dict[str, Any] = {}
    params = candidate.get("parameters")
    if isinstance(params, dict):
        result.update(params)
    steps = candidate.get("steps")
    if isinstance(steps, list):
        for step in steps:
            if isinstance(step, dict) and isinstance(step.get("parameters"), dict):
                result.update(step["parameters"])
    return result


def parameter_domains(case: dict[str, Any]) -> dict[str, dict[str, Any]]:
    raw = case.get("parameter_domains", case.get("parameter_contract", {}))
    result: dict[str, dict[str, Any]] = {}
    if isinstance(raw, dict):
        for name, spec in raw.items():
            if isinstance(spec, dict):
                result[str(name)] = spec
    elif isinstance(raw, list):
        for spec in raw:
            if isinstance(spec, dict):
                name = spec.get("parameter", spec.get("name", spec.get("id")))
                if name is not None:
                    result[str(name)] = spec
    return result


def _check(checks: list[dict[str, Any]], check_id: str, passed: bool | None,
           expected: Any, observed: Any, message: str, source_ref: str | None = None) -> None:
    checks.append({
        "check_id": check_id,
        "status": "unknown" if passed is None else ("pass" if passed else "fail"),
        "expected": expected,
        "observed": observed,
        "message": message,
        "source_ref": source_ref,
    })


def audit_candidates(case: dict[str, Any]) -> dict[str, Any]:
    """Audit canonical domains and exact arithmetic without inventing replacements."""
    candidates = find_candidates(case)
    domains = parameter_domains(case)
    limits = resource_limits(case)
    case_deadline = limits["deadline_days"]
    case_budget = limits["budget_cap"]
    assessments: list[dict[str, Any]] = []
    for source_ref, candidate in candidates:
        cid = str(candidate.get("version", candidate.get("plan_id", candidate.get("candidate_id", candidate.get("id", "unknown_plan")))))
        checks: list[dict[str, Any]] = []
        params = candidate_parameters(candidate)
        for name, domain in sorted(domains.items()):
            if name not in params:
                _check(checks, f"domain:{name}:presence", None, "candidate value", None,
                       "Domain exists but this candidate does not state the parameter.")
                continue
            raw = params[name]
            unit = domain.get("unit")
            allowed = domain.get("values") if domain.get("type") == "enum" else domain.get("allowed_values", domain.get("enum"))
            if isinstance(allowed, list):
                _check(checks, f"domain:{name}:enum", raw in allowed, allowed, raw,
                       "Candidate value must belong to the canonical values/allowed_values enum." + (f" Unit: {unit}." if unit else ""),
                       "$.parameter_domains")
                continue
            try:
                value = dec(raw, f"{cid}.{name}")
                lower = domain.get("min", domain.get("minimum"))
                upper = domain.get("max", domain.get("maximum"))
                low = dec(lower, f"domain.{name}.min") if lower is not None else None
                high = dec(upper, f"domain.{name}.max") if upper is not None else None
                if low is not None:
                    _check(checks, f"domain:{name}:min", value >= low, f">= {dstr(low)}", dstr(value),
                           "Inclusive lower-bound check.", "$.parameter_domains")
                if high is not None:
                    _check(checks, f"domain:{name}:max", value <= high, f"<= {dstr(high)}", dstr(value),
                           "Inclusive upper-bound check.", "$.parameter_domains")
                if domain.get("step") is not None:
                    step = dec(domain["step"], f"domain.{name}.step")
                    if step <= 0:
                        raise ValueError(f"domain.{name}.step must be > 0")
                    origin = low if low is not None else ZERO
                    ratio = exact_ratio(value, origin, step)
                    _check(checks, f"domain:{name}:step", ratio.denominator == 1,
                           f"(value - {dstr(origin)}) / {dstr(step)} is an integer", dstr(value),
                           "Exact rational grid check; Decimal context precision cannot hide an off-grid value.",
                           "$.parameter_domains")
            except ValueError as exc:
                _check(checks, f"domain:{name}:numeric", False, "valid finite domain and decimal value", raw,
                       str(exc), "$.parameter_domains")
        computed_subtotals: list[decimal.Decimal] = []
        raw_cost_value = next((candidate.get(key) for key in ("cost_items", "items", "materials", "line_items") if key in candidate), None)
        cost_complete = isinstance(raw_cost_value, list)
        if raw_cost_value is not None and not isinstance(raw_cost_value, list):
            _check(checks, "cost:items", False, "cost_items array", raw_cost_value,
                   "Malformed cost items cannot be silently discarded.")
        for index, (item_path, item) in enumerate(candidate_items(candidate)):
            prefix = f"cost:{index}"
            if not isinstance(item, dict):
                cost_complete = False
                _check(checks, f"{prefix}:object", False, "cost item object", item,
                       "Non-object cost items are explicit failures, not ignored entries.", item_path)
                continue
            try:
                unit_price = dec(item.get("unit_price"), f"{cid}.{prefix}.unit_price", minimum=ZERO)
                quantity = dec(item.get("quantity"), f"{cid}.{prefix}.quantity", minimum=ZERO)
                subtotal = dec(item.get("subtotal"), f"{cid}.{prefix}.subtotal", minimum=ZERO)
                computed = exact_product(unit_price, quantity)
                computed_subtotals.append(computed)
                _check(checks, f"{prefix}:multiplication", True,
                       f"{dstr(unit_price)} * {dstr(quantity)}", dstr(computed),
                       "Exact rational/Decimal multiplication; context precision is not used.", item_path)
                _check(checks, f"{prefix}:subtotal", subtotal == computed, dstr(computed), dstr(subtotal),
                       "Declared subtotal is required and must exactly equal unit_price * quantity.", item_path)
            except ValueError as exc:
                cost_complete = False
                _check(checks, f"{prefix}:arithmetic", False, "unit_price, quantity and subtotal as valid nonnegative Decimals", None, str(exc), item_path)
        if cost_complete and computed_subtotals:
            expected_total = exact_sum(computed_subtotals)
            if "total_cost" in candidate:
                try:
                    total = dec(candidate["total_cost"], f"{cid}.total_cost")
                    _check(checks, "cost:total", total == expected_total, dstr(expected_total), dstr(total),
                           "Total must equal the exact sum of unit_price * quantity line values.")
                except ValueError as exc:
                    _check(checks, "cost:total", False, dstr(expected_total), candidate.get("total_cost"), str(exc))
            else:
                _check(checks, "cost:total", False, dstr(expected_total), None, "Candidate total_cost is required.")
            if case_budget is not None:
                try:
                    budget = dec(case_budget, "resource_contract.budget_cap", minimum=ZERO)
                    _check(checks, "cost:budget", expected_total <= budget, f"exact total <= {dstr(budget)}", dstr(expected_total),
                           "Exact recomputed candidate cost must not exceed resource_contract.budget_cap.",
                           "$.resource_contract.budget_cap")
                except ValueError as exc:
                    _check(checks, "cost:budget", False, "valid resource_contract.budget_cap", case_budget, str(exc))
        elif "total_cost" in candidate:
            _check(checks, "cost:total", None, "complete valid line items for independent recomputation", candidate.get("total_cost"),
                   "Total cannot be certified while cost items are missing or malformed.")
        est = candidate.get("est_days")
        deadline = candidate.get("deadline_days", case_deadline)
        if est is None or deadline is None:
            _check(checks, "calendar:est_days", None, "est_days and deadline_days", {"est_days": est, "deadline_days": deadline},
                   "Calendar-day feasibility is unknown. est_days is never converted into task minutes.")
        else:
            try:
                est_d = dec(est, f"{cid}.est_days", minimum=ZERO)
                deadline_d = dec(deadline, f"{cid}.deadline_days", minimum=ZERO)
                _check(checks, "calendar:est_days", est_d <= deadline_d, f"est_days <= {dstr(deadline_d)}", dstr(est_d),
                       "Calendar-day comparison only; task scheduling uses explicit duration_minutes.")
            except ValueError as exc:
                _check(checks, "calendar:est_days", False, "valid nonnegative Decimal days", None, str(exc))
        failures = [c for c in checks if c["status"] == "fail"]
        unknowns = [c for c in checks if c["status"] == "unknown"]
        assessments.append({
            "plan_id": cid,
            "version": cid,
            "source_ref": source_ref,
            "audit_status": "fail" if failures else ("partial" if unknowns or not checks else "pass"),
            "failed_check_count": len(failures),
            "unknown_check_count": len(unknowns),
            "checks": checks,
            "note": "Audit only; no candidate value has been repaired or selected automatically.",
        })
    expected = len(candidates) == 3
    return {
        "status": "complete" if expected else "partial",
        "expected_canonical_plan_count": 3,
        "audited_plan_count": len(candidates),
        "plans": assessments,
        "limitations": [] if expected else ["The canonical three candidate plans were not all found; missing candidates were not invented."],
        "arithmetic": "Exact rational arithmetic converted back to finite Decimals; displayed currency is separately rounded only for presentation.",
        "resource_limits": jsonable(limits),
    }


def extract_resource_contract(case: dict[str, Any]) -> list[dict[str, Any]]:
    """Read canonical equipment/reagents plus the generic resources compatibility array."""
    contract = case.get("resource_contract")
    if not isinstance(contract, dict):
        return []
    resources: list[dict[str, Any]] = []
    for section, default_kind in (("equipment", "equipment"), ("reagents", "reagent"), ("resources", "unknown")):
        raw = contract.get(section, [])
        if isinstance(raw, dict):
            raw = [dict(value, id=key) if isinstance(value, dict) else {"id": key, "name": value}
                   for key, value in raw.items()]
        if not isinstance(raw, list):
            continue
        for index, item in enumerate(raw):
            if not isinstance(item, dict):
                continue
            rid = item.get("id", item.get("resource_id"))
            if rid is None:
                continue
            resources.append({
                "id": str(rid),
                "kind": item.get("kind", item.get("type", default_kind)),
                "name": item.get("name", str(rid)),
                "model": item.get("model"),
                "spec": item.get("spec"),
                "unit": item.get("unit"),
                "unit_price": item.get("unit_price"),
                "pack_size": item.get("pack_size"),
                "stock_quantity": item.get("stock_quantity", item.get("available_quantity")),
                "reorder_point": item.get("reorder_point"),
                "lead_time_minutes": item.get("lead_time_minutes"),
                "confirmation_status": item.get("confirmation_status"),
                "availability_windows": item.get("availability_windows", item.get("availability", [])),
                "booking_slots": item.get("booking_slots", []),
                "substitute_ids": item.get("substitute_ids", []),
                "criticality": item.get("criticality"),
                "qualification_required": item.get("qualification_required"),
                "provenance": {
                    "origin": "resource_contract",
                    "source_ref": f"$.resource_contract.{section}[{index}]",
                    "label": "contract_supplied_planning_data_not_a_real_reservation",
                },
            })
    return resources


def material_sources(material_args: list[str] | None, work: Path) -> tuple[list[dict[str, Any]], list[str]]:
    """Read actual material bytes and extract text, with explicit PDF limitations."""
    if material_args:
        roots = [Path(p) for p in material_args]
    elif Path("/input/materials").exists():
        roots = [Path("/input/materials")]
    else:
        roots = [Path("/input")]
    files: list[Path] = []
    for root in roots:
        if root.is_file():
            files.append(root)
        elif root.is_dir():
            files.extend(p for p in sorted(root.rglob("*")) if p.is_file() and not p.is_symlink())
    # Preserve order while deduplicating paths.
    unique: list[Path] = []
    seen: set[str] = set()
    for path in files:
        key = str(path.resolve())
        if key not in seen:
            seen.add(key)
            unique.append(path)
    extracts_dir = work / "material_text"
    extracts_dir.mkdir(parents=True, exist_ok=True)
    records: list[dict[str, Any]] = []
    limitations: list[str] = []
    pdftotext = shutil.which("pdftotext")
    for index, path in enumerate(unique):
        record: dict[str, Any] = {"path": str(path), "status": "pending", "kind": path.suffix.lower().lstrip(".") or "unknown"}
        try:
            data = path.read_bytes()
            record["sha256"] = hashlib.sha256(data).hexdigest()
            record["bytes"] = len(data)
            suffix = path.suffix.lower()
            extracted: Path | None = None
            if suffix == ".pdf" or data.startswith(b"%PDF"):
                record["kind"] = "pdf"
                if pdftotext:
                    extracted = extracts_dir / f"material_{index:03d}.txt"
                    proc = subprocess.run([pdftotext, "-layout", str(path), str(extracted)], capture_output=True,
                                          text=True, timeout=60, check=False)
                    if proc.returncode == 0:
                        record["status"] = "text_extracted"
                        record["extractor"] = "pdftotext -layout"
                        record["text_extract"] = str(extracted)
                    else:
                        record["status"] = "extraction_failed"
                        record["error"] = (proc.stderr or "pdftotext failed")[:1000]
                        limitations.append(f"PDF text extraction failed for {path}; its contents were not inferred.")
                else:
                    record["status"] = "not_extracted"
                    limitations.append(f"pdftotext is unavailable; PDF {path} was hashed but not text-read.")
            elif suffix in TEXT_SUFFIXES:
                text = data.decode("utf-8", errors="replace")
                extracted = extracts_dir / f"material_{index:03d}.txt"
                extracted.write_text(text[:500000], encoding="utf-8")
                record["status"] = "text_read"
                record["text_extract"] = str(extracted)
                record["truncated"] = len(text) > 500000
            else:
                record["status"] = "unsupported_text_extraction"
                limitations.append(f"Material {path} has unsupported text format {suffix or 'unknown'}; bytes hashed only.")
            if extracted and extracted.exists():
                record["text_preview"] = extracted.read_text(encoding="utf-8", errors="replace")[:1200]
        except (OSError, subprocess.SubprocessError) as exc:
            record["status"] = "read_failed"
            record["error"] = str(exc)
            limitations.append(f"Could not read material {path}: {exc}")
        records.append(record)
    write_json(work / "material_sources.json", records)
    return records, limitations


def partial_field(reason: str, **extra: Any) -> dict[str, Any]:
    return {"status": "partial", "value": None, "reason": reason, **extra}


def build_result(case: dict[str, Any], *, status: str, artifacts: dict[str, Any],
                 candidate_assessment: dict[str, Any], sources: list[dict[str, Any]],
                 uncertainty: list[Any], change_log: list[Any], confirmation_items: list[Any],
                 spec: dict[str, Any] | None = None) -> dict[str, Any]:
    """Populate every dynamic required field and explicitly mark unknown mappings."""
    fields = required_fields(case)
    spec = spec or {}
    direct: dict[str, Any] = {
        "hypotheses": spec.get("hypotheses"),
        "variables": spec.get("variables"),
        "controls": spec.get("controls"),
        "steps": spec.get("tasks"),
        "tasks": spec.get("tasks"),
        "resources": spec.get("resources"),
        "parameters": spec.get("selected_parameters") or [task.get("parameters") for task in spec.get("tasks", []) if isinstance(task, dict)] or None,
        "parameter_decisions": spec.get("parameter_decisions"),
        "evidence": spec.get("evidence"),
        "inventory": spec.get("inventory"),
        "acceptance_criteria": spec.get("acceptance_criteria"),
        "risks": spec.get("risks"),
    }
    aliases: dict[str, str] = {
        "experimental_plan": "plan", "experiment_plan": "plan", "runbook": "runbook",
        "plan": "plan", "schedule": "schedule", "booking_sheet": "booking_sheet",
        "validation": "validation", "comparison": "comparison", "candidate_assessment": "candidate_assessment",
        "optimization_report": "optimization_report",
        "optimization": "optimization_report", "execution_checklist": "execution_checklist",
        "sources": "sources", "uncertainty": "uncertainty", "change_log": "change_log",
        "confirmation_items": "confirmation_items", "status": "status", "case_id": "case_id",
    }
    result: dict[str, Any] = {"case_id": case_identifier(case), "status": status}
    for field in fields:
        if field == "case_id":
            result[field] = case_identifier(case)
        elif field == "status":
            result[field] = status
        elif field == "candidate_assessment":
            result[field] = candidate_assessment
        elif field == "sources":
            result[field] = sources
        elif field == "uncertainty":
            result[field] = uncertainty
        elif field == "change_log":
            result[field] = change_log
        elif field == "confirmation_items":
            result[field] = confirmation_items
        elif field in aliases and aliases[field] in artifacts:
            result[field] = artifacts[aliases[field]]
        elif field in direct and direct[field] not in (None, [], {}):
            result[field] = direct[field]
        elif field in artifacts:
            result[field] = artifacts[field]
        else:
            result[field] = partial_field(f"No source-grounded mapping is available for organizer-required field '{field}'.")
    # Core provenance is retained even if a custom contract omits these fields.
    result["artifact_status_semantics"] = "complete denotes planning/schedule artifact completeness only; it is not a reservation, scientific validation, safety review, ethics approval, or measured performance claim."
    result["artifacts"] = artifacts
    result["unmapped_required_fields"] = [f for f in fields if isinstance(result.get(f), dict) and result[f].get("status") == "partial"]
    return result


def write_blocked_result(output: Path, case: dict[str, Any], stage: str, failure: BaseException) -> dict[str, Any]:
    """Best-effort honest checkpoint for missing, malformed, or unreadable inputs."""
    message = f"{stage}: {type(failure).__name__}: {failure}"
    assessment = {"status": "blocked", "plans": [], "limitations": [message]}
    result = build_result(
        case, status="blocked", artifacts={}, candidate_assessment=assessment, sources=[],
        uncertainty=[{"item": message, "status": "open"}],
        change_log=[{"event": stage, "time": utc_now(), "detail": "Input/runtime failure; no scientific or scheduling result was fabricated."}],
        confirmation_items=[{"item": "Restore readable canonical inputs and rerun bootstrap/compile.", "status": "open"}], spec=None)
    result["failure"] = {"stage": stage, "type": type(failure).__name__, "message": str(failure)}
    if not case.get("output_contract"):
        result["output_contract_limitation"] = "The original case/output_contract was unreadable, so its dynamic required fields could not be recovered."
    write_json(output / "result.json", result)
    return result


def utc_now() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


def rel_artifact(path: str) -> dict[str, str]:
    return {"path": path, "status": "generated"}
