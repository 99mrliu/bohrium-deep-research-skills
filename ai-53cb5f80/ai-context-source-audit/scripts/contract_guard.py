#!/usr/bin/env python3
"""Scaffold and validate the context-audit output contract.

No rule in this file assigns a semantic verdict. Semantic judgments must come
from the agent (or, in the synthetic example, from the explicit decisions file).
"""

import argparse
import hashlib
import json
import sys
from collections import Counter, deque
from pathlib import Path

BASE_FIELDS = ("case_id", "result", "evidence", "status", "uncertainties")
JUDGMENT_FIELDS = (
    "candidate_id", "observed_feature", "verdict", "contextual_function",
    "evidence", "handling_direction",
)
VERDICTS = ("应修改", "应保留")
CANDIDATE_KEYS = ("candidates", "anchors", "candidate_list", "flagged_candidates")
ID_KEYS = ("candidate_id", "anchor_id", "id")
TEXT_KEYS = (
    "original_text", "source_text", "candidate_text", "anchor_text",
    "highlighted_text", "quote", "excerpt", "text", "content", "original",
)


def sha256_file(path):
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for block in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def load_json(path):
    with path.open("r", encoding="utf-8") as handle:
        value = json.load(handle)
    if not isinstance(value, dict):
        raise ValueError("%s: JSON root must be an object" % path)
    return value


def write_json(path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8") as handle:
        json.dump(value, handle, ensure_ascii=False, indent=2)
        handle.write("\n")


def walk(root):
    queue = deque([(root, "$")])
    while queue:
        node, path = queue.popleft()
        yield node, path
        if isinstance(node, dict):
            for key, value in node.items():
                if isinstance(value, (dict, list)):
                    queue.append((value, path + "." + str(key)))
        elif isinstance(node, list):
            for index, value in enumerate(node):
                if isinstance(value, (dict, list)):
                    queue.append((value, "%s[%d]" % (path, index)))


def find_case_id(case):
    for node, _ in walk(case):
        if isinstance(node, dict) and "case_id" in node:
            value = node["case_id"]
            if isinstance(value, (str, int)) and str(value):
                return str(value)
    return None


def find_candidate_list(case):
    empty_seen = None
    for node, path in walk(case):
        if not isinstance(node, dict):
            continue
        for key in CANDIDATE_KEYS:
            value = node.get(key)
            if isinstance(value, list):
                if any(isinstance(x, dict) and any(k in x for k in ID_KEYS) for x in value):
                    return value, path + "." + key
                if empty_seen is None:
                    empty_seen = (value, path + "." + key)
    return empty_seen if empty_seen is not None else (None, None)


def extract_candidates(case):
    items, path = find_candidate_list(case)
    candidates, warnings = [], []
    if items is None:
        return candidates, path, ["no identified candidates/anchors list was found"]
    for index, item in enumerate(items):
        if not isinstance(item, dict):
            warnings.append("ignored non-object candidate at %s[%d]" % (path, index))
            continue
        candidate_id = next((item[k] for k in ID_KEYS if k in item), None)
        if candidate_id is None or isinstance(candidate_id, (dict, list)) or not str(candidate_id):
            warnings.append("ignored candidate without usable id at %s[%d]" % (path, index))
            continue
        text = next((item[k] for k in TEXT_KEYS if isinstance(item.get(k), str)), None)
        candidates.append({
            "candidate_id": str(candidate_id),
            "original_text": text,
            "source_path": "%s[%d]" % (path, index),
        })
    return candidates, path, warnings


def find_output_contract(case):
    for node, path in walk(case):
        if isinstance(node, dict) and isinstance(node.get("output_contract"), dict):
            return node["output_contract"], path + ".output_contract"
    return {}, None


def extract_required_fields(contract):
    raw = contract.get("required_fields", [])
    warnings = []
    if raw is None:
        raw = []
    if isinstance(raw, str):
        raw = [raw]
    if not isinstance(raw, list):
        return list(BASE_FIELDS), ["output_contract.required_fields is not a list; base fields retained"]
    fields = []
    for index, item in enumerate(raw):
        if isinstance(item, str):
            field = item
        elif isinstance(item, dict):
            field = next((item[k] for k in ("path", "field", "name") if isinstance(item.get(k), str)), None)
        else:
            field = None
        if not field:
            warnings.append("ignored invalid required_fields entry at index %d" % index)
            continue
        if field.startswith("$."):
            field = field[2:]
        if field.startswith(".") or field.endswith(".") or ".." in field or "[" in field:
            warnings.append("unsupported required field path ignored: %s" % field)
            continue
        if field not in fields:
            fields.append(field)
    for field in BASE_FIELDS:
        if field not in fields:
            fields.append(field)
    return list(BASE_FIELDS) + [f for f in fields if f not in BASE_FIELDS], warnings


def get_path(root, path):
    node = root
    for part in path.split("."):
        if not isinstance(node, dict) or part not in node:
            return False, None
        node = node[part]
    return True, node


def set_path(root, path, value):
    parts = path.split(".")
    node = root
    for part in parts[:-1]:
        if part not in node:
            node[part] = {}
        if not isinstance(node[part], dict):
            raise ValueError("required field path collides with a scalar: %s" % path)
        node = node[part]
    node[parts[-1]] = value


def nonempty_text(value):
    return isinstance(value, str) and bool(value.strip())


def make_scaffold(case, case_path):
    candidates, candidate_path, warnings = extract_candidates(case)
    contract, contract_path = find_output_contract(case)
    required, contract_warnings = extract_required_fields(contract)
    warnings.extend(contract_warnings)
    judgments = []
    for candidate in candidates:
        judgments.append({
            "candidate_id": candidate["candidate_id"],
            "observed_feature": "",
            "verdict": None,
            "contextual_function": "",
            "evidence": {
                "candidate": {
                    "quote": candidate["original_text"] or "",
                    "location": "",
                },
                "context": [],
            },
            "handling_direction": "",
        })
    result = {
        "case_id": find_case_id(case),
        "result": {"judgments": judgments},
        "evidence": {
            "case_json_path": str(case_path),
            "case_sha256": sha256_file(case_path),
            "candidate_list_path": candidate_path,
            "output_contract_path": contract_path,
            "note": "诚实 partial 脚手架：未读取 DOCX，未作任何语义裁决。",
        },
        "status": "部分完成：仅生成候选脚手架；待 DOCX 抽取、全上下文阅读、Agent 二元裁决和 validate。",
        "uncertainties": [
            "所有 verdict 均为 null；这不是可提交的最终答案，禁止把 null 猜成任一标签。",
        ] + warnings,
    }
    for field in required:
        if field in BASE_FIELDS or get_path(result, field)[0]:
            continue
        found, value = get_path(case, field)
        try:
            set_path(result, field, value if found else None)
        except ValueError as exc:
            result["uncertainties"].append(str(exc))
    if len(required) > len(BASE_FIELDS):
        result["evidence"]["additional_required_fields"] = [
            f for f in required if f not in BASE_FIELDS
        ]
        result["uncertainties"].append(
            "output_contract 的额外字段已保留；源案例没有对应值的字段为 null，须由 Agent 如实填写。"
        )
    return result, candidates, required


def add_error(errors, code, message, path=None, candidate_id=None):
    item = {"code": code, "message": message}
    if path:
        item["path"] = path
    if candidate_id is not None:
        item["candidate_id"] = candidate_id
    errors.append(item)


def validate_evidence_shape(evidence, path, candidate_id, errors):
    if not isinstance(evidence, dict):
        add_error(errors, "EVIDENCE_TYPE", "evidence must be an object", path, candidate_id)
        return
    candidate = evidence.get("candidate")
    if not isinstance(candidate, dict):
        add_error(errors, "CANDIDATE_EVIDENCE", "evidence.candidate must be an object", path + ".candidate", candidate_id)
    else:
        for key in ("quote", "location"):
            if not nonempty_text(candidate.get(key)):
                add_error(errors, "CANDIDATE_EVIDENCE_FIELD", "candidate evidence needs nonempty %s" % key,
                          path + ".candidate." + key, candidate_id)
    context = evidence.get("context")
    if not isinstance(context, list) or not context:
        add_error(errors, "CONTEXT_EVIDENCE", "evidence.context must be a nonempty array", path + ".context", candidate_id)
        return
    for index, item in enumerate(context):
        item_path = "%s.context[%d]" % (path, index)
        if not isinstance(item, dict):
            add_error(errors, "CONTEXT_EVIDENCE_TYPE", "context evidence must be an object", item_path, candidate_id)
            continue
        for key in ("quote", "location"):
            if not nonempty_text(item.get(key)):
                add_error(errors, "CONTEXT_EVIDENCE_FIELD", "context evidence needs nonempty %s" % key,
                          item_path + "." + key, candidate_id)


def resolve_paragraph(location, by_id, by_location):
    if location in by_id:
        return by_id[location]
    return by_location.get(location)


def validate_against_anchor_map(result, anchor_map, errors, warnings):
    if anchor_map.get("status") not in ("complete", "partial"):
        add_error(errors, "ANCHOR_MAP_STATUS", "anchor map is not a usable complete/partial extraction")
    paragraphs = anchor_map.get("paragraphs", [])
    if not isinstance(paragraphs, list):
        paragraphs = []
    by_id = {
        p.get("paragraph_id"): p for p in paragraphs
        if isinstance(p, dict) and isinstance(p.get("paragraph_id"), str)
    }
    by_location = {
        p.get("location"): p for p in paragraphs
        if isinstance(p, dict) and isinstance(p.get("location"), str)
    }
    bindings = {}
    raw_bindings = anchor_map.get("candidates", [])
    if not isinstance(raw_bindings, list):
        raw_bindings = []
    for binding in raw_bindings:
        if not isinstance(binding, dict) or not isinstance(binding.get("candidate_id"), str):
            continue
        candidate_id = binding["candidate_id"]
        if candidate_id in bindings:
            warnings.append("anchor map has duplicate binding for %s; first binding used" % candidate_id)
            continue
        bindings[candidate_id] = binding
    main_result = result.get("result", {})
    raw_judgments = main_result.get("judgments", []) if isinstance(main_result, dict) else []
    if not isinstance(raw_judgments, list):
        raw_judgments = []
    for index, judgment in enumerate(raw_judgments):
        if not isinstance(judgment, dict):
            continue
        candidate_id = judgment.get("candidate_id")
        evidence = judgment.get("evidence")
        if not isinstance(evidence, dict) or not isinstance(candidate_id, str):
            continue
        binding = bindings.get(candidate_id)
        path = "result.judgments[%d].evidence" % index
        if binding is None:
            add_error(errors, "ANCHOR_BINDING_MISSING", "candidate has no anchor-map binding", path, candidate_id)
            continue
        if binding.get("match_status") != "matched" or not isinstance(binding.get("match"), dict):
            add_error(errors, "ANCHOR_BINDING_UNRESOLVED", "candidate is not uniquely matched in the DOCX", path, candidate_id)
            continue
        bound = binding["match"].get("paragraph", {})
        candidate_evidence = evidence.get("candidate", {})
        if not isinstance(candidate_evidence, dict):
            continue
        location = candidate_evidence.get("location")
        quote = candidate_evidence.get("quote")
        if location not in (bound.get("paragraph_id"), bound.get("location")):
            add_error(errors, "CANDIDATE_LOCATION_MISMATCH", "candidate evidence location differs from its unique binding",
                      path + ".candidate.location", candidate_id)
        if not isinstance(quote, str) or quote not in bound.get("text", ""):
            add_error(errors, "CANDIDATE_QUOTE_MISMATCH", "candidate quote is not verbatim text at the bound paragraph",
                      path + ".candidate.quote", candidate_id)
        original = binding.get("original_text")
        if nonempty_text(original) and quote != original:
            add_error(errors, "CANDIDATE_QUOTE_NOT_ANCHOR", "candidate quote must equal original candidate text",
                      path + ".candidate.quote", candidate_id)
        context = evidence.get("context", [])
        if not isinstance(context, list):
            continue
        for context_index, item in enumerate(context):
            if not isinstance(item, dict):
                continue
            if not nonempty_text(item.get("location")):
                continue
            paragraph = resolve_paragraph(item["location"], by_id, by_location)
            context_path = "%s.context[%d]" % (path, context_index)
            if paragraph is None:
                add_error(errors, "CONTEXT_LOCATION_UNKNOWN", "context location is absent from anchor map",
                          context_path + ".location", candidate_id)
            elif not isinstance(item.get("quote"), str) or item["quote"] not in paragraph.get("text", ""):
                add_error(errors, "CONTEXT_QUOTE_MISMATCH", "context quote is not verbatim text at its stated location",
                          context_path + ".quote", candidate_id)
    outer_evidence = result.get("evidence")
    inputs = anchor_map.get("inputs", {})
    expected_hash = inputs.get("docx_sha256") if isinstance(inputs, dict) else None
    if isinstance(outer_evidence, dict) and expected_hash and "docx_sha256" in outer_evidence:
        if outer_evidence["docx_sha256"] != expected_hash:
            add_error(errors, "DOCX_HASH_MISMATCH", "outer evidence DOCX SHA256 differs from anchor map", "evidence.docx_sha256")


def make_validation_report(case, result, anchor_map=None):
    candidates, candidate_path, extraction_warnings = extract_candidates(case)
    contract, _ = find_output_contract(case)
    required, contract_warnings = extract_required_fields(contract)
    errors, warnings = [], []
    warnings.extend(extraction_warnings + contract_warnings)
    expected = [c["candidate_id"] for c in candidates]
    expected_case_id = find_case_id(case)
    if not expected:
        add_error(errors, "NO_INPUT_CANDIDATES", "no usable candidate IDs were extracted from the case", candidate_path)
    expected_duplicates = [key for key, count in Counter(expected).items() if count > 1]
    if expected_duplicates:
        add_error(errors, "INPUT_CANDIDATE_DUPLICATES", "input candidate IDs are not unique: %s" % expected_duplicates)

    for field in required:
        found, value = get_path(result, field)
        if not found:
            add_error(errors, "REQUIRED_FIELD_MISSING", "required output_contract field is missing", field)
        elif value is None:
            add_error(errors, "REQUIRED_FIELD_NULL", "required field is null", field)
    if get_path(result, "case_id")[0] and result.get("case_id") != expected_case_id:
        add_error(errors, "CASE_ID_MISMATCH", "case_id must equal %r" % expected_case_id, "case_id")
    if not nonempty_text(result.get("status")):
        add_error(errors, "STATUS_INVALID", "status must be a nonempty string with reason", "status")
    elif not result["status"].startswith(("成功", "部分完成", "无法判断", "失败")):
        add_error(errors, "STATUS_PREFIX", "status must start with 成功/部分完成/无法判断/失败", "status")
    outer_evidence = result.get("evidence")
    if not isinstance(outer_evidence, (dict, list, str)) or not outer_evidence:
        add_error(errors, "OUTER_EVIDENCE_INVALID", "outer evidence must be a nonempty object, array, or string", "evidence")
    if not isinstance(result.get("uncertainties"), (list, str)):
        add_error(errors, "UNCERTAINTIES_TYPE", "uncertainties must be an array or string", "uncertainties")

    main = result.get("result")
    if not isinstance(main, dict):
        add_error(errors, "RESULT_TYPE", "result must be an object containing judgments", "result")
        judgments = []
    else:
        judgments = main.get("judgments")
        if not isinstance(judgments, list):
            add_error(errors, "JUDGMENTS_TYPE", "result.judgments must be an array", "result.judgments")
            judgments = []
    actual = []
    for index, judgment in enumerate(judgments):
        path = "result.judgments[%d]" % index
        if not isinstance(judgment, dict):
            add_error(errors, "JUDGMENT_TYPE", "judgment must be an object", path)
            continue
        candidate_id = judgment.get("candidate_id")
        if isinstance(candidate_id, str):
            actual.append(candidate_id)
        for field in JUDGMENT_FIELDS:
            if field not in judgment:
                add_error(errors, "JUDGMENT_FIELD_MISSING", "judgment field is required", path + "." + field,
                          candidate_id if isinstance(candidate_id, str) else None)
        if not nonempty_text(candidate_id):
            add_error(errors, "CANDIDATE_ID_INVALID", "candidate_id must be a nonempty string", path + ".candidate_id")
        if judgment.get("verdict") not in VERDICTS:
            add_error(errors, "VERDICT_NOT_BINARY", "verdict must be exactly 应修改 or 应保留", path + ".verdict",
                      candidate_id if isinstance(candidate_id, str) else None)
        for field in ("observed_feature", "contextual_function", "handling_direction"):
            if not nonempty_text(judgment.get(field)):
                add_error(errors, "JUDGMENT_TEXT_EMPTY", "%s must be nonempty" % field, path + "." + field,
                          candidate_id if isinstance(candidate_id, str) else None)
        validate_evidence_shape(judgment.get("evidence"), path + ".evidence",
                                candidate_id if isinstance(candidate_id, str) else None, errors)

    missing = list((Counter(expected) - Counter(actual)).elements())
    unexpected = list((Counter(actual) - Counter(expected)).elements())
    duplicates = sorted(key for key, count in Counter(actual).items() if count > Counter(expected)[key])
    if missing:
        add_error(errors, "CANDIDATES_MISSING", "missing candidate IDs: %s" % missing, "result.judgments")
    if unexpected:
        add_error(errors, "CANDIDATES_OUT_OF_SCOPE", "out-of-scope candidate IDs: %s" % unexpected, "result.judgments")
    if duplicates:
        add_error(errors, "CANDIDATES_DUPLICATED", "duplicate/out-of-scope occurrences: %s" % duplicates, "result.judgments")
    if actual != expected:
        add_error(errors, "CANDIDATE_ORDER", "judgment order must exactly match input candidate order", "result.judgments")

    if anchor_map is not None and isinstance(main, dict):
        validate_against_anchor_map(result, anchor_map, errors, warnings)
    return {
        "schema": "contract-validation/v1",
        "valid": not errors,
        "semantic_judgments_performed": False,
        "case_id": expected_case_id,
        "expected_candidate_ids": expected,
        "actual_candidate_ids": actual,
        "required_fields": required,
        "errors": errors,
        "warnings": warnings,
        "summary": {
            "expected_count": len(expected),
            "actual_count": len(actual),
            "error_count": len(errors),
            "warning_count": len(warnings),
        },
    }


def parse_args(argv):
    parser = argparse.ArgumentParser(description=__doc__)
    subparsers = parser.add_subparsers(dest="command", required=True)
    scaffold = subparsers.add_parser("scaffold", help="write an honest partial, unjudged result scaffold")
    scaffold.add_argument("--case", required=True, type=Path, help="input.json or case.json")
    scaffold.add_argument("--output", required=True, type=Path, help="scaffold JSON output")
    validate = subparsers.add_parser("validate", help="validate a completed result; exit 1 on contract failure")
    validate.add_argument("--case", required=True, type=Path, help="input.json or case.json")
    validate.add_argument("--result", required=True, type=Path, help="result JSON to validate")
    validate.add_argument("--anchor-map", type=Path, help="optional map for exact quote/location checks")
    validate.add_argument("--report", type=Path, help="write validation report here (otherwise stdout)")
    return parser.parse_args(argv)


def main(argv=None):
    args = parse_args(argv)
    try:
        case = load_json(args.case)
        if args.command == "scaffold":
            scaffold, candidates, _ = make_scaffold(case, args.case)
            write_json(args.output, scaffold)
            print("partial scaffold: %d candidate(s); output=%s" % (len(candidates), args.output))
            return 0

        result = load_json(args.result)
        anchor_map = load_json(args.anchor_map) if args.anchor_map else None
        report = make_validation_report(case, result, anchor_map)
        report["checked_result"] = str(args.result)
        report["anchor_map"] = str(args.anchor_map) if args.anchor_map else None
        if args.report:
            write_json(args.report, report)
            print("valid=%s errors=%d report=%s" % (report["valid"], len(report["errors"]), args.report))
        else:
            json.dump(report, sys.stdout, ensure_ascii=False, indent=2)
            sys.stdout.write("\n")
        return 0 if report["valid"] else 1
    except json.JSONDecodeError as exc:
        print("contract_guard.py: invalid JSON: %s" % exc, file=sys.stderr)
        return 2
    except ValueError as exc:
        print("contract_guard.py: %s" % exc, file=sys.stderr)
        return 2
    except OSError as exc:
        print("contract_guard.py: I/O failure: %s" % exc, file=sys.stderr)
        return 3


if __name__ == "__main__":
    sys.exit(main())
