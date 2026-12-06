#!/usr/bin/env python3
"""Deterministic finite-domain, budget-aware multiobjective experiment planning.

Python 3 standard library only.  Numeric decision arithmetic uses Decimal.
This program plans and audits experiments; it never executes them or creates data.
"""
from __future__ import annotations

import argparse
import hashlib
import itertools
import json
import math
import os
import shutil
import subprocess
import sys
from decimal import Decimal, InvalidOperation, ROUND_FLOOR, getcontext, localcontext
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional, Sequence, Tuple
from xml.sax.saxutils import escape as xml_escape

getcontext().prec = 60

VERSION = "1.0.0"
TRACE_SCHEMA = "budgeted-search-trace/1.0"
SPEC_SCHEMA = "budgeted-search-spec/1.0"
KNOWN_FIELDS = {
    "case_id", "revised_plan", "candidate_assessment", "validation",
    "status", "uncertainty", "sources", "change_log", "confirmation_items",
}
ARTIFACT_NAMES = ("search_trace.json", "plan.json", "plan.md", "tradeoff.svg")


class InputError(ValueError):
    """An invalid, internally inconsistent, or unsupported input."""


def canonical_json(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"))


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for block in iter(lambda: f.read(1024 * 1024), b""):
            h.update(block)
    return h.hexdigest()


def reject_json_constant(value: str) -> None:
    raise InputError(f"non-standard/non-finite JSON numeric constant is forbidden: {value}")


def read_json(path: Path) -> Dict[str, Any]:
    try:
        value = json.loads(path.read_text(encoding="utf-8"), parse_constant=reject_json_constant)
    except FileNotFoundError:
        raise InputError(f"required JSON file not found: {path}")
    except (OSError, UnicodeError, json.JSONDecodeError) as exc:
        raise InputError(f"cannot read valid UTF-8 JSON {path}: {exc}")
    if not isinstance(value, dict):
        raise InputError(f"top-level JSON value must be an object: {path}")
    return value


def write_text(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temp = path.with_name(path.name + ".tmp")
    temp.write_text(text, encoding="utf-8")
    os.replace(str(temp), str(path))


def write_json(path: Path, value: Any) -> None:
    write_text(path, json.dumps(value, ensure_ascii=False, sort_keys=True, indent=2) + "\n")


def dec(value: Any, label: str) -> Decimal:
    if isinstance(value, bool) or value is None:
        raise InputError(f"{label} must be a finite decimal, not {value!r}")
    try:
        with localcontext() as ctx:
            ctx.prec = 60
            # str(float) is intentional; Decimal(float) would import binary noise.
            result = Decimal(str(value))
    except (InvalidOperation, ValueError, TypeError) as exc:
        raise InputError(f"{label} is not a valid decimal: {value!r}: {exc}")
    if not result.is_finite():
        raise InputError(f"{label} must be finite")
    return result


def nonnegative(value: Any, label: str) -> Decimal:
    result = dec(value, label)
    if result < 0:
        raise InputError(f"{label} must be >= 0")
    return result


def positive(value: Any, label: str) -> Decimal:
    result = dec(value, label)
    if result <= 0:
        raise InputError(f"{label} must be > 0")
    return result


def dstr(value: Decimal) -> str:
    if value == 0:
        return "0"
    text = format(value, "f")
    if "." in text:
        text = text.rstrip("0").rstrip(".")
    return text


def require_str(value: Any, label: str, allow_empty: bool = False) -> str:
    if not isinstance(value, str) or (not allow_empty and not value.strip()):
        raise InputError(f"{label} must be a {'possibly empty ' if allow_empty else 'non-empty '}string")
    return value


def identity_text(value: Any, label: str) -> str:
    if value is None or isinstance(value, bool) or not isinstance(value, (str, int, float)):
        raise InputError(f"{label} must be a non-empty string or number")
    return require_str(str(value), label)


def required_fields(case: Dict[str, Any]) -> List[str]:
    """Normalize the canonical required-field list, object-list, or object-map forms."""
    contract = case.get("output_contract")
    if not isinstance(contract, dict):
        raise InputError("output_contract must be an object")
    raw = contract.get("required_fields")
    if isinstance(raw, dict):
        fields: Sequence[Any] = list(raw)
    elif isinstance(raw, list):
        fields = raw
    else:
        raise InputError("output_contract.required_fields must be a string/object list or an object/map")
    result: List[str] = []
    for i, field in enumerate(fields):
        label = f"required_fields[{i}]"
        if isinstance(field, dict):
            alias = next((key for key in ("name", "field", "key") if field.get(key) is not None), None)
            if alias is None:
                raise InputError(f"{label} must expose a non-empty name, field, or key")
            name = require_str(field[alias], f"{label}.{alias}")
        else:
            name = require_str(field, label)
        if name in result:
            raise InputError(f"duplicate required output field: {name}")
        result.append(name)
    if "case_id" not in result:
        # The platform requires case_id even if a malformed contract omits it.
        result.append("case_id")
    return result


def require_list(value: Any, label: str) -> List[Any]:
    if not isinstance(value, list):
        raise InputError(f"{label} must be a list")
    return value


def safe_source_files(case_path: Path, task_path: Optional[Path], materials: Optional[Path]) -> List[Tuple[str, Path]]:
    """Return each physical input once, without treating generated artifacts as materials."""
    files: List[Tuple[str, Path]] = []
    seen_identities = set()

    def add(kind: str, path: Path) -> None:
        identity = path.resolve()
        if identity not in seen_identities:
            seen_identities.add(identity)
            files.append((kind, path))

    add("case", case_path)
    if task_path is not None:
        add("task", task_path)
    if materials is not None and materials.exists():
        if materials.is_symlink():
            raise InputError(f"materials path must not be a symlink: {materials}")
        if materials.is_file():
            add("material", materials)
        elif materials.is_dir():
            for path in sorted(materials.rglob("*"), key=lambda p: str(p.relative_to(materials))):
                if path.is_symlink():
                    raise InputError(f"material symlink is not accepted: {path}")
                relative = path.relative_to(materials)
                # /input is also the default discovery root. Never ingest its work/output trees.
                if any(part in {"work", "output", "outputs"} for part in relative.parts[:-1]):
                    continue
                if path.is_file():
                    add("material", path)
        else:
            raise InputError(f"unsupported materials path: {materials}")
    return files


def portable_source_path(kind: str, path: Path, materials: Optional[Path]) -> str:
    """A stable display locator, not the machine-specific path used for hash rechecks."""
    resolved = path.resolve()
    if kind in {"case", "task"}:
        return resolved.name
    if materials is not None:
        root = materials if materials.is_dir() else materials.parent
        try:
            return resolved.relative_to(root.resolve()).as_posix()
        except ValueError:
            pass
    # source_id/kind preserve identity if two unrelated inputs share a basename.
    return resolved.name


def public_source_record(source: Dict[str, Any]) -> Dict[str, Any]:
    """Strip runtime-only absolute paths before a source reaches any deliverable."""
    return {key: value for key, value in source.items() if not key.startswith("_")}


def materialize_sources(case_path: Path, task_path: Optional[Path], materials: Optional[Path], work: Path) -> Dict[str, Any]:
    records: List[Dict[str, Any]] = []
    pdftotext = shutil.which("pdftotext")
    text_root = work / "source_text"
    for index, (kind, path) in enumerate(safe_source_files(case_path, task_path, materials), 1):
        sid = f"S{index:03d}"
        display_path = portable_source_path(kind, path, materials)
        record: Dict[str, Any] = {
            "source_id": sid,
            "kind": kind,
            "path": display_path,
            "_resolved_path": str(path.resolve()),
            "sha256": sha256_file(path),
            "size_bytes": path.stat().st_size,
        }
        if path.suffix.lower() == ".pdf":
            target = text_root / f"{sid}.txt"
            display_text_path = f"source_text/{sid}.txt"
            target.parent.mkdir(parents=True, exist_ok=True)
            if pdftotext:
                proc = subprocess.run(
                    [pdftotext, "-layout", "-enc", "UTF-8", str(path), str(target)],
                    stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, check=False,
                )
                text_nonempty = False
                if proc.returncode == 0 and target.exists():
                    extracted = target.read_text(encoding="utf-8", errors="replace")
                    text_nonempty = bool(extracted.replace("\f", "").strip())
                stderr = proc.stderr.strip()
                for actual, portable in (
                    (str(path.resolve()), display_path), (str(target.resolve()), display_text_path),
                    (str(path), display_path), (str(target), display_text_path),
                ):
                    stderr = stderr.replace(actual, portable)
                record["pdf_extraction"] = {
                    "command": "pdftotext -layout -enc UTF-8 <actual.pdf> <work/source_text/id.txt>",
                    "returncode": proc.returncode,
                    "stderr": stderr,
                    "text_path": display_text_path if proc.returncode == 0 else None,
                    "text_sha256": sha256_file(target) if proc.returncode == 0 and target.exists() else None,
                    "text_nonempty": text_nonempty,
                }
            else:
                record["pdf_extraction"] = {
                    "command": None, "returncode": None,
                    "stderr": "pdftotext not found; PDF was hashed but not extracted",
                    "text_path": None, "text_sha256": None, "text_nonempty": False,
                }
        records.append(record)
    manifest = {
        "schema_version": "budgeted-search-source-manifest/1.0",
        "tool_version": VERSION,
        "sources": records,
        "note": "Hashes identify supplied inputs; they do not validate scientific claims or prices. _resolved_path is runtime-only and is omitted from deliverables.",
    }
    write_json(work / "source_manifest.json", manifest)
    return manifest


def case_basics(case: Dict[str, Any]) -> Tuple[str, Dict[str, Any], Decimal, Decimal, str]:
    case_id = require_str(case.get("case_id"), "case_id")
    require_str(case.get("research_goal"), "research_goal")
    rc = case.get("resource_contract")
    if not isinstance(rc, dict):
        raise InputError("resource_contract must be an object")
    currency = require_str(rc.get("currency"), "resource_contract.currency")
    budget = nonnegative(rc.get("budget_cap"), "resource_contract.budget_cap")
    deadline = nonnegative(rc.get("deadline_days"), "resource_contract.deadline_days")
    required_fields(case)
    return case_id, rc, budget, deadline, currency


def normalize_domains(case: Dict[str, Any]) -> List[Dict[str, Any]]:
    raw = case.get("parameter_domains")
    if isinstance(raw, dict):
        converted = []
        for name, body in raw.items():
            if not isinstance(body, dict):
                raise InputError(f"parameter_domains.{name} must be an object")
            item = dict(body)
            item.setdefault("name", name)
            converted.append(item)
        raw = converted
    domains = require_list(raw, "parameter_domains")
    if not domains:
        raise InputError("parameter_domains must not be empty")
    result: List[Dict[str, Any]] = []
    seen = set()
    for i, item in enumerate(domains):
        if not isinstance(item, dict):
            raise InputError(f"parameter_domains[{i}] must be an object")
        name = require_str(item.get("name", item.get("parameter_id")), f"parameter_domains[{i}].name")
        if name in seen:
            raise InputError(f"duplicate parameter domain: {name}")
        seen.add(name)
        enum_values = item.get("values", item.get("enum"))
        base = {"name": name, "unit": str(item.get("unit", ""))}
        if enum_values is not None:
            values = require_list(enum_values, f"domain {name}.values")
            if not values:
                raise InputError(f"domain {name} has empty enum values")
            canonical = [canonical_json(v) for v in values]
            if any(not isinstance(v, (str, int, float, bool)) or v is None for v in values):
                raise InputError(f"domain {name} enum values must be JSON scalar values")
            if len(set(canonical)) != len(values):
                raise InputError(f"domain {name} has duplicate enum values")
            ordered = [v for _, v in sorted(zip(canonical, values), key=lambda pair: pair[0])]
            base.update({"kind": "enum", "values": ordered, "size": len(ordered)})
        else:
            minimum = dec(item.get("min"), f"domain {name}.min")
            maximum = dec(item.get("max"), f"domain {name}.max")
            step = positive(item.get("step"), f"domain {name}.step")
            if maximum < minimum:
                raise InputError(f"domain {name}: max < min")
            quotient = (maximum - minimum) / step
            integral = quotient.to_integral_value(rounding=ROUND_FLOOR)
            # An off-grid maximum is legal but deliberately not silently snapped in.
            size = int(integral) + 1
            base.update({
                "kind": "range", "min": minimum, "max": maximum, "step": step,
                "size": size, "max_is_on_grid": quotient == integral,
            })
        result.append(base)
    result.sort(key=lambda d: d["name"])
    return result


def domain_public(domain: Dict[str, Any]) -> Dict[str, Any]:
    result = {"name": domain["name"], "kind": domain["kind"], "unit": domain["unit"], "grid_size": domain["size"]}
    if domain["kind"] == "range":
        result.update({
            "min": dstr(domain["min"]), "max": dstr(domain["max"]),
            "step": dstr(domain["step"]), "max_is_on_grid": domain["max_is_on_grid"],
        })
    else:
        result["values"] = domain["values"]
    return result


def normalize_parameters(parameters: Any, domains: Sequence[Dict[str, Any]], label: str) -> Dict[str, Any]:
    if not isinstance(parameters, dict):
        raise InputError(f"{label} must be an object")
    expected = {d["name"] for d in domains}
    if set(parameters) != expected:
        missing = sorted(expected - set(parameters))
        extra = sorted(set(parameters) - expected)
        raise InputError(f"{label} parameter keys mismatch; missing={missing}, extra={extra}")
    normalized: Dict[str, Any] = {}
    for domain in domains:
        name = domain["name"]
        value = parameters[name]
        if domain["kind"] == "range":
            number = dec(value, f"{label}.{name}")
            offset = number - domain["min"]
            if number < domain["min"] or number > domain["max"]:
                raise InputError(f"{label}.{name}={dstr(number)} is outside inclusive bounds")
            if offset % domain["step"] != 0:
                raise InputError(f"{label}.{name}={dstr(number)} is off-grid for min+step*k")
            normalized[name] = dstr(number)
        else:
            if canonical_json(value) not in {canonical_json(v) for v in domain["values"]}:
                raise InputError(f"{label}.{name}={value!r} is not an enum value")
            normalized[name] = value
    return normalized


def point_key(parameters: Dict[str, Any]) -> str:
    return canonical_json(parameters)


def flat_index(parameters: Dict[str, Any], domains: Sequence[Dict[str, Any]]) -> int:
    index = 0
    for domain in domains:
        index *= domain["size"]
        value = parameters[domain["name"]]
        if domain["kind"] == "range":
            position = int((dec(value, domain["name"]) - domain["min"]) / domain["step"])
        else:
            position = [canonical_json(v) for v in domain["values"]].index(canonical_json(value))
        index += position
    return index


def point_at(index: int, domains: Sequence[Dict[str, Any]]) -> Dict[str, Any]:
    positions = [0] * len(domains)
    remainder = index
    for i in range(len(domains) - 1, -1, -1):
        remainder, positions[i] = divmod(remainder, domains[i]["size"])
    if remainder:
        raise InputError("internal mixed-radix index overflow")
    result: Dict[str, Any] = {}
    for domain, position in zip(domains, positions):
        if domain["kind"] == "range":
            result[domain["name"]] = dstr(domain["min"] + domain["step"] * position)
        else:
            result[domain["name"]] = domain["values"][position]
    return result


def enumerated_indices(total: int, cap: int, seed_points: Sequence[Dict[str, Any]], domains: Sequence[Dict[str, Any]]) -> Tuple[List[int], str]:
    if total <= cap:
        return list(range(total)), "exhaustive_lexicographic_mixed_radix"
    seeds = sorted({flat_index(p, domains) for p in seed_points})
    remaining_slots = cap - len(seeds)
    if remaining_slots < 1:
        raise InputError("search.max_enumerated_points must exceed the number of candidate seed points")
    systematic: List[int] = []
    # Equal fractional positions in [0,total-1], independent of candidate order.
    for k in range(remaining_slots):
        systematic.append((k * (total - 1)) // max(1, remaining_slots - 1))
    selected = sorted(set(seeds + systematic))
    # Duplicates at endpoints are filled by a deterministic diagonal walk.
    cursor = 0
    while len(selected) < cap:
        candidate = (cursor * 2654435761) % total
        if candidate not in selected:
            selected.append(candidate)
            selected.sort()
        cursor += 1
        if cursor > cap * 4 + total:
            raise InputError("unable to construct deterministic bounded subset")
    return selected, "bounded_systematic_mixed_radix_plus_candidate_seeds"


def constraint_value(parameters: Dict[str, Any], constraint: Dict[str, Any]) -> Any:
    name = require_str(constraint.get("parameter"), "constraint.parameter")
    if name not in parameters:
        raise InputError(f"constraint references unknown parameter {name}")
    op = require_str(constraint.get("op"), "constraint.op")
    expected = constraint.get("value")
    actual = parameters[name]
    numeric_ops = {"<", "<=", ">", ">="}
    try:
        if op in numeric_ops or op in {"==", "!="}:
            a = dec(actual, f"constraint {name} actual")
            b = dec(expected, f"constraint {name} value")
            return {"<": a < b, "<=": a <= b, ">": a > b, ">=": a >= b, "==": a == b, "!=": a != b}[op]
        if op in {"in", "not_in"}:
            values = require_list(expected, f"constraint {name}.value")
            inside = canonical_json(actual) in {canonical_json(v) for v in values}
            return inside if op == "in" else not inside
    except InputError:
        if op == "==":
            return canonical_json(actual) == canonical_json(expected)
        if op == "!=":
            return canonical_json(actual) != canonical_json(expected)
        raise
    raise InputError(f"unsupported constraint op {op}; use ==,!=,<,<=,>,>=,in,not_in")


def constraint_violations(parameters: Dict[str, Any], constraints: Sequence[Dict[str, Any]]) -> List[str]:
    violations = []
    for i, constraint in enumerate(constraints):
        if not isinstance(constraint, dict):
            raise InputError(f"hard_constraints[{i}] must be an object")
        if not constraint_value(parameters, constraint):
            violations.append(require_str(constraint.get("id"), f"hard_constraints[{i}].id"))
    return violations


def validate_cost_payload(payload: Dict[str, Any], label: str, expected_currency: Optional[str] = None) -> Dict[str, Any]:
    items = require_list(payload.get("cost_items"), f"{label}.cost_items")
    total = Decimal("0")
    public_items = []
    for i, item in enumerate(items):
        if not isinstance(item, dict):
            raise InputError(f"{label}.cost_items[{i}] must be an object")
        name = require_str(item.get("item", item.get("name")), f"{label}.cost_items[{i}].item")
        unit_price = nonnegative(item.get("unit_price"), f"{label}.cost_items[{i}].unit_price")
        quantity = nonnegative(item.get("quantity"), f"{label}.cost_items[{i}].quantity")
        subtotal = nonnegative(item.get("subtotal"), f"{label}.cost_items[{i}].subtotal")
        with localcontext() as ctx:
            ctx.prec = 60
            calculated = unit_price * quantity
        if subtotal != calculated:
            raise InputError(f"{label}.cost_items[{i}] subtotal {dstr(subtotal)} != unit_price*quantity {dstr(calculated)}")
        total += subtotal
        public_items.append({
            "item": name, "unit": str(item.get("unit", "")),
            "unit_price": dstr(unit_price), "quantity": dstr(quantity), "subtotal": dstr(subtotal),
            "source_refs": item.get("source_refs", []),
        })
    declared_total = nonnegative(payload.get("total_cost"), f"{label}.total_cost")
    if declared_total != total:
        raise InputError(f"{label}.total_cost {dstr(declared_total)} != sum(subtotals) {dstr(total)}")
    days = nonnegative(payload.get("est_days"), f"{label}.est_days")
    if expected_currency is not None:
        currency = payload.get("currency", expected_currency)
        if currency != expected_currency:
            raise InputError(f"{label}.currency {currency!r} != resource contract currency {expected_currency!r}")
    return {"cost_items": public_items, "total_cost": dstr(total), "est_days": dstr(days)}


def validate_candidates(case: Dict[str, Any], domains: Sequence[Dict[str, Any]], constraints: Sequence[Dict[str, Any]], currency: str) -> List[Dict[str, Any]]:
    plans = require_list(case.get("candidate_plans"), "candidate_plans")
    if len(plans) != 3:
        raise InputError(f"exactly three versioned candidate_plans are required, got {len(plans)}")
    result = []
    seen = set()
    for i, plan in enumerate(plans):
        if not isinstance(plan, dict):
            raise InputError(f"candidate_plans[{i}] must be an object")
        identity_key = next(
            (key for key in ("plan_id", "candidate_id", "id", "version") if plan.get(key) is not None),
            None,
        )
        if identity_key is None:
            raise InputError(f"candidate_plans[{i}] needs plan_id, candidate_id, id, or version")
        plan_id = identity_text(plan[identity_key], f"candidate_plans[{i}].{identity_key}")
        raw_version = plan.get("version")
        # An ID-only candidate has one retained identity, used as its explicit version too.
        version = plan_id if raw_version is None else identity_text(raw_version, f"candidate_plans[{i}].version")
        if plan_id in seen:
            raise InputError(f"duplicate candidate plan_id: {plan_id}")
        seen.add(plan_id)
        parameters = normalize_parameters(plan.get("parameters"), domains, f"candidate {plan_id}.parameters")
        costs = validate_cost_payload(plan, f"candidate {plan_id}", currency)
        violations = constraint_violations(parameters, constraints)
        result.append({
            "plan_id": plan_id, "version": version, "parameters": parameters, **costs,
            "hard_constraint_violations": violations,
            "domain_and_arithmetic_valid": True,
            "cost_semantics": "prospective_planning_estimate_not_vendor_quote_or_actual_spend",
        })
    return sorted(result, key=lambda p: (p["plan_id"], p["version"]))


def validate_metrics_and_weights(spec: Dict[str, Any]) -> Tuple[List[Dict[str, Any]], Dict[str, Any]]:
    metrics_raw = require_list(spec.get("response_metrics"), "response_metrics")
    if not metrics_raw:
        raise InputError("at least one response metric is required")
    metrics = []
    seen = set()
    for i, raw in enumerate(metrics_raw):
        if not isinstance(raw, dict):
            raise InputError(f"response_metrics[{i}] must be an object")
        mid = require_str(raw.get("metric_id"), f"response_metrics[{i}].metric_id")
        if mid in seen:
            raise InputError(f"duplicate response metric {mid}")
        seen.add(mid)
        direction = raw.get("direction")
        if direction not in {"maximize", "minimize"}:
            raise InputError(f"metric {mid}.direction must be maximize or minimize")
        metrics.append({
            "metric_id": mid,
            "name": require_str(raw.get("name", mid), f"metric {mid}.name"),
            "unit": require_str(raw.get("unit"), f"metric {mid}.unit", allow_empty=True),
            "direction": direction,
            "target": dstr(dec(raw.get("target"), f"metric {mid}.target")),
            "acceptable_tolerance": dstr(nonnegative(raw.get("acceptable_tolerance"), f"metric {mid}.acceptable_tolerance")),
            "dominance_tolerance": dstr(nonnegative(raw.get("dominance_tolerance"), f"metric {mid}.dominance_tolerance")),
            "measurement_method": require_str(raw.get("measurement_method"), f"metric {mid}.measurement_method"),
            "acceptance_rule": require_str(raw.get("acceptance_rule"), f"metric {mid}.acceptance_rule"),
            "source_refs": raw.get("source_refs", []),
        })
    objectives = require_list(spec.get("objectives"), "objectives")
    obj_by_id = {}
    for i, obj in enumerate(objectives):
        if not isinstance(obj, dict):
            raise InputError(f"objectives[{i}] must be an object")
        mid = require_str(obj.get("metric_id"), f"objectives[{i}].metric_id")
        if mid in obj_by_id:
            raise InputError(f"duplicate objective {mid}")
        obj_by_id[mid] = positive(obj.get("weight"), f"objective {mid}.weight")
    if set(obj_by_id) != seen:
        raise InputError("objectives must contain every response metric exactly once and no extras")
    scalar = spec.get("scalarization")
    if not isinstance(scalar, dict):
        raise InputError("scalarization must be an object")
    raw_weights = {mid: obj_by_id[mid] for mid in sorted(obj_by_id)}
    raw_weights["__cost__"] = nonnegative(scalar.get("cost_weight"), "scalarization.cost_weight")
    raw_weights["__time__"] = nonnegative(scalar.get("time_weight"), "scalarization.time_weight")
    if sum(raw_weights.values()) <= 0:
        raise InputError("sum of scalarization weights must be > 0")
    total_weight = sum(raw_weights.values())
    normalized = {key: value / total_weight for key, value in raw_weights.items()}
    return metrics, {
        "method": "weighted_normalized_regret_over_current_nondominated_and_dominated_eligible_set",
        "raw_weights": {k: dstr(v) for k, v in raw_weights.items()},
        "normalized_weights": {k: dstr(v) for k, v in normalized.items()},
        "cost_tolerance": dstr(nonnegative(scalar.get("cost_tolerance"), "scalarization.cost_tolerance")),
        "time_tolerance": dstr(nonnegative(scalar.get("time_tolerance"), "scalarization.time_tolerance")),
        "normalization": "benefit=max:(x-min)/(max-min), min:(max-x)/(max-min); regret=1-benefit; constant objective regret=0",
        "selection": "maximum utility=1-sum(normalized_weight*regret); ties: cost,time,point_key,observation_id",
        "interpretation": "deterministic preference rule for observed/scenario values only; not proof of physical optimality",
    }, normalized


def source_reference_check(refs: Any, label: str, known_sources: set) -> List[str]:
    refs = require_list(refs, label)
    result = []
    for ref in refs:
        sid = require_str(ref, label + " item")
        if sid not in known_sources:
            raise InputError(f"{label} references unknown source_id {sid}")
        result.append(sid)
    return result


def validate_nested_source_refs(value: Any, known_sources: set, label: str = "search_spec") -> None:
    if isinstance(value, dict):
        for key, child in value.items():
            if key == "source_refs":
                source_reference_check(child, f"{label}.source_refs", known_sources)
            else:
                validate_nested_source_refs(child, known_sources, f"{label}.{key}")
    elif isinstance(value, list):
        for i, child in enumerate(value):
            validate_nested_source_refs(child, known_sources, f"{label}[{i}]")


def validate_observations(
    spec: Dict[str, Any], candidates: Sequence[Dict[str, Any]], metrics: Sequence[Dict[str, Any]],
    domains: Sequence[Dict[str, Any]], constraints: Sequence[Dict[str, Any]], known_sources: set,
    file_backed_sources: set, synthetic: bool,
) -> Tuple[List[Dict[str, Any]], Optional[Dict[str, Any]]]:
    candidate_by_id = {c["plan_id"]: c for c in candidates}
    metric_by_id = {m["metric_id"]: m for m in metrics}
    search = spec.get("search")
    if not isinstance(search, dict):
        raise InputError("search must be an object")
    cost_model_raw = search.get("per_point_cost_model")
    cost_model = None
    if cost_model_raw is not None:
        if not isinstance(cost_model_raw, dict):
            raise InputError("search.per_point_cost_model must be an object")
        cost_model = validate_cost_payload(cost_model_raw, "search.per_point_cost_model", spec["_currency"])
        cost_model = dict(cost_model)
        cost_model["cost_semantics"] = "prospective_planning_estimate_not_vendor_quote_or_actual_spend"
    observations: List[Dict[str, Any]] = []
    seen_ids = set()

    def add_observation(raw: Dict[str, Any], default_id: Optional[str], default_round: Optional[int]) -> None:
        if not isinstance(raw, dict):
            raise InputError("observation must be an object")
        oid = require_str(raw.get("observation_id", default_id), "observation.observation_id")
        if oid in seen_ids:
            raise InputError(f"duplicate observation_id {oid}")
        seen_ids.add(oid)
        round_no = raw.get("round", default_round)
        if isinstance(round_no, bool) or not isinstance(round_no, int) or round_no < 1:
            raise InputError(f"observation {oid}.round must be an integer >=1")
        plan_id = raw.get("plan_id")
        base = candidate_by_id.get(plan_id) if plan_id is not None else None
        if plan_id is not None and base is None:
            raise InputError(f"observation {oid} references unknown plan_id {plan_id}")
        if raw.get("parameters") is not None:
            parameters = normalize_parameters(raw["parameters"], domains, f"observation {oid}.parameters")
            if base is not None and point_key(parameters) != point_key(base["parameters"]):
                raise InputError(f"observation {oid} parameters do not match its candidate plan")
        elif base is not None:
            parameters = dict(base["parameters"])
        else:
            raise InputError(f"observation {oid} needs parameters or plan_id")
        costs = dict(base) if base is not None else cost_model
        if costs is None:
            raise InputError(f"observation {oid} has no candidate cost and search.per_point_cost_model is absent")
        responses_raw = raw.get("responses", raw)
        if not isinstance(responses_raw, dict):
            raise InputError(f"observation {oid}.responses must be an object")
        responses: Dict[str, Any] = {}
        for mid, metric in metric_by_id.items():
            value_raw = responses_raw.get(mid, {"value": None, "basis": "unmeasured"})
            if not isinstance(value_raw, dict):
                raise InputError(f"observation {oid}.responses.{mid} must be an object")
            basis = value_raw.get("basis")
            if basis not in {"measured", "prospective_assumption", "unmeasured", "synthetic_example"}:
                raise InputError(f"observation {oid}.{mid} has unsupported basis {basis!r}")
            if basis == "synthetic_example" and not synthetic:
                raise InputError("synthetic_example responses require the explicit --synthetic flag")
            refs = source_reference_check(value_raw.get("source_refs", []), f"observation {oid}.{mid}.source_refs", known_sources)
            rationale = str(value_raw.get("rationale", ""))
            if basis == "measured":
                if value_raw.get("value") is None:
                    raise InputError(f"measured observation {oid}.{mid} requires a value")
                if not refs:
                    raise InputError(f"measured observation {oid}.{mid} requires source_refs")
                if not set(refs).issubset(file_backed_sources):
                    raise InputError(f"measured observation {oid}.{mid} must cite bootstrap file-backed sources, not unresolved external IDs")
            if basis == "prospective_assumption" and not rationale.strip():
                raise InputError(f"prospective assumption {oid}.{mid} requires a rationale")
            if basis == "synthetic_example" and not rationale.strip():
                raise InputError(f"synthetic response {oid}.{mid} requires a rationale")
            if basis == "unmeasured":
                if value_raw.get("value") is not None:
                    raise InputError(f"unmeasured observation {oid}.{mid} must have null value")
                value = None
            else:
                value = dstr(dec(value_raw.get("value"), f"observation {oid}.{mid}.value"))
            responses[mid] = {
                "value": value, "unit": metric["unit"], "basis": basis,
                "source_refs": refs, "rationale": rationale,
            }
        extra_response_keys = set(responses_raw) - set(metric_by_id) - {
            "observation_id", "plan_id", "parameters", "round",
        }
        # Candidate response maps are nested separately; extra response IDs are errors.
        if raw.get("responses") is not None and extra_response_keys:
            raise InputError(f"observation {oid} has unknown response metric IDs: {sorted(extra_response_keys)}")
        violations = constraint_violations(parameters, constraints)
        observations.append({
            "observation_id": oid, "round": round_no, "plan_id": plan_id,
            "parameters": parameters, "responses": responses,
            **{k: costs[k] for k in ("cost_items", "total_cost", "est_days")},
            "cost_semantics": "prospective_planning_estimate_not_vendor_quote_or_actual_spend",
            "hard_constraint_violations": violations,
        })

    candidate_maps = spec.get("candidate_responses", {})
    if not isinstance(candidate_maps, dict):
        raise InputError("candidate_responses must be an object keyed by plan_id")
    if set(candidate_maps) - set(candidate_by_id):
        raise InputError("candidate_responses contains an unknown plan_id")
    for plan_id in sorted(candidate_maps):
        mapping = candidate_maps[plan_id]
        if not isinstance(mapping, dict):
            raise InputError(f"candidate_responses.{plan_id} must be an object")
        add_observation(
            {"responses": mapping, "plan_id": plan_id},
            f"candidate:{plan_id}:round1", 1,
        )
    for i, raw in enumerate(require_list(spec.get("observations", []), "observations")):
        add_observation(raw, f"observation:{i + 1}", None)
    observations.sort(key=lambda o: (o["round"], point_key(o["parameters"]), o["observation_id"]))
    return observations, cost_model


def response_complete(observation: Dict[str, Any], metrics: Sequence[Dict[str, Any]]) -> bool:
    return all(observation["responses"][m["metric_id"]]["value"] is not None for m in metrics)


def response_basis(observation: Dict[str, Any]) -> str:
    bases = {r["basis"] for r in observation["responses"].values()}
    return "+".join(sorted(bases))


def objectives_for(observation: Dict[str, Any], metrics: Sequence[Dict[str, Any]]) -> Dict[str, Tuple[Decimal, str, Decimal]]:
    values: Dict[str, Tuple[Decimal, str, Decimal]] = {}
    for metric in metrics:
        mid = metric["metric_id"]
        raw = observation["responses"][mid]["value"]
        if raw is None:
            raise InputError("internal attempt to score incomplete response")
        values[mid] = (dec(raw, mid), metric["direction"], dec(metric["dominance_tolerance"], mid + ".dominance_tolerance"))
    values["__cost__"] = (dec(observation["total_cost"], "cost"), "minimize", Decimal("0"))
    values["__time__"] = (dec(observation["est_days"], "time"), "minimize", Decimal("0"))
    return values


def dominates(a: Dict[str, Any], b: Dict[str, Any], metrics: Sequence[Dict[str, Any]], scalar: Dict[str, Any]) -> bool:
    av = objectives_for(a, metrics)
    bv = objectives_for(b, metrics)
    strict = False
    for key, (x, direction, tolerance) in av.items():
        y = bv[key][0]
        if key == "__cost__":
            tolerance = dec(scalar["cost_tolerance"], "cost_tolerance")
        elif key == "__time__":
            tolerance = dec(scalar["time_tolerance"], "time_tolerance")
        if direction == "maximize":
            if x < y - tolerance:
                return False
            if x > y + tolerance:
                strict = True
        else:
            if x > y + tolerance:
                return False
            if x < y - tolerance:
                strict = True
    return strict


def pareto_layers(observations: Sequence[Dict[str, Any]], metrics: Sequence[Dict[str, Any]], scalar: Dict[str, Any]) -> Tuple[List[List[str]], Dict[str, List[str]]]:
    remaining = sorted(observations, key=lambda o: o["observation_id"])
    layers: List[List[str]] = []
    dominators: Dict[str, List[str]] = {}
    for a in remaining:
        dominators[a["observation_id"]] = sorted(
            b["observation_id"] for b in remaining
            if a["observation_id"] != b["observation_id"] and dominates(b, a, metrics, scalar)
        )
    while remaining:
        front = [o for o in remaining if not any(
            b["observation_id"] in {r["observation_id"] for r in remaining} and dominates(b, o, metrics, scalar)
            for b in remaining if b["observation_id"] != o["observation_id"]
        )]
        if not front:
            # Conservative tolerance relations can be non-transitive; avoid a cycle silently claiming a frontier.
            front = [min(remaining, key=lambda o: (len(dominators[o["observation_id"]]), o["observation_id"]))]
        ids = sorted(o["observation_id"] for o in front)
        layers.append(ids)
        remaining = [o for o in remaining if o["observation_id"] not in set(ids)]
    return layers, dominators


def score_observations(observations: Sequence[Dict[str, Any]], metrics: Sequence[Dict[str, Any]], scalar: Dict[str, Any], normalized_weights: Dict[str, Decimal]) -> Dict[str, Any]:
    if not observations:
        return {"normalization_ranges": {}, "scores": {}}
    objective_values = {o["observation_id"]: objectives_for(o, metrics) for o in observations}
    keys = list(next(iter(objective_values.values())))
    ranges: Dict[str, Any] = {}
    for key in keys:
        vals = [values[key][0] for values in objective_values.values()]
        low, high = min(vals), max(vals)
        ranges[key] = {"min": dstr(low), "max": dstr(high), "span": dstr(high - low)}
    scores: Dict[str, Any] = {}
    for oid, values in objective_values.items():
        regrets = {}
        utility = Decimal("1")
        for key, (value, direction, _) in values.items():
            low, high = dec(ranges[key]["min"], "range min"), dec(ranges[key]["max"], "range max")
            if high == low:
                regret = Decimal("0")
            elif direction == "maximize":
                regret = (high - value) / (high - low)
            else:
                regret = (value - low) / (high - low)
            regrets[key] = dstr(regret)
            utility -= normalized_weights[key] * regret
        scores[oid] = {"normalized_regrets": regrets, "utility": dstr(utility)}
    best_id = min(scores, key=lambda oid: (
        -dec(scores[oid]["utility"], "utility"),
        dec(next(o["total_cost"] for o in observations if o["observation_id"] == oid), "cost"),
        dec(next(o["est_days"] for o in observations if o["observation_id"] == oid), "days"),
        point_key(next(o["parameters"] for o in observations if o["observation_id"] == oid)), oid,
    ))
    return {"normalization_ranges": ranges, "scores": scores, "best_observation_id": best_id}


def target_status(observation: Dict[str, Any], metrics: Sequence[Dict[str, Any]]) -> Dict[str, Any]:
    checks = {}
    for metric in metrics:
        mid = metric["metric_id"]
        raw = observation["responses"][mid]["value"]
        if raw is None:
            checks[mid] = {"met": None, "reason": "unmeasured"}
            continue
        value = dec(raw, mid)
        target = dec(metric["target"], mid + ".target")
        tolerance = dec(metric["acceptable_tolerance"], mid + ".acceptable_tolerance")
        met = value >= target - tolerance if metric["direction"] == "maximize" else value <= target + tolerance
        checks[mid] = {"met": met, "value": raw, "target": dstr(target), "acceptable_tolerance": dstr(tolerance)}
    return {"metrics": checks, "all_met": bool(checks) and all(c["met"] is True for c in checks.values())}


def normalized_coordinates(parameters: Dict[str, Any], domains: Sequence[Dict[str, Any]]) -> Dict[str, Decimal]:
    coords = {}
    for domain in domains:
        name = domain["name"]
        if domain["kind"] == "range":
            span = domain["max"] - domain["min"]
            value = dec(parameters[name], name) - domain["min"]
            coords[name] = value / span if span else Decimal("0")
        elif domain["size"] <= 1:
            coords[name] = Decimal("0")
        else:
            index = [canonical_json(v) for v in domain["values"]].index(canonical_json(parameters[name]))
            coords[name] = Decimal(index) / Decimal(domain["size"] - 1)
    return coords


def distance_squared(a: Dict[str, Decimal], b: Dict[str, Decimal]) -> Decimal:
    return sum((a[key] - b[key]) ** 2 for key in a)


def choose_next_points(
    feasible_points: Sequence[Dict[str, Any]], observations: Sequence[Dict[str, Any]],
    domains: Sequence[Dict[str, Any]], cost_model: Optional[Dict[str, Any]], budget_left: Decimal,
    days_left: Decimal, batch_size: int,
) -> List[Dict[str, Any]]:
    used = {point_key(o["parameters"]) for o in observations}
    eligible = [p for p in feasible_points if point_key(p) not in used]
    if not cost_model:
        return []
    cost = dec(cost_model["total_cost"], "next point cost")
    days = dec(cost_model["est_days"], "next point days")
    eligible = [p for p in eligible if cost <= budget_left and days <= days_left]
    anchors = [normalized_coordinates(o["parameters"], domains) for o in observations]
    # Candidate coordinates are initial planned designs even if no response was supplied.
    chosen: List[Dict[str, Any]] = []
    local_budget, local_days = budget_left, days_left
    for _ in range(batch_size):
        if not eligible or cost > local_budget or days > local_days:
            break
        candidates = []
        for point in eligible:
            coord = normalized_coordinates(point, domains)
            if anchors:
                minimum = min(distance_squared(coord, anchor) for anchor in anchors)
            else:
                # With no anchors choose the point nearest the centre, then lexicographic key.
                centre = {name: Decimal("0.5") for name in coord}
                minimum = -distance_squared(coord, centre)
            candidates.append((-minimum, point_key(point), point, minimum))
        _, _, point, minimum = min(candidates, key=lambda row: (row[0], row[1]))
        chosen.append({
            "parameters": point, "responses": "unmeasured_no_surrogate_prediction",
            "minimum_normalized_distance_squared": dstr(minimum),
            "selection_rule": "maximum minimum Euclidean distance in min-max normalized factor space; categorical levels use ordinal positions solely for spacing",
            "cost_items": cost_model["cost_items"], "estimated_incremental_cost": dstr(cost),
            "estimated_incremental_days": dstr(days),
            "response_prediction_status": "unknown_until_actual_measurement",
        })
        anchors.append(normalized_coordinates(point, domains))
        eligible = [p for p in eligible if point_key(p) != point_key(point)]
        local_budget -= cost
        local_days -= days
    return chosen


def spec_public_sources(manifest: Dict[str, Any], spec: Dict[str, Any]) -> Tuple[List[Dict[str, Any]], List[str]]:
    locators = spec.get("source_locators", [])
    locators = require_list(locators, "source_locators")
    sources = [public_source_record(s) for s in manifest.get("sources", [])]
    uncertainties = []
    for i, locator in enumerate(locators):
        if not isinstance(locator, dict):
            raise InputError(f"source_locators[{i}] must be an object")
        sid = require_str(locator.get("source_id"), f"source_locators[{i}].source_id")
        path = locator.get("path")
        if path is not None:
            require_str(path, f"source_locators[{i}].path")
        if sid in {s["source_id"] for s in sources}:
            source = next(s for s in sources if s["source_id"] == sid)
            supplied_hash = locator.get("sha256")
            if supplied_hash is not None and supplied_hash != source.get("sha256"):
                raise InputError(f"source_locators[{i}].sha256 does not match bootstrap source {sid}")
            # An explicit portable locator is preferred; hashing still uses the runtime path.
            if path is not None:
                source["path"] = str(path)
            source["locators"] = source.get("locators", []) + [{
                "locator": str(locator.get("locator", "unspecified")),
                "supports": str(locator.get("supports", "unspecified")),
                "quote": str(locator.get("quote", "")),
            }]
            locator_text = str(locator.get("locator", "")).strip()
            supports_text = str(locator.get("supports", "")).strip()
            if locator_text.upper().startswith("TODO") or supports_text.upper().startswith("TODO") or locator_text.lower() in {"", "unspecified"} or supports_text.lower() in {"", "unspecified"}:
                uncertainties.append(f"{sid} lacks a grounded locator/support claim")
        else:
            record = dict(locator)
            record["source_id"] = sid
            record["path"] = str(path or "external-reference-not-resolved")
            sources.append(record)
    return sources, uncertainties


def target_round_stability(round_scoring: Sequence[Dict[str, Any]], stop: Dict[str, Any]) -> Tuple[bool, str]:
    stable_rounds = stop["stable_rounds"]
    if stable_rounds <= 0:
        return False, "stability check disabled"
    if len(round_scoring) < stable_rounds + 1:
        return False, "insufficient consecutive supplied rounds for stability"
    recent_rows = round_scoring[-(stable_rounds + 1):]
    if any(row.get("best_utility") is None for row in recent_rows):
        return False, "a required recent round has no complete scored response"
    recent = [dec(row["best_utility"], "utility") for row in recent_rows]
    gain = max(recent) - min(recent)
    return gain <= stop["min_utility_gain"], f"best-utility range over last {stable_rounds + 1} consecutive supplied rounds={dstr(gain)}"


def contains_todo(value: Any) -> bool:
    if isinstance(value, str):
        upper = value.upper()
        return "TODO" in upper or "UNSPECIFIED" in upper or "NOT_SPECIFIED" in upper
    if isinstance(value, list):
        return any(contains_todo(v) for v in value)
    if isinstance(value, dict):
        return any(contains_todo(v) for v in value.values())
    return False


def evaluate_case(case: Dict[str, Any], spec: Dict[str, Any], manifest: Dict[str, Any], work: Path, output: Path, synthetic: bool) -> Dict[str, Any]:
    case_id, rc, budget, deadline, currency = case_basics(case)
    if spec.get("schema_version") != SPEC_SCHEMA:
        raise InputError(f"search spec schema_version must be {SPEC_SCHEMA}")
    if spec.get("case_id") != case_id:
        raise InputError("search spec case_id does not match case.json")
    spec = dict(spec)
    spec["_currency"] = currency
    domains = normalize_domains(case)
    constraints = require_list(spec.get("hard_constraints", []), "hard_constraints")
    for i, constraint in enumerate(constraints):
        if not isinstance(constraint, dict):
            raise InputError(f"hard_constraints[{i}] must be an object")
        require_str(constraint.get("id"), f"hard_constraints[{i}].id")
        source_reference_check(constraint.get("source_refs", []), f"hard_constraints[{i}].source_refs", set(s["source_id"] for s in manifest["sources"]) | set(s.get("source_id") for s in spec.get("source_locators", []) if isinstance(s, dict)))
    candidates = validate_candidates(case, domains, constraints, currency)
    metrics, scalar, normalized_weights = validate_metrics_and_weights(spec)
    sources, locator_uncertainties = spec_public_sources(manifest, spec)
    known_sources = {s["source_id"] for s in sources}
    file_backed_sources = {s["source_id"] for s in manifest.get("sources", [])}
    validate_nested_source_refs(spec, known_sources)
    # Re-check references after combining manifest and locator sources.
    for metric in metrics:
        source_reference_check(metric["source_refs"], f"metric {metric['metric_id']}.source_refs", known_sources)
    observations, cost_model = validate_observations(spec, candidates, metrics, domains, constraints, known_sources, file_backed_sources, synthetic)
    search = spec["search"]
    cap_raw = search.get("max_enumerated_points", 512)
    if isinstance(cap_raw, bool) or not isinstance(cap_raw, int) or not 8 <= cap_raw <= 100000:
        raise InputError("search.max_enumerated_points must be an integer in [8,100000]")
    batch_raw = search.get("batch_size", 1)
    if isinstance(batch_raw, bool) or not isinstance(batch_raw, int) or not 1 <= batch_raw <= 32:
        raise InputError("search.batch_size must be an integer in [1,32]")
    max_rounds = search.get("max_rounds", 3)
    if isinstance(max_rounds, bool) or not isinstance(max_rounds, int) or max_rounds < 1:
        raise InputError("search.max_rounds must be an integer >=1")
    stop_raw = spec.get("stop_criteria")
    if not isinstance(stop_raw, dict):
        raise InputError("stop_criteria must be an object")
    stable_rounds_raw = stop_raw.get("stable_rounds", 2)
    if isinstance(stable_rounds_raw, bool) or not isinstance(stable_rounds_raw, int):
        raise InputError("stop_criteria.stable_rounds must be an integer in [0,20]")
    if search.get("next_point_rule", "maximin") != "maximin":
        raise InputError("Only the explicitly documented search.next_point_rule='maximin' is supported")
    stop_config = {
        "max_rounds": max_rounds,
        "stable_rounds": stable_rounds_raw,
        "min_utility_gain": nonnegative(stop_raw.get("min_utility_gain"), "stop_criteria.min_utility_gain"),
        "target_rule": "maximize: value>=target-acceptable_tolerance; minimize: value<=target+acceptable_tolerance; all metrics required",
    }
    if stop_config["stable_rounds"] < 0 or stop_config["stable_rounds"] > 20:
        raise InputError("stop_criteria.stable_rounds must be an integer in [0,20]")
    total_grid = math.prod(d["size"] for d in domains)
    indices, enumeration_method = enumerated_indices(total_grid, cap_raw, [c["parameters"] for c in candidates], domains)
    feasible_points: List[Dict[str, Any]] = []
    excluded_points = []
    for index in indices:
        point = point_at(index, domains)
        violations = constraint_violations(point, constraints)
        if violations:
            excluded_points.append({"point_key_sha256": sha256_bytes(point_key(point).encode("utf-8")), "violations": violations})
        else:
            feasible_points.append(point)
    enumeration = {
        "method": enumeration_method, "total_grid_size": total_grid,
        "max_enumerated_points": cap_raw, "examined_grid_points": len(indices),
        "feasible_examined_points": len(feasible_points), "constraint_excluded_points": len(excluded_points),
        "complete_enumeration": len(indices) == total_grid,
        "selected_indices_sha256": sha256_bytes(",".join(str(i) for i in indices).encode("ascii")),
        "subset_rule": "candidate seeds plus equal fractional mixed-radix positions; deterministic duplicate fill" if len(indices) < total_grid else "all points in lexicographic mixed-radix order",
        "excluded_examples": excluded_points[:20],
    }
    cumulative_cost = Decimal("0")
    cumulative_days = Decimal("0")
    admitted: List[Dict[str, Any]] = []
    rounds: List[Dict[str, Any]] = []
    round_scoring: List[Dict[str, Any]] = []
    final_pareto: Dict[str, Any] = {"layers": [], "dominators": {}, "normalization_ranges": {}, "scores": {}}
    for round_no in sorted({o["round"] for o in observations}):
        round_obs = [o for o in observations if o["round"] == round_no]
        entries = []
        for obs in round_obs:
            cost = dec(obs["total_cost"], "observation cost")
            days = dec(obs["est_days"], "observation days")
            would_be_cost = cumulative_cost + cost
            would_be_days = cumulative_days + days
            exclusions = []
            if obs["hard_constraint_violations"]:
                exclusions.append("hard_constraint_violation")
            if would_be_cost > budget or would_be_days > deadline:
                exclusions.append("resource_cap_exceeded")
            within = not exclusions
            record = dict(obs)
            # Rejected comparisons stay visible, but only admitted execution consumes the path.
            record["planned_cumulative_cost"] = dstr(would_be_cost if within else cumulative_cost)
            record["planned_cumulative_days"] = dstr(would_be_days if within else cumulative_days)
            record["would_be_cumulative_cost"] = dstr(would_be_cost)
            record["would_be_cumulative_days"] = dstr(would_be_days)
            record["admitted_to_budget_path"] = within
            record["admission_exclusions"] = exclusions
            if within:
                cumulative_cost = would_be_cost
                cumulative_days = would_be_days
                admitted.append(obs)
            entries.append(record)
        eligible = [o for o in admitted if response_complete(o, metrics)]
        unranked = [o["observation_id"] for o in admitted if not response_complete(o, metrics)]
        layers, dominators = pareto_layers(eligible, metrics, scalar)
        scoring = score_observations(eligible, metrics, scalar, normalized_weights)
        final_pareto = {"layers": layers, "dominators": dominators, **scoring, "unranked_missing_responses": unranked}
        best_oid = scoring.get("best_observation_id")
        best_utility = scoring["scores"][best_oid]["utility"] if best_oid else None
        round_scoring.append({"round": round_no, "best_utility": best_utility})
        rounds.append({
            "round": round_no, "evaluations": entries,
            "eligible_for_response_ranking": [o["observation_id"] for o in eligible],
            "unranked_missing_responses": unranked,
            "pareto_layers": layers, **scoring,
            "planned_cumulative_cost": dstr(cumulative_cost), "planned_cumulative_days": dstr(cumulative_days),
            "planned_budget_cap": dstr(budget), "planned_deadline_days": dstr(deadline),
            "note": "Values are supplied comparisons; only admissible evaluations consume the prospective execution path. Rejected rows retain their own cost and would-be arithmetic.",
        })
    eligible = [o for o in admitted if response_complete(o, metrics)]
    if not rounds:
        final_pareto = {
            "layers": [], "dominators": {}, "normalization_ranges": {}, "scores": {},
            "unranked_missing_responses": [], "rounds_without_observations": True,
        }
    best = None
    if final_pareto.get("best_observation_id"):
        best = next(o for o in eligible if o["observation_id"] == final_pareto["best_observation_id"])
    remaining_budget = budget - cumulative_cost
    remaining_days = deadline - cumulative_days
    stop_codes: List[str] = []
    stop_reasons: List[str] = []
    if not feasible_points:
        stop_codes.append("no_feasible_point" if enumeration["complete_enumeration"] else "no_feasible_point_in_bounded_subset")
        stop_reasons.append("Hard constraints excluded every examined point; do not relax safety/equipment constraints automatically.")
    target_met = target_status(best, metrics)["all_met"] if best else False
    if target_met:
        if any(v["basis"] != "measured" for v in best["responses"].values()):
            stop_codes.append("synthetic_or_assumed_targets_only")
            stop_reasons.append("Scenario values meet arithmetic targets but are not measured stopping evidence.")
        else:
            stop_codes.append("quality_targets_met")
            stop_reasons.append("All measured response targets met within declared tolerances.")
    stable, stable_reason = target_round_stability(round_scoring, stop_config)
    if stable and best and all(v["basis"] == "measured" for v in best["responses"].values()):
        stop_codes.append("utility_stable")
        stop_reasons.append(stable_reason)
    last_round = max((o["round"] for o in observations), default=0)
    if last_round >= max_rounds and not stop_codes:
        stop_codes.append("max_rounds_reached")
        stop_reasons.append(f"Supplied rounds reached explicit cap {max_rounds}.")
    can_propose = not stop_codes and bool(feasible_points)
    next_points = choose_next_points(
        feasible_points, observations, domains, cost_model,
        max(Decimal("0"), remaining_budget), max(Decimal("0"), remaining_days), batch_raw,
    ) if can_propose else []
    if not stop_codes:
        if cost_model is None:
            stop_codes.append("missing_evaluation_cost_model")
            stop_reasons.append("Cannot bound a new point without an explicit per-point cost/time model.")
        elif remaining_budget < dec(cost_model["total_cost"], "next cost") or remaining_days < dec(cost_model["est_days"], "next days"):
            stop_codes.append("budget_or_deadline_exhausted")
            stop_reasons.append("No complete next evaluation fits the remaining prospective budget/deadline.")
        elif not next_points:
            used = {point_key(o["parameters"]) for o in observations}
            unused = [p for p in feasible_points if point_key(p) not in used]
            if not unused:
                stop_codes.append("finite_domain_exhausted" if enumeration["complete_enumeration"] else "bounded_subset_exhausted")
                stop_reasons.append("No unevaluated feasible point remains in the documented search set.")
            else:
                stop_codes.append("next_points_not_budget_feasible")
                stop_reasons.append("Unevaluated points exist, but the batch cannot fit remaining resources.")
        else:
            stop_codes.append("awaiting_next_round")
            stop_reasons.append("Next point(s) are proposed; their responses remain unknown until measurement.")
    trace = {
        "schema_version": TRACE_SCHEMA, "tool_version": VERSION, "case_id": case_id,
        "synthetic_example": synthetic,
        "research_goal": case["research_goal"],
        "search_spec_sha256": sha256_bytes(canonical_json({k: v for k, v in spec.items() if k != "_currency"}).encode("utf-8")),
        "parameter_domains": [domain_public(d) for d in domains],
        "hard_constraints": constraints,
        "enumeration": enumeration,
        "multiobjective_method": {
            "dominance": "Pareto over all response metrics plus cost and est_days; per-objective tolerances; incomplete responses unranked",
            "scalarization": scalar,
        },
        "rounds": rounds,
        "final_pareto": final_pareto,
        "next_points": next_points,
        "stop": {
            "codes": stop_codes, "primary_code": stop_codes[0],
            "reasons": stop_reasons, "configuration": {**stop_config, "min_utility_gain": dstr(stop_config["min_utility_gain"])},
        },
        "budget": {
            "currency": currency, "budget_cap": dstr(budget), "deadline_days": dstr(deadline),
            "planned_cumulative_cost": dstr(cumulative_cost), "planned_cumulative_days": dstr(cumulative_days),
            "remaining_cost": dstr(remaining_budget), "remaining_days": dstr(remaining_days),
            "admitted_evaluation_count": len(admitted),
            "rejected_evaluation_count": len(observations) - len(admitted),
            "all_listed_evaluations_would_be_cost": dstr(sum((dec(o["total_cost"], "observation cost") for o in observations), Decimal("0"))),
            "all_listed_evaluations_would_be_days": dstr(sum((dec(o["est_days"], "observation days") for o in observations), Decimal("0"))),
            "semantics": "prospective execution arithmetic over admitted evaluations only; rejected comparisons never consume remaining resources; not actual spend, booking, or procurement",
        },
        "predictive_model": {
            "used": False, "reason": "No fitted surrogate is claimed; all next-point responses are explicitly unknown.",
        },
    }
    # Candidate assessment is always exactly three rows and uses Decimal-checked totals.
    first_obs_by_plan: Dict[str, List[Dict[str, Any]]] = {}
    for obs in admitted:
        if obs.get("plan_id"):
            first_obs_by_plan.setdefault(obs["plan_id"], []).append(obs)
    layer_by_oid = {oid: i + 1 for i, layer in enumerate(final_pareto.get("layers", [])) for oid in layer}
    candidate_assessment = []
    for candidate in candidates:
        oids = [o["observation_id"] for o in first_obs_by_plan.get(candidate["plan_id"], [])]
        scored = [oid for oid in oids if oid in final_pareto.get("scores", {})]
        best_oid = max(scored, key=lambda oid: dec(final_pareto["scores"][oid]["utility"], "utility")) if scored else None
        obs = next((o for o in admitted if o["observation_id"] == best_oid), None)
        candidate_assessment.append({
            **candidate,
            "individually_budget_feasible": dec(candidate["total_cost"], "cost") <= budget and dec(candidate["est_days"], "days") <= deadline,
            "observation_ids": oids,
            "representative_observation_id": best_oid,
            "responses": obs["responses"] if obs else {m["metric_id"]: {"value": None, "basis": "unmeasured", "unit": m["unit"]} for m in metrics},
            "pareto_layer": layer_by_oid.get(best_oid),
            "weighted_utility": final_pareto["scores"][best_oid]["utility"] if best_oid else None,
            "dominated_by": final_pareto.get("dominators", {}).get(best_oid, []) if best_oid else [],
            "ranking_status": "ranked_on_supplied_values" if best_oid else "unranked_missing_or_infeasible_responses",
        })

    def public_observation(obs: Optional[Dict[str, Any]]) -> Optional[Dict[str, Any]]:
        if obs is None:
            return None
        return {
            "observation_id": obs["observation_id"], "plan_id": obs.get("plan_id"),
            "parameters": obs["parameters"], "responses": obs["responses"],
            "total_cost": obs["total_cost"], "est_days": obs["est_days"],
            "target_status": target_status(obs, metrics),
            "recommendation_scope": "best_supplied_observation_under_explicit_weights_not_global_optimum",
        }

    steps = spec.get("experimental_steps", [])
    controls = spec.get("controls", [])
    variables = spec.get("variables", [])
    risks = spec.get("risks", [])
    confirmations = spec.get("expert_confirmations", [])
    plan = {
        "schema_version": "budgeted-search-plan/1.0", "tool_version": VERSION,
        "case_id": case_id, "synthetic_example": synthetic,
        "completion_scope": "machine_checkable_planning_and_search_only_not_experimental_completion",
        "research_goal": case["research_goal"],
        "hypotheses": spec.get("hypotheses", []),
        "assumptions": spec.get("assumptions", []),
        "variables": variables, "controls": controls,
        "parameter_domains": [domain_public(d) for d in domains],
        "hard_constraints": constraints,
        "best_supplied_observation": public_observation(best),
        "next_experiments": next_points,
        "response_metrics": metrics,
        "experimental_steps": steps if isinstance(steps, list) else [],
        "round_protocol": {
            "batch_size": batch_raw, "max_rounds": max_rounds,
            "next_point_rule": search.get("next_point_rule", "maximin"),
            "replicate_policy": search.get("replicate_policy", "unspecified_requires_expert_confirmation"),
            "randomization_blocking": search.get("randomization_blocking", "unspecified_requires_expert_confirmation"),
            "measurement_blinding": search.get("measurement_blinding", "not_specified"),
            "data_return_schema": "For each executed point return actual parameters, response value/unit/basis=measured, source_refs, cost, days, deviations; never replace missing values with predictions.",
        },
        "resource_contract": rc,
        "next_point_cost_model": cost_model,
        "budget_trace": trace["budget"],
        "stop": trace["stop"], "risks": risks,
        "expert_confirmations": confirmations,
        "approval_gate": "Do not commence execution until applicable safety, ethics, equipment, booking, price, and expert confirmations are resolved. Prospective constraints are not approvals.",
        "source_locators": spec.get("source_locators", []),
    }

    uncertainties: List[str] = list(locator_uncertainties)
    uncertainties.extend([
        "Costs, days, equipment bookings and resource prices are prospective planning inputs, not actual expenditure or vendor confirmation.",
        "No future measured responses are generated; weighted utility is a decision rule over supplied values, not proof of scientific optimality.",
    ])
    if not enumeration["complete_enumeration"]:
        uncertainties.append(f"Only {len(indices)} of {total_grid} grid points were examined under the deterministic cap; absence of a feasible point is subset-local.")
    if synthetic:
        uncertainties.append("SYNTHETIC EXAMPLE: every response labelled synthetic_example is invented solely for algorithm demonstration and is not benchmark or laboratory evidence.")
    assumed = [o["observation_id"] for o in eligible if any(v["basis"] != "measured" for v in o["responses"].values())]
    if assumed:
        uncertainties.append("Scenario/assumed responses affect rankings for observation IDs: " + ", ".join(sorted(assumed)))
    missing = [o["observation_id"] for o in admitted if not response_complete(o, metrics)]
    if missing:
        uncertainties.append("Missing responses prevent multiobjective ranking for observation IDs: " + ", ".join(sorted(missing)))
    extraction_failed = False
    for source in manifest.get("sources", []):
        extraction = source.get("pdf_extraction")
        if extraction and (extraction.get("returncode") != 0 or extraction.get("text_nonempty") is False):
            extraction_failed = True
            uncertainties.append(f"PDF text extraction unavailable/failed/empty for {source['source_id']}: {source['path']}")
    partial_reasons = []
    if extraction_failed:
        partial_reasons.append("one or more supplied PDFs could not be text-extracted; relevant grounding remains unverified")
    if synthetic:
        partial_reasons.append("synthetic demonstration is not a formal case result")
    if assumed or not eligible:
        partial_reasons.append("no fully measured, budget-admitted, response-complete observation set")
    if not feasible_points or not best:
        partial_reasons.append("no measured best observed selection is available")
    critical_sections = {
        "hypotheses": spec.get("hypotheses", []),
        "experimental_steps": steps,
        "controls": controls,
        "variables": variables,
        "risks": risks,
        "expert_confirmations": confirmations,
        "response_metrics": metrics,
        "round_protocol": plan["round_protocol"],
    }
    for label, value in critical_sections.items():
        if label in {"experimental_steps", "controls", "variables", "risks", "expert_confirmations", "hypotheses"} and (not isinstance(value, list) or not value):
            partial_reasons.append(f"{label} missing or empty")
        if contains_todo(value):
            partial_reasons.append(f"{label} still contains a TODO placeholder")
    if locator_uncertainties:
        partial_reasons.append("source locators still contain TODO/unspecified locator or support grounding")
    if stop_codes[0] in {"no_feasible_point", "no_feasible_point_in_bounded_subset", "missing_evaluation_cost_model", "next_points_not_budget_feasible", "budget_or_deadline_exhausted"}:
        partial_reasons.append(stop_reasons[0])
    validation = {
        "valid_decimal_domains_and_candidate_grids": True,
        "cost_item_subtotals_and_totals_exact": True,
        "candidate_plan_count": 3,
        "complete_enumeration": enumeration["complete_enumeration"],
        "feasible_examined_point_count": len(feasible_points),
        "fully_response_complete_budget_admitted_observation_count": len(eligible),
        "dynamic_contract_fields": {},
        "partial_reasons": list(dict.fromkeys(partial_reasons)),
        "artifact_hashes": {},
        "checks_not_performed": ["physical experiment", "vendor quote confirmation", "equipment booking", "safety or ethics approval"],
    }
    change_log = [
        {"change": "bootstrap", "detail": "Read actual case/task/material paths; hashed sources; ran pdftotext -layout when available; saved early partial result."},
        {"change": "grounded_spec", "detail": "Validated Agent-supplied hypotheses, constraints, metrics, sources, response basis, round and stopping rules without inventing responses."},
        {"change": "evaluate", "detail": "Enumerated deterministic finite set, checked Decimal grids/costs, computed Pareto layers and normalized weighted trade-offs, selected next maximin point(s) within remaining resources."},
        {"change": "artifacts", "detail": "Wrote search_trace.json, plan.json, plan.md, tradeoff.svg and result.json deterministically."},
    ]
    known_values = {
        "case_id": case_id, "revised_plan": plan, "candidate_assessment": candidate_assessment,
        "validation": validation, "status": "partial", "uncertainty": list(dict.fromkeys(uncertainties + partial_reasons)),
        "sources": sources, "change_log": change_log, "confirmation_items": confirmations,
    }
    result: Dict[str, Any] = {}
    for field in required_fields(case):
        if field in known_values:
            result[field] = known_values[field]
        else:
            marker = {"status": "partial", "reason": f"No handler for dynamic required field {field!r}; not silently invented."}
            result[field] = marker
            validation["dynamic_contract_fields"][field] = "unhandled_partial"
            partial_reasons.append(f"unknown required output field: {field}")
        if field in KNOWN_FIELDS:
            validation["dynamic_contract_fields"][field] = "handled"
    result["status"] = "partial" if partial_reasons else "complete"
    validation["partial_reasons"] = list(dict.fromkeys(partial_reasons))
    result["uncertainty"] = list(dict.fromkeys(uncertainties + validation["partial_reasons"]))
    if "validation" in result:
        result["validation"] = validation
    output.mkdir(parents=True, exist_ok=True)
    write_json(work / "search_trace.json", trace)
    write_json(output / "search_trace.json", trace)
    write_json(work / "plan.json", plan)
    write_json(output / "plan.json", plan)
    markdown = render_plan_markdown(plan, candidate_assessment, rounds, metrics, sources, result["status"])
    write_text(work / "plan.md", markdown)
    write_text(output / "plan.md", markdown)
    svg = render_svg(trace, metrics, observations, next_points)
    write_text(work / "tradeoff.svg", svg)
    write_text(output / "tradeoff.svg", svg)
    for name in ARTIFACT_NAMES:
        validation["artifact_hashes"][name] = sha256_file(output / name)
    # Re-write result after hashes are final. result.json intentionally has no self-hash.
    write_json(work / "result.json", result)
    write_json(output / "result.json", result)
    return result


def value_cell(observation: Dict[str, Any], mid: str) -> str:
    response = observation["responses"][mid]
    return f"{response['value']} {response['unit']} ({response['basis']})" if response["value"] is not None else "未测量"


def render_plan_markdown(plan: Dict[str, Any], candidates: Sequence[Dict[str, Any]], rounds: Sequence[Dict[str, Any]], metrics: Sequence[Dict[str, Any]], sources: Sequence[Dict[str, Any]], status: str) -> str:
    synthetic = plan["synthetic_example"]
    lines = [
        "# 预算约束有限域多目标实验搜索计划",
        "",
        "> **SYNTHETIC / 合成演示：响应值仅用于算法验证，不得作为实验事实。**" if synthetic else "> 本文件是实验规划，不是已执行实验、供应商报价、预约或安全批准。",
        "",
        f"- case_id：`{plan['case_id']}`",
        f"- 结果状态：`{status}`；范围：{plan['completion_scope']}",
        f"- 研究目标：{plan['research_goal']}",
        f"- 停止：`{plan['stop']['primary_code']}` — {'；'.join(plan['stop']['reasons'])}",
        "",
        "## 1. 建议与下一轮开机参数",
        "",
    ]
    best = plan["best_supplied_observation"]
    if best:
        lines += [
            f"当前按明确权重选出的已给值方案：`{best['observation_id']}`；这只是 `best_supplied_observation`，不是全局最优或未来响应承诺。",
            "", "参数：" + "，".join(f"`{k}={v}`" for k, v in best["parameters"].items()),
            "响应：" + "；".join(value_cell(best, m["metric_id"]) for m in metrics), "",
        ]
    else:
        lines += ["没有可用于响应排序的完整已接纳观测；不能声称存在最优方案。", ""]
    if plan["next_experiments"]:
        for i, point in enumerate(plan["next_experiments"], 1):
            lines.append(f"下一轮点 {i}：" + "，".join(f"`{k}={v}`" for k, v in point["parameters"].items()))
            lines.append(f"  - 增量估计成本 `{point['estimated_incremental_cost']}`，估计 `{point['estimated_incremental_days']}` 天；响应：**未测量**。")
        lines.append("")
    else:
        lines += ["本轮没有可安全/可负担地建议的新点；先处理停止原因，不自动放宽约束。", ""]
    lines += ["## 2. 响应定义与判读", "", "| 指标 | 单位 | 方向 | 目标 | 可接受容差 | 测量方法 | 判读规则 |", "|---|---|---|---|---|---|---|"]
    for m in metrics:
        lines.append(f"| {m['name']} (`{m['metric_id']}`) | {m['unit']} | {m['direction']} | {m['target']} | {m['acceptable_tolerance']} | {m['measurement_method']} | {m['acceptance_rule']} |")
    lines += ["", "## 3. 三个版本化候选的 Decimal 成本与响应比较", "", "| plan_id / version | 参数 | 总成本 | 天数 | 单独预算可行 | Pareto层 | utility | 排序状态 |", "|---|---|---:|---:|---|---:|---:|---|"]
    for c in candidates:
        params = ", ".join(f"{k}={v}" for k, v in c["parameters"].items())
        lines.append(f"| {c['plan_id']} / {c['version']} | {params} | {c['total_cost']} | {c['est_days']} | {c['individually_budget_feasible'] and not c['hard_constraint_violations']} | {c['pareto_layer'] or '—'} | {c['weighted_utility'] or '—'} | {c['ranking_status']} |")
        for item in c["cost_items"]:
            lines.append(f"|  | 成本项 {item['item']} | {item['unit_price']} × {item['quantity']} = {item['subtotal']} |  |  |  |  |  |")
    lines += ["", "## 4. 变量、对照和执行步骤", "", "### 变量", "", "```json", json.dumps(plan["variables"], ensure_ascii=False, indent=2), "```", "", "### 对照", "", "```json", json.dumps(plan["controls"], ensure_ascii=False, indent=2), "```", "", "### 步骤", ""]
    for i, step in enumerate(plan["experimental_steps"], 1):
        lines.append(f"{i}. {step if isinstance(step, str) else canonical_json(step)}")
    lines += ["", "每轮设置：", "", "```json", json.dumps(plan["round_protocol"], ensure_ascii=False, indent=2), "```", "", "## 5. 逐轮成本、响应和停止轨迹", "", "只有 `admitted=true` 的 evaluation 才增加 planned cumulative cost/days；违规或超资源行保留自身成本及 would-be 算术，但不会消耗执行预算。", "", "| round | observation | 自身成本/天数 | planned cumulative cost/days | would-be cumulative cost/days | admitted | 排除原因 |", "|---:|---|---:|---:|---:|---|---|"]
    for rnd in rounds:
        for o in rnd["evaluations"]:
            lines.append(f"| {rnd['round']} | {o['observation_id']} | {o['total_cost']} / {o['est_days']} | {o['planned_cumulative_cost']} / {o['planned_cumulative_days']} | {o['would_be_cumulative_cost']} / {o['would_be_cumulative_days']} | {str(o['admitted_to_budget_path']).lower()} | {', '.join(o['admission_exclusions']) or '—'} |")
    lines += ["", f"预算轨迹：`{json.dumps(plan['budget_trace'], ensure_ascii=False)}`", "", "完整逐目标归一化、Pareto 层、支配关系和 stopping 配置见 `search_trace.json`，不要只按表中 utility 推断科学最优。", "", "## 6. 风险、异常和确认门", ""]
    for risk in plan["risks"]:
        lines.append(f"- {risk if isinstance(risk, str) else canonical_json(risk)}")
    lines += ["", plan["approval_gate"], ""]
    for item in plan["expert_confirmations"]:
        lines.append(f"- [ ] {item if isinstance(item, str) else canonical_json(item)}")
    lines += ["", "## 7. 来源定位与限制", ""]
    for source in sources:
        lines.append(f"- `{source.get('source_id')}` `{source.get('path')}`；SHA-256 `{source.get('sha256', 'unknown')}`。定位：`{json.dumps(source.get('locators', []), ensure_ascii=False)}`")
    lines += ["", "缺失响应不参与响应 Pareto 比较；未预测下一轮响应。成本与时间均为前瞻性估计。安全阈值不得由搜索算法自动放宽。", ""]
    return "\n".join(lines)


def fnum(value: Decimal) -> float:
    # Presentation only. All selection and validation has already used Decimal.
    return float(value)


def render_svg(trace: Dict[str, Any], metrics: Sequence[Dict[str, Any]], observations: Sequence[Dict[str, Any]], next_points: Sequence[Dict[str, Any]]) -> str:
    width, height = 1200, 780
    primary = metrics[0]
    mid = primary["metric_id"]
    scored_ids = set(trace["final_pareto"].get("scores", {}))
    drawable = [o for o in observations if o["observation_id"] in scored_ids]
    cost_cap = dec(trace["budget"]["budget_cap"], "budget")
    xs = [fnum(dec(o["total_cost"], "cost")) for o in drawable] + [0.0, fnum(cost_cap)]
    ys = [fnum(dec(o["responses"][mid]["value"], mid)) for o in drawable]
    if not ys:
        ys = [0.0, 1.0]
    xmin, xmax = min(xs), max(xs)
    ymin, ymax = min(ys), max(ys)
    if xmax == xmin:
        xmax = xmin + 1.0
    if ymax == ymin:
        ymax = ymin + 1.0
    xpad, ypad = (xmax - xmin) * 0.08, (ymax - ymin) * 0.10
    xmin, xmax = max(0.0, xmin - xpad), xmax + xpad
    ymin, ymax = ymin - ypad, ymax + ypad
    left = (75, 760, 90, 465)
    right = (825, 1140, 90, 465)

    def sx(v: float, box: Tuple[int, int, int, int], lo: float, hi: float) -> float:
        return box[0] + (v - lo) / (hi - lo) * (box[1] - box[0])

    def sy(v: float, box: Tuple[int, int, int, int], lo: float, hi: float) -> float:
        return box[3] - (v - lo) / (hi - lo) * (box[3] - box[2])

    layer_by_id = {oid: i + 1 for i, layer in enumerate(trace["final_pareto"].get("layers", [])) for oid in layer}
    colors = {1: "#007c78", 2: "#d47a1f", 3: "#64748b"}
    parts = [
        '<?xml version="1.0" encoding="UTF-8"?>',
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{width}" height="{height}" viewBox="0 0 {width} {height}" role="img" aria-labelledby="title desc">',
        '<title id="title">Budgeted multiobjective search trade-off and trajectory</title>',
        '<desc id="desc">Text SVG generated deterministically from supplied response values. No future response is predicted.</desc>',
        '<rect width="1200" height="780" fill="#f8fafc"/>',
        '<style>text{font-family:Arial,Helvetica,sans-serif;fill:#14213d}.small{font-size:12px}.label{font-size:14px}.head{font-size:22px;font-weight:700}.mono{font-family:monospace;font-size:11px}.axis{stroke:#64748b;stroke-width:1}.grid{stroke:#dbe3ea;stroke-width:1}.pareto{fill:#007c78}.dominated{fill:#d47a1f}</style>',
        f'<text class="head" x="40" y="38">Finite-domain budgeted search — {xml_escape(trace["case_id"])}</text>',
        f'<text class="label" x="40" y="64">{"SYNTHETIC EXAMPLE — NOT MEASURED EVIDENCE" if trace["synthetic_example"] else "Supplied values only; planning trace, not measured future performance"}</text>',
        f'<text class="label" x="75" y="84">Pareto trade-off: cost vs {xml_escape(primary["name"])} [{xml_escape(mid)}]</text>',
        f'<text class="label" x="825" y="84">Search trajectory: best weighted utility by supplied round</text>',
    ]
    # Trade-off grid and ticks.
    for j in range(5):
        xv = xmin + (xmax - xmin) * j / 4
        x = sx(xv, left, xmin, xmax)
        parts.append(f'<line class="grid" x1="{x:.2f}" y1="{left[2]}" x2="{x:.2f}" y2="{left[3]}"/>')
        parts.append(f'<text class="small" text-anchor="middle" x="{x:.2f}" y="485">{xv:.2f}</text>')
        yv = ymin + (ymax - ymin) * j / 4
        y = sy(yv, left, ymin, ymax)
        parts.append(f'<line class="grid" x1="{left[0]}" y1="{y:.2f}" x2="{left[1]}" y2="{y:.2f}"/>')
        parts.append(f'<text class="small" text-anchor="end" x="68" y="{y + 4:.2f}">{yv:.3g}</text>')
    parts.append(f'<rect x="{left[0]}" y="{left[2]}" width="{left[1]-left[0]}" height="{left[3]-left[2]}" fill="none" class="axis"/>')
    capx = fnum(cost_cap)
    if xmin <= capx <= xmax:
        x = sx(capx, left, xmin, xmax)
        parts += [f'<line x1="{x:.2f}" y1="90" x2="{x:.2f}" y2="465" stroke="#c2414b" stroke-dasharray="7 5"/>', f'<text class="small" x="{x + 5:.2f}" y="108" fill="#c2414b">budget cap</text>']
    chronological = sorted(drawable, key=lambda o: (o["round"], o["observation_id"]))
    points = [(sx(fnum(dec(o["total_cost"], "cost")), left, xmin, xmax), sy(fnum(dec(o["responses"][mid]["value"], mid)), left, ymin, ymax)) for o in chronological]
    if len(points) > 1:
        parts.append('<polyline points="' + " ".join(f"{x:.2f},{y:.2f}" for x, y in points) + '" fill="none" stroke="#7c8da6" stroke-width="1.5" stroke-dasharray="3 3"/>')
    for i, obs in enumerate(chronological):
        x, y = points[i]
        layer = layer_by_id.get(obs["observation_id"], 9)
        color = colors.get(layer, "#64748b")
        parts.append(f'<circle cx="{x:.2f}" cy="{y:.2f}" r="6" fill="{color}" stroke="white" stroke-width="1"/>')
        parts.append(f'<text class="mono" x="{x + 8:.2f}" y="{y - 7:.2f}">r{obs["round"]} L{layer}</text>')
    if not drawable:
        parts.append('<text class="label" x="260" y="280">No complete numeric responses: ranking unavailable</text>')
    parts += [
        '<text class="label" text-anchor="middle" x="417" y="515">prospective total cost</text>',
        f'<text class="label" transform="translate(22,280) rotate(-90)" text-anchor="middle">{xml_escape(primary["name"])} ({xml_escape(primary["unit"])})</text>',
        '<circle cx="86" cy="544" r="6" class="pareto"/><text class="small" x="99" y="548">Pareto layer 1</text>',
        '<circle cx="235" cy="544" r="6" class="dominated"/><text class="small" x="248" y="548">later Pareto layers</text>',
        '<text class="small" x="75" y="575">Dashed grey = supplied-round chronology. Missing responses are not plotted or ranked.</text>',
    ]
    # Round utility panel.
    round_rows = trace["rounds"]
    utilities = [(r["round"], fnum(dec(r["scores"][r["best_observation_id"]]["utility"], "utility"))) for r in round_rows if r.get("best_observation_id")]
    if utilities:
        umin, umax = min(v for _, v in utilities), max(v for _, v in utilities)
        umin, umax = min(0.0, umin), max(1.0, umax)
        if umax == umin:
            umax = umin + 1.0
        rmin, rmax = min(r for r, _ in utilities), max(r for r, _ in utilities)
        if rmax == rmin:
            rmin, rmax = rmin - 0.5, rmax + 0.5
        for j in range(5):
            uv = umin + (umax - umin) * j / 4
            y = sy(uv, right, umin, umax)
            parts.append(f'<line class="grid" x1="{right[0]}" y1="{y:.2f}" x2="{right[1]}" y2="{y:.2f}"/>')
            parts.append(f'<text class="small" text-anchor="end" x="817" y="{y + 4:.2f}">{uv:.2f}</text>')
        coords = [(sx(r, right, rmin, rmax), sy(v, right, umin, umax)) for r, v in utilities]
        if len(coords) > 1:
            parts.append('<polyline points="' + " ".join(f"{x:.2f},{y:.2f}" for x, y in coords) + '" fill="none" stroke="#007c78" stroke-width="2"/>')
        for (rnd, utility), (x, y) in zip(utilities, coords):
            parts += [f'<circle cx="{x:.2f}" cy="{y:.2f}" r="6" class="pareto"/>', f'<text class="small" text-anchor="middle" x="{x:.2f}" y="{y - 12:.2f}">r{rnd}: {utility:.3f}</text>']
    else:
        parts.append('<text class="label" x="845" y="280">No utility without complete responses</text>')
    parts.append(f'<rect x="{right[0]}" y="{right[2]}" width="{right[1]-right[0]}" height="{right[3]-right[2]}" fill="none" class="axis"/>')
    parts += [
        '<text class="label" text-anchor="middle" x="982" y="500">supplied observation round</text>',
        '<rect x="55" y="610" width="1090" height="135" rx="8" fill="#eef4f7" stroke="#cbd5e1"/>',
        f'<text class="label" x="75" y="638">Stop: {xml_escape(trace["stop"]["primary_code"])}</text>',
        f'<text class="small" x="75" y="661">{xml_escape(" | ".join(trace["stop"]["reasons"]))}</text>',
        f'<text class="small" x="75" y="684">Enumeration: {trace["enumeration"]["method"]}; examined {trace["enumeration"]["examined_grid_points"]} / {trace["enumeration"]["total_grid_size"]}; feasible {trace["enumeration"]["feasible_examined_points"]}</text>',
        f'<text class="small" x="75" y="707">Next: {len(next_points)} point(s), responses UNKNOWN; cumulative planned cost {xml_escape(trace["budget"]["planned_cumulative_cost"])} / cap {xml_escape(trace["budget"]["budget_cap"])} {xml_escape(trace["budget"]["currency"])}</text>',
        '<text class="small" x="75" y="730">Weights/tolerances and every dominance relation are recorded in search_trace.json.</text>',
        '</svg>',
    ]
    return "\n".join(parts) + "\n"


def template_for(case: Dict[str, Any], manifest: Dict[str, Any]) -> Dict[str, Any]:
    case_id, rc, budget, deadline, currency = case_basics(case)
    # Domain/candidate Decimal validation is intentionally performed during bootstrap too.
    constraints: List[Any] = []
    domains = normalize_domains(case)
    candidates = validate_candidates(case, domains, constraints, currency)
    candidate_responses = {c["plan_id"]: {} for c in candidates}
    return {
        "schema_version": SPEC_SCHEMA, "case_id": case_id,
        "hypotheses": [{"id": "H1", "statement": "TODO: source-grounded falsifiable hypothesis", "source_refs": []}],
        "assumptions": [{"id": "A1", "statement": "Costs/days are prospective organizer resource-contract values, not vendor quotes/bookings."}],
        "variables": [{"name": d["name"], "role": "factor", "unit": d["unit"], "source_refs": []} for d in domains],
        "controls": [{"id": "TODO_CONTROL", "parameters_or_condition": "TODO grounded control", "purpose": "TODO"}],
        "response_metrics": [{
            "metric_id": "TODO_PRIMARY_RESPONSE", "name": "TODO", "unit": "TODO",
            "direction": "maximize", "target": "0", "acceptable_tolerance": "0",
            "dominance_tolerance": "0", "measurement_method": "TODO instrument, sample preparation and calculation",
            "acceptance_rule": "TODO explicit replicate/QC acceptance", "source_refs": [],
        }],
        "objectives": [{"metric_id": "TODO_PRIMARY_RESPONSE", "weight": "0.7"}],
        "scalarization": {"cost_weight": "0.2", "time_weight": "0.1", "cost_tolerance": "0", "time_tolerance": "0"},
        "hard_constraints": [],
        "candidate_responses": candidate_responses,
        "observations": [],
        "search": {
            "max_enumerated_points": 512, "batch_size": 1, "max_rounds": 3,
            "next_point_rule": "maximin",
            "replicate_policy": "TODO e.g. independent biological/technical replicates; define before execution",
            "randomization_blocking": "TODO define run order randomization and batch/block controls",
            "measurement_blinding": "TODO where feasible",
            "per_point_cost_model": {
                "currency": currency, "cost_items": [], "total_cost": "0", "est_days": "0",
            },
        },
        "stop_criteria": {"stable_rounds": 2, "min_utility_gain": "0.01"},
        "experimental_steps": ["TODO: executable source-grounded preparation, control, treatment, measurement and QC steps"],
        "risks": [{"risk": "TODO", "trigger": "TODO", "action": "pause/quarantine/do not relax safety bounds; expert review"}],
        "expert_confirmations": ["Confirm equipment range/booking, resource prices, safety/ethics and domain-specific protocol before execution."],
        "source_locators": [{
            "source_id": s["source_id"], "path": s["path"], "sha256": s["sha256"],
            "locator": "TODO page/table/section/material line; inspect extracted text, not filenames",
            "supports": "TODO specific parameter/metric/protocol claim", "quote": "",
        } for s in manifest["sources"]],
    }


def early_partial(case: Dict[str, Any], manifest: Dict[str, Any], error: Optional[str] = None) -> Dict[str, Any]:
    case_id = str(case.get("case_id", "UNKNOWN_CASE_ID"))
    fields = required_fields(case)
    uncertainty = [
        "Bootstrap only: responses and final search have not been evaluated.",
        "Prospective prices/bookings are not vendor confirmations; no safety approval or future measurement is implied.",
    ]
    if error:
        uncertainty.append(error)
    known = {
        "case_id": case_id,
        "revised_plan": {"status": "partial", "reason": "Ground and validate search_spec.json, then run evaluate.", "parameters": None},
        "candidate_assessment": [],
        "validation": {"stage": "bootstrap", "status": "partial", "error": error, "source_count": len(manifest.get("sources", []))},
        "status": "partial",
        "uncertainty": uncertainty,
        "sources": [public_source_record(s) for s in manifest.get("sources", [])],
        "change_log": [{"change": "bootstrap", "detail": "Saved honest partial output before search; source manifest and template are in work."}],
        "confirmation_items": ["Expert confirmation required for safety/ethics, equipment range and booking, protocol, and prospective resource prices."],
    }
    result = {}
    for field in fields:
        result[field] = known.get(field, {"status": "partial", "reason": f"Unknown dynamic output field {field!r}; no value invented at bootstrap."})
    result["case_id"] = case_id
    result["status"] = "partial"
    return result


def bootstrap(case_path: Path, task_path: Optional[Path], materials: Optional[Path], work: Path, output: Path) -> None:
    work.mkdir(parents=True, exist_ok=True)
    output.mkdir(parents=True, exist_ok=True)
    case = read_json(case_path)
    # A basic parse is required to guarantee dynamic output fields and a case identity.
    case_basics(case)
    manifest = materialize_sources(case_path, task_path, materials, work)
    partial = early_partial(case, manifest)
    write_json(output / "result.json", partial)
    write_json(work / "result.partial.json", partial)
    template = template_for(case, manifest)
    write_json(work / "search_spec.template.json", template)
    # Do not overwrite an Agent-grounded spec during iterative bootstrap.
    if not (work / "search_spec.json").exists():
        write_json(work / "search_spec.json", template)


def run_evaluation(case_path: Path, spec_path: Path, work: Path, output: Path, synthetic: bool) -> Dict[str, Any]:
    case = read_json(case_path)
    spec = read_json(spec_path)
    work.mkdir(parents=True, exist_ok=True)
    output.mkdir(parents=True, exist_ok=True)
    manifest_path = work / "source_manifest.json"
    if manifest_path.exists():
        loaded = read_json(manifest_path)
        manifest = {"sources": loaded.get("sources", [])}
        if not isinstance(manifest["sources"], list):
            raise InputError("source_manifest.sources must be a list")
        case_sources = [s for s in manifest["sources"] if isinstance(s, dict) and s.get("kind") == "case"]
        if not case_sources or sha256_file(case_path) != case_sources[0].get("sha256"):
            raise InputError("current case.json does not match the bootstrap source hash; rerun bootstrap and review grounding")
        for source in manifest["sources"]:
            if not isinstance(source, dict):
                raise InputError("source_manifest.sources entries must be objects")
            # Portable path is a display locator; only the private runtime path opens files.
            runtime_path = source.get("_resolved_path", source.get("path"))
            path = Path(require_str(runtime_path, "source_manifest runtime source path"))
            expected_hash = require_str(source.get("sha256"), "source_manifest source sha256")
            if not path.is_file():
                raise InputError(f"manifest source is no longer a readable file: {source.get('path')}; rerun bootstrap")
            actual_hash = sha256_file(path)
            if actual_hash != expected_hash:
                raise InputError(f"source content changed since bootstrap: {path}; rerun bootstrap and review grounding")
    else:
        # Still hash actual sources. The preferred runtime path is bootstrap first.
        manifest = materialize_sources(case_path, None, None, work)
        if not (output / "result.json").exists():
            write_json(output / "result.json", early_partial(case, manifest))
    return evaluate_case(case, spec, manifest, work, output, synthetic)


def parser() -> argparse.ArgumentParser:
    base = argparse.ArgumentParser(description=__doc__)
    base.add_argument("--version", action="version", version=VERSION)
    sub = base.add_subparsers(dest="command", required=True)
    b = sub.add_parser("bootstrap", help="hash actual inputs, extract PDFs, save early partial and search spec template")
    b.add_argument("--case", type=Path, default=Path("/input/case.json"))
    b.add_argument("--task", type=Path, default=Path("/input/task.md"))
    b.add_argument("--materials", type=Path, default=Path("/input"), help="material file/directory (default: /input, including direct PDFs; case/task are deduplicated)")
    b.add_argument("--work", type=Path, default=Path("/app/work"))
    b.add_argument("--output", type=Path, default=Path("/app/output"))
    r = sub.add_parser("run", aliases=["evaluate"], help="validate a grounded spec and generate all search artifacts")
    r.add_argument("--case", type=Path, default=Path("/input/case.json"))
    r.add_argument("--spec", type=Path, default=Path("/app/work/search_spec.json"))
    r.add_argument("--work", type=Path, default=Path("/app/work"))
    r.add_argument("--output", type=Path, default=Path("/app/output"))
    r.add_argument("--synthetic", action="store_true", help="allow explicitly labelled synthetic_example responses; formal runs must omit this")
    return base


def main(argv: Optional[Sequence[str]] = None) -> int:
    args = parser().parse_args(argv)
    try:
        if args.command == "bootstrap":
            task = args.task if args.task and args.task.exists() else None
            materials = args.materials if args.materials and args.materials.exists() else None
            bootstrap(args.case, task, materials, args.work, args.output)
            print(f"bootstrap saved partial result and template in {args.work}")
            return 0
        result = run_evaluation(args.case, args.spec, args.work, args.output, bool(args.synthetic))
        print(f"case_id={result['case_id']} status={result['status']} output={args.output}")
        return 0
    except InputError as exc:
        print(f"INPUT ERROR: {exc}", file=sys.stderr)
        return 2
    except (OSError, UnicodeError) as exc:
        print(f"I/O ERROR: {type(exc).__name__}: {exc}", file=sys.stderr)
        return 3


if __name__ == "__main__":
    sys.exit(main())
