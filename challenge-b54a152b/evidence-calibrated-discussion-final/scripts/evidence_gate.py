#!/usr/bin/env python3
"""Check outline dispositions and claim evidence, then assemble an honest result."""

import argparse
import hashlib
import json
import re
import shutil
import sys
from pathlib import Path

ALLOWED_ACTIONS = {
    "established_finding": {"use_as_finding", "use_as_context", "omit_with_reason"},
    "design_boundary": {"preserve_as_boundary"},
    "negative_result": {"preserve_as_negative_result"},
    "reported_limitation": {"preserve_as_limitation"},
    "unverified_question": {"exclude_unverified", "future_only_if_requested"},
    "future_recommendation": {"future_only_if_requested", "omit_if_out_of_scope"},
    "locked_text": {"preserve_verbatim"},
    "scope_instruction": {"follow_scope"},
}
CLAIM_KINDS = {"observation", "interpretation", "boundary", "negative_result", "future_recommendation"}


def read_json(path):
    return json.loads(Path(path).read_text(encoding="utf-8"))


def atomic_json(path, value):
    temporary = path.with_name(path.name + ".tmp")
    temporary.write_text(json.dumps(value, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    temporary.replace(path)


def record_ids(case):
    identifiers = set()
    for key in ("research_records", "records", "materials"):
        records = case.get(key, [])
        if isinstance(records, dict):
            identifiers.update(str(item) for item in records)
        elif isinstance(records, list):
            for item in records:
                if isinstance(item, dict) and (item.get("id") or item.get("source_id")):
                    identifiers.add(str(item.get("id") or item.get("source_id")))
    return identifiers


def outline_ids(case):
    outline = []
    for key in ("outline", "discussion_outline", "outline_items"):
        if key in case:
            outline = case[key]
            break
    if isinstance(outline, dict):
        outline = outline.get("items", [])
    return [str(item.get("id")) for item in outline if isinstance(item, dict) and item.get("id")]


def mixed_word_count(text):
    english = re.findall(r"[A-Za-z]+(?:[-'][A-Za-z]+)*|\d+(?:\.\d+)?", text)
    chinese = re.findall(r"[\u3400-\u9fff]", text)
    return len(english) + len(chinese)


def main():
    parser = argparse.ArgumentParser(description="Validate an evidence plan and finalize result.json")
    parser.add_argument("--case", required=True)
    parser.add_argument("--plan", required=True)
    parser.add_argument("--discussion", required=True)
    parser.add_argument("--values", required=True, help="JSON object containing values for the actual output_contract")
    parser.add_argument("--output", required=True)
    parser.add_argument("--strict", action="store_true")
    args = parser.parse_args()

    try:
        case = read_json(args.case)
        plan = read_json(args.plan)
        values = read_json(args.values)
        discussion = Path(args.discussion).read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError, json.JSONDecodeError) as error:
        print(f"Input error: {error}", file=sys.stderr)
        return 2

    errors = []
    warnings = []
    if plan.get("case_id") != case.get("case_id"):
        errors.append("Plan case_id does not exactly match the input case_id")
    if not isinstance(values, dict):
        errors.append("Contract values must be a JSON object")
        values = {}

    known_records = record_ids(case)
    expected_outline = outline_ids(case)
    dispositions = plan.get("outline_dispositions", [])
    if not isinstance(dispositions, list):
        errors.append("outline_dispositions must be an array")
        dispositions = []
    seen = []
    for index, item in enumerate(dispositions):
        if not isinstance(item, dict):
            errors.append(f"Disposition {index} is not an object")
            continue
        outline_id = str(item.get("outline_id", ""))
        status = item.get("source_status")
        action = item.get("action")
        seen.append(outline_id)
        if status not in ALLOWED_ACTIONS:
            errors.append(f"{outline_id or index}: unknown source_status {status!r}")
        elif action not in ALLOWED_ACTIONS[status]:
            errors.append(f"{outline_id or index}: {status} cannot use action {action!r}")
        if action in {"omit_with_reason", "omit_if_out_of_scope", "exclude_unverified", "future_only_if_requested"} and not item.get("reason"):
            errors.append(f"{outline_id or index}: action {action} needs a material-based reason")
    for outline_id in expected_outline:
        if seen.count(outline_id) != 1:
            errors.append(f"Outline item {outline_id} must have exactly one disposition")
    for unknown in sorted(set(seen) - set(expected_outline)):
        errors.append(f"Disposition references unknown outline item {unknown}")

    claims = plan.get("claims", [])
    if not isinstance(claims, list) or not claims:
        errors.append("At least one planned claim is required")
        claims = []
    for index, claim in enumerate(claims):
        if not isinstance(claim, dict):
            errors.append(f"Claim {index} is not an object")
            continue
        claim_id = claim.get("claim_id", f"claim[{index}]")
        kind = claim.get("kind")
        if kind not in CLAIM_KINDS:
            errors.append(f"{claim_id}: unknown claim kind {kind!r}")
        evidence = claim.get("evidence_ids", [])
        if kind != "future_recommendation" and not evidence:
            errors.append(f"{claim_id}: non-future claim has no evidence_ids")
        unknown = sorted(set(evidence) - known_records)
        if unknown:
            errors.append(f"{claim_id}: unknown evidence ids {unknown}")
        if kind == "future_recommendation" and not claim.get("requested_by_scope"):
            errors.append(f"{claim_id}: future recommendation was not requested by the case scope")
        if not str(claim.get("text", "")).strip():
            errors.append(f"{claim_id}: empty claim text")

    if "⟦" in discussion or "【待确认】" in discussion:
        errors.append("The clean discussion still contains internal planning or pending markers")
    if not discussion.strip():
        errors.append("The discussion is empty")
    count = mixed_word_count(discussion)
    requirements = case.get("requirements", {})
    minimum = requirements.get("min_words")
    maximum = requirements.get("max_words")
    if isinstance(requirements.get("word_range"), list) and len(requirements["word_range"]) == 2:
        minimum, maximum = requirements["word_range"]
    if isinstance(minimum, (int, float)) and count < minimum:
        errors.append(f"Mixed word/character count {count} is below the requested minimum {minimum}")
    if isinstance(maximum, (int, float)) and count > maximum:
        errors.append(f"Mixed word/character count {count} exceeds the requested maximum {maximum}")

    contract = case.get("output_contract", {})
    if not isinstance(contract, dict):
        errors.append("output_contract is not an object")
        contract = {}
    result = {}
    for field in contract:
        value = values.get(field)
        if field == "case_id":
            value = case.get("case_id")
        if value is None or value == "":
            errors.append(f"Contract field {field!r} has no supplied value")
        result[field] = value
    result["case_id"] = case.get("case_id")
    result["status"] = "complete" if not errors else "partial"
    result["uncertainty"] = plan.get("unresolved", [])
    result["verification"] = {
        "outline_items_expected": len(expected_outline),
        "outline_items_disposed": len(dispositions),
        "claims": len(claims),
        "mixed_word_character_count": count,
        "structural_checks_only": True,
        "errors": errors,
        "warnings": warnings,
    }
    result["reproducibility"] = {
        "discussion_sha256": hashlib.sha256(discussion.encode("utf-8")).hexdigest(),
        "plan_sha256": hashlib.sha256(Path(args.plan).read_bytes()).hexdigest(),
        "script": "evidence_gate.py",
    }

    output = Path(args.output)
    output.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(args.discussion, output / "discussion.md")
    atomic_json(output / "evidence_gate_report.json", result["verification"])
    atomic_json(output / "result.json", result)
    print(json.dumps({"status": result["status"], "errors": errors,
                      "mixed_word_character_count": count}, ensure_ascii=False))
    if args.strict and errors:
        return 3
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
