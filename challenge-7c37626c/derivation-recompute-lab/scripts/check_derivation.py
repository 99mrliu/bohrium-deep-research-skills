#!/usr/bin/env python3
"""Check an Agent-authored derivation JSON against exact algebra and samples.

Inputs: case.json, task.md, derivation.json, and an optional early result.json.
Outputs: OUTPUT/derivation_check.json, OUTPUT/derivation_report.md, and an
updated OUTPUT/result.json.  Scientific violations are reported with exit 0;
malformed inputs, unreadable files, and internal check failures exit non-zero.
"""

from __future__ import annotations

import argparse
import json
import math
import re
import sys
from dataclasses import dataclass
from fractions import Fraction
from pathlib import Path
from typing import Any, Dict, List, Mapping, Optional, Sequence, Tuple

from bootstrap import (
    base_result,
    bootstrap,
    choose_status,
    default_for_spec,
    load_json,
    required_field_specs,
    write_json,
)
from expr import (
    EvaluationError,
    ExpressionError,
    Node,
    Rational,
    canonical,
    denominators,
    evaluate,
    exact_equal,
    is_constant,
    normalize,
    number_string,
    numeric_distance,
    parse,
    rat_constant,
    rat_mul,
    rat_string,
    substitute,
    symbols,
    to_rational,
)

OPERATIONS = {
    "given",
    "expand",
    "simplify",
    "substitute",
    "multiply_nonzero",
    "add_term",
    "approximation",
    "limit",
}
VERDICTS = ("exact_verified", "numeric_witness", "blocked", "violated")
COMPARISON_RE = re.compile(r"!=|==|>=|<=|=|>|<")
IDENTIFIER_RE = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*$")


class CheckInputError(ValueError):
    pass


@dataclass
class GuardOutcome:
    record: Dict[str, Any]
    difference: Optional[Rational] = None
    comparison: Optional[str] = None
    kind: Optional[str] = None


def as_fraction(value: Any, label: str) -> Fraction:
    if isinstance(value, bool) or value is None:
        raise CheckInputError("%s must be a number or numeric string" % label)
    try:
        return Fraction(str(value))
    except (ValueError, ZeroDivisionError) as exc:
        raise CheckInputError("invalid numeric value for %s: %r" % (label, value)) from exc


def parse_samples(raw: Any, label: str) -> List[Dict[str, Any]]:
    if raw is None:
        return []
    if not isinstance(raw, list):
        raise CheckInputError("%s must be an array" % label)
    samples: List[Dict[str, Any]] = []
    names = set()
    for index, item in enumerate(raw):
        if not isinstance(item, dict) or not isinstance(item.get("values"), dict):
            raise CheckInputError("%s[%d] requires a values object" % (label, index))
        name = str(item.get("name", "sample-%d" % (index + 1)))
        if name in names:
            raise CheckInputError("duplicate sample name %s" % name)
        names.add(name)
        values = {
            str(name): as_fraction(value, "%s.%s" % (label, name))
            for name, value in item["values"].items()
        }
        samples.append({"name": name, "values": values})
    return samples


def public_sample(sample: Mapping[str, Any]) -> Dict[str, str]:
    return {name: str(value) for name, value in sample["values"].items()}


def source_ok(source: Any) -> bool:
    return isinstance(source, dict) and any(
        source.get(key) not in (None, "") for key in ("formula_id", "page", "section")
    )


def validate_derivation(data: Any, case_id: str) -> Dict[str, Any]:
    if not isinstance(data, dict):
        raise CheckInputError("derivation top level must be an object")
    if data.get("case_id") != case_id:
        raise CheckInputError("derivation case_id does not match case.json")
    for key in ("variables", "assumptions", "steps"):
        if not isinstance(data.get(key), list):
            raise CheckInputError("derivation.%s must be an array" % key)
    variable_names = set()
    for index, variable in enumerate(data["variables"]):
        if not isinstance(variable, dict):
            raise CheckInputError("variables[%d] must be an object" % index)
        name = variable.get("name")
        if not isinstance(name, str) or not IDENTIFIER_RE.match(name):
            raise CheckInputError("invalid variable name at variables[%d]" % index)
        if name in variable_names:
            raise CheckInputError("duplicate variable %s" % name)
        variable_names.add(name)
        if not isinstance(variable.get("definition"), str):
            raise CheckInputError("variable %s needs a definition" % name)
        if variable.get("origin") not in ("explicit", "inferred", "missing"):
            raise CheckInputError("variable %s has invalid origin" % name)
        if variable.get("origin") != "missing" and not source_ok(variable.get("source")):
            raise CheckInputError("variable %s needs source location" % name)
    assumption_ids = set()
    for index, assumption in enumerate(data["assumptions"]):
        if not isinstance(assumption, dict):
            raise CheckInputError("assumptions[%d] must be an object" % index)
        assumption_id = assumption.get("id")
        if not isinstance(assumption_id, str) or not assumption_id:
            raise CheckInputError("assumption %d needs an id" % index)
        if assumption_id in assumption_ids:
            raise CheckInputError("duplicate assumption %s" % assumption_id)
        assumption_ids.add(assumption_id)
        if not isinstance(assumption.get("statement"), str):
            raise CheckInputError("assumption %s needs a statement" % assumption_id)
        if assumption.get("kind") not in ("explicit", "inferred", "missing"):
            raise CheckInputError("assumption %s has invalid kind" % assumption_id)
        if assumption.get("kind") != "missing" and not source_ok(assumption.get("source")):
            raise CheckInputError("assumption %s needs source location" % assumption_id)
    step_ids = set()
    for index, step in enumerate(data["steps"]):
        if not isinstance(step, dict):
            raise CheckInputError("steps[%d] must be an object" % index)
        step_id = step.get("id")
        if not isinstance(step_id, str) or not step_id:
            raise CheckInputError("step %d needs an id" % index)
        if step_id in step_ids:
            raise CheckInputError("duplicate step id %s" % step_id)
        step_ids.add(step_id)
        if step.get("operation") not in OPERATIONS:
            raise CheckInputError("step %s has unsupported operation" % step_id)
        dependencies = step.get("depends_on", [])
        if not isinstance(dependencies, list) or not all(
            isinstance(item, str) for item in dependencies
        ):
            raise CheckInputError("step %s depends_on must be a string array" % step_id)
        if any(dependency not in step_ids for dependency in dependencies):
            raise CheckInputError("step %s must depend only on earlier steps" % step_id)
        if not isinstance(step.get("expression"), str):
            raise CheckInputError("step %s needs an expression" % step_id)
        if not source_ok(step.get("source")):
            raise CheckInputError("step %s needs formula_id/page/section source location" % step_id)
        if step.get("guards", []) is not None and not isinstance(step.get("guards", []), list):
            raise CheckInputError("step %s guards must be an array" % step_id)
        parse(step["expression"])
        parse_samples(step.get("samples"), "step %s samples" % step_id)
    data["_samples"] = parse_samples(data.get("samples"), "samples")
    data["_assumptions"] = {item["id"]: item for item in data["assumptions"]}
    return data


def parse_comparison(statement: str) -> Optional[Tuple[str, str, Node, Node]]:
    matches = list(COMPARISON_RE.finditer(statement))
    if len(matches) != 1:
        return None
    match = matches[0]
    left_text = statement[: match.start()].strip()
    right_text = statement[match.end() :].strip()
    if not left_text or not right_text:
        return None
    try:
        return match.group(), statement, parse(left_text), parse(right_text)
    except ExpressionError:
        return None


def comparison_true(operator: str, left: Any, right: Any) -> bool:
    if operator == "!=":
        return left != right
    if operator in ("=", "=="):
        if isinstance(left, float) or isinstance(right, float):
            return math.isclose(float(left), float(right), rel_tol=1e-12, abs_tol=1e-12)
        return left == right
    if operator == ">":
        return left > right
    if operator == "<":
        return left < right
    if operator == ">=":
        return left >= right
    if operator == "<=":
        return left <= right
    raise CheckInputError("unsupported comparison %s" % operator)


def evaluation_verdict(exc: EvaluationError) -> str:
    message = str(exc)
    if "missing numeric value" in message:
        return "blocked"
    return "violated"


def check_guard(
    reference: Any,
    assumptions: Mapping[str, Dict[str, Any]],
    samples: List[Dict[str, Any]],
) -> GuardOutcome:
    statement = str(reference)
    kind: Optional[str] = None
    if isinstance(reference, str) and reference in assumptions:
        assumption = assumptions[reference]
        statement = assumption["statement"]
        kind = assumption["kind"]
    record: Dict[str, Any] = {
        "guard": reference,
        "statement": statement,
        "kind": kind or "direct_sample_guard",
        "sample_results": [],
    }
    if kind == "missing":
        record["status"] = "blocked"
        record["reason"] = "required premise is marked missing"
        return GuardOutcome(record, kind=kind)
    comparison = parse_comparison(statement)
    if comparison is None:
        if kind in ("explicit", "inferred"):
            record["status"] = "assumed_explicit" if kind == "explicit" else "assumed_inferred"
            record["reason"] = "textual premise retained; it is not a universal proof"
        else:
            record["status"] = "blocked"
            record["reason"] = "unknown assumption id or unsupported guard syntax"
        return GuardOutcome(record, kind=kind)
    operator, _, left_node, right_node = comparison
    difference = normalize(("bin", "-", left_node, right_node))
    if not samples:
        if kind in ("explicit", "inferred"):
            record["status"] = "assumed_explicit" if kind == "explicit" else "assumed_inferred"
            record["reason"] = "declared premise retained; no numeric sample was supplied"
        else:
            record["status"] = "blocked"
            record["reason"] = "direct guard needs at least one numeric sample"
        return GuardOutcome(record, difference, operator, kind)
    for sample in samples:
        try:
            left = evaluate(left_node, sample["values"])
            right = evaluate(right_node, sample["values"])
            passed = comparison_true(operator, left, right)
            record["sample_results"].append(
                {
                    "name": sample["name"],
                    "left": number_string(left),
                    "right": number_string(right),
                    "passed": passed,
                }
            )
            if not passed:
                record["status"] = "violated"
                record["reason"] = "guard is false at a sample"
                return GuardOutcome(record, difference, operator, kind)
        except EvaluationError as exc:
            record["status"] = evaluation_verdict(exc)
            record["reason"] = str(exc)
            return GuardOutcome(record, difference, operator, kind)
    record["status"] = (
        "assumed_explicit" if kind == "explicit" else
        "assumed_inferred" if kind == "inferred" else
        "numeric_witness"
    )
    return GuardOutcome(record, difference, operator, kind)


def guard_covers(guards: List[GuardOutcome], value: Rational) -> bool:
    for guard in guards:
        if (
            guard.record.get("status") == "assumed_explicit"
            and guard.comparison == "!="
            and guard.difference is not None
            and (
                exact_equal(guard.difference, value)
                or exact_equal(guard.difference, rat_mul(rat_constant(Fraction(-1)), value))
            )
        ):
            return True
    return False


def one_dependency(step: Mapping[str, Any], steps: Mapping[str, Dict[str, Any]]) -> Dict[str, Any]:
    dependencies = step.get("depends_on", [])
    if len(dependencies) != 1:
        raise CheckInputError("step %s requires exactly one dependency" % step["id"])
    return steps[dependencies[0]]


def evaluate_samples(
    node: Node,
    reference: Optional[Node],
    samples: List[Dict[str, Any]],
) -> Tuple[str, List[Dict[str, Any]]]:
    verdict = "exact_verified"
    records: List[Dict[str, Any]] = []
    for sample in samples:
        record: Dict[str, Any] = {"name": sample["name"], "assignment": public_sample(sample)}
        try:
            value = evaluate(node, sample["values"])
            record["value"] = number_string(value)
            if reference is not None:
                reference_value = evaluate(reference, sample["values"])
                record["reference_value"] = number_string(reference_value)
                record["relative_distance"] = numeric_distance(value, reference_value)
                if record["relative_distance"] > 1e-9:
                    record["numeric_match"] = False
            else:
                record["numeric_match"] = None
        except EvaluationError as exc:
            record["error"] = str(exc)
            verdict = combine_verdict(verdict, evaluation_verdict(exc))
        records.append(record)
    return verdict, records


def combine_verdict(current: str, candidate: str) -> str:
    priority = {"exact_verified": 0, "numeric_witness": 1, "blocked": 2, "violated": 3}
    return candidate if priority[candidate] > priority[current] else current


def check_approximation(
    previous: Node,
    current: Node,
    samples: List[Dict[str, Any]],
    tolerance_raw: Any,
) -> Tuple[str, List[Dict[str, Any]], List[str]]:
    if not samples:
        return "blocked", [], ["approximation requires at least one numeric witness"]
    tolerance = float(as_fraction(tolerance_raw, "tolerance")) if tolerance_raw is not None else None
    if tolerance is not None and tolerance < 0:
        raise CheckInputError("approximation tolerance must be non-negative")
    records = []
    verdict = "numeric_witness"
    reasons = ["numeric agreement is a witness, never a proof of an approximation"]
    for sample in samples:
        record: Dict[str, Any] = {"name": sample["name"], "assignment": public_sample(sample)}
        try:
            old = evaluate(previous, sample["values"])
            new = evaluate(current, sample["values"])
            distance = numeric_distance(old, new)
            record.update(
                {
                    "previous_value": number_string(old),
                    "approximation_value": number_string(new),
                    "relative_distance": distance,
                    "tolerance": tolerance,
                    "passed": tolerance is None or distance <= tolerance,
                }
            )
            if not record["passed"]:
                verdict = "violated"
                reasons.append("approximation exceeds its declared tolerance")
        except EvaluationError as exc:
            record["error"] = str(exc)
            verdict = combine_verdict(verdict, evaluation_verdict(exc))
        records.append(record)
    if tolerance is None:
        reasons.append("no error bound or tolerance was supplied")
    return verdict, records, reasons


def check_limit(
    previous: Node,
    target: Node,
    samples: List[Dict[str, Any]],
    step: Mapping[str, Any],
) -> Tuple[str, List[Dict[str, Any]], List[str], Optional[Dict[str, Any]]]:
    variable = step.get("variable")
    if not isinstance(variable, str) or not IDENTIFIER_RE.match(variable):
        return "blocked", [], ["limit requires a valid variable"], None
    if variable in symbols(target):
        return "blocked", [], ["limit target must not contain the limit variable"], None
    if not samples:
        return "blocked", [], ["limit requires a base numeric assignment"], None
    try:
        destination = as_fraction(step.get("to"), "limit.to")
        tolerance = float(as_fraction(step.get("tolerance", "0.000001"), "limit.tolerance"))
    except CheckInputError as exc:
        return "blocked", [], [str(exc)], None
    direction = step.get("direction", "both")
    if direction not in ("both", "left", "right"):
        return "blocked", [], ["limit direction must be both, left, or right"], None
    signs = (-1, 1) if direction == "both" else (-1 if direction == "left" else 1,)
    verdict = "numeric_witness"
    records: List[Dict[str, Any]] = []
    reasons = ["a finite approach sequence is numerical evidence, not a limit proof"]
    metadata = {"variable": variable, "to": str(destination), "direction": direction}
    for sample in samples:
        try:
            target_value = evaluate(target, sample["values"])
        except EvaluationError as exc:
            return evaluation_verdict(exc), records, [str(exc)], metadata
        for sign in signs:
            distances = []
            for power in range(1, 7):
                delta = Fraction(1, 10 ** power)
                values = dict(sample["values"])
                values[variable] = destination + sign * delta
                record: Dict[str, Any] = {
                    "base_sample": sample["name"],
                    "side": "left" if sign < 0 else "right",
                    "variable_value": str(values[variable]),
                    "target_value": number_string(target_value),
                }
                try:
                    value = evaluate(previous, values)
                    distance = numeric_distance(value, target_value)
                    distances.append(distance)
                    record.update({"value": number_string(value), "relative_distance": distance})
                except EvaluationError as exc:
                    record["error"] = str(exc)
                    verdict = combine_verdict(verdict, evaluation_verdict(exc))
                records.append(record)
            if distances and distances[-1] > tolerance:
                verdict = "violated"
                reasons.append("last approach sample exceeds limit tolerance")
    return verdict, records, reasons, metadata


def check_steps(data: Dict[str, Any]) -> List[Dict[str, Any]]:
    checked: Dict[str, Dict[str, Any]] = {}
    outputs: List[Dict[str, Any]] = []
    global_samples = data["_samples"]
    for step in data["steps"]:
        step_id = step["id"]
        operation = step["operation"]
        current = parse(step["expression"])
        normalization_error: Optional[str] = None
        normalization_verdict = "blocked"
        try:
            current_rat: Optional[Rational] = to_rational(current)
        except ExpressionError as exc:
            current_rat = None
            normalization_error = str(exc)
            if "zero" in normalization_error:
                normalization_verdict = "violated"
        own_samples = parse_samples(step.get("samples"), "step %s samples" % step_id)
        samples = own_samples if own_samples else global_samples
        output: Dict[str, Any] = {
            "id": step_id,
            "operation": operation,
            "depends_on": step.get("depends_on", []),
            "source": step["source"],
            "expression": step["expression"],
            "normalized_expression": rat_string(current_rat) if current_rat is not None else None,
            "verdict": "blocked",
            "reasons": [],
            "guards": [],
            "samples": [],
        }
        if normalization_error is not None:
            output["reasons"].append("exact normalization failed: %s" % normalization_error)
        guards = [
            check_guard(reference, data["_assumptions"], samples)
            for reference in step.get("guards", [])
        ]
        output["guards"] = [guard.record for guard in guards]
        verdict = normalization_verdict if normalization_error is not None else "exact_verified"
        for guard in guards:
            status = guard.record["status"]
            if status == "violated":
                verdict = "violated"
            elif status == "blocked" and verdict != "violated":
                verdict = "blocked"
            elif status in ("assumed_inferred", "numeric_witness") and verdict == "exact_verified":
                verdict = "numeric_witness"

        for denominator in (denominators(current) if normalization_error is None else []):
            denominator_rat = to_rational(denominator)
            if not is_constant(denominator_rat) and not guard_covers(guards, denominator_rat):
                verdict = combine_verdict(verdict, "blocked")
                output["reasons"].append(
                    "missing explicit non-zero premise for divisor %s" % canonical(denominator)
                )

        previous: Optional[Node] = None
        reference: Optional[Node] = None
        special_samples: Optional[List[Dict[str, Any]]] = None
        try:
            if normalization_error is not None:
                pass
            elif operation == "given":
                if step.get("depends_on", []):
                    raise CheckInputError("given step cannot have dependencies")
                output["reasons"].append("source-declared zero-form; transcription is not independently proved")
            elif operation in ("expand", "simplify"):
                previous_step = one_dependency(step, checked)
                previous = previous_step["_node"]
                reference = previous
                if exact_equal(to_rational(previous), current_rat):
                    output["reasons"].append("exact sparse-polynomial/rational equality")
                else:
                    verdict = "violated"
                    output["reasons"].append("exact normalized expressions differ")
            elif operation == "substitute":
                previous_step = one_dependency(step, checked)
                previous = previous_step["_node"]
                replacements_raw = step.get("substitutions")
                if not isinstance(replacements_raw, dict) or not replacements_raw:
                    raise CheckInputError("substitute step needs a non-empty substitutions object")
                replacements = {name: parse(str(value)) for name, value in replacements_raw.items()}
                reference = substitute(previous, replacements)
                output["substitutions"] = {name: str(value) for name, value in replacements_raw.items()}
                if exact_equal(to_rational(reference), current_rat):
                    output["reasons"].append("simultaneous substitution is exactly equal")
                else:
                    verdict = "violated"
                    output["reasons"].append("substituted expression differs from target")
            elif operation in ("multiply_nonzero", "add_term"):
                previous_step = one_dependency(step, checked)
                previous = previous_step["_node"]
                field = "factor" if operation == "multiply_nonzero" else "term"
                if field not in step:
                    raise CheckInputError("%s step needs %s" % (operation, field))
                operand = parse(str(step[field]))
                output[field] = str(step[field])
                reference = ("bin", "*" if operation == "multiply_nonzero" else "+", previous, operand)
                if operation == "multiply_nonzero":
                    operand_rat = to_rational(operand)
                    if is_constant(operand_rat):
                        if not operand_rat.numerator:
                            verdict = "violated"
                            output["reasons"].append("multiplication factor is exactly zero")
                    elif not guard_covers(guards, operand_rat):
                        verdict = combine_verdict(verdict, "blocked")
                        output["reasons"].append("missing explicit non-zero premise matching factor")
                if exact_equal(to_rational(reference), current_rat):
                    output["reasons"].append("requested exact transformation matches target")
                else:
                    verdict = "violated"
                    output["reasons"].append("requested exact transformation differs from target")
            elif operation == "approximation":
                previous_step = one_dependency(step, checked)
                previous = previous_step["_node"]
                special_verdict, special_samples, reasons = check_approximation(
                    previous, current, samples, step.get("tolerance")
                )
                verdict = combine_verdict(verdict, special_verdict)
                output["reasons"].extend(reasons)
            elif operation == "limit":
                previous_step = one_dependency(step, checked)
                previous = previous_step["_node"]
                special_verdict, special_samples, reasons, metadata = check_limit(
                    previous, current, samples, step
                )
                verdict = combine_verdict(verdict, special_verdict)
                output["reasons"].extend(reasons)
                output["limit"] = metadata
        except (ExpressionError, CheckInputError) as exc:
            verdict = combine_verdict(verdict, "blocked")
            output["reasons"].append(str(exc))

        if operation not in ("approximation", "limit"):
            sample_verdict, sample_records = evaluate_samples(current, reference, samples)
            output["samples"] = sample_records
            if sample_verdict == "blocked":
                verdict = combine_verdict(verdict, "blocked")
                output["reasons"].append("one or more intermediate sample values are unavailable")
            elif sample_verdict == "violated":
                verdict = combine_verdict(verdict, "violated")
                output["reasons"].append("numeric domain/evaluation violation")
            if any(record.get("numeric_match") is False for record in sample_records):
                verdict = "violated"
                output["reasons"].append("numeric witness contradicts claimed exact transformation")
        else:
            output["samples"] = special_samples or []

        dependency_problems = [
            dependency for dependency in step.get("depends_on", [])
            if checked[dependency]["verdict"] in ("blocked", "violated")
        ]
        if dependency_problems and verdict not in ("violated", "blocked"):
            verdict = "blocked"
            output["reasons"].append("upstream steps are not verified: %s" % ", ".join(dependency_problems))
        if verdict not in VERDICTS:
            raise RuntimeError("invalid internal verdict")
        output["verdict"] = verdict
        output["_node"] = current
        checked[step_id] = output
        outputs.append(output)
    for output in outputs:
        del output["_node"]
    return outputs


def uncertainties_for(data: Mapping[str, Any], steps: List[Dict[str, Any]]) -> List[str]:
    uncertainties = [
        "Exact verdicts cover parsed zero-form algebra only; they do not prove faithful transcription from publisher MathML.",
        "Numeric samples and approach sequences are witnesses, not universal proofs or error bounds.",
    ]
    for assumption in data["assumptions"]:
        if assumption["kind"] == "inferred":
            uncertainties.append("Inferred premise %s is not explicit in the cited source." % assumption["id"])
        elif assumption["kind"] == "missing":
            uncertainties.append("Premise %s is missing." % assumption["id"])
    for variable in data["variables"]:
        if variable["origin"] != "explicit":
            uncertainties.append("Variable %s has origin %s." % (variable["name"], variable["origin"]))
    for step in steps:
        if step["verdict"] in ("blocked", "violated"):
            uncertainties.append("Step %s: %s" % (step["id"], "; ".join(step["reasons"])))
    return list(dict.fromkeys(uncertainties))


def verdict_counts(steps: List[Dict[str, Any]]) -> Dict[str, int]:
    return {verdict: sum(step["verdict"] == verdict for step in steps) for verdict in VERDICTS}


def overall_for_steps(steps: List[Dict[str, Any]]) -> str:
    if steps and all(step["verdict"] == "exact_verified" for step in steps):
        return "complete"
    return "partial"


def report_markdown(check: Mapping[str, Any]) -> str:
    lines = [
        "# Derivation check report",
        "",
        "**SYNTHETIC FIXTURE — NOT AN OFFICIAL RESULT**" if check.get("synthetic") else "**Material-derived check; see source caveats.**",
        "",
        "- case_id: `%s`" % check["case_id"],
        "- overall: `%s`" % check["overall_status"],
        "- verdicts: `%s`" % json.dumps(check["verdict_counts"], sort_keys=True),
        "- convention: each expression is a zero-form `lhs - rhs`.",
        "",
        "## Verdict law",
        "",
        "- `exact_verified`: exact rational/polynomial equality under retained premises.",
        "- `numeric_witness`: finite samples support the step but do not prove it.",
        "- `blocked`: a premise, value, dependency, or supported procedure is missing.",
        "- `violated`: exact expressions differ, a guard/domain fails, or a tolerance fails.",
        "",
        "## Variables",
        "",
        "| name | definition | unit | range | origin | source |",
        "|---|---|---|---|---|---|",
    ]
    for variable in check["variables"]:
        lines.append(
            "| %s | %s | %s | %s | %s | %s |"
            % tuple(
                str(value).replace("|", "\\|")
                for value in (
                    variable["name"], variable["definition"], variable.get("unit", ""),
                    variable.get("range", ""), variable["origin"],
                    json.dumps(variable.get("source", {}), ensure_ascii=False, sort_keys=True),
                )
            )
        )
    lines.extend(["", "## Assumptions", ""])
    for assumption in check["assumptions"]:
        lines.append(
            "- `%s` [%s]: %s; source `%s`" % (
                assumption["id"], assumption["kind"], assumption["statement"],
                json.dumps(assumption.get("source", {}), ensure_ascii=False, sort_keys=True),
            )
        )
    lines.extend(["", "## Steps", ""])
    for step in check["steps"]:
        lines.extend(
            [
                "### `%s` — %s" % (step["id"], step["verdict"].upper()),
                "",
                "- operation: `%s`; depends_on: `%s`" % (step["operation"], step["depends_on"]),
                "- source: `%s`" % json.dumps(step["source"], ensure_ascii=False, sort_keys=True),
                "- input expression: `%s`" % step["expression"],
                "- normalized: `%s`" % step["normalized_expression"],
            ]
        )
        for reason in step["reasons"]:
            lines.append("- reason: %s" % reason)
        for guard in step["guards"]:
            lines.append(
                "- guard `%s`: **%s** — %s" % (guard["statement"], guard["status"], guard.get("reason", "sampled true"))
            )
        for sample in step["samples"]:
            lines.append("- witness: `%s`" % json.dumps(sample, ensure_ascii=False, sort_keys=True))
        lines.append("")
    lines.extend(["## Uncertainty", ""])
    lines.extend("- %s" % item for item in check["uncertainty"])
    lines.append("")
    return "\n".join(lines)


def ensure_result(case_path: Path, task_path: Path, work: Path, output: Path) -> Dict[str, Any]:
    result_path = output / "result.json"
    if not result_path.is_file():
        bootstrap(case_path, task_path, work, output)
    result = load_json(result_path)
    if not isinstance(result, dict):
        raise CheckInputError("existing result.json must be an object")
    case = load_json(case_path)
    for name, spec in required_field_specs(case.get("output_contract", {})):
        if name not in result:
            result[name] = default_for_spec(name, spec, case["case_id"])
    result.setdefault("case_id", case["case_id"])
    result.setdefault("sources", [])
    result.setdefault("uncertainty", [])
    result.setdefault("change_records", [])
    return result


def finalize_result(
    result: Dict[str, Any], case: Mapping[str, Any], check: Mapping[str, Any], error: Optional[str] = None
) -> None:
    contract = case.get("output_contract", {})
    if check["overall_status"] == "insufficient_evidence":
        status = choose_status(contract, ("insufficient_evidence", "partial", "incomplete", "failed"))
    elif error:
        status = choose_status(contract, ("failed", "partial", "incomplete"))
    elif check["overall_status"] == "complete":
        status = choose_status(contract, ("complete", "completed", "success", "partial"))
    else:
        status = choose_status(contract, ("partial", "incomplete", "failed"))
    result["status"] = status
    result["summary"] = (
        "Derivation check failed to run: %s" % error if error else
        "Derivation verdict counts: %s" % json.dumps(check["verdict_counts"], sort_keys=True)
    )
    result["uncertainty"] = check["uncertainty"]
    result["derivation_check"] = "derivation_check.json"
    result["derivation_report"] = "derivation_report.md"
    output_names = {
        "derivation_check": "derivation_check.json",
        "derivation_report": "derivation_report.md",
    }
    if "outputs" in result:
        if result["outputs"] is None:
            result["outputs"] = {}
        if isinstance(result["outputs"], dict):
            result["outputs"].update(output_names)
        elif isinstance(result["outputs"], list):
            result["outputs"] = list(dict.fromkeys(result["outputs"] + list(output_names.values())))
    if isinstance(result.get("uncertainties"), list):
        result["uncertainties"] = list(check["uncertainty"])
    result["change_records"].append(
        {
            "sequence": len(result["change_records"]),
            "stage": "derivation_check",
            "change": "wrote exact/sample adjudication and readable report",
            "verdict_counts": check["verdict_counts"],
            "error": error,
        }
    )
    if isinstance(result.get("changes"), list):
        result["changes"] = list(result["change_records"])


def run(case_path: Path, task_path: Path, derivation_path: Path, work: Path, output: Path) -> int:
    case = load_json(case_path)
    if not isinstance(case, dict) or not isinstance(case.get("case_id"), str):
        raise CheckInputError("invalid case.json or case_id")
    result = ensure_result(case_path, task_path, work, output)
    sources = result.get("sources", [])
    formula_found = any(isinstance(item, dict) and item.get("mathml_detected") for item in sources)
    if not formula_found:
        check = {
            "case_id": case["case_id"],
            "synthetic": case["case_id"].startswith("SYNTHETIC"),
            "overall_status": "insufficient_evidence",
            "verdict_counts": {verdict: 0 for verdict in VERDICTS},
            "variables": [],
            "assumptions": [],
            "steps": [],
            "uncertainty": [
                "No MathML formula source was detected; derivation input was not used to reverse-engineer an answer.",
                "Absent formulas/data remain unknown, never zero.",
            ],
        }
    else:
        data = validate_derivation(load_json(derivation_path), case["case_id"])
        steps = check_steps(data)
        check = {
            "case_id": case["case_id"],
            "synthetic": bool(data.get("synthetic", False)) or case["case_id"].startswith("SYNTHETIC"),
            "overall_status": overall_for_steps(steps),
            "verdict_counts": verdict_counts(steps),
            "variables": data["variables"],
            "assumptions": data["assumptions"],
            "steps": steps,
            "uncertainty": uncertainties_for(data, steps),
        }
    write_json(output / "derivation_check.json", check)
    with (output / "derivation_report.md").open("w", encoding="utf-8", newline="\n") as handle:
        handle.write(report_markdown(check))
    finalize_result(result, case, check)
    write_json(output / "result.json", result)
    print(
        "derivation_check: case_id=%s overall=%s verdicts=%s"
        % (case["case_id"], check["overall_status"], json.dumps(check["verdict_counts"], sort_keys=True))
    )
    return 0


def main(argv: Optional[Sequence[str]] = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--case", required=True, type=Path, help="input case.json")
    parser.add_argument("--task", required=True, type=Path, help="input task.md")
    parser.add_argument("--derivation", required=True, type=Path, help="Agent-authored derivation.json")
    parser.add_argument("--work", type=Path, default=Path("/app/work"), help="work directory")
    parser.add_argument("--output", type=Path, default=Path("/app/output"), help="final output directory")
    args = parser.parse_args(argv)
    try:
        return run(args.case, args.task, args.derivation, args.work, args.output)
    except Exception as exc:
        # Preserve the early result and make the tool failure visible.  If the
        # output is available, also leave a readable failure report.
        print("DERIVATION_CHECK_FAILED: %s" % exc, file=sys.stderr)
        try:
            case = load_json(args.case)
            result = ensure_result(args.case, args.task, args.work, args.output)
            check = {
                "case_id": case["case_id"],
                "synthetic": str(case["case_id"]).startswith("SYNTHETIC"),
                "overall_status": "partial",
                "verdict_counts": {verdict: 0 for verdict in VERDICTS},
                "variables": [], "assumptions": [], "steps": [],
                "uncertainty": ["Checker error: %s" % exc],
            }
            write_json(args.output / "derivation_check.json", check)
            with (args.output / "derivation_report.md").open(
                "w", encoding="utf-8", newline="\n"
            ) as handle:
                handle.write("# Derivation check report\n\nCHECKER ERROR: %s\n" % exc)
            finalize_result(result, case, check, str(exc))
            write_json(args.output / "result.json", result)
        except Exception as secondary:
            print("RESULT_UPDATE_FAILED: %s" % secondary, file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
