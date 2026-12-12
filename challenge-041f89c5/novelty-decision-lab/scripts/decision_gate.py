#!/usr/bin/env python3
"""Stress-test novelty claims and feasibility gates using bounded JSON input.

The program does not infer scientific similarity or global priority. Relations
and evidence locators are supplied by the reading Agent; deterministic rules
expose misclassification, unresolved differences, and critical constraints.
"""
import argparse
import json
import sys
from pathlib import Path

DIMENSIONS = ("method", "data", "context", "evaluation", "conclusion")
RELATIONS = {"same", "different", "unknown"}
CLAIM_TYPES = {"method", "data", "context", "evaluation", "conclusion", "combination"}
AVAILABILITY = {"supported", "assumed", "unknown", "violated"}
QUESTION_KEYS = ("object", "intervention", "comparator", "outcome", "falsification_test")
TERMINAL = {"success", "partial", "failed"}


def load_object(path):
    try:
        obj = json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, UnicodeError, json.JSONDecodeError) as exc:
        raise ValueError(f"unable to load {path}: {exc}") from exc
    if not isinstance(obj, dict):
        raise ValueError(f"expected a JSON object: {path}")
    return obj


def dump(path, obj):
    target = Path(path)
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(json.dumps(obj, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def present(value):
    return isinstance(value, (str, int, float)) and bool(str(value).strip())


def substantive_list(value):
    return isinstance(value, list) and any(
        present(item) or (isinstance(item, dict) and bool(item)) for item in value)


def compare_claim(claim):
    central = claim.get("claimed_type")
    comparisons = []
    for work in claim.get("nearest_works", []):
        dims = work.get("dimensions", {})
        relations = {d: dims.get(d) for d in DIMENSIONS}
        changed = [d for d in DIMENSIONS if relations[d] == "different"]
        unknown = [d for d in DIMENSIONS if relations[d] == "unknown"]
        central_relation = relations.get(central) if central in DIMENSIONS else None
        if central in DIMENSIONS and central_relation == "unknown":
            label = "unresolved_claimed_dimension"
        elif all(relations[d] == "same" for d in DIMENSIONS):
            label = "covered_in_scope"
        elif central == "method" and central_relation == "same" and changed == ["context"]:
            label = "context_transfer_not_method"
        elif central in DIMENSIONS and central_relation == "same":
            label = "claimed_dimension_already_present"
        elif central in DIMENSIONS and central_relation == "different":
            label = "residual_difference_in_scope"
        elif not changed and unknown:
            label = "unresolved_no_verified_difference"
        elif changed:
            label = "residual_difference_in_scope"
        else:
            label = "unresolved_no_verified_difference"
        comparisons.append({
            "work_id": work.get("work_id"),
            "evidence_refs": work.get("evidence_refs", []),
            "dimensions": relations,
            "different_dimensions": changed,
            "unknown_dimensions": unknown,
            "pairwise_judgment": label,
            "scope": "relative to this named work only"
        })
    labels = {row["pairwise_judgment"] for row in comparisons}
    challenging = {"covered_in_scope", "context_transfer_not_method", "claimed_dimension_already_present"}
    if labels & challenging:
        overall = "covered_or_misclassified_in_scope"
    elif any(row["pairwise_judgment"].startswith("unresolved") for row in comparisons):
        overall = "unresolved"
    elif comparisons:
        overall = "residual_difference_in_scope"
    else:
        overall = "unresolved"
    return comparisons, overall


def assess(model):
    errors, cautions, audit_limits = [], [], []
    def caution(message, limiting=True):
        cautions.append(message)
        if limiting:
            audit_limits.append(message)

    if not present(model.get("case_id")):
        errors.append("case_id is required")
    question = model.get("question")
    if not isinstance(question, dict):
        errors.append("question must be an object")
        question = {}
    missing_question = [key for key in QUESTION_KEYS if not present(question.get(key))]
    if missing_question:
        caution("incomplete falsifiable question: " + ", ".join(missing_question))

    scope = model.get("search_scope", {})
    if not isinstance(scope, dict) or not scope.get("sources_searched") or not scope.get("queries"):
        caution("search_scope must record actual sources_searched and queries")
    if not isinstance(scope, dict) or not scope.get("limits"):
        caution("search coverage limits are not stated")

    raw_claims = model.get("novelty_claims")
    raw_constraints = model.get("constraints")
    if not isinstance(raw_claims, list):
        errors.append("novelty_claims must be an array")
        raw_claims = []
    if not isinstance(raw_constraints, list):
        errors.append("constraints must be an array")
        raw_constraints = []
    if not raw_claims:
        caution("no novelty claims supplied")

    claim_ids, claim_rows = set(), []
    for pos, claim in enumerate(raw_claims):
        if not isinstance(claim, dict):
            errors.append(f"novelty_claims[{pos}] must be an object")
            continue
        cid = claim.get("claim_id")
        if not present(cid):
            errors.append(f"novelty_claims[{pos}] lacks claim_id")
            cid = f"claim[{pos}]"
        if cid in claim_ids:
            errors.append(f"duplicate claim_id: {cid}")
        claim_ids.add(cid)
        claimed_type = claim.get("claimed_type")
        if claimed_type not in CLAIM_TYPES:
            errors.append(f"{cid}: invalid claimed_type {claimed_type!r}")
        if not present(claim.get("text")):
            errors.append(f"{cid}: claim text is required")
        for key in ("discriminating_test", "falsification_condition"):
            if not present(claim.get(key)):
                caution(f"{cid}: missing {key}")
        works = claim.get("nearest_works")
        if not isinstance(works, list):
            errors.append(f"{cid}: nearest_works must be an array")
            works = []
        elif not works:
            caution(f"{cid}: no nearest work identified; novelty remains bounded and unresolved")
        for wpos, work in enumerate(works):
            if not isinstance(work, dict):
                errors.append(f"{cid}: nearest_works[{wpos}] must be an object")
                continue
            if not present(work.get("work_id")):
                errors.append(f"{cid}: nearest work lacks work_id")
            refs = work.get("evidence_refs")
            if not isinstance(refs, list) or not refs or not all(present(ref) for ref in refs):
                errors.append(f"{cid}/{work.get('work_id')}: evidence_refs required")
            dims = work.get("dimensions")
            if not isinstance(dims, dict):
                errors.append(f"{cid}/{work.get('work_id')}: dimensions object required")
                work["dimensions"] = {}
                dims = work["dimensions"]
            for dim in DIMENSIONS:
                if dims.get(dim) not in RELATIONS:
                    errors.append(f"{cid}/{work.get('work_id')}: {dim} must be same/different/unknown")
        claim["nearest_works"] = [work for work in works if isinstance(work, dict)]
        comparisons, overall = compare_claim(claim)
        if overall == "unresolved":
            caution(f"{cid}: novelty remains unresolved")
        elif overall == "covered_or_misclassified_in_scope":
            caution(f"{cid}: claim is covered or misclassified and must be revised",
                    limiting=False)
        claim_rows.append({
            "claim_id": cid, "text": claim.get("text"), "claimed_type": claimed_type,
            "discriminating_test": claim.get("discriminating_test"),
            "falsification_condition": claim.get("falsification_condition"),
            "nearest_work_comparisons": comparisons, "overall_judgment": overall,
            "global_priority": "not assessed"
        })

    constraint_rows = []
    constraint_ids = set()
    for pos, item in enumerate(raw_constraints):
        if not isinstance(item, dict):
            errors.append(f"constraints[{pos}] must be an object")
            continue
        fid = item.get("constraint_id")
        if not present(fid):
            errors.append(f"constraints[{pos}] lacks a nonempty string constraint_id")
            fid = f"constraint[{pos}]"
        if fid in constraint_ids:
            errors.append(f"duplicate constraint_id: {fid}")
        constraint_ids.add(fid)
        availability = item.get("availability")
        if availability not in AVAILABILITY:
            errors.append(f"{fid}: invalid availability {availability!r}")
        refs = item.get("evidence_refs", [])
        if availability == "supported" and (not isinstance(refs, list) or not refs or
                                           not all(present(ref) for ref in refs)):
            errors.append(f"{fid}: supported availability needs substantive evidence_refs")
        if availability in {"assumed", "unknown", "violated"}:
            caution(f"{fid}: {availability} constraint",
                    limiting=availability != "violated")
        if availability in {"assumed", "unknown"}:
            for key in ("validation_test", "stop_condition"):
                if not present(item.get(key)):
                    errors.append(f"{fid}: {availability} needs {key}")
        for key in ("category", "requirement"):
            if not present(item.get(key)):
                errors.append(f"{fid}: missing {key}")
        if not isinstance(item.get("critical"), bool):
            errors.append(f"{fid}: critical must be boolean")
        constraint_rows.append({
            "constraint_id": fid, "category": item.get("category"),
            "requirement": item.get("requirement"), "critical": item.get("critical"),
            "availability": availability, "evidence_refs": refs,
            "validation_test": item.get("validation_test"),
            "stop_condition": item.get("stop_condition"),
            "fallback": item.get("fallback")
        })

    conflicts = model.get("conflicts", [])
    if not isinstance(conflicts, list):
        errors.append("conflicts must be an array")
        conflicts = []
    for pos, conflict in enumerate(conflicts):
        refs = conflict.get("evidence_refs") if isinstance(conflict, dict) else None
        if not isinstance(refs, list) or len(refs) < 2 or not all(present(ref) for ref in refs):
            errors.append(f"conflicts[{pos}] needs at least two substantive competing evidence_refs")
        elif not present(conflict.get("resolution")):
            caution(f"unresolved conflict: {conflict.get('conflict_id', pos)}")

    critical = [row for row in constraint_rows if row["critical"] is True]
    if any(row["availability"] == "violated" for row in critical):
        gate = "no_go_as_designed"
    elif missing_question:
        gate = "revise_question"
    elif claim_rows and all(row["overall_judgment"] == "covered_or_misclassified_in_scope"
                            for row in claim_rows):
        gate = "revise_novelty_claims"
    elif not claim_rows:
        gate = "insufficient_basis"
    elif any(row["overall_judgment"] == "unresolved" for row in claim_rows):
        gate = "novelty_unresolved"
    elif any(row["availability"] in {"assumed", "unknown"} for row in critical):
        gate = "conditional_go"
    elif not critical:
        gate = "insufficient_basis"
        caution("no critical feasibility constraints were declared")
    else:
        gate = "go_within_stated_scope"

    tests = [{"constraint_id": row["constraint_id"],
              "validation_test": row["validation_test"],
              "stop_condition": row["stop_condition"]}
             for row in critical if row["availability"] in {"assumed", "unknown"}]
    return {
        "case_id": model.get("case_id"),
        "example_kind": model.get("example_kind", "not specified"),
        "status": "failed" if errors else ("partial" if audit_limits else "success"),
        "scope_note": "Judgments are bounded by the supplied nearest works and constraints; global novelty and experimental success are not established.",
        "question": {"model": question, "missing_fields": missing_question},
        "search_scope": scope,
        "novelty_assessments": claim_rows,
        "feasibility_constraints": constraint_rows,
        "conflicts": conflicts,
        "decision_gate": gate,
        "priority_validation_tests": tests,
        "errors": errors, "cautions": cautions,
        "uncertainties": audit_limits
    }


def render(report):
    out = ["# Novelty and feasibility stress test", "",
           f"Status: **{report['status']}**", f"Decision gate: **{report['decision_gate']}**", "",
           report["scope_note"], "", "## Question", ""]
    missing = report["question"]["missing_fields"]
    out.append("- Missing falsifiable-question fields: " + (", ".join(missing) if missing else "none"))
    out += ["", "## Nearest-work novelty comparisons", ""]
    for claim in report["novelty_assessments"]:
        out.append(f"### {claim['claim_id']}: {claim['overall_judgment']}")
        out.append("")
        out.append(f"Claimed type: `{claim['claimed_type']}`; global priority: {claim['global_priority']}")
        out.append("")
        out.append("| Work | Pairwise judgment | Different | Unknown | Evidence |")
        out.append("|---|---|---|---|---|")
        for row in claim["nearest_work_comparisons"]:
            out.append("| {work} | {decision} | {different} | {unknown} | {refs} |".format(
                work=row["work_id"], decision=row["pairwise_judgment"],
                different=", ".join(row["different_dimensions"]) or "none",
                unknown=", ".join(row["unknown_dimensions"]) or "none",
                refs="; ".join(str(x) for x in row["evidence_refs"])))
        out.append("")
    out += ["## Feasibility gates", "",
            "| Constraint | Critical | Availability | Validation | Stop condition |",
            "|---|---|---|---|---|"]
    for row in report["feasibility_constraints"]:
        out.append("| {id} | {critical} | {availability} | {test} | {stop} |".format(
            id=row["constraint_id"], critical=row["critical"], availability=row["availability"],
            test=row["validation_test"] or "—", stop=row["stop_condition"] or "—"))
    for key, title in (("errors", "Errors"), ("cautions", "Cautions and limits")):
        out += ["", f"## {title}", ""]
        out.extend(f"- {item}" for item in report[key]) if report[key] else out.append("- None")
    out += ["", "A go decision is conditional on the stated evidence scope and is not a prediction of success.", ""]
    return "\n".join(out)


def command_assess(args):
    try:
        report = assess(load_object(args.model))
    except ValueError as exc:
        report = {"status": "failed", "decision_gate": "not_evaluated",
                  "errors": [str(exc)], "cautions": []}
    destination = Path(args.out)
    destination.mkdir(parents=True, exist_ok=True)
    dump(destination / "assessment.json", report)
    if "question" in report:
        (destination / "assessment.md").write_text(render(report), encoding="utf-8")
    print(json.dumps({"status": report["status"], "gate": report["decision_gate"],
                      "errors": len(report["errors"]), "cautions": len(report["cautions"])}, ensure_ascii=False))
    return 1 if report["status"] == "failed" else 0


def fields_from_contract(contract):
    if isinstance(contract, list):
        names = []
        for entry in contract:
            if isinstance(entry, str):
                names.append(entry)
            elif isinstance(entry, dict):
                names.extend(entry[key] for key in ("name", "field", "key")
                             if isinstance(entry.get(key), str))
        return list(dict.fromkeys(names))
    if not isinstance(contract, dict):
        return []
    for key in ("properties", "fields"):
        if key in contract:
            return fields_from_contract(contract[key])
    if isinstance(contract.get("required"), list):
        explicit = [x for x in contract["required"] if isinstance(x, str)]
        others = [key for key, value in contract.items()
                  if isinstance(value, dict) and key not in {"type", "description"}]
        return list(dict.fromkeys(explicit + others))
    reserved = {"title", "description", "type", "required", "$schema", "additionalProperties"}
    return [key for key in contract if key not in reserved]


def command_verify(args):
    problems = []
    try:
        case = load_object(args.case)
        result = load_object(args.result)
    except ValueError as exc:
        print(json.dumps({"ok": False, "problems": [str(exc)]}, ensure_ascii=False))
        return 1
    expected = list(dict.fromkeys(["case_id"] + fields_from_contract(case.get("output_contract")) +
                                  ["status", "sources", "uncertainty", "change_records"]))
    problems.extend(f"missing output field: {key}" for key in expected if key not in result)
    if result.get("case_id") != case.get("case_id"):
        problems.append("case_id mismatch")
    state = result.get("status")
    if state not in TERMINAL:
        problems.append("status is not a terminal success/partial/failed state")
    if state == "success":
        problems.extend(f"success field is null: {key}" for key in expected if result.get(key) is None)
        for key in expected:
            if key == "uncertainty" or key not in result:
                continue
            value = result[key]
            if (isinstance(value, str) and not value.strip()) or (isinstance(value, (list, dict)) and not value):
                problems.append(f"success field is empty: {key}")
    if state in {"partial", "failed"} and not substantive_list(result.get("uncertainty")):
        problems.append("partial/failed result does not contain substantive uncertainty entries")
    for key in ("sources", "uncertainty", "change_records"):
        if key in result and not isinstance(result[key], list):
            problems.append(f"{key} must be an array")
    if not substantive_list(result.get("change_records")):
        problems.append("change_records must contain substantive entries")
    report = {"ok": not problems, "expected_fields": expected, "problems": problems}
    if args.report:
        dump(args.report, report)
    print(json.dumps(report, ensure_ascii=False))
    return 0 if not problems else 1


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="action", required=True)
    run = commands.add_parser("assess")
    run.add_argument("--model", required=True)
    run.add_argument("--out", required=True)
    run.set_defaults(handler=command_assess)
    verify = commands.add_parser("verify-result")
    verify.add_argument("--case", required=True)
    verify.add_argument("--result", required=True)
    verify.add_argument("--report")
    verify.set_defaults(handler=command_verify)
    args = parser.parse_args()
    return args.handler(args)


if __name__ == "__main__":
    sys.exit(main())
