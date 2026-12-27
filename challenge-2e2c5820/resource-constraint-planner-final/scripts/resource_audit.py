#!/usr/bin/env python3
"""Deterministic resource arithmetic and calendar audit; Python standard library only."""

import argparse
import csv
import hashlib
import json
import math
import sys
from decimal import Decimal, ROUND_CEILING
from pathlib import Path

CATEGORIES = (
    "assumptions_variables", "controls", "equipment_materials", "time_cost",
    "parameter_ranges", "risks_anomalies", "ethics_safety",
)
FEASIBILITY_RANK = {"feasible": 0, "conditionally_feasible": 1, "undetermined": 2, "infeasible": 3}
RUNTIME_CONTRACT_ORDER = ("case_id", "status", "sources", "uncertainty", "change_record")
RUNTIME_CONTRACT_FIELDS = set(RUNTIME_CONTRACT_ORDER)


class AuditError(Exception):
    pass


def load_json(path):
    try:
        with Path(path).open("r", encoding="utf-8") as handle:
            return json.load(handle, parse_float=Decimal,
                             parse_constant=lambda value: (_ for _ in ()).throw(
                                 AuditError("non-finite JSON number: " + value)))
    except (OSError, json.JSONDecodeError) as exc:
        raise AuditError("cannot read JSON %s: %s" % (path, exc))


def plain(value):
    if isinstance(value, Decimal):
        return str(value)
    if isinstance(value, dict):
        return {str(key): plain(item) for key, item in value.items()}
    if isinstance(value, (list, tuple)):
        return [plain(item) for item in value]
    return value


def write_json(path, value):
    Path(path).write_text(json.dumps(plain(value), ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def decimal(value, context, allow_none=False):
    if value is None and allow_none:
        return None
    if isinstance(value, bool) or value is None:
        raise AuditError(context + " must be a finite decimal, not " + repr(value))
    try:
        result = Decimal(str(value))
    except Exception:
        raise AuditError(context + " is not a decimal: " + repr(value))
    if not result.is_finite():
        raise AuditError(context + " must be finite")
    return result


def integer(value, context, minimum=0, allow_none=False):
    result = decimal(value, context, allow_none)
    if result is None:
        return None
    if result != result.to_integral_value() or result < minimum:
        raise AuditError("%s must be an integer >= %s" % (context, minimum))
    return int(result)


def ceil_decimal(value):
    return int(value.to_integral_value(rounding=ROUND_CEILING))


def dec_text(value):
    if value is None:
        return ""
    if isinstance(value, Decimal):
        return str(value)
    if isinstance(value, (list, tuple)):
        return "[" + ", ".join(dec_text(item) for item in value) + "]"
    if isinstance(value, dict):
        return json.dumps(plain(value), ensure_ascii=False, sort_keys=True)
    return str(value)


def require_citation(value, context):
    if not isinstance(value, dict):
        raise AuditError(context + " must be a citation object")
    for key in ("source", "locator", "quote"):
        if not isinstance(value.get(key), str) or not value.get(key).strip():
            raise AuditError(context + "." + key + " must be a non-empty string")


def contract_fields(contract):
    """Return ordered {name: specification}; accepts list/dict/properties/fields/outputs."""
    specs = []
    if contract is None:
        return {}, []
    if isinstance(contract, list):
        specs = contract
    elif isinstance(contract, dict):
        if isinstance(contract.get("properties"), dict):
            required = set(contract.get("required", []))
            result = {}
            for name, spec in contract["properties"].items():
                item = dict(spec) if isinstance(spec, dict) else {"type": spec}
                item.setdefault("required", name in required)
                result[name] = item
            return result, list(result)
        container = contract.get("fields", contract.get("outputs"))
        if isinstance(container, dict):
            specs = [dict(spec, name=name) if isinstance(spec, dict) else
                     {"name": name, "type": spec} for name, spec in container.items()]
        elif isinstance(container, list):
            specs = container
        else:
            specs = [dict(spec, name=name) if isinstance(spec, dict) else
                     {"name": name, "type": spec} for name, spec in contract.items()
                     if name != "required"]
    else:
        raise AuditError("output_contract must be a list or object")
    result = {}
    for index, spec in enumerate(specs):
        if isinstance(spec, str):
            name, item = spec, {}
        elif isinstance(spec, dict):
            item = dict(spec)
            name = item.get("name", item.get("key", item.get("id")))
        else:
            raise AuditError("invalid output_contract entry %d" % index)
        if not isinstance(name, str) or not name:
            raise AuditError("output_contract entry %d lacks name" % index)
        if name in result:
            raise AuditError("duplicate output_contract field: " + name)
        item.setdefault("required", True)
        result[name] = item
    return result, list(result)


def check_json_type(value, expected, context):
    if expected is None:
        return
    expected_types = expected if isinstance(expected, list) else [expected]
    checks = {
        "string": lambda item: isinstance(item, str),
        "number": lambda item: isinstance(item, (int, float, Decimal)) and not isinstance(item, bool) and
                              (not isinstance(item, float) or math.isfinite(item)) and
                              (not isinstance(item, Decimal) or item.is_finite()),
        "integer": lambda item: (isinstance(item, int) and not isinstance(item, bool)) or
                               (isinstance(item, float) and math.isfinite(item) and item.is_integer()) or
                                (isinstance(item, Decimal) and item == item.to_integral_value()),
        "boolean": lambda item: isinstance(item, bool),
        "array": lambda item: isinstance(item, list),
        "object": lambda item: isinstance(item, dict),
        "null": lambda item: item is None,
    }
    for name in expected_types:
        if name not in checks:
            raise AuditError(context + " has unsupported contract type " + str(name))
        if checks[name](value):
            return
    raise AuditError(context + " does not match contract type " + str(expected))


def contract_nullable(spec):
    expected = spec.get("type")
    return (spec.get("nullable") is True or expected == "null" or
            isinstance(expected, list) and "null" in expected or
            isinstance(spec.get("enum"), list) and None in spec["enum"])


def contract_placeholder(spec):
    """Return only an honest structural placeholder; never invent a scalar."""
    expected = spec.get("type")
    if isinstance(expected, list):
        expected = next((item for item in expected if item != "null"), None)
    if expected == "object" or isinstance(spec.get("properties"), dict):
        value = {}
        required = set(spec.get("required", [])) if isinstance(spec.get("required"), list) else set()
        for name, child in spec.get("properties", {}).items():
            child = child if isinstance(child, dict) else {"type": child}
            if name in required or child.get("required") is True:
                value[name] = contract_placeholder(child)
        return value
    if expected == "array":
        return []
    return None


def validate_contract_value(value, spec, path, missing, explicit=True, required=True):
    """Recursively validate and fill contract values, retaining full missing paths."""
    if not isinstance(spec, dict):
        spec = {"type": spec}
    if value is None:
        if contract_nullable(spec):
            return None
        if explicit:
            raise AuditError(path + " is null but the contract is not nullable")
        if required:
            missing.append(path)
        return None
    check_json_type(value, spec.get("type"), path)
    if "enum" in spec:
        allowed = spec["enum"]
        if not isinstance(allowed, list) or value not in allowed:
            raise AuditError(path + " is not in the contract enum")
    expected = spec.get("type")
    is_object = isinstance(value, dict) and (expected in (None, "object") or
                                              isinstance(expected, list) and "object" in expected)
    if is_object and isinstance(spec.get("properties"), dict):
        required_raw = spec.get("required", [])
        if not isinstance(required_raw, list):
            raise AuditError(path + ".required must be an array")
        required_names = set(required_raw)
        for name, child in spec["properties"].items():
            child = child if isinstance(child, dict) else {"type": child}
            child_path = path + "." + name
            child_required = name in required_names or child.get("required") is True
            if name not in value:
                value[name] = contract_placeholder(child) if child_required else None
                if child_required:
                    missing.append(child_path)
                continue
            value[name] = validate_contract_value(value[name], child, child_path, missing,
                                                   explicit=explicit, required=child_required)
    if isinstance(value, list) and isinstance(spec.get("items"), dict):
        for index, item in enumerate(value):
            value[index] = validate_contract_value(item, spec["items"], "%s[%d]" % (path, index),
                                                   missing, explicit=explicit)
    return value


def unique_result_key(preferred, order):
    key = preferred
    while key in order:
        key = "_" + key
    return key


def contract_mirror_key(order):
    return unique_result_key("contract_results", order)


def base_result(case):
    fields, order = contract_fields(case.get("output_contract"))
    mirror = contract_mirror_key(order)
    result = {
        "case_id": case.get("case_id"),
        "status": "partial",
        "feasibility": "undetermined",
        "sources": [],
        "uncertainty": ["Initialized before normalized review; quantitative and qualitative checks are pending."],
        "change_record": [{"action": "init", "detail": "Honest partial result created before review finalization."}],
        "output_contract": case.get("output_contract"),
        mirror: {name: None for name in order},
    }
    runtime = {name: result[name] for name in RUNTIME_CONTRACT_FIELDS}
    for name in order:
        result[name] = runtime[name] if name in RUNTIME_CONTRACT_FIELDS else contract_placeholder(fields[name])
        result[mirror][name] = result[name]
    return result


def command_init(args):
    case = load_json(args.case)
    if not isinstance(case, dict) or not isinstance(case.get("case_id"), str) or not case["case_id"]:
        raise AuditError("case.case_id must be a non-empty string")
    output = Path(args.output_dir)
    output.mkdir(parents=True, exist_ok=True)
    write_json(output / "result.json", base_result(case))
    print("partial result written: " + str(output / "result.json"))


class VersionAudit:
    def __init__(self, engine, raw, index):
        self.engine = engine
        self.raw = raw
        self.index = index
        self.version_id = raw.get("version_id")
        if not isinstance(self.version_id, str) or not self.version_id:
            raise AuditError("versions[%d].version_id is required" % index)
        self.issues = []
        self.calculations = {"version_id": self.version_id}
        self.schedule_rows = []
        self.schedule_status = "not_run"
        self.makespan = None
        self.deadline_slack = None
        self.material_release_floors = {}
        self.material_release_sources = {}
        self.material_unknown_steps = set()
        self.material_link_unknown = False

    def issue(self, code, message, hard=False, action="Resolve the named evidence or resource condition.",
              owner="responsible_researcher", acceptance="A cited record satisfies the stated condition.",
              due_hours=None):
        item = {
            "code": code, "severity": "hard_fail" if hard else "condition",
            "message": message, "action": action, "owner": owner,
            "acceptance_criterion": acceptance, "due_hours": due_hours,
        }
        self.issues.append(item)
        return item

    def unit(self, symbol, context):
        if not isinstance(symbol, str) or not symbol:
            raise AuditError(context + " requires an explicit unit")
        if symbol not in self.engine.units:
            raise AuditError(context + " uses undeclared/unknown unit " + symbol)
        return symbol

    def quantity(self, obj, context, allow_none=False):
        if obj is None and allow_none:
            return None, None
        if not isinstance(obj, dict):
            raise AuditError(context + " must be {value,unit}")
        value = decimal(obj.get("value"), context + ".value", allow_none)
        unit = self.unit(obj.get("unit"), context)
        return value, unit

    def run(self):
        self.audit_qualitative()
        self.audit_parameters()
        self.audit_resources_and_equipment()
        self.audit_materials()
        self.audit_samples()
        self.audit_costs()
        self.audit_approvals()
        self.schedule()
        self.audit_manual_corrections()
        hard = [item for item in self.issues if item["severity"] == "hard_fail"]
        conditions = [item for item in self.issues if item["severity"] == "condition"]
        if hard:
            status = "infeasible"
        elif conditions:
            status = "undetermined" if self.schedule_status == "unknown" else "conditionally_feasible"
        else:
            status = "feasible"
        return {
            "version_id": self.version_id,
            "feasibility": status,
            "hard_failure_count": len(hard),
            "condition_count": len(conditions),
            "issues": self.issues,
            "makespan_hours": self.makespan,
            "deadline_hours": self.engine.deadline_for(self.raw),
            "deadline_slack_hours": self.deadline_slack,
            "schedule_status": self.schedule_status,
            "theoretical_critical_path": self.calculations.get("critical_path"),
            "total_cost": self.calculations.get("costs", {}).get("total"),
            "currency": self.calculations.get("costs", {}).get("currency"),
            "qualitative_coverage": self.calculations.get("qualitative_coverage", {}),
        }

    def audit_qualitative(self):
        qualitative = self.raw.get("qualitative_review")
        if not isinstance(qualitative, dict):
            raise AuditError(self.version_id + ".qualitative_review must be an object")
        results, coverage = {}, {}
        for category in CATEGORIES:
            entries = qualitative.get(category)
            if not isinstance(entries, list):
                raise AuditError(self.version_id + ".qualitative_review." + category + " must be a list")
            if not entries:
                self.issue("missing_qualitative_content", category + " has no review entry.",
                           action="Add a source-grounded finding, evidence and condition for " + category + ".",
                           owner="scientific_reviewer", acceptance="The category contains a non-empty review entry.")
            verified_evidence = 0
            for entry_index, entry in enumerate(entries):
                context = "%s.qualitative_review.%s[%d]" % (self.version_id, category, entry_index)
                if not isinstance(entry, dict):
                    raise AuditError(context + " must be an object")
                for key in ("status", "finding", "evidence", "condition"):
                    if key not in entry:
                        raise AuditError(context + " missing " + key)
                if not isinstance(entry["finding"], str) or not entry["finding"].strip():
                    raise AuditError(context + ".finding must be non-empty")
                if not isinstance(entry["condition"], str) or not entry["condition"].strip():
                    raise AuditError(context + ".condition must be a non-empty string")
                evidence = entry["evidence"]
                entry_verified_evidence = 0
                if isinstance(evidence, dict):
                    require_citation(evidence, context + ".evidence")
                    entry_verified_evidence += 1
                elif isinstance(evidence, list):
                    for cite_index, citation in enumerate(evidence):
                        require_citation(citation, "%s.evidence[%d]" % (context, cite_index))
                    entry_verified_evidence += len(evidence)
                elif not isinstance(evidence, str):
                    raise AuditError(context + ".evidence must be text, citation, or citation list")
                verified_evidence += entry_verified_evidence
                if entry_verified_evidence == 0:
                    self.issue("qualitative_evidence_unverified", category + " entry %d has no located citation." % entry_index,
                               action="Attach a citation with source, root-relative path, locator and verbatim quote.",
                               owner="scientific_reviewer", acceptance="The finding is supported by a verified citation.")
                status = str(entry["status"])
                if status not in ("pass", "approved", "not_applicable", "unknown", "missing", "conditional",
                                  "pending", "fail", "hard_fail", "rejected", "denied"):
                    raise AuditError(context + " has unsupported qualitative status " + status)
                if status in ("hard_fail", "fail", "rejected", "denied") and category == "ethics_safety":
                    self.issue("ethics_safety_hard_fail", category + ": " + entry["finding"], hard=True,
                               action="Stop work until the responsible safety/ethics authority resolves the finding.",
                               owner="ethics_safety_authority", acceptance="Written authorization and safe revised plan are recorded.")
                elif status == "hard_fail":
                    self.issue("qualitative_hard_fail", category + ": " + entry["finding"], hard=True,
                               action=entry["condition"], owner="scientific_reviewer",
                               acceptance="The hard qualitative finding is resolved with retained evidence.")
                elif status in ("unknown", "missing", "conditional", "pending", "fail", "rejected", "denied"):
                    self.issue("qualitative_" + status, category + ": " + entry["finding"],
                               action=str(entry["condition"]) if entry["condition"] else "Resolve the qualitative finding.",
                               owner="scientific_reviewer", acceptance="The finding is resolved with retained evidence.")
            results[category] = entries
            coverage[category] = {"entries": len(entries), "verified_evidence": verified_evidence,
                                  "complete": bool(entries) and verified_evidence > 0}
        citations = self.raw.get("citations", [])
        if not isinstance(citations, list):
            raise AuditError(self.version_id + ".citations must be a list")
        for index, citation in enumerate(citations):
            require_citation(citation, "%s.citations[%d]" % (self.version_id, index))
        self.calculations["qualitative_review"] = results
        self.calculations["qualitative_coverage"] = coverage
        self.calculations["citations"] = citations

    def audit_parameters(self):
        parameters = self.raw.get("parameters", [])
        constraints = self.raw.get("parameter_constraints", [])
        if not isinstance(parameters, list) or not isinstance(constraints, list):
            raise AuditError(self.version_id + " parameters and parameter_constraints must be lists")
        values, rows = {}, []
        for index, param in enumerate(parameters):
            context = "%s.parameters[%d]" % (self.version_id, index)
            name = param.get("name")
            if not isinstance(name, str) or not name or name in values:
                raise AuditError(context + " requires a unique name")
            unit = self.unit(param.get("unit"), context)
            value = decimal(param.get("proposed_value"), context + ".proposed_value", allow_none=True)
            values[name] = (value, unit)
            row = {"name": name, "proposed_value": value, "unit": unit, "allowed": None,
                   "lower": None, "upper": None, "violations": []}
            if value is None:
                row["violations"].append("missing")
                self.issue("parameter_missing", name + " has no proposed value.", action="Provide the proposed value and unit.",
                           acceptance="A finite value in the declared unit is present.")
            allowed = param.get("allowed")
            if allowed is not None:
                if not isinstance(allowed, list) or not allowed:
                    raise AuditError(context + ".allowed must be a non-empty list")
                row["allowed"] = [decimal(item, context + ".allowed") for item in allowed]
                if value is not None and value not in row["allowed"]:
                    row["violations"].append("not_in_allowed")
            for key, label in (("min", "lower"), ("max", "upper")):
                if param.get(key) is not None:
                    row[label] = decimal(param[key], context + "." + key)
            if row["lower"] is not None and row["upper"] is not None and row["lower"] > row["upper"]:
                raise AuditError(context + " has min > max")
            if value is not None and row["lower"] is not None and value < row["lower"]:
                row["violations"].append("below_min")
            if value is not None and row["upper"] is not None and value > row["upper"]:
                row["violations"].append("above_max")
            tolerance = param.get("tolerance")
            if tolerance is not None:
                if not isinstance(tolerance, dict) or not isinstance(tolerance.get("source"), str) or not tolerance["source"].strip():
                    raise AuditError(context + ".tolerance requires a non-empty source")
                tol, tol_unit = self.quantity(tolerance, context + ".tolerance")
                if tol < 0 or tol_unit != unit:
                    raise AuditError(context + ".tolerance must be nonnegative and use the parameter unit")
                row["tolerance"] = {"value": tol, "unit": tol_unit, "source": tolerance["source"]}
            if any(item in row["violations"] for item in ("not_in_allowed", "below_min", "above_max")):
                self.issue("parameter_domain_violation", name + " violates its finite domain or bounds: " +
                           ", ".join(row["violations"]), hard=True,
                           action="Select an allowed value inside the declared bounds; do not merely relabel it.",
                           owner="protocol_author", acceptance="The revised value passes allowed-set and bound checks.")
            rows.append(row)
        constraint_rows = []
        operators = {
            "<": lambda a, b: a < b, "<=": lambda a, b: a <= b,
            "==": lambda a, b: a == b, ">=": lambda a, b: a >= b, ">": lambda a, b: a > b,
        }
        for index, constraint in enumerate(constraints):
            context = "%s.parameter_constraints[%d]" % (self.version_id, index)
            left, operator = constraint.get("left"), constraint.get("operator")
            if left not in values or operator not in operators:
                raise AuditError(context + " has unknown left parameter/operator")
            left_value, left_unit = values[left]
            multiplier = decimal(constraint.get("multiplier", "1"), context + ".multiplier")
            if "right" in constraint:
                right_name = constraint["right"]
                if right_name not in values:
                    raise AuditError(context + " has unknown right parameter")
                right_value, right_unit = values[right_name]
            else:
                right_name = None
                right_value = decimal(constraint.get("right_value"), context + ".right_value", allow_none=True)
                right_unit = self.unit(constraint.get("right_unit", left_unit), context + ".right_unit")
            if right_unit != left_unit:
                raise AuditError(context + " compares different units without conversion")
            offset = decimal(constraint.get("offset", "0"), context + ".offset")
            passed = None if left_value is None or right_value is None else operators[operator](
                left_value, right_value * multiplier + offset)
            row = {"left": left, "operator": operator, "right": right_name,
                   "right_value": right_value, "right_unit": right_unit,
                   "multiplier": multiplier, "offset": offset, "passed": passed}
            constraint_rows.append(row)
            if passed is False:
                self.issue("cross_parameter_violation", left + " " + operator + " normalized right side is false.", hard=True,
                           action="Change the coupled parameters together and rerun all domain checks.",
                           owner="protocol_author", acceptance="The normalized cross-parameter expression evaluates true.")
            elif passed is None:
                self.issue("cross_parameter_unknown", left + " constraint cannot be evaluated because a value is missing.")
        self.calculations["parameters"] = {"values": rows, "constraints": constraint_rows}

    def resource_map(self):
        resources = self.raw.get("resources", [])
        if not isinstance(resources, list):
            raise AuditError(self.version_id + ".resources must be a list")
        result = {}
        for index, resource in enumerate(resources):
            context = "%s.resources[%d]" % (self.version_id, index)
            resource_id = resource.get("id")
            if not isinstance(resource_id, str) or not resource_id or resource_id in result:
                raise AuditError(context + " requires unique id")
            result[resource_id] = resource
        return result

    def interval(self, raw, context):
        if not isinstance(raw, list) or len(raw) != 2:
            raise AuditError(context + " must be [start_hours,end_hours]")
        start = decimal(raw[0], context + ".start")
        end = decimal(raw[1], context + ".end")
        if start < 0 or end <= start:
            raise AuditError(context + " requires 0 <= start < end")
        return [start, end]

    def audit_resources_and_equipment(self):
        resources = self.resource_map()
        used_resources = {use.get("resource_id") for step in self.raw.get("steps", [])
                          for use in step.get("resources", [])}
        used_resources.update(requirement.get("resource_id") for requirement in self.raw.get("equipment_requirements", []))
        rows = []
        for resource_id, resource in resources.items():
            capacity = integer(resource.get("capacity", 1), resource_id + ".capacity", minimum=1)
            status = resource.get("status", "unknown")
            if status not in ("on_hand", "external", "purchase", "unavailable", "unknown"):
                raise AuditError(resource_id + ".status must be on_hand/external/purchase/unavailable/unknown")
            available_from = decimal(resource.get("available_from_hours"), resource_id + ".available_from_hours", allow_none=True)
            if available_from is not None and available_from < 0:
                raise AuditError(resource_id + ".available_from_hours cannot be negative")
            if resource_id in used_resources:
                if status == "unavailable":
                    self.issue("resource_unavailable", resource_id + " is explicitly unavailable to a requiring step/requirement.", hard=True,
                               action="Provide a different resource that passes every capability and calendar check.", owner="equipment_owner",
                               acceptance="The replacement is available and all numeric/model/schedule checks pass.")
                elif status == "purchase":
                    self.issue("resource_purchase_required", resource_id + " is not yet on hand; purchase does not prove availability.",
                               action="Complete acquisition, acceptance and calendar confirmation before the requiring step.", owner="procurement",
                               acceptance="The resource is received, accepted and reclassified as on_hand with evidence.")
                elif status == "external" and not resource.get("evidence"):
                    self.issue("external_resource_unconfirmed", resource_id + " external availability lacks evidence.",
                               action="Obtain an external resource commitment covering capability and calendar.", owner="external_facility",
                                acceptance="A dated external commitment and matching calendar are retained.")
                if status in ("external", "purchase") and available_from is None:
                    self.issue("resource_release_unknown", resource_id + " has no evidenced available_from_hours release.",
                               action="Record the documented acquisition/external release hour and retain its evidence.",
                               owner="procurement" if status == "purchase" else "external_facility",
                               acceptance="A nonnegative release hour is supported and enforced by the scheduler.")
                elif status == "unknown":
                    self.issue("resource_status_unknown", resource_id + " status is missing/unknown; on_hand is not assumed.",
                               action="Record the actual resource state and evidence.", owner="equipment_owner",
                               acceptance="The resource is explicitly classified and all related conditions close.")
            windows_raw = resource.get("availability_windows")
            windows = None
            if windows_raw is not None:
                if not isinstance(windows_raw, list):
                    raise AuditError(resource_id + ".availability_windows must be a list or null")
                windows = [self.interval(item, resource_id + ".availability_windows") for item in windows_raw]
                ordered = sorted(windows)
                for previous, current in zip(ordered, ordered[1:]):
                    if current[0] < previous[1]:
                        raise AuditError(resource_id + " has overlapping availability windows")
            bookings = [self.interval(item, resource_id + ".booked_intervals") for item in resource.get("booked_intervals", [])]
            rows.append({"id": resource_id, "kind": resource.get("kind"), "model": resource.get("model"),
                         "status": status, "capacity": capacity, "availability_windows": windows,
                         "booked_intervals": bookings, "available_from_hours": available_from})
        requirements = self.raw.get("equipment_requirements", [])
        if not isinstance(requirements, list):
            raise AuditError(self.version_id + ".equipment_requirements must be a list")
        step_ids = {step.get("id") for step in self.raw.get("steps", []) if isinstance(step, dict)}
        requirement_rows = []
        operators = {
            "<": lambda a, b: a < b, "<=": lambda a, b: a <= b,
            "==": lambda a, b: a == b, ">=": lambda a, b: a >= b, ">": lambda a, b: a > b,
        }
        for index, requirement in enumerate(requirements):
            context = "%s.equipment_requirements[%d]" % (self.version_id, index)
            resource_id = requirement.get("resource_id")
            if resource_id not in resources:
                raise AuditError(context + " references unknown resource")
            if requirement.get("step_id") is not None and requirement.get("step_id") not in step_ids:
                raise AuditError(context + " references unknown step " + repr(requirement.get("step_id")))
            resource = resources[resource_id]
            required_model = requirement.get("required_model")
            model_result = None
            if required_model is not None:
                model_result = resource.get("model") == required_model
                if not model_result:
                    self.issue("equipment_model_mismatch", resource_id + " model " + repr(resource.get("model")) +
                               " does not match required " + repr(required_model) + "; equivalence is not assumed.", hard=True,
                               action="Provide the required model or obtain documented equivalence and revise the explicit requirement.",
                               owner="equipment_owner", acceptance="Exact model match or separately approved equivalence is recorded.")
            capability = requirement.get("capability")
            if not isinstance(capability, str) or not capability:
                raise AuditError(context + ".capability must be a non-empty string")
            required_value, unit = self.quantity(requirement, context)
            specifications = resource.get("specifications", {})
            if not isinstance(specifications, dict):
                raise AuditError(context + " resource specifications must be an object")
            specification = specifications.get(capability)
            actual, actual_unit = self.quantity(specification, context + ".specification", allow_none=True)
            operator = requirement.get("comparison", ">=")
            if operator not in operators:
                raise AuditError(context + " has unsupported comparison")
            passed = None
            if actual is not None:
                if actual_unit != unit:
                    raise AuditError(context + " capability unit differs from resource specification")
                passed = operators[operator](actual, required_value)
                if not passed:
                    self.issue("equipment_capability_fail", resource_id + " " + str(capability) + " fails " +
                               operator + " " + str(required_value) + " " + unit, hard=True,
                               action="Use equipment whose cited numeric specification passes the comparison.",
                               owner="equipment_owner", acceptance="The actual specification passes in the same explicit unit.")
            else:
                self.issue("equipment_specification_unknown", resource_id + " lacks numeric specification " + str(capability),
                           action="Supply the equipment manual row and numeric specification.", owner="equipment_owner",
                           acceptance="The cited specification is present in the same unit and can be compared.")
            requirement_rows.append({"resource_id": resource_id, "step_id": requirement.get("step_id"),
                                     "capability": capability, "required_value": required_value, "unit": unit,
                                     "comparison": operator, "actual_value": actual, "actual_unit": actual_unit,
                                     "required_model": required_model, "actual_model": resource.get("model"),
                                     "model_match": model_result, "passed": passed})
        self.calculations["resources"] = rows
        self.calculations["equipment_requirements"] = requirement_rows

    def audit_materials(self):
        materials = self.raw.get("materials", [])
        if not isinstance(materials, list):
            raise AuditError(self.version_id + ".materials must be a list")
        rows = []
        step_ids = {step.get("id") for step in self.raw.get("steps", []) if isinstance(step, dict)}
        for index, material in enumerate(materials):
            context = "%s.materials[%d]" % (self.version_id, index)
            material_id = material.get("id", context)
            demand, unit = self.quantity(material.get("demand"), context + ".demand", allow_none=True)
            if demand is not None and demand < 0:
                raise AuditError(context + ".demand.value cannot be negative")
            required_by = decimal(material.get("required_by_hours"), context + ".required_by_hours", allow_none=True)
            if required_by is not None and required_by < 0:
                raise AuditError(context + ".required_by_hours cannot be negative")
            required_for_steps = material.get("required_for_steps", [])
            if not isinstance(required_for_steps, list) or any(not isinstance(item, str) or not item for item in required_for_steps):
                raise AuditError(context + ".required_for_steps must be a list of step ids")
            if len(set(required_for_steps)) != len(required_for_steps):
                raise AuditError(context + ".required_for_steps contains duplicates")
            unknown_steps = sorted(set(required_for_steps) - step_ids)
            if unknown_steps:
                raise AuditError(context + " references unknown consuming steps: " + ", ".join(unknown_steps))
            totals = {key: Decimal("0") for key in ("on_hand", "external", "purchase", "unavailable")}
            unknown_supply_states = set()
            supply_rows = []
            supplies = material.get("supplies")
            if not isinstance(supplies, list):
                raise AuditError(context + ".supplies must be a list")
            timed_supplies = []
            for supply_index, supply in enumerate(supplies):
                supply_context = "%s.supplies[%d]" % (context, supply_index)
                status = supply.get("status")
                if status not in totals:
                    raise AuditError(supply_context + ".status must be on_hand/external/purchase/unavailable")
                quantity, supply_unit = self.quantity(supply, supply_context, allow_none=True)
                if quantity is not None and quantity < 0:
                    raise AuditError(supply_context + ".value cannot be negative")
                if supply_unit is not None and unit is not None and supply_unit != unit:
                    raise AuditError(supply_context + " unit differs from demand; conversion is not implicit")
                if quantity is not None:
                    totals[status] += quantity
                elif status != "unavailable":
                    unknown_supply_states.add(status)
                lead = decimal(supply.get("lead_time_hours"), supply_context + ".lead_time_hours", allow_none=True)
                if lead is not None and lead < 0:
                    raise AuditError(supply_context + ".lead_time_hours cannot be negative")
                available_from = decimal(supply.get("available_from_hours"), supply_context + ".available_from_hours", allow_none=True)
                if available_from is not None and available_from < 0:
                    raise AuditError(supply_context + ".available_from_hours cannot be negative")
                supply_rows.append({"status": status, "quantity": quantity, "unit": supply_unit,
                                    "lead_time_hours": lead, "available_from_hours": available_from,
                                    "evidence": supply.get("evidence")})
                positive = quantity is not None and quantity > 0
                if status == "external" and not supply.get("evidence"):
                    self.issue("external_supply_unconfirmed", material_id + " external quantity lacks evidence.",
                               action="Obtain a dated external-capacity commitment.", owner="external_facility",
                               acceptance="The external facility confirms quantity, unit and availability window.")
                if positive and status in ("external", "purchase"):
                    timed_supplies.append({"status": status, "lead": lead, "available_from": available_from})
            if unknown_supply_states:
                self.issue("material_supply_unknown", material_id + " has unknown quantity for " +
                           ", ".join(sorted(unknown_supply_states)) + "; missing quantities are not treated as zero.",
                           action="Provide every unknown on-hand, external or purchase quantity in the declared unit.",
                           owner="procurement", acceptance="All availability and purchase totals are complete and every exact gap is recomputed.",
                           due_hours=required_by)
            availability_complete = not bool({"on_hand", "external"}.intersection(unknown_supply_states))
            purchase_complete = "purchase" not in unknown_supply_states
            available = totals["on_hand"] + totals["external"]
            gap = None if demand is None or not availability_complete else max(Decimal("0"), demand - available)
            residual = None
            if gap is not None:
                residual = Decimal("0") if gap == 0 else max(Decimal("0"), gap - totals["purchase"]) if purchase_complete else None
            purchase_needed = gap is not None and gap > 0
            external_needed = demand is not None and availability_complete and totals["on_hand"] < demand
            release_candidates = []
            release_unknown = False
            for timed in timed_supplies:
                if timed["status"] == "external" and external_needed:
                    if timed["available_from"] is None:
                        release_unknown = True
                        self.issue("external_supply_timing_unknown", material_id + " needed external supply lacks available_from_hours.",
                                   action="Record the dated external availability hour.", owner="external_facility",
                                   acceptance="External quantity and release hour are evidenced.")
                    else:
                        release_candidates.append(timed["available_from"])
                if timed["status"] == "purchase" and purchase_needed:
                    if timed["lead"] is None:
                        release_unknown = True
                        self.issue("procurement_lead_unknown", material_id + " purchase lead time is unknown.",
                                   action="Obtain a scenario lead-time record; do not treat purchase as immediate.",
                                   owner="procurement", acceptance="Lead time is recorded and compared with required_by_hours.",
                                   due_hours=required_by)
                    else:
                        if required_by is not None and timed["lead"] > required_by:
                            self.issue("procurement_late", material_id + " lead time exceeds required_by_hours.",
                                       action="Move the consuming step or secure an earlier documented supply, then rerun deadline checks.",
                                       owner="procurement", acceptance="Arrival precedes the consuming release and the deadline still passes.",
                                       due_hours=required_by)
                        release_candidates.append(timed["lead"])
            if demand is None:
                self.issue("material_demand_missing", material_id + " demand is missing.",
                           action="Normalize the exact demand and unit from the protocol.", owner="protocol_author",
                           acceptance="Demand is explicit and all supplies use the same unit.")
            elif gap is not None and gap > 0 and residual is not None:
                if residual > 0:
                    self.issue("material_hard_shortage", material_id + " gap after declared purchase is " + str(residual) + " " + str(unit),
                               hard=True, action="Add a feasible documented supply or reduce demand without violating the design.",
                               owner="procurement", acceptance="On-hand plus external plus purchasable quantity covers demand.")
                else:
                    self.issue("procurement_required", material_id + " requires purchase covering " + str(gap) + " " + str(unit),
                               action="Complete purchase and receipt before consuming steps.", owner="procurement",
                               acceptance="Purchased quantity and lead time cover the calculated gap.", due_hours=required_by)
            needs_release = bool(release_candidates or release_unknown)
            if required_by is not None and not required_for_steps:
                self.material_link_unknown = True
                self.issue("material_required_by_unlinked", material_id + " has required_by_hours but no consuming step ids.",
                           action="Link required_by_hours to the actual consuming steps so it can be enforced.",
                           owner="protocol_author", acceptance="required_for_steps names every step governed by required_by_hours.")
            if needs_release:
                if not required_for_steps:
                    self.material_link_unknown = True
                    self.issue("material_step_link_unknown", material_id + " has timed supply but no consuming step ids.",
                               action="Link the material to every consuming step so release floors can be scheduled.",
                               owner="protocol_author", acceptance="required_for_steps names the actual consuming steps.")
                elif release_unknown:
                    self.material_unknown_steps.update(required_for_steps)
                else:
                    floor = max(release_candidates)
                    for step_id in required_for_steps:
                        self.material_release_floors[step_id] = max(
                            floor, self.material_release_floors.get(step_id, Decimal("0")))
                        self.material_release_sources.setdefault(step_id, []).append(material_id)
            rows.append({"id": material_id, "demand": demand, "unit": unit, "supplies": supply_rows,
                         "on_hand": totals["on_hand"], "external": totals["external"],
                         "purchase": totals["purchase"], "unavailable": totals["unavailable"],
                         "availability_complete": availability_complete, "purchase_complete": purchase_complete,
                         "unknown_supply_states": sorted(unknown_supply_states),
                         "known_available_on_hand_plus_external": available,
                         "available_on_hand_plus_external": available if availability_complete else None,
                         "demand_minus_available": None if gap is None else demand - available,
                         "surplus_before_purchase": None if gap is None else max(Decimal("0"), available - demand),
                         "gap_before_purchase": gap,
                         "gap_after_purchase": residual, "required_by_hours": required_by,
                         "required_for_steps": required_for_steps,
                         "release_floor_hours": max(release_candidates) if release_candidates else None,
                         "release_unknown": release_unknown})
        self.calculations["materials"] = rows

    def audit_samples(self):
        samples = self.raw.get("samples", [])
        if not isinstance(samples, list):
            raise AuditError(self.version_id + ".samples must be a list")
        rows = []
        for index, sample in enumerate(samples):
            context = "%s.samples[%d]" % (self.version_id, index)
            sample_id = sample.get("id", context)
            groups = integer(sample.get("groups"), context + ".groups", minimum=0, allow_none=True)
            per_group = integer(sample.get("samples_per_group"), context + ".samples_per_group", minimum=0, allow_none=True)
            reserve = decimal(sample.get("reserve_rate", "0"), context + ".reserve_rate")
            if reserve < 0:
                raise AuditError(context + ".reserve_rate cannot be negative")
            attrition = decimal(sample.get("attrition_rate"), context + ".attrition_rate", allow_none=True)
            if attrition is not None:
                if "reserve_rate" in sample:
                    raise AuditError(context + " attrition_rate and reserve_rate are mutually exclusive")
                if attrition < 0 or attrition >= 1:
                    raise AuditError(context + ".attrition_rate must satisfy 0 <= rate < 1")
            replicates = integer(sample.get("technical_replicates", 1),
                                 context + ".technical_replicates", minimum=1)
            sample_unit = self.unit(sample.get("sample_unit"), context + ".sample_unit")
            base = None if groups is None or per_group is None else Decimal(groups * per_group)
            if base is None:
                required = None
            elif attrition is not None:
                required = Decimal(ceil_decimal(base / (Decimal("1") - attrition)))
            else:
                required = Decimal(ceil_decimal(base * (Decimal("1") + reserve)))
            usage, usage_unit = self.quantity(sample.get("per_sample_usage"), context + ".per_sample_usage", allow_none=True)
            consumable = None if required is None or usage is None else required * replicates * usage
            available_samples, available_sample_unit = self.quantity(sample.get("available_samples"), context + ".available_samples", allow_none=True)
            available_consumable, available_consumable_unit = self.quantity(sample.get("available_consumable"), context + ".available_consumable", allow_none=True)
            for label, amount in (("per_sample_usage.value", usage), ("available_samples.value", available_samples),
                                  ("available_consumable.value", available_consumable)):
                if amount is not None and amount < 0:
                    raise AuditError(context + "." + label + " cannot be negative")
            if available_sample_unit is not None and available_sample_unit != sample_unit:
                raise AuditError(context + " available_samples unit mismatch")
            if available_consumable_unit is not None and usage_unit is not None and available_consumable_unit != usage_unit:
                raise AuditError(context + " available_consumable unit mismatch")
            sample_gap = None if required is None or available_samples is None else max(Decimal("0"), required - available_samples)
            consumable_gap = None if consumable is None or available_consumable is None else max(Decimal("0"), consumable - available_consumable)
            positive_gaps = []
            if sample_gap is not None and sample_gap > 0:
                positive_gaps.append("sample gap=" + str(sample_gap) + " " + sample_unit)
            if consumable_gap is not None and consumable_gap > 0:
                positive_gaps.append("consumable gap=" + str(consumable_gap) + " " + str(usage_unit))
            if positive_gaps:
                self.issue("sample_hard_shortage", sample_id + " has a determined shortage: " + "; ".join(positive_gaps),
                           hard=True, action="Secure additional eligible samples/consumable or redesign group counts with scientific review.",
                           owner="sample_custodian", acceptance="Every determined sample and consumable gap is zero before work starts.")
            if sample_gap is None or consumable_gap is None:
                self.issue("sample_quantity_unknown", sample_id + " sample or consumable arithmetic is incomplete.",
                           action="Provide group counts, reserve or attrition, technical replicates, per-sample use and both available quantities.",
                           owner="sample_custodian", acceptance="Both sample and consumable gaps are computable in declared units; no determined positive gap remains.")
            rows.append({"id": sample_id, "groups": groups, "samples_per_group": per_group,
                         "base_samples": base, "reserve_rate": reserve, "attrition_rate": attrition,
                         "technical_replicates": replicates, "required_samples_ceiling": required,
                         "sample_unit": sample_unit, "per_sample_usage": usage, "usage_unit": usage_unit,
                         "consumable_required": consumable, "available_samples": available_samples,
                         "available_consumable": available_consumable, "sample_gap": sample_gap,
                         "consumable_gap": consumable_gap})
        self.calculations["samples"] = rows

    def audit_costs(self):
        costs = self.raw.get("costs", [])
        if not isinstance(costs, list):
            raise AuditError(self.version_id + ".costs must be a list")
        rows, total = [], Decimal("0")
        currencies, lines_complete = set(), True
        for index, cost in enumerate(costs):
            context = "%s.costs[%d]" % (self.version_id, index)
            currency = self.unit(cost.get("currency"), context + ".currency")
            currencies.add(currency)
            quantity = decimal(cost.get("quantity"), context + ".quantity", allow_none=True)
            unit_price = decimal(cost.get("unit_price"), context + ".unit_price", allow_none=True)
            fixed = decimal(cost.get("fixed_cost"), context + ".fixed_cost", allow_none=True)
            for label, amount in (("quantity", quantity), ("unit_price", unit_price), ("fixed_cost", fixed)):
                if amount is not None and amount < 0:
                    raise AuditError(context + "." + label + " cannot be negative")
            line_total = None if quantity is None or unit_price is None or fixed is None else quantity * unit_price + fixed
            if line_total is None:
                lines_complete = False
                self.issue("cost_missing", str(cost.get("id", context)) + " lacks quantity, unit_price or fixed_cost; no estimate was inserted.",
                           action="Fill the scenario's explicit quantity, unit price and fixed fee.", owner="budget_owner",
                           acceptance="Every cost line has a Decimal line total and retained source.")
            else:
                total += line_total
            rows.append({"id": cost.get("id", context), "quantity": quantity, "unit_price": unit_price,
                         "fixed_cost": fixed, "currency": currency, "line_total": line_total,
                         "source": cost.get("source")})
        budget_obj = self.raw.get("budget")
        budget = None
        budget_currency = None
        budget_remaining = None
        if budget_obj is not None:
            budget = decimal(budget_obj.get("amount"), "budget.amount", allow_none=True)
            if budget is not None and budget < 0:
                raise AuditError("budget.amount cannot be negative")
            budget_currency = self.unit(budget_obj.get("currency"), "budget.currency")
            currencies.add(budget_currency)
        if len(currencies) > 1:
            raise AuditError(self.version_id + " mixes currencies without explicit conversion")
        currency = next(iter(currencies), None)
        if budget is None:
            self.issue("budget_missing", "Budget amount is missing or unknown.",
                       action="Provide the scenario budget in the declared currency.", owner="budget_owner",
                       acceptance="Budget and complete cost total use the same currency.")
        elif budget_currency == currency:
            lower_bound_remaining = budget - total
            if lines_complete:
                budget_remaining = lower_bound_remaining
            if lower_bound_remaining < 0:
                message = ("Complete cost exceeds budget by " + str(-budget_remaining) if lines_complete else
                           "Known nonnegative cost lines already exceed budget by at least " + str(-lower_bound_remaining))
                self.issue("budget_exceeded", message + " " + str(currency), hard=True,
                            action="Obtain additional authorized budget or change actual scenario quantities.", owner="budget_owner",
                            acceptance="Recalculated total cost is no greater than budget.")
        lower_bound_remaining = None if budget is None or budget_currency != currency else budget - total
        self.calculations["costs"] = {"lines": rows, "total_known_lines": total, "total": total if lines_complete else None,
                                      "cost_lines_complete": lines_complete,
                                      "complete": lines_complete and budget is not None, "currency": currency, "budget": budget,
                                      "budget_remaining": budget_remaining,
                                      "budget_remaining_lower_bound": lower_bound_remaining}

    def audit_approvals(self):
        approvals = self.raw.get("approvals", [])
        if not isinstance(approvals, list):
            raise AuditError(self.version_id + ".approvals must be a list")
        for index, approval in enumerate(approvals):
            context = "%s.approvals[%d]" % (self.version_id, index)
            status = approval.get("status", "unknown")
            if status in ("denied", "rejected", "expired", "failed"):
                self.issue("approval_hard_fail", str(approval.get("id", context)) + " status is " + status, hard=True,
                           action="Stop the regulated activity and obtain a new valid authorization before any revised start.",
                           owner="ethics_safety_authority", acceptance="Written valid approval covers this exact version.")
            elif status != "approved" or not approval.get("evidence"):
                self.issue("approval_condition", str(approval.get("id", context)) + " is not evidenced as approved.",
                           action="Obtain documented approval for this exact version; a duration is not approval evidence.",
                           owner="ethics_safety_authority", acceptance="Approval status, identifier and evidence are recorded.",
                           due_hours=approval.get("due_hours"))

    def topological_steps(self):
        steps = self.raw.get("steps", [])
        if not isinstance(steps, list) or not steps:
            raise AuditError(self.version_id + ".steps must be a non-empty list")
        by_id, order = {}, {}
        for index, step in enumerate(steps):
            step_id = step.get("id")
            if not isinstance(step_id, str) or not step_id or step_id in by_id:
                raise AuditError(self.version_id + " steps require unique non-empty ids")
            by_id[step_id], order[step_id] = step, index
            decimal(step.get("duration_hours"), step_id + ".duration_hours", allow_none=True)
            if step.get("duration_hours") is not None and decimal(step["duration_hours"], step_id) < 0:
                raise AuditError(step_id + " has negative duration")
        for step in steps:
            predecessors = step.get("predecessors", [])
            if not isinstance(predecessors, list):
                raise AuditError(step["id"] + ".predecessors must be a list")
            for predecessor in predecessors:
                if predecessor not in by_id:
                    raise AuditError(step["id"] + " has unknown predecessor " + repr(predecessor))
        temporary, permanent, result = set(), set(), []

        def visit(step_id):
            if step_id in permanent:
                return
            if step_id in temporary:
                raise AuditError(self.version_id + " DAG contains a cycle involving " + step_id)
            temporary.add(step_id)
            for predecessor in by_id[step_id].get("predecessors", []):
                visit(predecessor)
            temporary.remove(step_id)
            permanent.add(step_id)
            result.append(step_id)

        for step in steps:
            visit(step["id"])
        result.sort(key=lambda step_id: (decimal(by_id[step_id].get("release_hours", "0"), step_id + ".release_hours"),
                                         order[step_id], step_id))
        # Restore predecessor safety after priority sorting.
        priority, placed = [], set()
        while len(priority) < len(result):
            for step_id in result:
                if step_id not in placed and all(pred in placed for pred in by_id[step_id].get("predecessors", [])):
                    priority.append(step_id)
                    placed.add(step_id)
                    break
        return by_id, priority

    def critical_path(self, by_id, priority):
        durations = {step_id: decimal(step.get("duration_hours"), step_id + ".duration_hours", allow_none=True)
                     for step_id, step in by_id.items()}
        if any(value is None for value in durations.values()):
            return {"makespan_hours": None, "path": [], "note": "Unknown step duration prevents critical-path arithmetic."}
        finish, predecessor_choice = {}, {}
        for step_id in priority:
            predecessors = by_id[step_id].get("predecessors", [])
            if predecessors:
                predecessor_choice[step_id] = max(predecessors, key=lambda item: (finish[item], item))
                start = finish[predecessor_choice[step_id]]
            else:
                predecessor_choice[step_id] = None
                start = Decimal("0")
            finish[step_id] = start + durations[step_id]
        end = max(finish, key=lambda item: (finish[item], item))
        path, cursor = [], end
        while cursor is not None:
            path.append(cursor)
            cursor = predecessor_choice[cursor]
        path.reverse()
        return {"makespan_hours": finish[end], "path": path,
                "note": "DAG durations only; excludes releases, resource calendars, bookings and capacity."}

    def interval_overlaps(self, start, end, other):
        return start < other[1] and other[0] < end

    def fits_resource(self, resource_id, start, duration, requirements, calendars, scheduled):
        resource = self.resource_data[resource_id]
        units = requirements[resource_id]
        if duration == 0:
            return True
        windows = calendars[resource_id]
        if windows is None:
            return False
        if not any(window[0] <= start and start + duration <= window[1] for window in windows):
            return False
        for booking in resource["_bookings"]:
            if self.interval_overlaps(start, start + duration, booking):
                return False
        intervals = [item for item in scheduled[resource_id] if self.interval_overlaps(start, start + duration, item)]
        points = {start}
        for item in intervals:
            if start < item[0] < start + duration:
                points.add(item[0])
            if start < item[1] < start + duration:
                points.add(item[1])
        for point in points:
            used = sum(item[2] for item in intervals if item[0] <= point < item[1])
            if used + units > resource["_capacity"]:
                return False
        return True

    def earliest_on_resource(self, resource_id, base, duration, requirements, calendars, scheduled, ignore_existing=False):
        resource = self.resource_data[resource_id]
        windows = calendars[resource_id]
        if windows is None or not windows:
            return None
        saved = scheduled[resource_id]
        if ignore_existing:
            scheduled[resource_id] = []
        try:
            candidates = {base}
            candidates.update(window[0] for window in windows if window[0] >= base)
            candidates.update(item[1] for item in resource["_bookings"] if item[1] >= base)
            candidates.update(item[1] for item in scheduled[resource_id] if item[1] >= base)
            for candidate in sorted(candidates):
                if self.fits_resource(resource_id, candidate, duration, requirements, calendars, scheduled):
                    return candidate
            return None
        finally:
            if ignore_existing:
                scheduled[resource_id] = saved

    def schedule(self):
        by_id, priority = self.topological_steps()
        self.calculations["critical_path"] = self.critical_path(by_id, priority)
        self.resource_data = self.resource_map()
        calendars, scheduled = {}, {}
        for resource_id, resource in self.resource_data.items():
            resource["_capacity"] = integer(resource.get("capacity", 1), resource_id + ".capacity", minimum=1)
            resource["_available_from"] = decimal(resource.get("available_from_hours"), resource_id + ".available_from_hours", allow_none=True)
            windows = resource.get("availability_windows")
            calendars[resource_id] = None if windows is None else sorted(
                [self.interval(item, resource_id + ".availability_windows") for item in windows])
            resource["_bookings"] = [self.interval(item, resource_id + ".booked_intervals")
                                     for item in resource.get("booked_intervals", [])]
            scheduled[resource_id] = []
        end_times = {}
        unknown = False
        for step_id in priority:
            step = by_id[step_id]
            duration = decimal(step.get("duration_hours"), step_id + ".duration_hours", allow_none=True)
            release = decimal(step.get("release_hours", "0"), step_id + ".release_hours")
            if release < 0:
                raise AuditError(step_id + ".release_hours cannot be negative")
            requirements = {}
            for use in step.get("resources", []):
                resource_id = use.get("resource_id")
                if resource_id not in self.resource_data:
                    raise AuditError(step_id + " references unknown resource " + repr(resource_id))
                units = integer(use.get("units", 1), step_id + ".resource.units", minimum=1)
                requirements[resource_id] = requirements.get(resource_id, 0) + units
            predecessors = step.get("predecessors", [])
            if any(pred not in end_times for pred in predecessors):
                unknown = True
                self.schedule_rows.append({"version_id": self.version_id, "step_id": step_id, "start_hours": None,
                                           "end_hours": None, "duration_hours": duration, "release_hours": release,
                                           "predecessors": predecessors, "resources": requirements,
                                           "wait_reasons": ["unknown_predecessor_timing"]})
                continue
            predecessor_end = max((end_times[pred] for pred in predecessors), default=Decimal("0"))
            dependency_base = max(release, predecessor_end)
            material_floor = self.material_release_floors.get(step_id, Decimal("0"))
            resource_floor = max((self.resource_data[resource_id]["_available_from"] or Decimal("0")
                                  for resource_id in requirements), default=Decimal("0"))
            base = max(dependency_base, material_floor, resource_floor)
            wait_reasons = []
            if release > predecessor_end and release > 0:
                wait_reasons.append("release_or_approval_window")
            if predecessors and predecessor_end >= release:
                wait_reasons.append("predecessor_completion")
            if material_floor > dependency_base:
                wait_reasons.append("material_availability:" + ",".join(self.material_release_sources.get(step_id, [])))
            if resource_floor > dependency_base:
                wait_reasons.append("resource_calendar_or_capacity:" + ",".join(
                    resource_id for resource_id in requirements
                    if (self.resource_data[resource_id]["_available_from"] or Decimal("0")) > dependency_base))
            if step.get("kind") in ("approval", "procurement") and not step.get("evidence"):
                self.issue("timing_evidence_unknown", step_id + " has only scenario duration; approval/procurement evidence is missing.",
                           action="Provide the approval/procurement record and confirm release timing; never replace it with zero.",
                           owner="procurement" if step.get("kind") == "procurement" else "ethics_safety_authority",
                           acceptance="A cited record supports the actual release condition.", due_hours=release)
            if duration is None:
                unknown = True
                self.issue("step_duration_unknown", step_id + " duration is unknown.",
                           action="Provide an evidence-labelled scenario duration.", owner="protocol_author",
                           acceptance="A finite nonnegative duration is present.")
                self.schedule_rows.append({"version_id": self.version_id, "step_id": step_id, "start_hours": None,
                                           "end_hours": None, "duration_hours": None, "release_hours": release,
                                           "predecessors": predecessors, "resources": requirements,
                                            "wait_reasons": wait_reasons + ["unknown_duration"]})
                continue
            if step_id in self.material_unknown_steps:
                unknown = True
                self.issue("material_timing_unknown", step_id + " cannot be scheduled because a required supply release is unknown.",
                           action="Provide the missing procurement/external release hour and rerun the schedule.",
                           owner="procurement", acceptance="Every required material has an explicit evidenced release floor.")
                self.schedule_rows.append({"version_id": self.version_id, "step_id": step_id, "start_hours": None,
                                           "end_hours": None, "duration_hours": duration, "release_hours": release,
                                           "predecessors": predecessors, "resources": requirements,
                                           "wait_reasons": wait_reasons + ["unknown_material_timing"]})
                continue
            if duration > 0 and any(calendars[resource_id] is None for resource_id in requirements):
                unknown = True
                missing = [resource_id for resource_id in requirements if calendars[resource_id] is None]
                self.issue("resource_calendar_unknown", step_id + " lacks calendar for " + ", ".join(missing),
                           action="Provide availability windows and booked intervals for the named resource.", owner="equipment_owner",
                           acceptance="Every occupied resource has an explicit calendar.")
                self.schedule_rows.append({"version_id": self.version_id, "step_id": step_id, "start_hours": None,
                                           "end_hours": None, "duration_hours": duration, "release_hours": release,
                                           "predecessors": predecessors, "resources": requirements,
                                           "wait_reasons": wait_reasons + ["unknown_resource_calendar"]})
                continue
            candidates = {base}
            for resource_id in requirements:
                if calendars[resource_id] is None:
                    continue
                candidates.update(window[0] for window in calendars[resource_id] if window[0] >= base)
                candidates.update(item[1] for item in self.resource_data[resource_id]["_bookings"] if item[1] >= base)
                candidates.update(item[1] for item in scheduled[resource_id] if item[1] >= base)
            start = None
            for candidate in sorted(candidates):
                if all(self.fits_resource(resource_id, candidate, duration, requirements, calendars, scheduled)
                       for resource_id in requirements):
                    start = candidate
                    break
            if start is None:
                names = []
                for resource_id in requirements:
                    if self.earliest_on_resource(resource_id, base, duration, requirements, calendars, scheduled) is None:
                        names.append(resource_id)
                self.issue("resource_window_infeasible", step_id + " has no nonpreemptive slot on " +
                           (", ".join(names) if names else "the combined resource calendars"), hard=True,
                           action="Open a suitable window, change the actual resource, or shorten/split only if the protocol permits.",
                           owner="scheduling_owner", acceptance="A continuous slot satisfies every availability, booking and capacity constraint.")
                self.schedule_rows.append({"version_id": self.version_id, "step_id": step_id, "start_hours": None,
                                           "end_hours": None, "duration_hours": duration, "release_hours": release,
                                           "predecessors": predecessors, "resources": requirements,
                                           "wait_reasons": wait_reasons + ["no_feasible_resource_window"]})
                continue
            if start > base:
                for resource_id in requirements:
                    resource_start = self.earliest_on_resource(resource_id, base, duration, requirements, calendars, scheduled)
                    if resource_start is not None and resource_start > base:
                        wait_reasons.append("resource_calendar_or_capacity:" + resource_id)
            end = start + duration
            end_times[step_id] = end
            for resource_id, units in requirements.items():
                if duration > 0:
                    scheduled[resource_id].append([start, end, units, step_id])
                    scheduled[resource_id].sort()
            self.schedule_rows.append({"version_id": self.version_id, "step_id": step_id, "start_hours": start,
                                       "end_hours": end, "duration_hours": duration, "release_hours": release,
                                       "predecessors": predecessors, "resources": requirements,
                                       "wait_reasons": wait_reasons})
        if all(row["end_hours"] is not None for row in self.schedule_rows):
            self.makespan = max((row["end_hours"] for row in self.schedule_rows), default=Decimal("0"))
            self.schedule_status = "unknown" if unknown else "scheduled"
        else:
            self.schedule_status = "unknown" if unknown and not any(
                issue["code"] == "resource_window_infeasible" for issue in self.issues) else "infeasible"
        if self.material_link_unknown and self.schedule_status != "infeasible":
            self.schedule_status = "unknown"
            self.makespan = None
            self.deadline_slack = None
        for row in self.schedule_rows:
            row["material_release_floor_hours"] = self.material_release_floors.get(row["step_id"])
            row["resource_release_floor_hours"] = max(
                (self.resource_data[resource_id]["_available_from"] for resource_id in row["resources"]
                if self.resource_data[resource_id]["_available_from"] is not None), default=None)
        schedule_by_step = {row["step_id"]: row for row in self.schedule_rows}
        for material in self.calculations["materials"]:
            required_by = material["required_by_hours"]
            if required_by is None:
                continue
            for step_id in material["required_for_steps"]:
                start = schedule_by_step[step_id]["start_hours"]
                if start is not None and start > required_by:
                    self.issue("material_required_by_missed",
                               material["id"] + " consuming step " + step_id + " starts at " + str(start) +
                               " hours, after required_by_hours=" + str(required_by) + ".",
                               hard=True, action="Move the consuming step earlier or obtain an explicit revised required-by constraint.",
                               owner="scheduling_owner", acceptance="Every linked consuming step starts no later than required_by_hours.",
                               due_hours=required_by)
        deadline = self.engine.deadline_for(self.raw)
        if deadline is not None and self.makespan is not None:
            self.deadline_slack = deadline - self.makespan
            if self.deadline_slack < 0:
                self.issue("deadline_missed", "Scheduled makespan exceeds deadline by " + str(-self.deadline_slack) + " hours.", hard=True,
                           action="Change actual releases/resources or the authorized deadline, then rerun the schedule.",
                           owner="study_manager", acceptance="Recalculated deadline_slack_hours is nonnegative.", due_hours=deadline)
        self.calculations["schedule"] = self.schedule_rows
        self.calculations["makespan_hours"] = self.makespan
        self.calculations["deadline_slack_hours"] = self.deadline_slack

    def audit_manual_corrections(self):
        corrections = self.raw.get("corrections", [])
        if not isinstance(corrections, list):
            raise AuditError(self.version_id + ".corrections must be a list")
        for index, correction in enumerate(corrections):
            context = "%s.corrections[%d]" % (self.version_id, index)
            if not isinstance(correction, dict):
                raise AuditError(context + " must be an object")
            for key in ("action", "owner", "acceptance_criterion", "due_hours"):
                if key not in correction:
                    raise AuditError(context + " missing " + key)
            for key in ("action", "owner", "acceptance_criterion"):
                if not isinstance(correction[key], str) or not correction[key].strip():
                    raise AuditError(context + "." + key + " must be a non-empty string")
            severity = correction.get("severity", "condition")
            if severity not in ("condition", "hard_fail"):
                raise AuditError(context + ".severity must be condition or hard_fail")
            due = decimal(correction["due_hours"], context + ".due_hours", allow_none=True)
            if due is not None and due < 0:
                raise AuditError(context + ".due_hours cannot be negative")
            self.issues.append({"code": correction.get("code", "manual_condition"),
                                "severity": severity,
                                "message": correction.get("message", correction["action"]),
                                "action": correction["action"], "owner": correction["owner"],
                                "acceptance_criterion": correction["acceptance_criterion"],
                                "due_hours": due})


class AuditEngine:
    def __init__(self, case, review):
        if not isinstance(case, dict) or not isinstance(review, dict):
            raise AuditError("case and review must be JSON objects")
        if case.get("case_id") != review.get("case_id"):
            raise AuditError("case_id mismatch between case and normalized review")
        self.case, self.review = case, review
        for key in ("sources", "uncertainty", "change_record"):
            if not isinstance(review.get(key, []), list):
                raise AuditError("normalized review." + key + " must be a list")
        if not isinstance(case.get("units", {}), dict) or not isinstance(review.get("units", {}), dict):
            raise AuditError("case.units and review.units must be objects")
        self.units = dict(case.get("units", {}))
        for unit, dimension in review.get("units", {}).items():
            if unit in self.units and self.units[unit] != dimension:
                raise AuditError("conflicting unit declaration: " + unit)
            self.units[unit] = dimension
        if not self.units:
            raise AuditError("normalized review must declare units as {symbol: dimension}")
        if "hour" not in self.units:
            raise AuditError("units must declare hour for duration/release/window fields")

    def deadline_for(self, version):
        value = version.get("deadline_hours", self.case.get("deadline_hours"))
        deadline = decimal(value, "deadline_hours", allow_none=True)
        if deadline is not None and deadline < 0:
            raise AuditError("deadline_hours cannot be negative")
        return deadline

    def run(self):
        raw_versions = self.review.get("versions")
        if not isinstance(raw_versions, list) or not raw_versions:
            raise AuditError("normalized review.versions must be a non-empty list")
        assessments, calculations, schedule_rows = [], [], []
        identifiers = set()
        for index, raw in enumerate(raw_versions):
            if not isinstance(raw, dict):
                raise AuditError("versions[%d] must be an object" % index)
            audit = VersionAudit(self, raw, index)
            if audit.version_id in identifiers:
                raise AuditError("duplicate version_id " + audit.version_id)
            identifiers.add(audit.version_id)
            assessment = audit.run()
            assessments.append(assessment)
            calculations.append(audit.calculations)
            schedule_rows.extend(audit.schedule_rows)
        expected_ids = None
        for key in ("plans", "versions", "candidates", "candidate_plans", "plan_versions"):
            roster = self.case.get(key)
            if not isinstance(roster, list) or not roster:
                continue
            candidate_ids = []
            for item in roster:
                if isinstance(item, str) and item:
                    candidate_ids.append(item)
                elif isinstance(item, dict):
                    identifier = next((item.get(field) for field in ("plan_id", "version_id", "id")
                                       if isinstance(item.get(field), str) and item.get(field)), None)
                    if identifier is None:
                        candidate_ids = []
                        break
                    candidate_ids.append(identifier)
                else:
                    candidate_ids = []
                    break
            if candidate_ids:
                if len(set(candidate_ids)) != len(candidate_ids):
                    raise AuditError("case roster contains duplicate version ids: " + ", ".join(candidate_ids))
                expected_ids = candidate_ids
                break
        if expected_ids is not None and set(expected_ids) != identifiers:
            raise AuditError("normalized version roster differs from case: expected %s, got %s" %
                             (expected_ids, sorted(identifiers)))
        # Overall feasibility is the best version, never a numeric score.
        overall = min((item["feasibility"] for item in assessments),
                      key=lambda status: FEASIBILITY_RANK[status])
        comparison = compare_versions(self.case, assessments)
        selected = comparison["selected_version"] if comparison else None
        return assessments, calculations, schedule_rows, overall, comparison, selected


def compare_versions(case, assessments):
    if not case.get("compare_versions", False):
        return None
    default = ["feasibility", "hard_failures", "deadline_slack", "cost", "version_id"]
    priority = case.get("comparison_priority", default)
    if not isinstance(priority, list) or not priority:
        raise AuditError("comparison_priority must be a non-empty list")
    rules = []
    for item in priority:
        if isinstance(item, str):
            field, direction = item, None
        elif isinstance(item, dict):
            field, direction = item.get("field"), item.get("direction")
        else:
            raise AuditError("invalid comparison priority")
        if field not in default:
            raise AuditError("unsupported comparison field " + str(field))
        if direction is None:
            direction = "desc" if field == "deadline_slack" else "asc"
        if direction not in ("asc", "desc"):
            raise AuditError("comparison direction must be asc/desc")
        rules.append((field, direction))

    def value(assessment, field):
        if field == "feasibility":
            return FEASIBILITY_RANK[assessment["feasibility"]]
        if field == "hard_failures":
            return assessment["hard_failure_count"]
        if field == "deadline_slack":
            return assessment["deadline_slack_hours"]
        if field == "cost":
            return assessment["total_cost"]
        return assessment["version_id"]

    def compare(left, right):
        for field, direction in rules:
            a, b = value(left, field), value(right, field)
            if a is None or b is None:
                if a is None and b is None:
                    continue
                return 1 if a is None else -1  # unknown always last
            if a != b:
                result = -1 if a < b else 1
                return result if direction == "asc" else -result
        return 0

    ordered = list(assessments)
    # Stable insertion sort avoids functools.cmp_to_key and is deterministic.
    for index in range(1, len(ordered)):
        item = ordered[index]
        position = index
        while position > 0 and compare(item, ordered[position - 1]) < 0:
            ordered[position] = ordered[position - 1]
            position -= 1
        ordered[position] = item
    best = next((item for item in ordered
                 if item["feasibility"] in ("feasible", "conditionally_feasible")), None)
    startable = best is not None
    note = "Transparent lexicographic ordering; unknown values last; not a subjective score or global optimization proof."
    if not startable:
        note += " No version is recommended for start because every version is infeasible or undetermined."
    return {"priority": [{"field": field, "direction": direction} for field, direction in rules],
            "ordered_versions": [item["version_id"] for item in ordered],
            "selected_version": best["version_id"] if startable else None,
            "note": note}


def verify_citation(citation, input_root, context):
    require_citation(citation, context)
    if input_root is None:
        return dict(citation)
    path_value = citation.get("path")
    if not isinstance(path_value, str) or not path_value.strip():
        raise AuditError(context + ".path is required when --input-root is used")
    root = Path(input_root).resolve()
    candidate = Path(path_value)
    resolved = (candidate if candidate.is_absolute() else root / candidate).resolve()
    try:
        resolved.relative_to(root)
    except ValueError:
        raise AuditError(context + ".path resolves outside --input-root: " + path_value)
    if not resolved.is_file():
        raise AuditError(context + ".path is not a file under --input-root: " + path_value)
    try:
        raw = resolved.read_bytes()
        text = raw.decode("utf-8")
    except (OSError, UnicodeDecodeError) as exc:
        raise AuditError(context + ".path is not readable UTF-8 text: " + str(exc))
    normalized_quote = " ".join(citation["quote"].split())
    if normalized_quote not in " ".join(text.split()):
        raise AuditError(context + ".quote was not found in the cited UTF-8 text: " + path_value)
    verified = dict(citation)
    verified["sha256"] = hashlib.sha256(raw).hexdigest()
    return verified


def all_citations(review, input_root=None):
    citations = []
    for index, citation in enumerate(review.get("sources", [])):
        citations.append(verify_citation(citation, input_root, "review.sources[%d]" % index))
    for version in review.get("versions", []):
        version_id = version.get("version_id", "unknown_version")
        for index, citation in enumerate(version.get("citations", [])):
            citations.append(verify_citation(citation, input_root, "%s.citations[%d]" % (version_id, index)))
        qualitative = version.get("qualitative_review", {})
        for category in CATEGORIES:
            for entry_index, entry in enumerate(qualitative.get(category, [])):
                evidence = entry.get("evidence")
                if isinstance(evidence, dict):
                    citations.append(verify_citation(evidence, input_root,
                                                     "%s.qualitative_review.%s[%d].evidence" % (version_id, category, entry_index)))
                elif isinstance(evidence, list):
                    for cite_index, citation in enumerate(evidence):
                        citations.append(verify_citation(citation, input_root,
                                                         "%s.qualitative_review.%s[%d].evidence[%d]" %
                                                         (version_id, category, entry_index, cite_index)))
    unique, seen = [], set()
    for citation in citations:
        key = (citation["source"], citation["locator"], citation["quote"], citation.get("path"))
        if key not in seen:
            seen.add(key)
            unique.append(citation)
    return unique


def markdown_report(assessments, calculations, schedule_rows, comparison, selected, case_sources):
    lines = ["# Resource feasibility report", "", "Quantitative passage is not scientific validation, ethics approval, or a supplier commitment.",
             "The serial schedule is deterministic and nonpreemptive; it does not prove global optimality.", "",
             "## Case-level retained citations", ""]
    if not case_sources:
        lines += ["No case-level citations supplied.", ""]
    for citation in case_sources:
        lines += ["- Source: " + citation["source"] + " | Locator: " + citation["locator"] +
                  " | Quote: “" + citation["quote"] + "”"]
    lines.append("")
    if comparison:
        selection = ("**" + str(selected) + "**" if selected is not None else
                     "No version recommended for start; ordering is retained for diagnosis only")
        lines += ["## Version comparison", "", "Selection by declared lexicographic rules: " + selection, "",
                  "Order: " + " → ".join(comparison["ordered_versions"]), "", comparison["note"], ""]
    for assessment, calculation in zip(assessments, calculations):
        version = assessment["version_id"]
        lines += ["## " + version, "", "**Feasibility: " + assessment["feasibility"] + "**", "",
                  "- Makespan (hours): " + dec_text(assessment["makespan_hours"]),
                  "- Deadline slack (hours): " + dec_text(assessment["deadline_slack_hours"]),
                  "- Total cost: " + dec_text(assessment["total_cost"]) + " " + str(assessment.get("currency") or ""),
                  "- Hard failures: " + str(assessment["hard_failure_count"]),
                  "- Conditions/unknowns: " + str(assessment["condition_count"]), ""]
        critical = calculation.get("critical_path", {})
        lines += ["### DAG critical path versus actual calendar", "",
                   "Theoretical critical path (hours): " + dec_text(critical.get("makespan_hours")) +
                   "; path: " + " → ".join(critical.get("path", [])),
                   "Actual scheduled makespan (hours): " + dec_text(assessment["makespan_hours"]) +
                   ". The former excludes releases, bookings and capacity; any excess is calendar/resource delay.", ""]
        lines += ["### Seven-category evidence coverage", "",
                  "| Category | Entries | Located citations | Complete |", "|---|---:|---:|---|"]
        for category in CATEGORIES:
            coverage = assessment["qualitative_coverage"][category]
            lines.append("| %s | %s | %s | %s |" % (category, coverage["entries"],
                         coverage["verified_evidence"], str(coverage["complete"]).lower()))
        lines.append("")
        lines += ["### Corrective conditions", ""]
        if not assessment["issues"]:
            lines += ["No unresolved condition was identified from the normalized inputs.", ""]
        for issue in assessment["issues"]:
            lines += ["- **" + issue["severity"] + " / " + issue["code"] + "**: " + issue["message"],
                      "  - Action: " + str(issue["action"]), "  - Owner: " + str(issue["owner"]),
                      "  - Acceptance: " + str(issue["acceptance_criterion"]),
                      "  - Due hours: " + dec_text(issue["due_hours"])]
        lines += ["", "### Retained citations", ""]
        citations = list(calculation.get("citations", []))
        for category in CATEGORIES:
            for entry in calculation["qualitative_review"][category]:
                evidence = entry.get("evidence")
                if isinstance(evidence, dict):
                    citations.append(evidence)
                elif isinstance(evidence, list):
                    citations.extend(item for item in evidence if isinstance(item, dict))
        unique_citations, seen_citations = [], set()
        for citation in citations:
            key = (citation["source"], citation["locator"], citation["quote"])
            if key not in seen_citations:
                seen_citations.add(key)
                unique_citations.append(citation)
        if not unique_citations:
            lines += ["No version-level citations supplied.", ""]
        for citation in unique_citations:
            lines += ["- Source: " + citation["source"] + " | Locator: " + citation["locator"] +
                      " | Quote: “" + citation["quote"] + "”"]
        lines.append("")
    return "\n".join(lines)


def markdown_ledger(calculations):
    lines = ["# Resource ledger", "", "All arithmetic uses Decimal. Quantities are never silently converted between units.", ""]
    for calc in calculations:
        lines += ["## " + calc["version_id"], "", "### Parameters", "",
                  "| Parameter | Proposed | Allowed | Min | Max | Result |", "|---|---:|---|---:|---:|---|"]
        for row in calc["parameters"]["values"]:
            result = ", ".join(row["violations"]) if row["violations"] else "pass"
            lines.append("| %s | %s %s | %s | %s | %s | %s |" % (
                row["name"], dec_text(row["proposed_value"]), row["unit"],
                dec_text(row["allowed"]), dec_text(row["lower"]), dec_text(row["upper"]), result))
        lines += ["", "### Materials", "", "| Material | Demand | On hand | External | Demand−available | Purchase | Unavailable | Gap before purchase | Gap after purchase | Release floor | Unknown states |",
                  "|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---|"]
        for row in calc["materials"]:
            unit = row["unit"] or ""
            lines.append("| %s | %s %s | %s | %s | %s | %s | %s | %s | %s | %s | %s |" % (
                row["id"], dec_text(row["demand"]), unit, dec_text(row["on_hand"]), dec_text(row["external"]),
                dec_text(row["demand_minus_available"]), dec_text(row["purchase"]), dec_text(row["unavailable"]),
                dec_text(row["gap_before_purchase"]), dec_text(row["gap_after_purchase"]),
                dec_text(row["release_floor_hours"]), ", ".join(row["unknown_supply_states"]) or "none"))
        lines += ["", "### Samples and consumables", "", "| Group | Base samples | Reserve | Attrition | Technical replicates | Required samples | Consumable required | Sample gap | Consumable gap |",
                  "|---|---:|---:|---:|---:|---:|---:|---:|---:|"]
        for row in calc["samples"]:
            lines.append("| %s | %s | %s | %s | %s | %s %s | %s %s | %s %s | %s %s |" % (
                row["id"], dec_text(row["base_samples"]), dec_text(row["reserve_rate"]), dec_text(row["attrition_rate"]),
                row["technical_replicates"], dec_text(row["required_samples_ceiling"]), row["sample_unit"],
                dec_text(row["consumable_required"]), row["usage_unit"] or "", dec_text(row["sample_gap"]),
                row["sample_unit"], dec_text(row["consumable_gap"]), row["usage_unit"] or ""))
        lines += ["", "### Resource states and calendars", "", "| Resource | Kind | Model | State | Capacity | Available from | Availability hours | Booked hours |",
                  "|---|---|---|---|---:|---:|---|---|"]
        for row in calc["resources"]:
            lines.append("| %s | %s | %s | %s | %s | %s | %s | %s |" % (
                row["id"], str(row["kind"]), str(row["model"]), row["status"], row["capacity"], dec_text(row["available_from_hours"]),
                dec_text(row["availability_windows"]), dec_text(row["booked_intervals"])))
        lines += ["", "### Equipment capability comparisons", "", "| Resource | Capability | Required | Actual | Model match | Result |",
                  "|---|---|---:|---:|---|---|"]
        for row in calc["equipment_requirements"]:
            lines.append("| %s | %s | %s %s %s | %s %s | %s | %s |" % (
                row["resource_id"], row["capability"], row["comparison"], dec_text(row["required_value"]), row["unit"],
                dec_text(row["actual_value"]), row["actual_unit"] or "unknown", str(row["model_match"]), str(row["passed"])))
        cost = calc["costs"]
        lines += ["", "### Cost recomputation", "", "| Line | Quantity × unit price + fixed | Total |", "|---|---:|---:|"]
        for row in cost["lines"]:
            lines.append("| %s | %s × %s + %s %s | %s |" % (
                row["id"], dec_text(row["quantity"]), dec_text(row["unit_price"]), dec_text(row["fixed_cost"]),
                row["currency"], dec_text(row["line_total"])))
        lines += ["", "Complete total: " + dec_text(cost["total"]) + " " + str(cost["currency"] or "") +
                  "; budget: " + dec_text(cost["budget"]) + "; remaining: " + dec_text(cost["budget_remaining"]) +
                  "; remaining lower bound: " + dec_text(cost["budget_remaining_lower_bound"]), ""]
    return "\n".join(lines)


def write_schedule(path, rows):
    fields = ["version_id", "step_id", "start_hours", "end_hours", "duration_hours", "release_hours",
              "predecessors", "resources", "material_release_floor_hours", "resource_release_floor_hours",
              "wait_reasons"]
    with Path(path).open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=fields)
        writer.writeheader()
        for row in rows:
            output = dict(row)
            output["predecessors"] = ";".join(row["predecessors"])
            output["resources"] = ";".join("%s:%s" % (key, value) for key, value in sorted(row["resources"].items()))
            output["wait_reasons"] = ";".join(row["wait_reasons"])
            for key in ("start_hours", "end_hours", "duration_hours", "release_hours",
                        "material_release_floor_hours", "resource_release_floor_hours"):
                output[key] = dec_text(output[key])
            writer.writerow(output)


def contract_json_value(value):
    """Preserve contract JSON types; Decimal is used for parsing/arithmetic, never float summation."""
    if isinstance(value, Decimal):
        if not value.is_finite():
            raise AuditError("non-finite Decimal cannot be written to result.json")
        if value == value.to_integral_value():
            return int(value)
        converted = float(value)
        if not math.isfinite(converted):
            raise AuditError("Decimal is outside the finite JSON float range in result.json")
        return converted
    if isinstance(value, float) and not math.isfinite(value):
        raise AuditError("non-finite float cannot be written to result.json")
    if isinstance(value, list):
        return [contract_json_value(item) for item in value]
    if isinstance(value, dict):
        return {key: contract_json_value(item) for key, item in value.items()}
    return value


def finalize_result(case, review, assessments, overall, comparison, selected, sources):
    result = base_result(case)
    fields, order = contract_fields(case.get("output_contract"))
    mirror = contract_mirror_key(order)
    supplied = review.get("contract_results", {})
    if not isinstance(supplied, dict):
        raise AuditError("normalized review.contract_results must be an object")
    extras = sorted(set(supplied) - set(order))
    if extras:
        raise AuditError("contract_results contains fields absent from output_contract: " + ", ".join(extras))
    feasibility_by_version = {item["version_id"]: item["feasibility"] for item in assessments}
    version_conditions = []
    for assessment in assessments:
        for issue in assessment["issues"]:
            version_conditions.append(dict(issue, version_id=assessment["version_id"]))
    summary = "; ".join("%s: %s" % (item["version_id"], item["feasibility"]) for item in assessments)
    summary += ". Run status is separate from version feasibility."
    if selected is None:
        summary += " No version is recommended for start."
    common = {
        "feasibility": overall, "version_assessments": assessments, "versions": assessments,
        "plan_verdicts": feasibility_by_version, "verdicts": feasibility_by_version,
        "feasibility_by_version": feasibility_by_version,
        "conditions": version_conditions, "start_conditions": version_conditions,
        "confirmation_items": version_conditions,
        "summary": summary, "review_summary": summary, "feasibility_summary": summary,
        "review_complete": True,
        "selected_version": selected, "selected_plan_id": selected, "recommended_version": selected,
        "recommendation": selected,
        "comparison": comparison,
        "resource_ledger": "resource_ledger.md", "schedule": "schedule.csv",
        "calculations": "calculations.json", "feasibility_report": "feasibility_report.md",
    }
    missing = []
    for name in order:
        if name in RUNTIME_CONTRACT_FIELDS:
            continue
        required = bool(fields[name].get("required", True))
        if name in supplied:
            value = validate_contract_value(supplied[name], fields[name], "contract_results." + name,
                                             missing, explicit=True, required=required)
        elif name in common:
            value = validate_contract_value(common[name], fields[name], "contract_results." + name,
                                             missing, explicit=False, required=required)
        else:
            value = contract_placeholder(fields[name])
            if required:
                missing.append(name)
        value = contract_json_value(value)
        result[name] = value
        result[mirror][name] = value
    if "review_complete" in order and "review_complete" not in supplied:
        complete = not missing
        value = validate_contract_value(complete, fields["review_complete"], "contract_results.review_complete",
                                         missing, explicit=False, required=True)
        result["review_complete"] = result[mirror]["review_complete"] = value
    uncertainty = list(review.get("uncertainty", []))
    if missing:
        uncertainty.append("Missing required contract values retained with honest placeholders: " + ", ".join(missing))
    if selected is None:
        uncertainty.append("No feasible or conditionally feasible version is recommended for start.")
    actual_runtime = {
        "case_id": case["case_id"], "status": "partial" if missing else "success",
        "sources": sources, "uncertainty": uncertainty,
        "change_record": review.get("change_record", []) + [
            {"action": "finalize", "detail": "Resource arithmetic, qualitative completeness and deterministic schedule finalized."}],
    }
    result.update({
        "case_id": actual_runtime["case_id"], "status": actual_runtime["status"],
        "sources": actual_runtime["sources"], "uncertainty": actual_runtime["uncertainty"],
        "change_record": actual_runtime["change_record"],
    })
    for name in (name for name in RUNTIME_CONTRACT_ORDER if name in order):
        runtime_missing = []
        value = validate_contract_value(actual_runtime[name], fields[name], "contract_results." + name,
                                         runtime_missing, explicit=True, required=True)
        if runtime_missing:
            raise AuditError("actual runtime value is incomplete for " + name + ": " + ", ".join(runtime_missing))
        value = contract_json_value(value)
        result[name] = result[mirror][name] = value
    diagnostics = {
        "feasibility": overall,
        "version_assessments": contract_json_value(assessments),
        "selected_version": selected,
        "comparison": comparison,
        "artifacts": ["resource_ledger.md", "schedule.csv", "calculations.json", "feasibility_report.md"],
        "missing_contract_fields": missing,
    }
    for name, value in diagnostics.items():
        if name not in order:
            result[name] = value
    return result


def command_finalize(args):
    case = load_json(args.case)
    review = load_json(args.review)
    output = Path(args.output_dir)
    output.mkdir(parents=True, exist_ok=True)
    if not (output / "result.json").exists():
        write_json(output / "result.json", base_result(case))
    engine = AuditEngine(case, review)
    assessments, calculations, schedule_rows, overall, comparison, selected = engine.run()
    sources = all_citations(review, args.input_root)
    write_json(output / "calculations.json", {"case_id": case["case_id"], "units": engine.units,
                                             "versions": calculations, "comparison": comparison})
    write_schedule(output / "schedule.csv", schedule_rows)
    (output / "resource_ledger.md").write_text(markdown_ledger(calculations), encoding="utf-8")
    (output / "feasibility_report.md").write_text(
        markdown_report(assessments, calculations, schedule_rows, comparison, selected, review.get("sources", [])),
        encoding="utf-8")
    result = finalize_result(case, review, assessments, overall, comparison, selected, sources)
    write_json(output / "result.json", result)
    print("finalized %d versions; run status=%s; best feasibility=%s" % (len(assessments), result["status"], overall))


def build_parser():
    parser = argparse.ArgumentParser(description=__doc__)
    subparsers = parser.add_subparsers(dest="command", required=True)
    for name in ("init", "finalize"):
        sub = subparsers.add_parser(name)
        sub.add_argument("--case", required=True)
        sub.add_argument("--output-dir", required=True)
        if name == "finalize":
            sub.add_argument("--review", required=True)
            sub.add_argument("--input-root", help="Verify every citation against UTF-8 text below this root")
    return parser


def main():
    parser = build_parser()
    args = parser.parse_args()
    try:
        if args.command == "init":
            command_init(args)
        else:
            command_finalize(args)
    except Exception as exc:
        try:
            output = Path(args.output_dir)
            output.mkdir(parents=True, exist_ok=True)
            existing = output / "result.json"
            if existing.exists():
                result = load_json(existing)
            else:
                case = load_json(args.case)
                result = base_result(case)
            failure_case = load_json(args.case)
            _, failure_order = contract_fields(failure_case.get("output_contract"))
            mirror = contract_mirror_key(failure_order)
            error_key = unique_result_key("error", failure_order)
            result["status"] = "partial"
            result[error_key] = str(exc)
            result["uncertainty"] = list(result.get("uncertainty", [])) + ["Finalization failed; outputs are not a completed audit."]
            contract_results = result.get(mirror)
            if isinstance(contract_results, dict):
                for key in (key for key in RUNTIME_CONTRACT_ORDER if key in contract_results):
                    if key in result:
                        contract_results[key] = result[key]
            write_json(existing, result)
        except Exception:
            pass
        print("resource_audit error: " + str(exc), file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
