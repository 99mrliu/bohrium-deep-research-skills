#!/usr/bin/env python3
"""Lightweight source-state, locked-text, scope, and output-contract checks."""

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


def record_ids(case, plan):
    identifiers = set()
    for key in ("research_records", "records", "materials"):
        records = case.get(key, [])
        if isinstance(records, dict):
            identifiers.update(str(item) for item in records)
        elif isinstance(records, list):
            for item in records:
                if isinstance(item, dict) and (item.get("id") or item.get("source_id")):
                    identifiers.add(str(item.get("id") or item.get("source_id")))
    registry = plan.get("record_registry", [])
    if isinstance(registry, dict):
        identifiers.update(str(item) for item in registry)
    elif isinstance(registry, list):
        for item in registry:
            if isinstance(item, dict) and (item.get("id") or item.get("source_id")):
                identifiers.add(str(item.get("id") or item.get("source_id")))
            elif isinstance(item, str):
                identifiers.add(item)
    return identifiers


def outline_items(case):
    outline = []
    for key in ("outline", "discussion_outline", "outline_items"):
        if key in case:
            outline = case[key]
            break
    if isinstance(outline, dict):
        outline = outline.get("items", [])
    if not isinstance(outline, list):
        return []
    result = []
    for index, item in enumerate(outline, 1):
        if isinstance(item, dict):
            identifier = str(item.get("id") or item.get("outline_id") or f"O{index}")
            result.append((identifier, item))
        elif isinstance(item, str):
            result.append((f"O{index}", {"text": item}))
    return result


def mixed_word_count(text):
    return len(re.findall(r"[A-Za-z]+(?:[-'][A-Za-z]+)*|\d+(?:\.\d+)?|[\u3400-\u9fff]", text))


def main():
    parser = argparse.ArgumentParser(description="Validate a lightweight evidence plan and finalize result.json")
    parser.add_argument("--case", required=True)
    parser.add_argument("--plan", required=True)
    parser.add_argument("--discussion", required=True)
    parser.add_argument("--values", required=True)
    parser.add_argument("--output", required=True)
    parser.add_argument("--strict", action="store_true")
    args = parser.parse_args()
    case_path = Path(args.case).resolve()
    try:
        case = read_json(case_path)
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
    if plan.get("unresolved"):
        errors.append("Plan has unresolved items; final status must remain partial")
    if not isinstance(values, dict):
        errors.append("Contract values must be a JSON object")
        values = {}

    known_records = record_ids(case, plan)
    actual_outline = outline_items(case)
    outline_text = {identifier: item.get("text", "") for identifier, item in actual_outline}
    expected_outline = [identifier for identifier, _ in actual_outline]
    dispositions = plan.get("outline_dispositions", [])
    if not isinstance(dispositions, list) or not dispositions:
        errors.append("outline_dispositions must be a non-empty array")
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
        if action == "preserve_verbatim":
            locked = item.get("text") or outline_text.get(outline_id, "")
            if not locked:
                errors.append(f"{outline_id}: locked text is unavailable")
            elif str(locked) not in discussion:
                errors.append(f"{outline_id}: locked text is not preserved verbatim")
    if len(seen) != len(set(seen)):
        errors.append("Duplicate outline disposition IDs found")
    if expected_outline:
        for outline_id in expected_outline:
            if seen.count(outline_id) != 1:
                errors.append(f"Outline item {outline_id} must have exactly one disposition")
        for unknown in sorted(set(seen) - set(expected_outline)):
            errors.append(f"Disposition references unknown outline item {unknown}")
        outline_mode = "input_ids"
    else:
        expected_outline = list(seen)
        outline_mode = "plan_registry_fallback"
        warnings.append("No supported input outline list; plan IDs require manual source review")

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
        if not isinstance(evidence, list):
            errors.append(f"{claim_id}: evidence_ids must be an array")
            evidence = []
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
    requirements = case.get("requirements") or case.get("style_and_scope") or case.get("delivery_requirements") or {}
    minimum = requirements.get("min_words")
    maximum = requirements.get("max_words")
    for key in ("word_range", "character_range"):
        if isinstance(requirements.get(key), list) and len(requirements[key]) == 2:
            minimum, maximum = requirements[key]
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
        value = case.get("case_id") if field == "case_id" else values.get(field)
        if value is None or value == "":
            errors.append(f"Contract field {field!r} has no supplied value")
        result[field] = value
    result["case_id"] = case.get("case_id")
    result["status"] = "complete" if not errors else "partial"
    result["uncertainty"] = plan.get("unresolved", [])
    result["verification"] = {
        "outline_items_expected": len(expected_outline),
        "outline_items_disposed": len(dispositions),
        "outline_id_mode": outline_mode,
        "claims": len(claims),
        "locked_text_items": sum(item.get("action") == "preserve_verbatim" for item in dispositions if isinstance(item, dict)),
        "mixed_word_character_count": count,
        "structural_checks_only": True,
        "errors": errors,
        "warnings": warnings,
    }
    result["reproducibility"] = {
        "case_sha256": hashlib.sha256(case_path.read_bytes()).hexdigest(),
        "discussion_sha256": hashlib.sha256(discussion.encode("utf-8")).hexdigest(),
        "plan_sha256": hashlib.sha256(Path(args.plan).read_bytes()).hexdigest(),
        "script": "evidence_gate.py v3-lite",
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
