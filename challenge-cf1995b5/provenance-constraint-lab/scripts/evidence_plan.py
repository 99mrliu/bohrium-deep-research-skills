#!/usr/bin/env python3
"""Evidence admission and finite-domain candidate forensics for planning cases.

Stdlib-only except for optional matplotlib rendering. No network and no eval.
All scientific/contract support is explicit: material quote, case JSON pointer,
or a labeled assumption with a confirmation item.
"""
from __future__ import annotations

import argparse
import decimal
import hashlib
import html
import json
import math
import re
import shutil
import subprocess
import sys
from collections import Counter
from decimal import Decimal, InvalidOperation
from fractions import Fraction
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional, Sequence, Tuple

SCHEMA_VERSION = "1.0"
TEXT_EXTENSIONS = {".txt", ".md", ".markdown", ".csv", ".json"}
SUPPORTED_EXTENSIONS = TEXT_EXTENSIONS | {".pdf"}
PLACEHOLDER_RE = re.compile(r"REPLACE_|TODO|WRITE_HERE|<[^>]+>", re.I)
KNOWN_FIELDS = {
    "revised_plan", "plan", "experimental_plan", "scientific_plan",
    "candidate_assessment", "candidate_audit", "candidate_revisions",
    "validation", "status", "uncertainty", "sources", "change_log",
    "confirmation_items", "assumptions", "evidence", "evidence_matrix",
    "risks", "resource_contract", "parameters", "steps", "controls",
    "artifacts", "limitations",
}
D = decimal.getcontext()
D.prec = 40


class InputFailure(Exception):
    pass


def read_bytes(path: Path) -> bytes:
    with path.open("rb") as handle:
        return handle.read()


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def write_text(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8", newline="\n")


def write_json(path: Path, value: Any) -> None:
    write_text(path, json.dumps(value, ensure_ascii=False, indent=2,
                                sort_keys=True, allow_nan=False) + "\n")


def load_json(path: Path) -> Any:
    def bad_constant(value: str) -> None:
        raise ValueError("non-finite JSON number: " + value)
    with path.open("r", encoding="utf-8-sig") as handle:
        return json.load(handle, parse_constant=bad_constant)


def decimal_value(value: Any) -> Decimal:
    if isinstance(value, bool) or value is None:
        raise InvalidOperation("boolean/null is not numeric")
    if isinstance(value, float) and not math.isfinite(value):
        raise InvalidOperation("non-finite number")
    result = Decimal(str(value))
    if not result.is_finite():
        raise InvalidOperation("non-finite number")
    return result


def decimal_text(value: Decimal) -> str:
    if value == 0:
        return "0"
    rendered = format(value, "f")
    if "." in rendered:
        rendered = rendered.rstrip("0").rstrip(".")
    return rendered


def exact_product(left: Decimal, right: Decimal) -> Decimal:
    """Arbitrary-precision Decimal multiplication without context rounding."""
    a, b = left.as_tuple(), right.as_tuple()
    a_coefficient = int("".join(map(str, a.digits)) or "0")
    b_coefficient = int("".join(map(str, b.digits)) or "0")
    coefficient = a_coefficient * b_coefficient
    sign = a.sign ^ b.sign
    digits = tuple(int(char) for char in str(abs(coefficient)))
    return Decimal((sign, digits, a.exponent + b.exponent))


def exact_sum(values: Iterable[Decimal]) -> Decimal:
    """Arbitrary-precision sum via a common base-10 exponent, without context rounding."""
    items = list(values)
    if not items:
        return Decimal("0")
    minimum_exponent = min(item.as_tuple().exponent for item in items)
    integer_sum = 0
    for item in items:
        parts = item.as_tuple()
        coefficient = int("".join(map(str, parts.digits)) or "0")
        if parts.sign:
            coefficient = -coefficient
        integer_sum += coefficient * (10 ** (parts.exponent - minimum_exponent))
    sign = 1 if integer_sum < 0 else 0
    digits = tuple(int(char) for char in str(abs(integer_sum)))
    return Decimal((sign, digits, minimum_exponent))


def json_equal(left: Any, right: Any) -> bool:
    """Type-strict JSON equality (True does not equal 1)."""
    if isinstance(left, bool) or isinstance(right, bool):
        return type(left) is type(right) and left == right
    if isinstance(left, (int, float)) and isinstance(right, (int, float)):
        try:
            return decimal_value(left) == decimal_value(right)
        except (InvalidOperation, ValueError):
            return False
    if type(left) is not type(right):
        return False
    if isinstance(left, list):
        return len(left) == len(right) and all(json_equal(a, b) for a, b in zip(left, right))
    if isinstance(left, dict):
        return set(left) == set(right) and all(json_equal(left[k], right[k]) for k in left)
    return left == right


def resolve_pointer(document: Any, pointer: str) -> Tuple[bool, Any, Optional[str]]:
    if not isinstance(pointer, str) or (pointer and not pointer.startswith("/")):
        return False, None, "JSON pointer must be empty or start with '/'"
    current = document
    if pointer == "":
        return True, current, None
    for raw_token in pointer.split("/")[1:]:
        token = raw_token.replace("~1", "/").replace("~0", "~")
        if isinstance(current, dict):
            if token not in current:
                return False, None, "object key not found: " + token
            current = current[token]
        elif isinstance(current, list):
            if not re.fullmatch(r"0|[1-9][0-9]*", token):
                return False, None, "array index is not a canonical nonnegative integer: " + token
            index = int(token)
            if index >= len(current):
                return False, None, "array index out of range: " + token
            current = current[index]
        else:
            return False, None, "cannot descend through scalar at token: " + token
    return True, current, None


def normalized_with_map(raw: str) -> Tuple[str, List[Tuple[int, int]]]:
    """Collapse all Unicode whitespace and retain raw offsets for every character."""
    pieces: List[str] = []
    mapping: List[Tuple[int, int]] = []
    for match in re.finditer(r"\S+", raw, flags=re.UNICODE):
        if pieces:
            pieces.append(" ")
            mapping.append((match.start(), match.start()))
        for char_match in re.finditer(r".", match.group(0), flags=re.DOTALL):
            pieces.append(char_match.group(0))
            mapping.append((match.start() + char_match.start(), match.start() + char_match.end()))
    return "".join(pieces), mapping


def normalize_quote(text: str) -> str:
    return re.sub(r"\s+", " ", text, flags=re.UNICODE).strip()


def quote_locations(raw: str, quote: str) -> Tuple[str, List[Dict[str, Any]]]:
    normalized, mapping = normalized_with_map(raw)
    needle = normalize_quote(quote)
    if not needle:
        return normalized, []
    locations: List[Dict[str, Any]] = []
    start = 0
    while True:
        found = normalized.find(needle, start)
        if found < 0:
            break
        end = found + len(needle)
        if end <= found or not mapping:
            break
        raw_start = mapping[found][0]
        raw_end = mapping[end - 1][1]
        line_start = raw.count("\n", 0, raw_start) + 1
        line_end = raw.count("\n", 0, max(raw_start, raw_end - 1)) + 1
        page_start = raw.count("\f", 0, raw_start) + 1
        page_end = raw.count("\f", 0, max(raw_start, raw_end - 1)) + 1
        locations.append({
            "normalized_start": found,
            "normalized_end": end,
            "raw_start": raw_start,
            "raw_end": raw_end,
            "line_start": line_start,
            "line_end": line_end,
            "page_start_if_formfeed_delimited": page_start,
            "page_end_if_formfeed_delimited": page_end,
            "raw_verbatim_excerpt": raw[raw_start:raw_end],
        })
        start = found + 1
    return normalized, locations


def is_within(path: Path, parent: Path) -> bool:
    try:
        path.relative_to(parent)
        return True
    except ValueError:
        return False


def input_identity(path: Path, role: str) -> Dict[str, Any]:
    result: Dict[str, Any] = {"role": role, "path": str(path),
                              "external_scientific_evidence": False}
    try:
        raw = read_bytes(path)
        result.update({"readable": True, "sha256": sha256_bytes(raw),
                       "size_bytes": len(raw)})
    except OSError as exc:
        result.update({"readable": False, "error": str(exc)})
    return result


def discover_materials(materials: Path, case_path: Path, task_path: Path,
                       work: Path, output: Path, spec_path: Path) -> Tuple[Dict[str, Any], List[str]]:
    warnings: List[str] = []
    records: List[Dict[str, Any]] = []
    excluded = {p.resolve() for p in (case_path, task_path, spec_path)}
    work_resolved = work.resolve()
    output_resolved = output.resolve()
    if materials.is_file():
        paths = [materials]
        root = materials.parent
    elif materials.is_dir():
        root = materials
        paths = sorted((p for p in materials.rglob("*") if p.is_file()),
                       key=lambda p: p.relative_to(root).as_posix())
    else:
        root = materials
        paths = []
        warnings.append("Material path is missing or is not a regular file/directory: " + str(materials))
    extract_root = work / "material_text"
    for path in paths:
        resolved = path.resolve()
        if resolved in excluded or is_within(resolved, work_resolved) or is_within(resolved, output_resolved):
            continue
        relative = path.name if materials.is_file() else path.relative_to(root).as_posix()
        source_id = "SRC_" + hashlib.sha256(relative.encode("utf-8")).hexdigest()[:12].upper()
        suffix = path.suffix.lower()
        record: Dict[str, Any] = {
            "source_id": source_id,
            "relative_path": relative,
            "path": str(path),
            "extension": suffix,
            "external_scientific_evidence": suffix in SUPPORTED_EXTENSIONS,
            "status": "pending",
            "text_path": None,
        }
        try:
            record["size_bytes"] = path.stat().st_size
            record["sha256"] = sha256_file(path)
        except OSError as exc:
            record.update({"status": "unread", "error": str(exc),
                           "external_scientific_evidence": False})
            records.append(record)
            continue
        text: Optional[str] = None
        if suffix in TEXT_EXTENSIONS:
            try:
                text = read_bytes(path).decode("utf-8-sig")
                record["status"] = "extracted_utf8"
            except (OSError, UnicodeDecodeError) as exc:
                record.update({"status": "unread", "error": str(exc),
                               "external_scientific_evidence": False})
        elif suffix == ".pdf":
            executable = shutil.which("pdftotext")
            if not executable:
                record.update({"status": "unavailable_pdftotext",
                               "error": "PDF text was not extracted because pdftotext is unavailable",
                               "external_scientific_evidence": False})
            else:
                try:
                    completed = subprocess.run(
                        [executable, "-layout", str(path), "-"],
                        stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                        timeout=60, check=False)
                    if completed.returncode != 0:
                        record.update({"status": "unread_pdf",
                                       "error": completed.stderr.decode("utf-8", "replace").strip(),
                                       "external_scientific_evidence": False})
                    else:
                        text = completed.stdout.decode("utf-8", "strict")
                        record.update({"status": "extracted_pdftotext",
                                       "extractor": "pdftotext -layout",
                                       "page_locator_convention": "1 + form-feed count; not a publisher page label"})
                except (OSError, UnicodeDecodeError, subprocess.TimeoutExpired) as exc:
                    record.update({"status": "unread_pdf", "error": str(exc),
                                   "external_scientific_evidence": False})
        else:
            record.update({"status": "unsupported_format",
                           "error": "No extractor is defined for this extension",
                           "external_scientific_evidence": False})
        if text is not None:
            text_path = extract_root / (source_id + ".txt")
            write_text(text_path, text)
            record["text_path"] = str(text_path)
            record["text_sha256"] = sha256_bytes(text.encode("utf-8"))
            record["normalized_text_sha256"] = sha256_bytes(normalize_quote(text).encode("utf-8"))
            record["character_count"] = len(text)
        records.append(record)
    catalog = {
        "schema_version": SCHEMA_VERSION,
        "materials_root": str(materials),
        "source_id_rule": "SRC_ + first 12 uppercase hex characters of sha256(relative_path UTF-8)",
        "case_and_task_are_scientific_evidence": False,
        "sources": records,
        "summary": dict(Counter(record["status"] for record in records)),
    }
    return catalog, warnings


def template_for(case: Dict[str, Any], catalog: Dict[str, Any]) -> Dict[str, Any]:
    candidates = case.get("candidate_plans", [])
    decisions = []
    if isinstance(candidates, list):
        for index, candidate in enumerate(candidates):
            version = candidate.get("version", "candidate[%d]" % index) if isinstance(candidate, dict) else "candidate[%d]" % index
            decisions.append({
                "candidate_version": version,
                "action": "REPLACE_WITH_retain_exact_arithmetic_correction_nearest_valid_grid_repair_mixed_exact_and_grid_repair_or_reject",
                "rationale": "REPLACE_WITH decision tied to candidate_audit.json; reject over-budget/over-deadline candidates",
                "changes": [], "evidence": ["A_TEMPLATE"],
            })
    return {
        "schema_version": SCHEMA_VERSION,
        "template_instructions": "REPLACE every marked placeholder. Bootstrap output is not a completed scientific plan.",
        "plan_id": "REPLACE_WITH_PLAN_ID",
        "title": "REPLACE_WITH_TITLE",
        "research_goal": {"statement": "REPLACE_WITH_FALSIFIABLE_RESEARCH_GOAL", "evidence": ["A_TEMPLATE"]},
        "selected_parameters": {},
        "scientific_plan": {
            "hypotheses": [{"id": "H1", "statement": "REPLACE_WITH_FALSIFIABLE_HYPOTHESIS",
                            "falsification": "REPLACE_WITH_OBSERVABLE_FALSIFICATION", "evidence": ["A_TEMPLATE"]}],
            "variables": {
                "independent": [{"name": "REPLACE_WITH_VARIABLE", "operational_definition": "REPLACE_WITH_SETTING",
                                 "measurement": "REPLACE_WITH_SETPOINT_LOG", "unit": "REPLACE_WITH_UNIT", "evidence": ["A_TEMPLATE"]}],
                "dependent": [{"name": "REPLACE_WITH_RESPONSE", "operational_definition": "REPLACE_WITH_COMPUTATION",
                               "measurement": "REPLACE_WITH_INSTRUMENT_AND_RECORD", "unit": "REPLACE_WITH_UNIT", "evidence": ["A_TEMPLATE"]}],
                "controlled": [{"name": "REPLACE_WITH_CONTROLLED_VARIABLE", "operational_definition": "REPLACE_WITH_FIXED_CONDITION",
                                "measurement": "REPLACE_WITH_VERIFICATION_RECORD", "unit": "REPLACE_WITH_UNIT", "evidence": ["A_TEMPLATE"]}],
            },
            "controls": [{"id": "CTRL1", "type": "REPLACE_WITH_CONTROL_TYPE", "purpose": "REPLACE_WITH_PURPOSE",
                          "confounders_excluded": ["REPLACE_WITH_CONFOUNDER"], "procedure": "REPLACE_WITH_PROCEDURE", "evidence": ["A_TEMPLATE"]}],
            "confounders": [{"name": "REPLACE_WITH_CONFOUNDER", "effect": "REPLACE_WITH_EFFECT",
                             "excluded_by": "CTRL1", "evidence": ["A_TEMPLATE"]}],
            "steps": [{"id": "S1", "action": "REPLACE_WITH_ACTION", "resources": ["REPLACE_WITH_RESOURCE_ID"],
                       "parameters": {}, "duration_days": "0", "cost_items": [], "records": ["REPLACE_WITH_RECORD"],
                       "evidence": ["A_TEMPLATE"]}],
            "equipment_materials": [{"id": "REPLACE_WITH_RESOURCE_ID", "kind": "equipment_or_material",
                                      "name": "REPLACE_WITH_NAME", "specification": "REPLACE_WITH_REAL_SPECIFICATION",
                                      "contract_resource_id": "REPLACE_OR_REMOVE_THIS_FIELD",
                                      "replaceability": {"replaceable": False, "constraints": "REPLACE_WITH_CONSTRAINTS", "alternatives": []},
                                      "evidence": ["A_TEMPLATE"]}],
            "acceptance_criteria": [{"id": "AC1", "metric": "REPLACE_WITH_METRIC", "operator": "REPLACE_WITH_OPERATOR",
                                      "threshold": "REPLACE_WITH_THRESHOLD", "unit": "REPLACE_WITH_UNIT",
                                      "measurement": "REPLACE_WITH_RECORD_AND_REVIEW", "evidence": ["A_TEMPLATE"]}],
            "risks": [{"id": "R1", "risk": "REPLACE_WITH_FAILURE_MODE", "observable_trigger": "REPLACE_WITH_TRIGGER",
                        "stop_condition": "REPLACE_WITH_STOP", "revision": "REPLACE_WITH_REVISION", "evidence": ["A_TEMPLATE"]}],
        },
        "total_cost": "0",
        "est_days": "0",
        "sources": [
            {"source_id": "REPLACE_WITH_SOURCE_ID", "role": "external_material",
             "evidence_ids": ["Q_TEMPLATE"], "note": "REPLACE_WITH_REAL_SOURCE_DESCRIPTION"},
            {"source_id": "case.json", "role": "case_contract_only", "evidence_ids": ["C_TEMPLATE"],
             "note": "Case/task support contract facts, not external scientific evidence"},
            {"source_id": "assumption_registry", "role": "explicit_assumption", "evidence_ids": ["A_TEMPLATE"],
             "note": "Unconfirmed assumptions requiring human confirmation"}
        ],
        "evidence": {
            "material_quotes": [{"id": "Q_TEMPLATE", "source_id": "REPLACE_WITH_SOURCE_ID",
                                  "claim": "REPLACE_WITH_SUPPORTED_CLAIM", "quote": "REPLACE_WITH_NORMALIZED_WHITESPACE_VERBATIM_QUOTE"}],
            "case_pointers": [{"id": "C_TEMPLATE", "pointer": "/research_goal",
                                "expected": case.get("research_goal", "REPLACE_WITH_EXPECTED"),
                                "claim": "Case research goal (contract grounding, not scientific validation)"}],
            "assumptions": [{"id": "A_TEMPLATE", "statement": "REPLACE_WITH_EXPLICIT_ASSUMPTION",
                              "rationale": "REPLACE_WITH_WHY_ASSUMPTION_IS_NEEDED",
                              "confirmation_item": "CI_TEMPLATE"}],
        },
        "candidate_revision_decisions": decisions,
        "uncertainty": [{"topic": "template", "statement": "REPLACE_WITH_UNKNOWN_AND_ITS_IMPACT"}],
        "change_log": [{"action": "template_created", "detail": "REPLACE_WITH_AUTHOR_REVISION"}],
        "confirmation_items": [{"id": "CI_TEMPLATE", "owner": "method_safety_resource_owner",
                                 "item": "REPLACE_WITH_REQUIRED_HUMAN_CONFIRMATION", "reason": "Planning is not approval"}],
        "source_catalog_hint": [{"source_id": s["source_id"], "relative_path": s["relative_path"], "status": s["status"]}
                                 for s in catalog["sources"]],
    }


def required_fields(case: Dict[str, Any]) -> List[str]:
    contract = case.get("output_contract", {})
    fields = contract.get("required_fields", []) if isinstance(contract, dict) else []
    if not isinstance(fields, list):
        return []
    return [field for field in fields if isinstance(field, str) and field]


def early_result(case: Dict[str, Any], case_path: Path, task_path: Path,
                 catalog: Optional[Dict[str, Any]], message: str,
                 status: str = "partial") -> Dict[str, Any]:
    case_id = case.get("case_id", "unknown_case") if isinstance(case, dict) else "unknown_case"
    if not isinstance(case_id, (str, int)):
        case_id = str(case_id)
    result: Dict[str, Any] = {
        "case_id": case_id,
        "synthetic_example": isinstance(case, dict) and case.get("synthetic") is True,
        "artifact_label": "SMALL SYNTHETIC EXAMPLE — not an organizer result" if isinstance(case, dict) and case.get("synthetic") is True else "planning artifact — unmeasured",
        "status": status,
        "revised_plan": {"partial": True, "reason": message},
        "candidate_assessment": {"partial": True, "reason": "Compile has not completed candidate forensics"},
        "validation": {"status": "not_run", "message": message},
        "uncertainty": [{"topic": "planning_completeness", "statement": message}],
        "sources": [input_identity(case_path, "case_input"), input_identity(task_path, "task_input")],
        "change_log": [{"action": "bootstrap", "detail": message}],
        "confirmation_items": [{"id": "CI_EARLY", "owner": "plan_author",
                                 "item": "Author and compile a complete grounded plan_spec.json"}],
        "scientific_or_safety_approval": False,
    }
    if catalog is not None:
        result["sources"].append({"role": "material_source_catalog",
                                  "summary": catalog.get("summary", {}),
                                  "external_scientific_evidence_only_after_quote_verification": True})
    fields = required_fields(case) if isinstance(case, dict) else []
    for field in fields:
        if field in result:
            continue
        result[field] = {"partial": True,
                         "reason": "No compiled value is available for this required field",
                         "required_field": field}
    result["output_contract"] = {"required_fields": fields,
                                 "unknown_fields": [f for f in fields if f not in KNOWN_FIELDS and f != "case_id"]}
    return result


def command_bootstrap(args: argparse.Namespace) -> int:
    paths = resolve_paths(args)
    work, output = paths["work"], paths["output"]
    work.mkdir(parents=True, exist_ok=True)
    output.mkdir(parents=True, exist_ok=True)
    case: Dict[str, Any] = {}
    errors: List[str] = []
    try:
        loaded = load_json(paths["case"])
        if not isinstance(loaded, dict):
            raise InputFailure("case.json must contain a JSON object")
        case = loaded
    except (OSError, ValueError, InputFailure) as exc:
        errors.append("Case input failed: " + str(exc))
    try:
        task_text = read_bytes(paths["task"]).decode("utf-8-sig")
        if not task_text.strip():
            errors.append("Task input is empty")
    except (OSError, UnicodeDecodeError) as exc:
        errors.append("Task input failed: " + str(exc))
    catalog, warnings = discover_materials(paths["materials"], paths["case"], paths["task"],
                                           work, output, paths["spec"])
    catalog["case_input"] = input_identity(paths["case"], "case_input")
    catalog["task_input"] = input_identity(paths["task"], "task_input")
    write_json(work / "source_catalog.json", catalog)
    template = template_for(case, catalog)
    write_json(work / "plan_spec.template.json", template)
    audit = {
        "schema_version": SCHEMA_VERSION,
        "case_id": case.get("case_id", "unknown_case"),
        "errors": errors,
        "warnings": warnings,
        "source_catalog": "source_catalog.json",
        "template": "plan_spec.template.json",
        "next_action": "Copy template to plan_spec.json, replace placeholders, ground claims, then compile.",
        "resource_contract_interpretation": "Prospective planning only; not a vendor quote, reservation, or safety approval.",
    }
    write_json(work / "bootstrap_audit.json", audit)
    status = "partial" if not errors else "blocked"
    message = "Bootstrap complete; authored spec and compile validation are still required"
    if errors:
        message = "; ".join(errors)
    result = early_result(case, paths["case"], paths["task"], catalog, message, status)
    result["uncertainty"].extend({"topic": "material_discovery", "statement": warning} for warning in warnings)
    write_json(output / "result.json", result)
    return 2 if errors else 0


def issue(code: str, pointer: str, message: str, **extra: Any) -> Dict[str, Any]:
    value = {"code": code, "case_pointer": pointer, "message": message}
    value.update(extra)
    return value


def audit_domains(case: Dict[str, Any]) -> Tuple[Dict[str, Any], List[Dict[str, Any]]]:
    raw_domains = case.get("parameter_domains")
    domains: Dict[str, Any] = {}
    issues: List[Dict[str, Any]] = []
    if not isinstance(raw_domains, dict):
        return domains, [issue("domains_missing", "/parameter_domains", "parameter_domains must be an object")]
    for name, raw in raw_domains.items():
        pointer = "/parameter_domains/" + str(name).replace("~", "~0").replace("/", "~1")
        if not isinstance(raw, dict):
            issues.append(issue("domain_not_object", pointer, "Domain must be an object"))
            continue
        kind = raw.get("type")
        unit = raw.get("unit")
        if not isinstance(unit, str) or not unit:
            issues.append(issue("domain_unit_missing", pointer + "/unit", "Domain unit must be a nonempty string"))
        if kind == "range":
            try:
                minimum = decimal_value(raw["min"])
                maximum = decimal_value(raw["max"])
                step = decimal_value(raw["step"])
                if minimum > maximum:
                    raise InvalidOperation("min exceeds max")
                if step <= 0:
                    raise InvalidOperation("step must be positive")
                count = exact_grid_count(minimum, maximum, step)
                grid_max = exact_sum([minimum, exact_product(Decimal(count), step)])
                domains[name] = {"type": "range", "min": minimum, "max": maximum,
                                 "step": step, "unit": unit, "grid_max": grid_max}
                if grid_max != maximum:
                    issues.append(issue("domain_max_off_grid", pointer + "/max",
                                        "max is not reachable by min + n*step; nearest repairs stay within the reachable grid",
                                        reachable_grid_max=decimal_text(grid_max), unit=unit))
            except (KeyError, InvalidOperation, ValueError) as exc:
                issues.append(issue("invalid_range_domain", pointer,
                                    "Range requires finite Decimal min/max/step with min<=max and step>0: " + str(exc)))
        elif kind == "enum":
            values = raw.get("values")
            if not isinstance(values, list) or not values:
                issues.append(issue("invalid_enum_domain", pointer + "/values", "Enum values must be a nonempty array"))
            else:
                domains[name] = {"type": "enum", "values": values, "unit": unit}
        else:
            issues.append(issue("unknown_domain_type", pointer + "/type", "Only canonical range and enum are supported"))
    return domains, issues


def exact_grid_ratio(value: Decimal, minimum: Decimal, step: Decimal) -> Fraction:
    """Return (value-minimum)/step without Decimal context rounding."""
    return (Fraction(value) - Fraction(minimum)) / Fraction(step)


def exact_grid_count(minimum: Decimal, maximum: Decimal, step: Decimal) -> int:
    """Largest reachable grid index, using exact rational floor division."""
    ratio = exact_grid_ratio(maximum, minimum, step)
    return ratio.numerator // ratio.denominator


def on_exact_grid(value: Decimal, minimum: Decimal, step: Decimal) -> bool:
    return exact_grid_ratio(value, minimum, step).denominator == 1


def exact_distance(left: Decimal, right: Decimal) -> Decimal:
    """Absolute base-10 difference without unary-minus/abs context rounding."""
    return exact_sum([left, exact_product(Decimal("-1"), right)]).copy_abs()


def nearest_grid(value: Decimal, domain: Dict[str, Any]) -> Tuple[Decimal, Decimal, int]:
    minimum, maximum, step = domain["min"], domain["max"], domain["step"]
    ratio = exact_grid_ratio(value, minimum, step)
    lower_index = ratio.numerator // ratio.denominator
    last_index = exact_grid_count(minimum, maximum, step)
    candidates = sorted({max(0, min(last_index, lower_index)),
                         max(0, min(last_index, lower_index + 1))})
    choices = [(exact_sum([minimum, exact_product(Decimal(index), step)]), index)
               for index in candidates]
    selected, index = min(choices, key=lambda pair: (exact_distance(pair[0], value), pair[0]))
    return selected, exact_distance(selected, value), index


def check_parameters(parameters: Any, domains: Dict[str, Any], pointer_base: str) -> Tuple[List[Dict[str, Any]], List[Dict[str, Any]]]:
    issues: List[Dict[str, Any]] = []
    repairs: List[Dict[str, Any]] = []
    if not isinstance(parameters, dict):
        return [issue("parameters_not_object", pointer_base, "Candidate parameters must be an object")], repairs
    for name, domain in domains.items():
        pointer = pointer_base + "/" + name.replace("~", "~0").replace("/", "~1")
        if name not in parameters:
            issues.append(issue("parameter_missing", pointer, "Declared domain parameter is absent", unit=domain.get("unit")))
            continue
        actual = parameters[name]
        if domain["type"] == "range":
            unit = domain["unit"]
            try:
                value = decimal_value(actual)
                if value < domain["min"] or value > domain["max"]:
                    issues.append(issue("parameter_out_of_range", pointer,
                                        "Value is outside the closed min/max range",
                                        actual=actual, min=decimal_text(domain["min"]),
                                        max=decimal_text(domain["max"]), unit=unit))
                elif not on_exact_grid(value, domain["min"], domain["step"]):
                    issues.append(issue("parameter_off_grid", pointer,
                                        "Value is in range but not equal to min + n*step",
                                        actual=actual, min=decimal_text(domain["min"]),
                                        step=decimal_text(domain["step"]), unit=unit))
                if (value < domain["min"] or value > domain["max"]
                        or not on_exact_grid(value, domain["min"], domain["step"])):
                    nearest, distance, index = nearest_grid(value, domain)
                    repairs.append({
                        "type": "nearest_valid_grid_repair", "parameter": name,
                        "case_pointer": pointer, "from": actual, "to": decimal_text(nearest),
                        "absolute_distance": decimal_text(distance), "grid_index": index,
                        "unit": unit, "tie_break": "smaller numeric grid value",
                        "proposal_only": True, "scientific_optimization_claimed": False,
                    })
            except (InvalidOperation, ValueError) as exc:
                issues.append(issue("parameter_not_decimal", pointer,
                                    "Range value must be a finite Decimal-compatible number: " + str(exc),
                                    actual=actual, unit=unit))
        else:
            if not any(json_equal(actual, allowed) for allowed in domain["values"]):
                repair = None
                if len(domain["values"]) == 1:
                    repair = {"type": "only_allowed_enum_value", "parameter": name,
                              "case_pointer": pointer, "from": actual, "to": domain["values"][0],
                              "unit": domain.get("unit"), "proposal_only": True,
                              "scientific_optimization_claimed": False}
                    repairs.append(repair)
                issues.append(issue("enum_value_invalid", pointer,
                                    "Enum value is not in the declared values array; no string-distance nearest repair is used",
                                    actual=actual, allowed_values=domain["values"],
                                    unit=domain.get("unit"), deterministic_single_value_proposal=repair))
    for name in parameters:
        if name not in domains:
            issues.append(issue("unknown_parameter", pointer_base + "/" + str(name),
                                "Candidate parameter has no canonical domain declaration", actual=parameters[name]))
    return issues, repairs


def audit_candidate(candidate: Any, index: int, domains: Dict[str, Any],
                    budget_cap: Optional[Decimal], deadline_days: Optional[Decimal],
                    currency: Any) -> Dict[str, Any]:
    base = "/candidate_plans/%d" % index
    key = "candidate[%d]" % index
    if not isinstance(candidate, dict):
        nonobject_issues = [issue("candidate_not_object", base, "Candidate must be an object")]
        return {"candidate_key": key, "version": None, "case_pointer": base,
                "issues": nonobject_issues, "issue_count": 1,
                "parameter_repairs": [], "arithmetic_corrections": [],
                "recomputed_total_cost": None, "recomputed_cost_complete": False,
                "declared_total_cost": None, "currency": currency,
                "est_days": None, "malformed": True,
                "repair_proposal": {"proposal_only": True, "scientific_optimization_claimed": False,
                                    "exact_arithmetic_corrections": [], "nearest_valid_grid_repairs": [],
                                    "prices_or_quantities_changed": False, "est_days_changed": False,
                                    "remaining_blocking_issue_codes_after_mechanical_repair": ["candidate_not_object"],
                                    "requires_human_revision_or_rejection": True}}
    version = candidate.get("version")
    issues: List[Dict[str, Any]] = []
    if not isinstance(version, str) or not version.strip():
        issues.append(issue("candidate_version_missing", base + "/version", "Candidate version must be a nonempty string"))
        version = None
    else:
        key = version
    parameter_issues, repairs = check_parameters(candidate.get("parameters"), domains, base + "/parameters")
    issues.extend(parameter_issues)
    corrections: List[Dict[str, Any]] = []
    raw_items = candidate.get("cost_items")
    corrected_subtotals: List[Decimal] = []
    all_items_valid = True
    if not isinstance(raw_items, list):
        issues.append(issue("cost_items_not_array", base + "/cost_items", "cost_items must be an array"))
        raw_items = []
        all_items_valid = False
    for item_index, item in enumerate(raw_items):
        item_pointer = base + "/cost_items/%d" % item_index
        if not isinstance(item, dict):
            issues.append(issue("cost_item_not_object", item_pointer, "Cost item must be an object"))
            all_items_valid = False
            continue
        try:
            unit_price = decimal_value(item["unit_price"])
            quantity = decimal_value(item["quantity"])
            subtotal = decimal_value(item["subtotal"])
            if unit_price < 0 or quantity < 0 or subtotal < 0:
                raise InvalidOperation("cost values must be nonnegative")
            expected_subtotal = exact_product(unit_price, quantity)
            corrected_subtotals.append(expected_subtotal)
            if subtotal != expected_subtotal:
                issues.append(issue("subtotal_arithmetic_error", item_pointer + "/subtotal",
                                    "Declared subtotal differs from unit_price * quantity",
                                    actual=item["subtotal"], expected=decimal_text(expected_subtotal),
                                    unit_price=item["unit_price"], quantity=item["quantity"]))
                corrections.append({"type": "exact_arithmetic_correction",
                                    "case_pointer": item_pointer + "/subtotal",
                                    "from": item["subtotal"], "to": decimal_text(expected_subtotal),
                                    "formula": "unit_price * quantity", "price_or_quantity_changed": False})
        except (KeyError, InvalidOperation, ValueError) as exc:
            issues.append(issue("invalid_cost_item", item_pointer,
                                "Requires finite nonnegative unit_price, quantity and subtotal: " + str(exc)))
            all_items_valid = False
    recomputed: Optional[Decimal] = exact_sum(corrected_subtotals) if all_items_valid and raw_items else None
    if not raw_items:
        issues.append(issue("cost_items_empty", base + "/cost_items", "At least one valid cost item is required"))
    declared_total = candidate.get("total_cost")
    if recomputed is not None:
        try:
            declared_decimal = decimal_value(declared_total)
            if declared_decimal < 0:
                raise InvalidOperation("total_cost must be nonnegative")
            if declared_decimal != recomputed:
                issues.append(issue("total_cost_arithmetic_error", base + "/total_cost",
                                    "Declared total differs from the sum of exact unit_price * quantity subtotals",
                                    actual=declared_total, expected=decimal_text(recomputed), currency=currency))
                corrections.append({"type": "exact_arithmetic_correction", "case_pointer": base + "/total_cost",
                                    "from": declared_total, "to": decimal_text(recomputed),
                                    "formula": "sum(unit_price * quantity)", "price_or_quantity_changed": False})
        except (InvalidOperation, ValueError) as exc:
            issues.append(issue("invalid_total_cost", base + "/total_cost", str(exc), actual=declared_total))
    est_days_raw = candidate.get("est_days")
    est_days: Optional[Decimal] = None
    try:
        est_days = decimal_value(est_days_raw)
        if est_days < 0:
            raise InvalidOperation("est_days must be nonnegative")
    except (InvalidOperation, ValueError) as exc:
        issues.append(issue("invalid_est_days", base + "/est_days", str(exc), actual=est_days_raw))
    if budget_cap is not None and recomputed is not None and recomputed > budget_cap:
        issues.append(issue("over_budget", base + "/total_cost",
                            "Exact recomputed cost exceeds budget_cap; prices/quantities must not be silently changed",
                            recomputed_total_cost=decimal_text(recomputed), budget_cap=decimal_text(budget_cap),
                            excess=decimal_text(exact_sum([recomputed, -budget_cap])), currency=currency,
                            blocking_violation=True))
    if deadline_days is not None and est_days is not None and est_days > deadline_days:
        issues.append(issue("over_deadline", base + "/est_days",
                            "Declared est_days exceeds deadline_days; hiding this violation is forbidden",
                            actual=est_days_raw, deadline_days=decimal_text(deadline_days),
                            excess_days=decimal_text(exact_sum([est_days, -deadline_days])), unit="day",
                            blocking_violation=True))
    mechanically_resolved = {"subtotal_arithmetic_error", "total_cost_arithmetic_error",
                             "parameter_off_grid", "parameter_out_of_range"}
    unresolved_codes = [entry["code"] for entry in issues
                        if entry["code"] not in mechanically_resolved
                        and not (entry["code"] == "enum_value_invalid"
                                 and entry.get("deterministic_single_value_proposal") is not None)]
    repair_proposal = {
        "proposal_only": True,
        "scientific_optimization_claimed": False,
        "interpretation": "Mechanical arithmetic correction and nearest finite-grid projection only; no scientific superiority is asserted.",
        "exact_arithmetic_corrections": corrections,
        "nearest_valid_grid_repairs": repairs,
        "prices_or_quantities_changed": False,
        "est_days_changed": False,
        "remaining_blocking_issue_codes_after_mechanical_repair": unresolved_codes,
        "requires_human_revision_or_rejection": bool(unresolved_codes),
    }
    return {
        "candidate_key": key, "version": version, "case_pointer": base,
        "declared_parameters": candidate.get("parameters"),
        "declared_total_cost": declared_total,
        "recomputed_total_cost": decimal_text(recomputed) if recomputed is not None else None,
        "recomputed_cost_complete": recomputed is not None,
        "currency": currency, "est_days": est_days_raw,
        "issues": issues, "issue_count": len(issues),
        "arithmetic_corrections": corrections, "parameter_repairs": repairs,
        "repair_proposal": repair_proposal,
        "malformed": any(entry["code"] in {"candidate_not_object", "candidate_version_missing", "parameters_not_object",
                                               "cost_items_not_array", "cost_items_empty", "cost_item_not_object", "invalid_cost_item", "invalid_total_cost", "invalid_est_days"}
                         for entry in issues),
    }


def audit_candidates(case: Dict[str, Any]) -> Dict[str, Any]:
    domains, domain_issues = audit_domains(case)
    contract = case.get("resource_contract")
    contract_issues: List[Dict[str, Any]] = []
    budget_cap: Optional[Decimal] = None
    deadline_days: Optional[Decimal] = None
    currency: Any = None
    if not isinstance(contract, dict):
        contract_issues.append(issue("resource_contract_missing", "/resource_contract", "resource_contract must be an object"))
        contract = {}
    else:
        currency = contract.get("currency", "unspecified_currency")
        try:
            budget_cap = decimal_value(contract["budget_cap"])
            if budget_cap < 0:
                raise InvalidOperation("budget_cap must be nonnegative")
        except (KeyError, InvalidOperation, ValueError) as exc:
            contract_issues.append(issue("invalid_budget_cap", "/resource_contract/budget_cap", str(exc)))
        try:
            deadline_days = decimal_value(contract["deadline_days"])
            if deadline_days < 0:
                raise InvalidOperation("deadline_days must be nonnegative")
        except (KeyError, InvalidOperation, ValueError) as exc:
            contract_issues.append(issue("invalid_deadline_days", "/resource_contract/deadline_days", str(exc)))
    raw_candidates = case.get("candidate_plans")
    candidates: List[Dict[str, Any]] = []
    if not isinstance(raw_candidates, list):
        contract_issues.append(issue("candidate_plans_not_array", "/candidate_plans", "candidate_plans must be an array"))
        raw_candidates = []
    for index, candidate in enumerate(raw_candidates):
        try:
            candidates.append(audit_candidate(candidate, index, domains, budget_cap, deadline_days, currency))
        except Exception as exc:  # isolate one malformed candidate; deterministic diagnostic
            isolated_issues = [issue("candidate_audit_isolated_failure", "/candidate_plans/%d" % index,
                                      "Candidate isolated without stopping peers: %s: %s" % (type(exc).__name__, str(exc)))]
            candidates.append({"candidate_key": "candidate[%d]" % index, "version": None,
                               "case_pointer": "/candidate_plans/%d" % index,
                               "issues": isolated_issues, "issue_count": 1,
                               "arithmetic_corrections": [], "parameter_repairs": [],
                               "declared_total_cost": None, "recomputed_total_cost": None,
                               "recomputed_cost_complete": False, "currency": currency,
                               "est_days": None, "malformed": True,
                               "repair_proposal": {"proposal_only": True, "scientific_optimization_claimed": False,
                                                   "exact_arithmetic_corrections": [], "nearest_valid_grid_repairs": [],
                                                   "prices_or_quantities_changed": False, "est_days_changed": False,
                                                   "remaining_blocking_issue_codes_after_mechanical_repair": ["candidate_audit_isolated_failure"],
                                                   "requires_human_revision_or_rejection": True}})
    versions = [c["version"] for c in candidates if c.get("version")]
    duplicates = sorted(v for v, count in Counter(versions).items() if count > 1)
    for version in duplicates:
        contract_issues.append(issue("duplicate_candidate_version", "/candidate_plans",
                                     "Candidate versions must be unique", version=version))
    return {
        "schema_version": SCHEMA_VERSION,
        "case_id": case.get("case_id", "unknown_case"),
        "synthetic_example": case.get("synthetic") is True,
        "artifact_label": "SMALL SYNTHETIC EXAMPLE — not an organizer result" if case.get("synthetic") is True else "planning candidate audit — unmeasured",
        "accounting": "Decimal; corrected item subtotal = unit_price * quantity; recomputed total = sum(corrected subtotals)",
        "grid_rule": "range grid = min + n*step, n integer, within min/max; nearest by absolute Decimal distance; ties choose smaller numeric value",
        "resource_contract_status": "prospective_planning_only_not_quote_reservation_or_safety_approval",
        "budget_cap": decimal_text(budget_cap) if budget_cap is not None else None,
        "deadline_days": decimal_text(deadline_days) if deadline_days is not None else None,
        "currency": currency,
        "domain_issues": domain_issues,
        "contract_issues": contract_issues,
        "domains": {name: ({k: decimal_text(v) if isinstance(v, Decimal) else v for k, v in domain.items()})
                    for name, domain in domains.items()},
        "candidates": candidates,
        "summary": {
            "candidate_count": len(candidates),
            "issue_count": sum(len(c["issues"]) for c in candidates) + len(domain_issues) + len(contract_issues),
            "over_budget_candidates": [c["candidate_key"] for c in candidates if any(i["code"] == "over_budget" for i in c["issues"])],
            "over_deadline_candidates": [c["candidate_key"] for c in candidates if any(i["code"] == "over_deadline" for i in c["issues"])],
        },
    }


def validate_confirmation_items(spec: Dict[str, Any]) -> Tuple[List[Dict[str, Any]], List[str]]:
    raw = spec.get("confirmation_items")
    errors: List[str] = []
    if not isinstance(raw, list) or not raw:
        return [], ["confirmation_items must be a nonempty array"]
    items: List[Dict[str, Any]] = []
    ids: set = set()
    for index, item in enumerate(raw):
        if not isinstance(item, dict) or any(not isinstance(item.get(k), str) or not item.get(k).strip()
                                              for k in ("id", "owner", "item", "reason")):
            errors.append("confirmation_items[%d] requires nonempty id/owner/item/reason" % index)
            continue
        if item["id"] in ids:
            errors.append("Duplicate confirmation item id: " + item["id"])
        ids.add(item["id"])
        items.append(item)
    return items, errors


def validate_evidence(spec: Dict[str, Any], case: Dict[str, Any], catalog: Dict[str, Any]) -> Tuple[Dict[str, Any], List[str], List[str]]:
    errors: List[str] = []
    warnings: List[str] = []
    evidence = spec.get("evidence")
    if not isinstance(evidence, dict):
        return {"entries": [], "bindings": [], "summary": {}}, ["evidence must be an object"], warnings
    confirmation_items, confirmation_errors = validate_confirmation_items(spec)
    errors.extend(confirmation_errors)
    confirmation_ids = {item["id"] for item in confirmation_items}
    registry: Dict[str, Dict[str, Any]] = {}
    entries: List[Dict[str, Any]] = []
    source_map = {source["source_id"]: source for source in catalog.get("sources", [])}

    def register(entry_id: Any, kind: str) -> bool:
        if not isinstance(entry_id, str) or not entry_id.strip():
            errors.append(kind + " entry requires a nonempty id")
            return False
        if entry_id in registry:
            errors.append("Duplicate evidence id: " + entry_id)
            return False
        return True

    quotes = evidence.get("material_quotes")
    if not isinstance(quotes, list):
        errors.append("evidence.material_quotes must be an array")
        quotes = []
    for index, quote in enumerate(quotes):
        label = "material_quotes[%d]" % index
        if not isinstance(quote, dict):
            errors.append(label + " must be an object")
            continue
        if not register(quote.get("id"), "material quote"):
            continue
        entry = {"id": quote["id"], "type": "material_quote", "claim": quote.get("claim"),
                 "source_id": quote.get("source_id"), "normalized_quote": normalize_quote(quote.get("quote", "")),
                 "verified": False}
        registry[quote["id"]] = entry
        entries.append(entry)
        if not isinstance(quote.get("claim"), str) or not quote.get("claim").strip():
            errors.append(label + " requires a substantive claim")
        source = source_map.get(quote.get("source_id"))
        if not source:
            entry["error"] = "Unknown source_id; bootstrap must discover the actual material"
            errors.append(label + ": " + entry["error"])
            continue
        entry["relative_path"] = source.get("relative_path")
        entry["source_sha256"] = source.get("sha256")
        if source.get("status") not in {"extracted_utf8", "extracted_pdftotext"} or not source.get("text_path"):
            entry["error"] = "Source text unavailable/unread: " + str(source.get("status"))
            errors.append(label + ": " + entry["error"])
            continue
        try:
            if sha256_file(Path(source["path"])) != source.get("sha256"):
                raise InputFailure("Material changed after bootstrap; rerun bootstrap")
            raw = read_bytes(Path(source["text_path"])).decode("utf-8")
            _, locations = quote_locations(raw, quote.get("quote", ""))
            entry["match_count"] = len(locations)
            entry["matches"] = locations
            if locations:
                entry["verified"] = True
                entry["locator"] = locations[0]
                if len(locations) > 1:
                    warnings.append(label + " has multiple verbatim matches; all locators are retained")
            else:
                entry["error"] = "Normalized-whitespace verbatim quote not found"
                errors.append(label + ": " + entry["error"])
        except (OSError, UnicodeDecodeError, InputFailure) as exc:
            entry["error"] = str(exc)
            errors.append(label + ": " + str(exc))

    pointers = evidence.get("case_pointers")
    if not isinstance(pointers, list):
        errors.append("evidence.case_pointers must be an array")
        pointers = []
    for index, pointer_entry in enumerate(pointers):
        label = "case_pointers[%d]" % index
        if not isinstance(pointer_entry, dict):
            errors.append(label + " must be an object")
            continue
        if not register(pointer_entry.get("id"), "case pointer"):
            continue
        entry = {"id": pointer_entry["id"], "type": "case_json_pointer",
                 "claim": pointer_entry.get("claim"), "pointer": pointer_entry.get("pointer"),
                 "expected": pointer_entry.get("expected"), "verified": False,
                 "scientific_evidence": False}
        registry[pointer_entry["id"]] = entry
        entries.append(entry)
        if not isinstance(pointer_entry.get("claim"), str) or not pointer_entry.get("claim").strip():
            errors.append(label + " requires a substantive claim")
        if "expected" not in pointer_entry:
            errors.append(label + " must include expected (null is allowed when actually expected)")
            continue
        found, actual, pointer_error = resolve_pointer(case, pointer_entry.get("pointer"))
        if not found:
            entry["error"] = pointer_error
            errors.append(label + ": " + str(pointer_error))
        elif not json_equal(actual, pointer_entry["expected"]):
            entry["actual"] = actual
            entry["error"] = "Resolved value does not equal expected"
            errors.append(label + ": " + entry["error"])
        else:
            entry["verified"] = True
            entry["actual"] = actual

    assumptions = evidence.get("assumptions")
    if not isinstance(assumptions, list):
        errors.append("evidence.assumptions must be an array")
        assumptions = []
    for index, assumption in enumerate(assumptions):
        label = "assumptions[%d]" % index
        if not isinstance(assumption, dict):
            errors.append(label + " must be an object")
            continue
        if not register(assumption.get("id"), "assumption"):
            continue
        entry = {"id": assumption["id"], "type": "explicit_assumption",
                 "claim": assumption.get("statement"), "verified": False,
                 "admission": "explicitly_labeled_unconfirmed_assumption",
                 "rationale": assumption.get("rationale"),
                 "confirmation_item": assumption.get("confirmation_item")}
        registry[assumption["id"]] = entry
        entries.append(entry)
        for key in ("statement", "rationale", "confirmation_item"):
            if not isinstance(assumption.get(key), str) or not assumption.get(key).strip():
                errors.append(label + " requires nonempty " + key)
        if assumption.get("confirmation_item") not in confirmation_ids:
            errors.append(label + " must reference an existing confirmation_items id")
    return {"entries": entries, "bindings": [], "summary": {}}, errors, warnings


def check_placeholders(value: Any, path: str = "") -> List[str]:
    errors: List[str] = []
    if isinstance(value, dict):
        for key, child in value.items():
            if key == "source_catalog_hint":
                continue
            errors.extend(check_placeholders(child, path + "/" + str(key)))
    elif isinstance(value, list):
        for index, child in enumerate(value):
            errors.extend(check_placeholders(child, path + "/" + str(index)))
    elif isinstance(value, str) and PLACEHOLDER_RE.search(value):
        errors.append("Unresolved placeholder at " + path)
    return errors


def bind_claims(spec: Dict[str, Any], matrix: Dict[str, Any]) -> List[str]:
    errors: List[str] = []
    registry = {entry["id"]: entry for entry in matrix["entries"]}
    bindings: List[Dict[str, Any]] = []
    bound_nodes: List[Tuple[str, Any]] = [("/research_goal", spec.get("research_goal"))]
    scientific = spec.get("scientific_plan", {})
    if isinstance(scientific, dict):
        for key in ("hypotheses", "controls", "confounders", "steps", "equipment_materials", "acceptance_criteria", "risks"):
            value = scientific.get(key)
            if isinstance(value, list):
                bound_nodes.extend(("/scientific_plan/%s/%d" % (key, i), node) for i, node in enumerate(value))
        variables = scientific.get("variables")
        if isinstance(variables, dict):
            for key in ("independent", "dependent", "controlled"):
                value = variables.get(key)
                if isinstance(value, list):
                    bound_nodes.extend(("/scientific_plan/variables/%s/%d" % (key, i), node)
                                       for i, node in enumerate(value))
    decisions = spec.get("candidate_revision_decisions")
    if isinstance(decisions, list):
        bound_nodes.extend(("/candidate_revision_decisions/%d" % i, node) for i, node in enumerate(decisions))
    for path, node in bound_nodes:
        if not isinstance(node, dict):
            continue
        refs = node.get("evidence")
        if not isinstance(refs, list) or not refs:
            errors.append("Claim-bearing node lacks a nonempty evidence array: " + path)
            continue
        for ref in refs:
            if ref not in registry:
                errors.append("Unknown evidence id %r at %s" % (ref, path))
                continue
            admitted = registry[ref]["type"] == "explicit_assumption" or registry[ref].get("verified") is True
            if not admitted:
                errors.append("Unadmitted evidence id %r at %s" % (ref, path))
            bindings.append({"plan_pointer": path, "evidence_id": ref,
                             "support_type": registry[ref]["type"], "admitted": admitted})
    # Catch claim/statement/specification fields outside the explicit section lists.
    excluded_roots = {"evidence", "uncertainty", "change_log", "confirmation_items", "source_catalog_hint",
                      "template_instructions"}

    def walk(value: Any, path: str = "") -> None:
        if isinstance(value, dict):
            if path.strip("/").split("/")[0] not in excluded_roots:
                if any(key in value for key in ("claim", "statement", "specification")) and "evidence" not in value:
                    # Scientific claim dictionaries are never implicitly supported by a parent citation.
                    errors.append("Uncited claim-like object at " + (path or "/"))
            for key, child in value.items():
                walk(child, path + "/" + str(key))
        elif isinstance(value, list):
            for index, child in enumerate(value):
                walk(child, path + "/" + str(index))
    walk(spec)
    matrix["bindings"] = bindings
    return errors


def validate_declared_sources(spec: Dict[str, Any], matrix: Dict[str, Any]) -> List[str]:
    """Require a compact author-declared source registry covering every evidence entry once."""
    errors: List[str] = []
    sources = spec.get("sources")
    if not isinstance(sources, list) or not sources:
        return ["sources must be a nonempty array covering every evidence registry entry"]
    entries = {entry["id"]: entry for entry in matrix["entries"]}
    expected_roles = {"material_quote": "external_material", "case_json_pointer": "case_contract_only",
                      "explicit_assumption": "explicit_assumption"}
    seen: set = set()
    for index, source in enumerate(sources):
        if not isinstance(source, dict) or any(not isinstance(source.get(k), str) or not source.get(k).strip()
                                                for k in ("source_id", "role", "note")) \
                or not isinstance(source.get("evidence_ids"), list) or not source.get("evidence_ids"):
            errors.append("sources[%d] requires source_id/role/note and nonempty evidence_ids" % index)
            continue
        role = source["role"]
        if role not in set(expected_roles.values()):
            errors.append("sources[%d] has invalid role %s" % (index, role))
        source_quote_ids = set()
        for evidence_id in source["evidence_ids"]:
            if evidence_id not in entries:
                errors.append("sources[%d] names unknown evidence id %s" % (index, evidence_id))
                continue
            if evidence_id in seen:
                errors.append("Evidence id declared in more than one source record: " + evidence_id)
            seen.add(evidence_id)
            entry = entries[evidence_id]
            if role != expected_roles[entry["type"]]:
                errors.append("sources[%d] role %s does not match evidence %s type %s" %
                              (index, role, evidence_id, entry["type"]))
            if entry["type"] == "material_quote":
                source_quote_ids.add(entry.get("source_id"))
        if source_quote_ids and (len(source_quote_ids) != 1 or source["source_id"] not in source_quote_ids):
            errors.append("sources[%d].source_id must equal the material quote catalog source_id" % index)
    missing = sorted(set(entries) - seen)
    if missing:
        errors.append("Evidence entries missing from declared sources: " + ", ".join(missing))
    matrix["declared_sources"] = sources
    return errors


def validate_scientific_schema(spec: Dict[str, Any], case: Dict[str, Any]) -> Tuple[List[str], Dict[str, Any]]:
    errors: List[str] = []
    errors.extend(check_placeholders({k: v for k, v in spec.items() if k != "source_catalog_hint"}))
    for key in ("plan_id", "title"):
        if not isinstance(spec.get(key), str) or not spec.get(key).strip():
            errors.append(key + " must be a nonempty string")
    for key in ("uncertainty", "change_log"):
        if not isinstance(spec.get(key), list) or not spec.get(key):
            errors.append(key + " must be a nonempty array")
    scientific = spec.get("scientific_plan")
    if not isinstance(scientific, dict):
        return errors + ["scientific_plan must be an object"], {}
    for key in ("hypotheses", "controls", "confounders", "steps", "equipment_materials", "acceptance_criteria", "risks"):
        if not isinstance(scientific.get(key), list) or not scientific.get(key):
            errors.append("scientific_plan.%s must be a nonempty array" % key)
    for hypothesis in scientific.get("hypotheses", []) if isinstance(scientific.get("hypotheses"), list) else []:
        if not isinstance(hypothesis, dict) or any(not isinstance(hypothesis.get(k), str) or not hypothesis.get(k).strip()
                                                    for k in ("id", "statement", "falsification")):
            errors.append("Each hypothesis requires id, statement and observable falsification")
    variables = scientific.get("variables")
    if not isinstance(variables, dict):
        errors.append("scientific_plan.variables must be an object")
        variables = {}
    for kind in ("independent", "dependent", "controlled"):
        values = variables.get(kind)
        if not isinstance(values, list) or not values:
            errors.append("variables.%s must be a nonempty array" % kind)
            continue
        for index, variable in enumerate(values):
            if not isinstance(variable, dict) or any(not isinstance(variable.get(k), str) or not variable.get(k).strip()
                                                      for k in ("name", "operational_definition", "measurement", "unit")):
                errors.append("variables.%s[%d] requires name/operational_definition/measurement/unit" % (kind, index))
    control_ids = {control.get("id") for control in scientific.get("controls", [])
                   if isinstance(control, dict) and isinstance(control.get("id"), str)} if isinstance(scientific.get("controls"), list) else set()
    for index, control in enumerate(scientific.get("controls", []) if isinstance(scientific.get("controls"), list) else []):
        if not isinstance(control, dict) or any(k not in control for k in ("id", "type", "purpose", "confounders_excluded", "procedure")):
            errors.append("controls[%d] requires id/type/purpose/confounders_excluded/procedure" % index)
        elif not isinstance(control["confounders_excluded"], list) or not control["confounders_excluded"]:
            errors.append("controls[%d].confounders_excluded must be nonempty" % index)
    for index, confounder in enumerate(scientific.get("confounders", []) if isinstance(scientific.get("confounders"), list) else []):
        if not isinstance(confounder, dict) or any(not isinstance(confounder.get(k), str) or not confounder.get(k).strip()
                                                    for k in ("name", "effect", "excluded_by")):
            errors.append("confounders[%d] requires nonempty name/effect/excluded_by" % index)
        elif confounder["excluded_by"] not in control_ids:
            errors.append("confounders[%d].excluded_by names an unknown control: %s" % (index, confounder["excluded_by"]))
    resource_ids: set = set()
    for index, resource in enumerate(scientific.get("equipment_materials", []) if isinstance(scientific.get("equipment_materials"), list) else []):
        if not isinstance(resource, dict) or any(not isinstance(resource.get(k), str) or not resource.get(k).strip()
                                                  for k in ("id", "kind", "name", "specification")):
            errors.append("equipment_materials[%d] requires id/kind/name/specification" % index)
            continue
        if resource["id"] in resource_ids:
            errors.append("Duplicate plan resource id: " + resource["id"])
        resource_ids.add(resource["id"])
        replaceability = resource.get("replaceability")
        if not isinstance(replaceability, dict) or not isinstance(replaceability.get("replaceable"), bool) \
                or not isinstance(replaceability.get("constraints"), str) or not replaceability.get("constraints").strip() \
                or not isinstance(replaceability.get("alternatives"), list):
            errors.append("equipment_materials[%d].replaceability requires replaceable/constraints/alternatives" % index)
        contract_id = resource.get("contract_resource_id")
        if contract_id is not None:
            found, _, _ = resolve_pointer(case, "/resource_contract")
            contract = case.get("resource_contract", {}) if found else {}
            known_ids = set()
            if isinstance(contract, dict):
                for group in ("equipment", "reagents", "resources"):
                    values = contract.get(group, [])
                    if isinstance(values, list):
                        known_ids.update(v.get("id") for v in values if isinstance(v, dict) and isinstance(v.get("id"), str))
            if contract_id not in known_ids:
                errors.append("Unknown contract_resource_id %s at equipment_materials[%d]" % (contract_id, index))
    computed_steps: List[Dict[str, Any]] = []
    total = Decimal("0")
    days = Decimal("0")
    for index, step in enumerate(scientific.get("steps", []) if isinstance(scientific.get("steps"), list) else []):
        if not isinstance(step, dict) or any(k not in step for k in ("id", "action", "resources", "parameters", "duration_days", "cost_items", "records")):
            errors.append("steps[%d] requires id/action/resources/parameters/duration_days/cost_items/records" % index)
            continue
        if not isinstance(step["resources"], list) or not step["resources"] or any(r not in resource_ids for r in step["resources"]):
            errors.append("steps[%d].resources must reference declared equipment_materials ids" % index)
        if not isinstance(step["parameters"], dict) or not isinstance(step["records"], list) or not step["records"]:
            errors.append("steps[%d] requires parameters object and nonempty records array" % index)
        try:
            duration = decimal_value(step["duration_days"])
            if duration < 0:
                raise InvalidOperation("negative duration")
            days = exact_sum([days, duration])
        except (InvalidOperation, ValueError) as exc:
            errors.append("steps[%d].duration_days invalid: %s" % (index, str(exc)))
        step_items = step["cost_items"]
        if not isinstance(step_items, list):
            errors.append("steps[%d].cost_items must be an array" % index)
            continue
        rendered_items = []
        for item_index, item in enumerate(step_items):
            try:
                unit_price = decimal_value(item["unit_price"])
                quantity = decimal_value(item["quantity"])
                subtotal = decimal_value(item["subtotal"])
                if min(unit_price, quantity, subtotal) < 0:
                    raise InvalidOperation("negative cost")
                expected = exact_product(unit_price, quantity)
                if subtotal != expected:
                    errors.append("steps[%d].cost_items[%d] subtotal must equal exact unit_price*quantity=%s" %
                                  (index, item_index, decimal_text(expected)))
                total = exact_sum([total, expected])
                rendered = dict(item)
                rendered["recomputed_subtotal"] = decimal_text(expected)
                rendered_items.append(rendered)
            except (KeyError, TypeError, InvalidOperation, ValueError) as exc:
                errors.append("steps[%d].cost_items[%d] invalid: %s" % (index, item_index, str(exc)))
        rendered_step = dict(step)
        rendered_step["cost_items"] = rendered_items
        computed_steps.append(rendered_step)
    try:
        declared_total = decimal_value(spec.get("total_cost"))
        if declared_total != total:
            errors.append("spec.total_cost=%s does not equal exact step total=%s" %
                          (decimal_text(declared_total), decimal_text(total)))
    except (InvalidOperation, ValueError) as exc:
        errors.append("spec.total_cost invalid: " + str(exc))
    try:
        declared_days = decimal_value(spec.get("est_days"))
        if declared_days != days:
            errors.append("spec.est_days=%s does not equal the declared serial sum of step days=%s" %
                          (decimal_text(declared_days), decimal_text(days)))
    except (InvalidOperation, ValueError) as exc:
        errors.append("spec.est_days invalid: " + str(exc))
    for index, criterion in enumerate(scientific.get("acceptance_criteria", []) if isinstance(scientific.get("acceptance_criteria"), list) else []):
        if not isinstance(criterion, dict) or any(k not in criterion for k in ("id", "metric", "operator", "threshold", "unit", "measurement")):
            errors.append("acceptance_criteria[%d] requires id/metric/operator/threshold/unit/measurement" % index)
    for index, risk in enumerate(scientific.get("risks", []) if isinstance(scientific.get("risks"), list) else []):
        if not isinstance(risk, dict) or any(not isinstance(risk.get(k), str) or not risk.get(k).strip()
                                              for k in ("id", "risk", "observable_trigger", "stop_condition", "revision")):
            errors.append("risks[%d] requires risk/observable_trigger/stop_condition/revision" % index)
    contract = case.get("resource_contract", {})
    if isinstance(contract, dict):
        try:
            cap = decimal_value(contract["budget_cap"])
            if total > cap:
                errors.append("Revised plan exact cost %s exceeds budget_cap %s; revise resources explicitly or remain partial" %
                              (decimal_text(total), decimal_text(cap)))
        except (KeyError, InvalidOperation, ValueError):
            pass
        try:
            deadline = decimal_value(contract["deadline_days"])
            if days > deadline:
                errors.append("Revised plan serial est_days %s exceeds deadline_days %s" %
                              (decimal_text(days), decimal_text(deadline)))
        except (KeyError, InvalidOperation, ValueError):
            pass
    domains, domain_errors = audit_domains(case)
    if not domain_errors:
        selected = spec.get("selected_parameters")
        parameter_issues, _ = check_parameters(selected, domains, "/parameter_domains")
        errors.extend("selected_parameters: " + entry["message"] + " at " + entry["case_pointer"]
                      for entry in parameter_issues)
        if isinstance(selected, dict) and isinstance(scientific.get("steps"), list):
            for index, step in enumerate(scientific["steps"]):
                if not isinstance(step, dict) or not isinstance(step.get("parameters"), dict):
                    continue
                effective = dict(selected)
                effective.update(step["parameters"])
                step_issues, _ = check_parameters(effective, domains, "/scientific_plan/steps/%d/parameters" % index)
                errors.extend("steps[%d] effective parameters: %s" % (index, entry["message"])
                              for entry in step_issues)
    computed = {"steps": computed_steps, "recomputed_total_cost": decimal_text(total),
                "recomputed_serial_est_days": decimal_text(days),
                "time_model": "serial sum of explicitly declared step durations; no booking/calendar claim"}
    return errors, computed


def validate_revision_decisions(spec: Dict[str, Any], candidate_audit: Dict[str, Any]) -> List[str]:
    errors: List[str] = []
    raw = spec.get("candidate_revision_decisions")
    if not isinstance(raw, list):
        return ["candidate_revision_decisions must be an array"]
    decisions: Dict[str, Dict[str, Any]] = {}
    allowed = {"retain", "exact_arithmetic_correction", "nearest_valid_grid_repair",
               "mixed_exact_and_grid_repair", "reject"}
    for index, decision in enumerate(raw):
        if not isinstance(decision, dict) or not isinstance(decision.get("candidate_version"), str):
            errors.append("candidate_revision_decisions[%d] requires candidate_version" % index)
            continue
        version = decision["candidate_version"]
        if version in decisions:
            errors.append("Duplicate revision decision for " + version)
        decisions[version] = decision
        if decision.get("action") not in allowed:
            errors.append("Invalid revision action for %s: %s" % (version, decision.get("action")))
        if not isinstance(decision.get("rationale"), str) or not decision.get("rationale").strip():
            errors.append("Revision decision requires rationale for " + version)
        if not isinstance(decision.get("changes"), list):
            errors.append("Revision decision requires a changes array for " + version)
    for candidate in candidate_audit["candidates"]:
        version = candidate.get("version")
        if not version:
            errors.append("Malformed candidate %s requires an explicit human decision but has no valid version key" % candidate["candidate_key"])
            continue
        decision = decisions.get(version)
        if not decision:
            errors.append("Missing candidate revision decision for " + version)
            continue
        codes = {entry["code"] for entry in candidate["issues"]}
        arithmetic = bool(codes & {"subtotal_arithmetic_error", "total_cost_arithmetic_error"})
        grid = bool(codes & {"parameter_off_grid", "parameter_out_of_range", "enum_value_invalid"})
        blocking = bool(codes & {"over_budget", "over_deadline"})
        action = decision.get("action")
        if blocking and action != "reject":
            errors.append("%s is over budget/deadline and must be rejected or explicitly revised by a human; mechanical action cannot hide it" % version)
        if arithmetic and action not in {"exact_arithmetic_correction", "mixed_exact_and_grid_repair", "reject"}:
            errors.append("%s has exact arithmetic errors incompatible with action %s" % (version, action))
        if grid and action not in {"nearest_valid_grid_repair", "mixed_exact_and_grid_repair", "reject"}:
            errors.append("%s has domain errors incompatible with action %s" % (version, action))
        handled_codes = {"subtotal_arithmetic_error", "total_cost_arithmetic_error",
                         "parameter_off_grid", "parameter_out_of_range", "enum_value_invalid",
                         "over_budget", "over_deadline"}
        if codes - handled_codes and action != "reject":
            errors.append("%s has non-mechanical findings %s and must be rejected pending human correction" %
                          (version, sorted(codes - handled_codes)))
        if candidate.get("malformed") and action != "reject":
            errors.append("Malformed candidate %s must be rejected pending human correction" % version)
        if not codes and action != "retain":
            errors.append("Issue-free candidate %s should use retain unless new external grounds are documented" % version)
        changes = decision.get("changes") if isinstance(decision.get("changes"), list) else []
        mechanical_actions = {"exact_arithmetic_correction", "nearest_valid_grid_repair", "mixed_exact_and_grid_repair"}
        if action in mechanical_actions:
            expected_changes: List[Dict[str, Any]] = []
            if arithmetic:
                expected_changes.extend(candidate.get("arithmetic_corrections", []))
            if grid:
                expected_changes.extend(candidate.get("parameter_repairs", []))
            unmatched = list(expected_changes)
            for change in changes:
                if not isinstance(change, dict):
                    errors.append("%s contains a non-object revision change" % version)
                    continue
                match_index = next((i for i, expected in enumerate(unmatched)
                                    if change.get("case_pointer") == expected.get("case_pointer")
                                    and json_equal(change.get("from"), expected.get("from"))
                                    and json_equal(change.get("to"), expected.get("to"))), None)
                if match_index is None:
                    errors.append("%s contains a change not equal to the deterministic correction/repair proposal: %s" %
                                  (version, change))
                else:
                    unmatched.pop(match_index)
            if unmatched:
                errors.append("%s omits deterministic correction/repair changes at: %s" %
                              (version, [entry.get("case_pointer") for entry in unmatched]))
        elif action in {"reject", "retain"} and changes:
            errors.append("%s action %s must not hide findings behind authored changes; keep changes empty" % (version, action))
    known_versions = {c.get("version") for c in candidate_audit["candidates"] if c.get("version")}
    for version in decisions:
        if version not in known_versions:
            errors.append("Revision decision names unknown candidate version: " + version)
    return errors


def markdown_escape(value: Any) -> str:
    return str(value).replace("|", "\\|").replace("\n", " ")


def render_plan_markdown(plan: Dict[str, Any]) -> str:
    scientific = plan["scientific_plan"]
    lines = ["# " + str(plan["title"]), "",
             "> " + str(plan.get("artifact_label", "planning artifact — unmeasured")),
             "> Planning artifact only. Compile status is not scientific validity, laboratory safety approval, a vendor quote, or a reservation.", "",
             "**Plan ID:** `%s`  " % plan["plan_id"], "**Case ID:** `%s`  " % plan["case_id"],
             "**Exact serial plan:** %s %s; %s day (no queue/calendar guarantee)" %
             (plan["recomputed_total_cost"], plan.get("currency", "unspecified_currency"), plan["recomputed_serial_est_days"]), "",
             "## Research goal", "", plan["research_goal"]["statement"],
             "Evidence: " + ", ".join(plan["research_goal"].get("evidence", [])), "", "## Selected parameters", "",
             "```json", json.dumps(plan["selected_parameters"], ensure_ascii=False, indent=2, sort_keys=True), "```", "",
             "## Falsifiable hypotheses", ""]
    for item in scientific["hypotheses"]:
        lines.extend(["### %s" % item["id"], item["statement"], "**Falsification:** " + item["falsification"],
                      "Evidence: " + ", ".join(item.get("evidence", [])), ""])
    lines.extend(["## Operational variables", "", "| Role | Name | Operational definition | Measurement | Unit | Evidence |",
                  "|---|---|---|---|---|---|"])
    for role, values in scientific["variables"].items():
        for item in values:
            lines.append("| %s | %s | %s | %s | %s | %s |" %
                         (role, markdown_escape(item["name"]), markdown_escape(item["operational_definition"]),
                          markdown_escape(item["measurement"]), markdown_escape(item["unit"]),
                          markdown_escape(", ".join(item.get("evidence", [])))))
    lines.extend(["", "## Controls and excluded confounders", ""])
    for item in scientific["controls"]:
        lines.extend(["### %s (%s)" % (item["id"], item["type"]), item["purpose"],
                      "Procedure: " + str(item["procedure"]),
                      "Confounders excluded: " + ", ".join(map(str, item["confounders_excluded"])),
                      "Evidence: " + ", ".join(item.get("evidence", [])), ""])
    lines.extend(["### Confounder register", "", "| Name | Potential effect | Excluded by | Evidence |", "|---|---|---|---|"])
    for item in scientific["confounders"]:
        lines.append("| %s | %s | %s | %s |" %
                     (markdown_escape(item["name"]), markdown_escape(item["effect"]),
                      markdown_escape(item["excluded_by"]), markdown_escape(", ".join(item.get("evidence", [])))))
    lines.extend(["", "## Executable planning steps", "", "| ID | Action | Resources | Parameters | Days | Exact cost | Evidence |",
                  "|---|---|---|---|---:|---:|---|"])
    for item in scientific["steps"]:
        cost = exact_sum(exact_product(decimal_value(entry["unit_price"]), decimal_value(entry["quantity"]))
                         for entry in item["cost_items"])
        lines.append("| %s | %s | %s | %s | %s | %s | %s |" %
                     (item["id"], markdown_escape(item["action"]), markdown_escape(", ".join(item["resources"])),
                      markdown_escape(json.dumps(item["parameters"], ensure_ascii=False, sort_keys=True)),
                      item["duration_days"], decimal_text(cost), markdown_escape(", ".join(item.get("evidence", [])))))
    lines.extend(["", "## Equipment, materials and replaceability", ""])
    for item in scientific["equipment_materials"]:
        lines.extend(["### %s — %s" % (item["id"], item["name"]), str(item["specification"]),
                      "Replaceability: " + json.dumps(item["replaceability"], ensure_ascii=False, sort_keys=True),
                      "Evidence: " + ", ".join(item.get("evidence", [])), ""])
    lines.extend(["## Acceptance criteria", ""])
    for item in scientific["acceptance_criteria"]:
        lines.append("- **%s** `%s %s %s %s`; measurement/review: %s. Evidence: %s" %
                     (item["id"], item["metric"], item["operator"], item["threshold"], item["unit"],
                      item["measurement"], ", ".join(item.get("evidence", []))))
    lines.extend(["", "## Risks: observable trigger → stop → revision", ""])
    for item in scientific["risks"]:
        lines.extend(["### %s: %s" % (item["id"], item["risk"]),
                      "- Observable trigger: " + item["observable_trigger"],
                      "- Stop: " + item["stop_condition"], "- Revision: " + item["revision"],
                      "- Evidence: " + ", ".join(item.get("evidence", [])), ""])
    lines.extend(["## Candidate revision decisions", ""])
    for item in plan["candidate_revision_decisions"]:
        lines.append("- **%s — %s**: %s Evidence: %s" %
                     (item["candidate_version"], item["action"], item["rationale"], ", ".join(item.get("evidence", []))))
    lines.extend(["", "## Uncertainty and confirmation", ""])
    for item in plan["uncertainty"]:
        lines.append("- %s: %s" % (item.get("topic", "unknown"), item.get("statement", item)))
    for item in plan["confirmation_items"]:
        lines.append("- **%s (%s)**: %s — %s" % (item["id"], item["owner"], item["item"], item["reason"]))
    lines.extend(["", "## Change log", ""])
    for item in plan["change_log"]:
        lines.append("- **%s**: %s" % (item.get("action", "change"), item.get("detail", item)))
    return "\n".join(lines) + "\n"


def render_evidence_markdown(matrix: Dict[str, Any]) -> str:
    lines = ["# Evidence admission matrix", "",
             "> " + str(matrix.get("artifact_label", "planning evidence matrix — unmeasured")), "",
             "Only verified normalized-whitespace material quotes, verified case JSON pointers, or explicitly labeled assumptions are admitted. Case/task inputs are not external scientific evidence.", "",
             "| ID | Type | Claim | Source / pointer | Admission | Locator |", "|---|---|---|---|---|---|"]
    for entry in matrix["entries"]:
        source = entry.get("relative_path", entry.get("pointer", "explicit assumption"))
        if entry["type"] == "material_quote":
            admission = "verified" if entry.get("verified") else "REJECTED: " + str(entry.get("error", "not verified"))
            locator = json.dumps(entry.get("locator", entry.get("matches", [])), ensure_ascii=False, sort_keys=True)
        elif entry["type"] == "case_json_pointer":
            admission = "verified expected value" if entry.get("verified") else "REJECTED: " + str(entry.get("error", "not verified"))
            locator = entry.get("pointer", "")
        else:
            admission = "assumption; confirm via " + str(entry.get("confirmation_item"))
            locator = "not externally verified"
        lines.append("| %s | %s | %s | %s | %s | %s |" %
                     (entry["id"], entry["type"], markdown_escape(entry.get("claim")),
                      markdown_escape(source), markdown_escape(admission), markdown_escape(locator)))
    lines.extend(["", "## Claim bindings", "", "| Plan JSON pointer | Evidence ID | Support | Admitted |", "|---|---|---|---|"])
    for binding in matrix["bindings"]:
        lines.append("| `%s` | %s | %s | %s |" % (binding["plan_pointer"], binding["evidence_id"],
                                                   binding["support_type"], binding["admitted"]))
    return "\n".join(lines) + "\n"


def fallback_svg(path: Path, candidate_audit: Dict[str, Any], matrix: Dict[str, Any]) -> None:
    rows = []
    for index, candidate in enumerate(candidate_audit["candidates"]):
        y = 80 + index * 45
        rows.append('<text x="30" y="%d" font-size="14">%s: cost=%s %s; days=%s; issues=%d</text>' %
                    (y, html.escape(candidate["candidate_key"]), html.escape(str(candidate.get("recomputed_total_cost"))),
                     html.escape(str(candidate_audit.get("currency"))), html.escape(str(candidate.get("est_days"))),
                     len(candidate["issues"])))
    svg = ['<svg xmlns="http://www.w3.org/2000/svg" width="1000" height="%d" viewBox="0 0 1000 %d">' %
           (160 + 45 * len(rows), 160 + 45 * len(rows)),
           '<rect width="100%" height="100%" fill="white"/>',
           '<text x="30" y="35" font-size="20">%sCandidate / evidence comparison (text fallback; PNG unavailable)</text>' %
           ("SYNTHETIC EXAMPLE — " if candidate_audit.get("synthetic_example") else ""),
           '<text x="30" y="58" font-size="13">Material quotes=%d, case pointers=%d, assumptions=%d</text>' %
           (matrix["summary"].get("verified_material_quotes", 0), matrix["summary"].get("verified_case_pointers", 0),
            matrix["summary"].get("explicit_assumptions", 0))] + rows + ["</svg>"]
    write_text(path, "\n".join(svg) + "\n")


def render_comparison(output: Path, candidate_audit: Dict[str, Any], matrix: Dict[str, Any]) -> Tuple[List[str], bool]:
    warnings: List[str] = []
    svg_path = output / "candidate_evidence_comparison.svg"
    png_path = output / "candidate_evidence_comparison.png"
    try:
        import matplotlib
        matplotlib.use("Agg")
        import matplotlib.pyplot as plt
        candidates = candidate_audit["candidates"]
        labels = [c["candidate_key"] for c in candidates] or ["none"]
        costs = [float(c["recomputed_total_cost"]) if c.get("recomputed_total_cost") is not None else 0.0 for c in candidates] or [0.0]
        days = []
        for candidate in candidates:
            try:
                days.append(float(decimal_value(candidate.get("est_days"))))
            except (InvalidOperation, ValueError):
                days.append(0.0)
        if not days:
            days = [0.0]
        colors = ["#c0392b" if c.get("issues") else "#2878b5" for c in candidates] or ["#999999"]
        figure, axes = plt.subplots(1, 3, figsize=(13, 4.6))
        x = list(range(len(labels)))
        axes[0].bar(x, costs, color=colors)
        if candidate_audit.get("budget_cap") is not None:
            axes[0].axhline(float(candidate_audit["budget_cap"]), color="black", linestyle="--", label="budget cap")
            axes[0].legend(fontsize=8)
        axes[0].set_title("Exact recomputed candidate cost")
        axes[0].set_ylabel(str(candidate_audit.get("currency")))
        axes[1].bar(x, days, color=colors)
        if candidate_audit.get("deadline_days") is not None:
            axes[1].axhline(float(candidate_audit["deadline_days"]), color="black", linestyle="--", label="deadline")
            axes[1].legend(fontsize=8)
        axes[1].set_title("Declared candidate duration")
        axes[1].set_ylabel("day")
        for axis in axes[:2]:
            axis.set_xticks(x)
            axis.set_xticklabels(labels, rotation=25, ha="right", fontsize=8)
            axis.grid(axis="y", alpha=0.2)
        summary = matrix["summary"]
        evidence_labels = ["verified\nmaterial quotes", "verified\ncase pointers", "explicit\nassumptions"]
        evidence_values = [summary.get("verified_material_quotes", 0), summary.get("verified_case_pointers", 0),
                           summary.get("explicit_assumptions", 0)]
        axes[2].bar(evidence_labels, evidence_values, color=["#1b9e77", "#7570b3", "#d95f02"])
        axes[2].set_title("Evidence admission (not a quality score)")
        axes[2].set_ylabel("entry count")
        axes[2].grid(axis="y", alpha=0.2)
        title_prefix = "SYNTHETIC EXAMPLE — " if candidate_audit.get("synthetic_example") else ""
        figure.suptitle(title_prefix + "Candidate forensics and provenance — planning only, no scientific optimization claim", fontsize=12)
        figure.tight_layout()
        figure.savefig(svg_path, format="svg", metadata={"Date": None})
        figure.savefig(png_path, format="png", dpi=160, metadata={"Software": "evidence_plan.py"})
        plt.close(figure)
        if not png_path.is_file() or png_path.stat().st_size < 100:
            raise RuntimeError("matplotlib did not produce a substantive PNG")
    except Exception as exc:
        warnings.append("Optional matplotlib PNG/SVG rendering unavailable/failed: %s: %s. Text fallback SVG written; real PNG preview missing, so result is partial." %
                        (type(exc).__name__, str(exc)))
        fallback_svg(svg_path, candidate_audit, matrix)
        if png_path.exists():
            png_path.unlink()
    return warnings, png_path.is_file()


def source_outputs(case_path: Path, task_path: Path, matrix: Dict[str, Any]) -> List[Dict[str, Any]]:
    sources = [input_identity(case_path, "case_input"), input_identity(task_path, "task_input")]
    for entry in matrix["entries"]:
        if entry["type"] == "material_quote":
            sources.append({"role": "material_quote", "evidence_id": entry["id"],
                            "source_id": entry.get("source_id"), "relative_path": entry.get("relative_path"),
                            "sha256": entry.get("source_sha256"), "verified": entry.get("verified"),
                            "locators": entry.get("matches", []), "claim": entry.get("claim")})
        elif entry["type"] == "case_json_pointer":
            sources.append({"role": "case_contract_pointer", "evidence_id": entry["id"],
                            "pointer": entry.get("pointer"), "verified": entry.get("verified"),
                            "external_scientific_evidence": False, "claim": entry.get("claim")})
        else:
            sources.append({"role": "explicit_assumption", "evidence_id": entry["id"],
                            "claim": entry.get("claim"), "externally_verified": False,
                            "confirmation_item": entry.get("confirmation_item")})
    return sources


def make_result(case: Dict[str, Any], paths: Dict[str, Path], status: str,
                plan: Dict[str, Any], matrix: Dict[str, Any], candidate_audit: Dict[str, Any],
                validation: Dict[str, Any], sources: List[Dict[str, Any]],
                uncertainty: List[Dict[str, Any]], change_log: List[Dict[str, Any]],
                confirmation_items: List[Dict[str, Any]], png_ready: bool) -> Dict[str, Any]:
    fields = required_fields(case)
    assumptions = [entry for entry in matrix["entries"] if entry["type"] == "explicit_assumption"]
    decisions = plan.get("candidate_revision_decisions", [])
    known_values: Dict[str, Any] = {
        "revised_plan": plan, "plan": plan, "experimental_plan": plan,
        "scientific_plan": plan.get("scientific_plan"),
        "candidate_assessment": {"candidate_audit": candidate_audit, "revision_decisions": decisions},
        "candidate_audit": candidate_audit, "candidate_revisions": decisions,
        "validation": validation, "status": status, "uncertainty": uncertainty,
        "sources": sources, "change_log": change_log, "confirmation_items": confirmation_items,
        "assumptions": assumptions, "evidence": matrix, "evidence_matrix": matrix,
        "risks": plan.get("scientific_plan", {}).get("risks", []),
        "resource_contract": {"value": case.get("resource_contract"),
                              "status": "prospective_planning_only_not_quote_reservation_or_safety_approval"},
        "parameters": plan.get("selected_parameters"),
        "steps": plan.get("scientific_plan", {}).get("steps", []),
        "controls": plan.get("scientific_plan", {}).get("controls", []),
        "artifacts": {"plan_json": "plan.json", "plan_markdown": "plan.md",
                      "evidence_matrix_json": "evidence_matrix.json", "evidence_matrix_markdown": "evidence_matrix.md",
                      "candidate_audit_json": "candidate_audit.json", "validation_json": "validation.json",
                      "comparison_svg": "candidate_evidence_comparison.svg",
                      "comparison_png": "candidate_evidence_comparison.png" if png_ready else None},
        "limitations": uncertainty,
    }
    unknown = [field for field in fields if field != "case_id" and field not in KNOWN_FIELDS]
    if unknown:
        status = "partial"
        known_values["status"] = status
    result: Dict[str, Any] = {"case_id": case.get("case_id", "unknown_case")}
    for field in fields:
        if field == "case_id":
            continue
        if field in known_values:
            result[field] = known_values[field]
        else:
            result[field] = {"partial": True, "required_field": field,
                             "reason": "No safe deterministic semantic mapping is defined for this organizer-required field",
                             "required_action": "Author a substantive mapping; no content was fabricated"}
    # Preserve substantive standard fields even when the organizer does not list them.
    for field in ("status", "sources", "uncertainty", "change_log", "confirmation_items"):
        if field not in result:
            result[field] = known_values[field]
    result.update({
        "output_contract": {"required_fields": fields, "unknown_fields": unknown,
                            "all_required_fields_present": all(field in result for field in fields)},
        "scientific_or_safety_approval": False,
        "synthetic_example": case.get("synthetic") is True,
        "artifact_label": "SMALL SYNTHETIC EXAMPLE — not an organizer result" if case.get("synthetic") is True else "planning result — unmeasured",
        "resource_contract_interpretation": "Prospective planning information only; never a real quote, reservation, or safety approval.",
        "rendering": {"svg": "candidate_evidence_comparison.svg",
                      "png": "candidate_evidence_comparison.png" if png_ready else None,
                      "png_available": png_ready},
    })
    return result


def command_compile(args: argparse.Namespace) -> int:
    paths = resolve_paths(args)
    work, output = paths["work"], paths["output"]
    work.mkdir(parents=True, exist_ok=True)
    output.mkdir(parents=True, exist_ok=True)
    case: Dict[str, Any] = {}
    spec: Dict[str, Any] = {}
    fatal: List[str] = []
    catalog: Dict[str, Any] = {"sources": [], "summary": {}}
    try:
        loaded_case = load_json(paths["case"])
        if not isinstance(loaded_case, dict):
            raise InputFailure("case must be a JSON object")
        case = loaded_case
        task_text = read_bytes(paths["task"]).decode("utf-8-sig")
        if not task_text.strip():
            raise InputFailure("task.md is empty")
        loaded_catalog = load_json(work / "source_catalog.json")
        if not isinstance(loaded_catalog, dict):
            raise InputFailure("source_catalog.json must be an object")
        catalog = loaded_catalog
        recorded_materials = catalog.get("materials_root")
        if not isinstance(recorded_materials, str) or Path(recorded_materials).resolve() != paths["materials"]:
            raise InputFailure("--materials differs from the bootstrap material root; rerun bootstrap with this root")
        for key, path in (("case_input", paths["case"]), ("task_input", paths["task"])):
            recorded = catalog.get(key, {}).get("sha256")
            if recorded != sha256_file(path):
                raise InputFailure(key + " changed after bootstrap; rerun bootstrap")
        spec_loaded = load_json(paths["spec"])
        if not isinstance(spec_loaded, dict):
            raise InputFailure("plan spec must be a JSON object")
        spec = spec_loaded
    except (OSError, ValueError, UnicodeDecodeError, InputFailure) as exc:
        fatal.append(str(exc))
    if fatal:
        message = "Compile input blocked: " + "; ".join(fatal)
        result = early_result(case, paths["case"], paths["task"], catalog if catalog.get("sources") else None,
                              message, "blocked")
        write_json(output / "result.json", result)
        write_json(output / "validation.json", {"status": "fail", "errors": fatal, "warnings": []})
        return 2

    candidate_audit = audit_candidates(case)
    matrix, evidence_errors, evidence_warnings = validate_evidence(spec, case, catalog)
    binding_errors = bind_claims(spec, matrix)
    source_errors = validate_declared_sources(spec, matrix)
    schema_errors, computed = validate_scientific_schema(spec, case)
    decision_errors = validate_revision_decisions(spec, candidate_audit)
    errors = evidence_errors + binding_errors + source_errors + schema_errors + decision_errors
    # Invalid canonical domains/contracts are compile errors; candidate-specific defects are audited and decided.
    errors.extend("Canonical domain: " + entry["message"] for entry in candidate_audit["domain_issues"])
    errors.extend("Canonical contract: " + entry["message"] for entry in candidate_audit["contract_issues"])
    matrix["case_id"] = case.get("case_id", "unknown_case")
    matrix["synthetic_example"] = case.get("synthetic") is True
    matrix["artifact_label"] = "SMALL SYNTHETIC EXAMPLE — not an organizer result" if case.get("synthetic") is True else "planning evidence matrix — unmeasured"
    matrix["summary"] = {
        "verified_material_quotes": sum(1 for e in matrix["entries"] if e["type"] == "material_quote" and e.get("verified")),
        "rejected_material_quotes": sum(1 for e in matrix["entries"] if e["type"] == "material_quote" and not e.get("verified")),
        "verified_case_pointers": sum(1 for e in matrix["entries"] if e["type"] == "case_json_pointer" and e.get("verified")),
        "rejected_case_pointers": sum(1 for e in matrix["entries"] if e["type"] == "case_json_pointer" and not e.get("verified")),
        "explicit_assumptions": sum(1 for e in matrix["entries"] if e["type"] == "explicit_assumption"),
        "claim_bindings": len(matrix["bindings"]),
        "interpretation": "Counts are provenance inventory, never a scientific quality score",
    }
    uncertainty = spec.get("uncertainty", [])
    if not isinstance(uncertainty, list):
        uncertainty = [{"topic": "invalid_uncertainty", "statement": "Spec uncertainty was not an array"}]
        errors.append("uncertainty must be an array")
    change_log = spec.get("change_log", [])
    if not isinstance(change_log, list):
        change_log = []
        errors.append("change_log must be an array")
    confirmation_items, _ = validate_confirmation_items(spec)
    scientific = spec.get("scientific_plan", {})
    if computed:
        scientific = dict(scientific)
        scientific["steps"] = computed["steps"]
    plan = {
        "schema_version": SCHEMA_VERSION, "plan_id": spec.get("plan_id"), "title": spec.get("title"),
        "case_id": case.get("case_id", "unknown_case"),
        "synthetic_example": case.get("synthetic") is True,
        "artifact_label": "SMALL SYNTHETIC EXAMPLE — not an organizer result" if case.get("synthetic") is True else "planning artifact — unmeasured",
        "outcome_status": "planning_only_unmeasured",
        "research_goal": spec.get("research_goal"), "selected_parameters": spec.get("selected_parameters"),
        "scientific_plan": scientific,
        "total_cost": spec.get("total_cost"), "est_days": spec.get("est_days"),
        "recomputed_total_cost": computed.get("recomputed_total_cost"),
        "recomputed_serial_est_days": computed.get("recomputed_serial_est_days"),
        "time_model": computed.get("time_model"),
        "currency": case.get("resource_contract", {}).get("currency", "unspecified_currency")
                    if isinstance(case.get("resource_contract"), dict) else "unspecified_currency",
        "candidate_revision_decisions": spec.get("candidate_revision_decisions", []),
        "uncertainty": uncertainty, "change_log": change_log, "confirmation_items": confirmation_items,
        "resource_contract_status": "prospective_planning_only_not_quote_reservation_or_safety_approval",
        "scientific_or_safety_approval": False,
    }
    sources = source_outputs(paths["case"], paths["task"], matrix)
    render_warnings, png_ready = render_comparison(output, candidate_audit, matrix)
    warnings = evidence_warnings + render_warnings
    checks = [
        {"name": "material_quote_admission", "status": "pass" if not evidence_errors else "fail",
         "detail": "Normalized-whitespace verbatim matching with raw/normalized offsets and line/page locators"},
        {"name": "claim_binding", "status": "pass" if not binding_errors else "fail",
         "detail": "All structured claim-bearing plan nodes require admitted evidence or explicit assumptions"},
        {"name": "declared_source_registry", "status": "pass" if not source_errors else "fail",
         "detail": "Author sources cover every quote, case pointer and assumption exactly once with matching roles"},
        {"name": "scientific_plan_schema_and_revised_constraints", "status": "pass" if not schema_errors else "fail",
         "detail": "Operational variables, controls, resources, exact revised cost/time, finite selected parameters"},
        {"name": "candidate_revision_dispositions", "status": "pass" if not decision_errors else "fail",
         "detail": "Original candidate findings remain visible; over-budget/deadline candidates cannot be silently repaired"},
        {"name": "real_png_preview", "status": "pass" if png_ready else "warning",
         "detail": "matplotlib rendering" if png_ready else "PNG unavailable; SVG text fallback retained"},
    ]
    validation = {
        "schema_version": SCHEMA_VERSION, "status": "fail" if errors else "pass",
        "case_id": case.get("case_id", "unknown_case"),
        "synthetic_example": case.get("synthetic") is True,
        "passed": not errors, "errors": errors, "warnings": warnings, "checks": checks,
        "candidate_findings_are_not_hidden": True,
        "candidate_original_issue_count": candidate_audit["summary"]["issue_count"],
        "meaning": "pass applies to planning artifact validation, not scientific efficacy, safety, ethics, resource availability, or approval",
    }
    write_json(output / "plan.json", plan)
    write_text(output / "plan.md", render_plan_markdown(plan))
    write_json(output / "evidence_matrix.json", matrix)
    write_text(output / "evidence_matrix.md", render_evidence_markdown(matrix))
    write_json(output / "candidate_audit.json", candidate_audit)
    write_json(output / "validation.json", validation)
    # Complete requires every dynamic field to have a known substantive mapping.
    unknown = [f for f in required_fields(case) if f != "case_id" and f not in KNOWN_FIELDS]
    if not errors and png_ready and not unknown:
        status = "complete"
    else:
        status = "partial"
    compile_changes = list(change_log) + [
        {"action": "compile_evidence_and_candidate_forensics", "spec_sha256": sha256_file(paths["spec"]),
         "validation_status": validation["status"], "original_candidate_issue_count": candidate_audit["summary"]["issue_count"]},
        {"action": "preserve_planning_boundary", "detail": "No measurements, scientific superiority, quote, reservation, or safety approval asserted"},
    ]
    result = make_result(case, paths, status, plan, matrix, candidate_audit, validation,
                         sources, uncertainty, compile_changes, confirmation_items, png_ready)
    write_json(output / "result.json", result)
    return 2 if errors else 0


def resolve_paths(args: argparse.Namespace) -> Dict[str, Path]:
    work = Path(args.work).expanduser().resolve()
    spec = Path(args.spec).expanduser().resolve() if args.spec else work / "plan_spec.json"
    return {
        "case": Path(args.case).expanduser().resolve(),
        "task": Path(args.task).expanduser().resolve(),
        "materials": Path(args.materials).expanduser().resolve(),
        "work": work,
        "output": Path(args.output).expanduser().resolve(),
        "spec": spec,
    }


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=__doc__)
    subparsers = parser.add_subparsers(dest="command", required=True)
    for command in ("bootstrap", "compile"):
        sub = subparsers.add_parser(command)
        sub.add_argument("--case", default="/input/case.json", help="Organizer case JSON")
        sub.add_argument("--task", default="/input/task.md", help="Organizer task Markdown")
        sub.add_argument("--materials", default="/input", help="Material root directory or one material file")
        sub.add_argument("--work", default="/app/work", help="Working directory")
        sub.add_argument("--output", default="/app/output", help="Final artifact directory")
        sub.add_argument("--spec", default=None, help="Authored plan spec (default: WORK/plan_spec.json)")
    return parser


def main(argv: Optional[Sequence[str]] = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    try:
        if args.command == "bootstrap":
            return command_bootstrap(args)
        if args.command == "compile":
            return command_compile(args)
        parser.error("unknown command")
    except Exception as exc:
        # Last-resort honest partial, without hiding the exception class or claiming success.
        try:
            paths = resolve_paths(args)
            paths["output"].mkdir(parents=True, exist_ok=True)
            result = early_result({}, paths["case"], paths["task"], None,
                                  "Unhandled %s: %s" % (type(exc).__name__, str(exc)), "blocked")
            write_json(paths["output"] / "result.json", result)
        except Exception:
            pass
        print("evidence_plan.py: %s: %s" % (type(exc).__name__, str(exc)), file=sys.stderr)
        return 2
    return 2


if __name__ == "__main__":
    sys.exit(main())
