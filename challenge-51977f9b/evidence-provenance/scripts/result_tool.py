#!/usr/bin/env python3
"""初始化 result.json partial 骨架，或执行契约/证据最终校验并可选提升 complete。"""

import argparse
import copy
import json
import sys
from pathlib import Path

from common import ToolError, as_list, extract_contract_fields, load_json, write_json

BASE_DEFAULTS = {
    "status": "partial",
    "review": "",
    "sources": [],
    "claims": [],
    "evidence": [],
    "uncertainty": ["契约骨架已建立；研究材料、证据回链与必要检查尚未完成，当前不能视为 complete。"],
    "change_records": [],
}
FIELD_DEFAULTS = {
    "review_markdown": "",
    "conclusions": [],
    "evidence_matrix": [],
    "research_gaps": [],
    "title_screening": [],
    "full_text_screening": [],
    "quality_assessment": [],
    "search_protocol": {},
    "research_question": None,
}


def check(checks, check_id, ok, message, details=None):
    item = {"id": check_id, "ok": bool(ok), "message": message}
    if details is not None:
        item["details"] = details
    checks.append(item)


def init_result(case, output, force=False):
    if not isinstance(case, dict):
        raise ToolError("case.json 顶层必须是对象")
    case_id = case.get("case_id")
    if not isinstance(case_id, str) or not case_id.strip():
        raise ToolError("case.json.case_id 必须是非空字符串")
    target = Path(output)
    if target.exists() and not force:
        raise ToolError(f"输出已存在，拒绝覆盖: {target}；如确需重建请显式使用 --force")
    fields, warnings = extract_contract_fields(case.get("output_contract"))
    ordered = ["case_id", "status"]
    for name in list(BASE_DEFAULTS) + fields:
        if name not in ordered:
            ordered.append(name)
    result = {"case_id": case_id}
    for name in ordered:
        if name == "case_id":
            continue
        if name in BASE_DEFAULTS:
            result[name] = copy.deepcopy(BASE_DEFAULTS[name])
        elif name in FIELD_DEFAULTS:
            result[name] = copy.deepcopy(FIELD_DEFAULTS[name])
        else:
            # 未知字段保留显式占位，绝不因无法推断类型而省略。
            result[name] = None
    if case.get("research_question") is not None and "research_question" in result:
        result["research_question"] = case["research_question"]
    result["change_records"] = ["result_tool.py init: 创建 partial 保底骨架；未知契约字段以 null 显式保留"]
    if warnings:
        result["uncertainty"].extend(f"output_contract 解析警告：{warning}" for warning in warnings)
    write_json(target, result)
    return result, fields, warnings


def nonempty(value):
    return value is not None and value != ""


def uncertainty_text(result):
    chunks = []
    for key in ("uncertainty", "limitations"):
        value = result.get(key)
        if isinstance(value, str):
            chunks.append(value)
        elif isinstance(value, list):
            chunks.extend(json.dumps(item, ensure_ascii=False) for item in value)
    return "\n".join(chunks)


def validate_result(case, result, evidence_report, identity_report, review_path):
    checks = []
    if not isinstance(case, dict) or not isinstance(result, dict):
        check(checks, "top_level_objects", False, "case 与 result 必须是 JSON 对象")
        return checks
    fields, contract_warnings = extract_contract_fields(case.get("output_contract"))
    required = list(dict.fromkeys(["case_id"] + fields))
    missing = [field for field in required if field not in result]
    check(checks, "contract_coverage", not missing, "case_id 与 output_contract 全部字段均须保留", {"required": required, "missing": missing})
    check(checks, "contract_parse", not contract_warnings, "output_contract 不得含无法识别的非空结构", contract_warnings)
    unpopulated = [field for field in required if field in result and not nonempty(result[field])]
    check(
        checks, "contract_values_for_complete", result.get("status") != "complete" or not unpopulated,
        "complete 时所有契约字段不得为 null 或空字符串", {"unpopulated": unpopulated},
    )
    check(checks, "case_id", isinstance(result.get("case_id"), str) and result.get("case_id") == case.get("case_id"), "result.case_id 必须与输入完全一致", {"expected": case.get("case_id"), "actual": result.get("case_id")})
    status = result.get("status")
    check(checks, "status_enum", status in {"complete", "partial", "failed"}, "status 必须是 complete/partial/failed")
    limits = uncertainty_text(result)
    check(checks, "partial_failed_limits", status == "complete" or bool(limits.strip()), "partial/failed 必须在 uncertainty 或 limitations 说明限制、缺失和失败原因")

    evidence = evidence_report.get("evidence") if isinstance(evidence_report, dict) else None
    evidence_by_id = {}
    if evidence_report is None:
        check(checks, "evidence_report_present", status != "complete", "complete 必须提供 evidence_verify.py 报告")
    elif not isinstance(evidence, list):
        check(checks, "evidence_report_shape", False, "证据报告必须含 evidence 数组")
        evidence = []
    else:
        check(checks, "evidence_report_shape", True, "证据报告含 evidence 数组")
        check(checks, "evidence_report_ok", status != "complete" or evidence_report.get("ok") is True, "complete 要求证据验证报告 ok=true")
        for index, unit in enumerate(evidence):
            eid = unit.get("evidence_id", f"evidence[{index}]") if isinstance(unit, dict) else f"evidence[{index}]"
            if not isinstance(unit, dict):
                check(checks, f"evidence_shape:{eid}", False, "evidence unit 必须是对象")
                continue
            evidence_by_id[eid] = unit
            source_ok = isinstance(unit.get("source_id"), str) and bool(unit.get("source_id")) and isinstance(unit.get("source_file"), str) and bool(unit.get("source_file"))
            locator = unit.get("locator")
            locator_ok = isinstance(locator, dict) and (
                isinstance(locator.get("page"), int) or isinstance(locator.get("start"), int)
            )
            verification = unit.get("verification_status", unit.get("status"))
            check(checks, f"evidence_source:{eid}", source_ok, "每条 evidence 必须有 source_id 与真实 source_file")
            check(checks, f"evidence_locator:{eid}", locator_ok and isinstance(unit.get("quote"), str) and bool(unit.get("quote")), "每条 evidence 必须有 quote 及 page 或字符 start locator")
            check(checks, f"evidence_status:{eid}", verification in {"verified", "failed", "unavailable", "unverified"}, "每条 evidence 必须有明确 verification_status/status")
            if isinstance(locator, dict) and locator.get("source_file") is not None:
                check(checks, f"evidence_file_match:{eid}", locator.get("source_file") == unit.get("source_file"), "locator.source_file 与 evidence.source_file 必须一致")
            if status == "complete":
                check(checks, f"evidence_verified:{eid}", verification == "verified" and unit.get("status") == "verified", "complete 仅允许 verified evidence")
                check(checks, f"evidence_offsets:{eid}", isinstance(locator, dict) and isinstance(locator.get("start"), int) and isinstance(locator.get("end"), int) and locator.get("end") > locator.get("start"), "verified evidence 必须有有效字符 offsets")
            if verification != "verified":
                check(checks, f"failed_evidence_disclosed:{eid}", status == "complete" or eid in limits or "证据" in limits, "未验证证据必须在 partial/failed 限制中披露")
            required_uncertainty = as_list(unit.get("required_uncertainty"))
            if required_uncertainty:
                check(checks, f"evidence_uncertainty:{eid}", eid in limits, "摘要限制或 metadata_conflict 必须进入 result.uncertainty", required_uncertainty)

    if status == "complete" and isinstance(evidence, list):
        check(checks, "result_evidence_matches_report", result.get("evidence") == evidence, "complete 的 result.evidence 必须与已验证报告逐字段一致")
        if "evidence_matrix" in result:
            check(checks, "result_matrix_matches_report", result.get("evidence_matrix") == evidence, "evidence_matrix 若存在则必须与已验证报告逐字段一致")

    sources = result.get("sources")
    source_ids = {item.get("source_id") for item in sources if isinstance(item, dict)} if isinstance(sources, list) else set()
    check(checks, "sources_shape", isinstance(sources, list), "result.sources 必须是数组")
    if status == "complete":
        check(checks, "sources_nonempty", bool(source_ids), "complete 至少需要已登记来源")
    for eid, unit in evidence_by_id.items():
        check(checks, f"evidence_source_registered:{eid}", unit.get("source_id") in source_ids, "evidence.source_id 必须登记在 result.sources")

    claims = result.get("claims", result.get("conclusions"))
    check(checks, "claims_shape", isinstance(claims, list), "result.claims（或 conclusions）必须是数组")
    if not isinstance(claims, list):
        claims = []
    if status == "complete":
        check(checks, "claims_nonempty", bool(claims), "complete 至少需要一条有证据链接的关键论断")
    review_text = result.get("review") or result.get("review_markdown") or ""
    if review_path is not None:
        try:
            review_text = Path(review_path).read_text(encoding="utf-8")
            check(checks, "review_file", bool(review_text.strip()), "review.md 必须存在且非空")
        except (OSError, UnicodeError) as exc:
            check(checks, "review_file", False, f"无法读取 UTF-8 review.md: {exc}")
    elif status == "complete":
        check(checks, "review_file", False, "complete 必须提供 --review 指向实际综述文件")
    for index, claim in enumerate(claims):
        cid = claim.get("claim_id", f"claims[{index}]") if isinstance(claim, dict) else f"claims[{index}]"
        if not isinstance(claim, dict):
            check(checks, f"claim_shape:{cid}", False, "claim 必须是对象")
            continue
        linked = claim.get("evidence_ids")
        shape_ok = isinstance(claim.get("claim_id"), str) and bool(claim.get("claim_id")) and isinstance(claim.get("text"), str) and bool(claim.get("text")) and isinstance(linked, list) and bool(linked)
        check(checks, f"claim_shape:{cid}", shape_ok, "每条关键论断必须有 claim_id、text 和非空 evidence_ids")
        if not isinstance(linked, list):
            linked = []
        for eid in linked:
            unit = evidence_by_id.get(eid)
            check(checks, f"claim_evidence_link:{cid}:{eid}", unit is not None, "论断必须链接已报告的 evidence_id")
            if unit is not None:
                check(checks, f"claim_evidence_match:{cid}:{eid}", unit.get("claim_id") == cid, "evidence.claim_id 必须与论断一致")
                check(checks, f"claim_strength_match:{cid}:{eid}", claim.get("claim_strength") == unit.get("claim_strength"), "claim 与 evidence 的 claim_strength 必须一致")
                if status == "complete":
                    check(checks, f"claim_evidence_verified:{cid}:{eid}", unit.get("verification_status") == "verified", "complete 的论断不得链接失败证据")
            check(checks, f"claim_in_review:{cid}:{eid}", cid in review_text and str(eid) in review_text, "review.md 必须显式包含 claim_id 与 evidence_id 回链")

    if identity_report is None:
        check(checks, "identity_report_present", status != "complete", "complete 必须提供题录身份审计报告")
    else:
        conflicts = as_list(identity_report.get("conflicts"))
        errors = as_list(identity_report.get("errors"))
        check(checks, "identity_report_ok", status != "complete" or (identity_report.get("ok") is True and not conflicts and not errors), "complete 不允许未解决题录身份冲突或 DOI 错误")
        if status != "complete" and (conflicts or errors):
            conflict_ids = [str(item.get("conflict_id", "metadata_conflict")) for item in conflicts if isinstance(item, dict)]
            disclosed = any(cid in limits for cid in conflict_ids) or "metadata_conflict" in limits or "题录冲突" in limits
            check(checks, "identity_conflicts_disclosed", disclosed, "partial/failed 的题录冲突必须进入 uncertainty")
    if status == "complete":
        protocol = result.get("search_protocol")
        if "search_protocol" in result:
            check(checks, "search_protocol_complete", isinstance(protocol, dict) and isinstance(protocol.get("searches"), list) and bool(protocol.get("searches")), "complete 的检索协议必须含实际 searches 数组")
        for key in ("title_screening", "full_text_screening", "quality_assessment"):
            if key in result:
                check(checks, f"{key}_complete", isinstance(result.get(key), list) and bool(result.get(key)), f"complete 的 {key} 必须是非空数组")
    check(checks, "change_records", isinstance(result.get("change_records"), list) and bool(result.get("change_records")), "必须保留实际处理变更记录")
    return checks


def run_validation(args):
    case = load_json(args.case, "case")
    result = load_json(args.result, "result")
    candidate = copy.deepcopy(result)
    promoted = False
    if args.promote:
        if not isinstance(candidate, dict):
            raise ToolError("result 必须是对象")
        candidate["status"] = "complete"
        records = candidate.get("change_records")
        if not isinstance(records, list):
            records = []
        records.append("result_tool.py validate --promote: 请求通过全部必要检查后提升 complete")
        candidate["change_records"] = records
    evidence_report = None
    identity_report = None
    auxiliary_errors = []
    if args.evidence:
        try:
            evidence_report = load_json(args.evidence, "证据验证报告")
        except ToolError as exc:
            auxiliary_errors.append(str(exc))
    if args.identity_audit:
        try:
            identity_report = load_json(args.identity_audit, "身份审计报告")
        except ToolError as exc:
            auxiliary_errors.append(str(exc))
    checks = validate_result(case, candidate, evidence_report, identity_report, args.review)
    for message in auxiliary_errors:
        check(checks, "auxiliary_report_readable", False, message)
    ok = all(item["ok"] for item in checks)
    if ok and args.promote:
        write_json(args.result, candidate)
        promoted = True
    report = {
        "schema_version": "1.0",
        "tool": "result_tool.py validate",
        "ok": ok,
        "requested_status": candidate.get("status") if isinstance(candidate, dict) else None,
        "promoted_to_complete": promoted,
        "summary": {"checks": len(checks), "passed": sum(item["ok"] for item in checks), "failed": sum(not item["ok"] for item in checks)},
        "checks": checks,
    }
    write_json(args.checks_output, report)
    print(json.dumps({"ok": ok, "promoted_to_complete": promoted, "checks_output": str(Path(args.checks_output)), "summary": report["summary"]}, ensure_ascii=False))
    return 0 if ok else 2


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)
    init = sub.add_parser("init", help="生成 partial 契约骨架")
    init.add_argument("--case", required=True)
    init.add_argument("--output", required=True)
    init.add_argument("--force", action="store_true")
    validate = sub.add_parser("validate", help="校验结果；--promote 仅在全通过时写入 complete")
    validate.add_argument("--case", required=True)
    validate.add_argument("--result", required=True)
    validate.add_argument("--evidence")
    validate.add_argument("--identity-audit")
    validate.add_argument("--review")
    validate.add_argument("--checks-output", required=True)
    validate.add_argument("--promote", action="store_true")
    args = parser.parse_args(argv)
    try:
        if args.command == "init":
            result, fields, warnings = init_result(load_json(args.case, "case"), args.output, args.force)
            print(json.dumps({"ok": True, "output": args.output, "status": result["status"], "contract_fields": fields, "warnings": warnings}, ensure_ascii=False))
            return 0
        return run_validation(args)
    except ToolError as exc:
        if args.command == "validate":
            report = {"schema_version": "1.0", "tool": "result_tool.py validate", "ok": False, "promoted_to_complete": False, "summary": {"checks": 1, "passed": 0, "failed": 1}, "checks": [{"id": "fatal", "ok": False, "message": str(exc)}]}
            try:
                write_json(args.checks_output, report)
            except ToolError:
                pass
        print(json.dumps({"ok": False, "error": str(exc)}, ensure_ascii=False), file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
