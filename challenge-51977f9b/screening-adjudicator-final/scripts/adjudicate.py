#!/usr/bin/env python3
"""Validate dual-reviewer screening and adjudicate only documented disagreements.

The engine never infers an include/exclude judgement from titles or full texts.
It combines two supplied independent decisions only when they agree, or uses a
supplied arbitration from an independent role. Protocol comparison is semantic
JSON comparison, not a hash ledger or replay mechanism.
"""

import argparse
import json
import math
import sys
from pathlib import Path

from init_result import load_json, write_json

STAGES = ("TA", "FT")
DECISIONS = ("include", "exclude", "unclear")


class ScreeningError(ValueError):
    pass


def read_jsonl(path):
    rows = []
    try:
        with Path(path).open("r", encoding="utf-8") as handle:
            for number, line in enumerate(handle, 1):
                if not line.strip():
                    continue
                try:
                    value = json.loads(line)
                except json.JSONDecodeError as exc:
                    raise ScreeningError(f"{path}:{number} 不是合法 JSON: {exc}") from exc
                if not isinstance(value, dict):
                    raise ScreeningError(f"{path}:{number} 必须是 JSON 对象")
                value = dict(value)
                value["_source"] = f"{path}:{number}"
                rows.append(value)
    except OSError as exc:
        raise ScreeningError(f"无法读取 JSONL {path}: {exc}") from exc
    return rows


def public(row):
    return {key: value for key, value in row.items() if not key.startswith("_")}


def require_text(row, key, context):
    value = row.get(key)
    if not isinstance(value, str) or not value.strip():
        raise ScreeningError(f"{context} 缺少非空 {key}")
    return value.strip()


def role_ids(case, key):
    value = case.get("screening_roles", {}).get(key)
    if not isinstance(value, list):
        raise ScreeningError(f"case.json screening_roles.{key} 必须是列表")
    result = []
    for item in value:
        if isinstance(item, str):
            result.append(item)
        elif isinstance(item, dict) and isinstance(item.get("reviewer_id" if key == "reviewers" else "arbitrator_id"), str):
            result.append(item["reviewer_id" if key == "reviewers" else "arbitrator_id"])
        elif isinstance(item, dict) and isinstance(item.get("id"), str):
            result.append(item["id"])
        else:
            raise ScreeningError(f"无法识别 screening_roles.{key} 中的角色 ID")
    return result


def validate_protocol(protocol, context):
    if not isinstance(protocol, dict):
        raise ScreeningError(f"{context} 必须是对象")
    require_text(protocol, "protocol_id", context)
    version = require_text(protocol, "protocol_version", context)
    if protocol.get("status") != "frozen":
        raise ScreeningError(f"{context} 筛选前必须 status=frozen")
    require_text(protocol, "frozen_at", context)
    criteria = protocol.get("criteria")
    if not isinstance(criteria, list) or not criteria:
        raise ScreeningError(f"{context}.criteria 必须是非空列表")
    by_id = {}
    for index, criterion in enumerate(criteria):
        where = f"{context}.criteria[{index}]"
        if not isinstance(criterion, dict):
            raise ScreeningError(f"{where} 必须是对象")
        cid = require_text(criterion, "criterion_id", where)
        if cid in by_id:
            raise ScreeningError(f"{context} 出现重复 criterion_id={cid}")
        if criterion.get("stage") not in STAGES:
            raise ScreeningError(f"{where}.stage 必须为 TA 或 FT")
        require_text(criterion, "definition", where)
        require_text(criterion, "reason_code", where)
        if criterion.get("criterion_type") not in ("inclusion", "exclusion"):
            raise ScreeningError(f"{where}.criterion_type 必须为 inclusion/exclusion")
        if not isinstance(criterion.get("priority"), int):
            raise ScreeningError(f"{where}.priority 必须是整数；数值越小优先级越高")
        by_id[cid] = criterion
    require_text(protocol, "conflict_rule", context)
    return version, by_id


def criteria_difference(baseline, current):
    old = {row["criterion_id"]: row for row in baseline["criteria"]}
    new = {row["criterion_id"]: row for row in current["criteria"]}
    return sorted(cid for cid in set(old) | set(new) if old.get(cid) != new.get(cid))


def audit_protocol(baseline, current, changes, records, decisions):
    old_version, _ = validate_protocol(baseline, "baseline protocol")
    new_version, _ = validate_protocol(current, "current protocol")
    identical = baseline == current
    changed_criteria = criteria_difference(baseline, current)
    audit = {
        "baseline_protocol_version": old_version,
        "current_protocol_version": new_version,
        "baseline_provided": True,
        "protocols_semantically_identical": identical,
        "changed_criterion_ids": changed_criteria,
        "change_record_ids": [],
        "affected_record_ids": [],
        "affected_stages": [],
        "rescreening_checks": [],
        "status": "passed",
        "note": "采用条款对象语义对比；不使用哈希账本或全流程重放。",
    }
    if identical:
        if changes:
            raise ScreeningError("协议未变化却提供 change_record；请移除无关变更记录")
        if old_version != new_version:
            raise ScreeningError("协议内容相同但版本号不同；不得无依据改号")
        return audit, old_version, set(), set()

    if old_version == new_version:
        raise ScreeningError("协议被修改但 protocol_version 未变，视为静默修改")
    if not changes:
        raise ScreeningError("协议筛选后发生变化，但没有 change_record；禁止静默覆盖")
    if len(changes) != 1:
        raise ScreeningError("本最小引擎要求一次旧版本到新版本对应一条完整 change_record")
    change = changes[0]
    where = change.get("_source", "change_record")
    require_text(change, "change_id", where)
    require_text(change, "authorized_by", where)
    require_text(change, "changed_at", where)
    require_text(change, "rationale", where)
    require_text(change, "impact_scope", where)
    if change.get("old_protocol_version") != old_version or change.get("new_protocol_version") != new_version:
        raise ScreeningError(f"{where} 的旧/新 protocol_version 与协议文件不符")
    if change.get("rescreening_required") is not True:
        raise ScreeningError(f"{where} 必须 rescreening_required=true")
    affected = change.get("affected_record_ids")
    stages = change.get("affected_stages")
    if not isinstance(affected, list) or not affected or not all(isinstance(x, str) and x for x in affected):
        raise ScreeningError(f"{where} 必须明确非空 affected_record_ids")
    if len(set(affected)) != len(affected) or not set(affected) <= set(records):
        raise ScreeningError(f"{where}.affected_record_ids 有重复或未知记录")
    if not isinstance(stages, list) or not stages or not set(stages) <= set(STAGES):
        raise ScreeningError(f"{where}.affected_stages 必须为 TA/FT 的非空子集")
    documented = change.get("changed_criterion_ids")
    if not isinstance(documented, list) or set(documented) != set(changed_criteria):
        raise ScreeningError(
            f"{where}.changed_criterion_ids 必须准确覆盖语义对比结果: {changed_criteria}")
    audit["change_record_ids"] = [change["change_id"]]
    audit["affected_record_ids"] = sorted(affected)
    audit["affected_stages"] = sorted(stages)

    # Affected records/stages must have both reviewers' decisions at the new
    # version. Old rows may remain as history, but cannot satisfy rescreening.
    for record_id in sorted(affected):
        for stage in sorted(stages):
            for reviewer in sorted({d.get("reviewer_id") for d in decisions}):
                if reviewer is None:
                    continue
                matches = [d for d in decisions if d.get("record_id") == record_id
                           and d.get("stage") == stage and d.get("reviewer_id") == reviewer
                           and d.get("protocol_version") == new_version]
                if len(matches) != 1:
                    raise ScreeningError(
                        f"变更后必须重筛: {record_id}/{stage}/{reviewer} 在新版本 {new_version} 下应有且仅有一条判定")
                audit["rescreening_checks"].append({
                    "record_id": record_id, "stage": stage, "reviewer_id": reviewer,
                    "decision_id": matches[0].get("decision_id"), "status": "passed",
                })
    return audit, old_version, set(affected), set(stages)


def validate_decision(row, reviewers, protocol_versions, records):
    where = row.get("_source", "decision")
    decision_id = require_text(row, "decision_id", where)
    record_id = require_text(row, "record_id", where)
    if record_id not in records:
        raise ScreeningError(f"{where} 引用了未知 record_id={record_id}")
    stage = row.get("stage")
    if stage not in STAGES:
        raise ScreeningError(f"{where}.stage 必须为 TA/FT")
    reviewer = require_text(row, "reviewer_id", where)
    if reviewer not in reviewers:
        raise ScreeningError(f"{where} 的 reviewer_id={reviewer} 不是指定评审或角色越权")
    if row.get("decision") not in DECISIONS:
        raise ScreeningError(f"{where}.decision 必须为 include/exclude/unclear")
    version = require_text(row, "protocol_version", where)
    if version not in protocol_versions:
        raise ScreeningError(f"{where} 引用了未加载的 protocol_version={version}")
    require_text(row, "rationale", where)
    require_text(row, "decided_at", where)
    criterion_id = row.get("criterion_id")
    reason_code = row.get("reason_code")
    if row["decision"] == "exclude":
        require_text(row, "criterion_id", where)
        require_text(row, "reason_code", where)
    elif criterion_id is not None or reason_code is not None:
        if not criterion_id or not reason_code:
            raise ScreeningError(f"{where} 的 criterion_id/reason_code 必须同时提供或同时为空")
    return decision_id, record_id, stage, reviewer, version


def check_criterion(row, protocol, stage, context):
    cid = row.get("criterion_id")
    if not cid:
        return
    criteria = {c["criterion_id"]: c for c in protocol["criteria"]}
    if cid not in criteria:
        raise ScreeningError(f"{context} 使用未知 criterion_id={cid}")
    criterion = criteria[cid]
    if criterion["stage"] != stage:
        raise ScreeningError(f"{context} 的条款 {cid} 不适用于 {stage}")
    if row.get("reason_code") != criterion["reason_code"]:
        raise ScreeningError(f"{context} 的 reason_code 与条款 {cid} 不匹配")
    expected_type = "exclusion" if row.get("decision", row.get("final_decision")) == "exclude" else "inclusion"
    if criterion["criterion_type"] != expected_type:
        raise ScreeningError(f"{context} 的条款类型 {criterion['criterion_type']} 与判定不符")


def choose_decisions(decisions, record_id, stage, reviewers, selected_version):
    matches = [d for d in decisions if d.get("record_id") == record_id
               and d.get("stage") == stage and d.get("protocol_version") == selected_version]
    by_reviewer = {}
    for row in matches:
        reviewer = row.get("reviewer_id")
        if reviewer in by_reviewer:
            raise ScreeningError(f"{record_id}/{stage}/{reviewer} 在同一协议版本有重复判定；不得覆盖，须显式纠错")
        by_reviewer[reviewer] = row
    missing = [r for r in reviewers if r not in by_reviewer]
    extra = [r for r in by_reviewer if r not in reviewers]
    if missing or extra:
        raise ScreeningError(f"{record_id}/{stage} 双评审不完整: missing={missing}, unexpected={extra}")
    return [by_reviewer[r] for r in reviewers]


def arbitration_for(arbitrations, record_id, stage, version):
    matches = [a for a in arbitrations if a.get("record_id") == record_id
               and a.get("stage") == stage and a.get("protocol_version") == version]
    if len(matches) > 1:
        raise ScreeningError(f"{record_id}/{stage} 有多条仲裁，无法确定有效仲裁")
    return matches[0] if matches else None


def validate_arbitration(row, pair, arbitrators, reviewers, protocol):
    if row is None:
        raise ScreeningError(f"{pair[0]['record_id']}/{pair[0]['stage']} 存在评审分歧但缺少独立仲裁")
    where = row.get("_source", "arbitration")
    require_text(row, "arbitration_id", where)
    arbitrator = require_text(row, "arbitrator_id", where)
    if arbitrator not in arbitrators or arbitrator in reviewers:
        raise ScreeningError(f"{where} 仲裁者必须登记且与两名 reviewer 完全分离")
    require_text(row, "rationale", where)
    require_text(row, "criterion_id", where)
    require_text(row, "reason_code", where)
    require_text(row, "decided_at", where)
    if row.get("final_decision") not in ("include", "exclude"):
        raise ScreeningError(f"{where}.final_decision 必须为 include/exclude，不允许 unclear 直接成为 final")
    expected_refs = sorted(d["decision_id"] for d in pair)
    refs = row.get("reviewer_decision_ids")
    if not isinstance(refs, list) or sorted(refs) != expected_refs:
        raise ScreeningError(f"{where}.reviewer_decision_ids 必须精确引用两条分歧判定 {expected_refs}")
    check_criterion(row, protocol, pair[0]["stage"], where)


def kappa_metric(pair_rows, stage):
    # pair_rows contains exactly two supplied categorical decisions per record.
    categories = ["include", "exclude", "unclear"]
    n = len(pair_rows)
    labels = ("reviewer_1", "reviewer_2")
    matrix = {a: {b: 0 for b in categories} for a in categories}
    marginals = {label: {category: 0 for category in categories} for label in labels}
    for first, second in pair_rows:
        a, b = first["decision"], second["decision"]
        matrix[a][b] += 1
        marginals[labels[0]][a] += 1
        marginals[labels[1]][b] += 1
    observed = sum(1 for a, b in pair_rows if a["decision"] == b["decision"]) / n if n else None
    expected = None
    kappa = None
    if n:
        expected = sum(marginals[labels[0]][c] * marginals[labels[1]][c] for c in categories) / (n * n)
        if math.isclose(1.0 - expected, 0.0, abs_tol=1e-15):
            explanation = "两名评审的边际分布完全没有变异（expected_agreement=1），Cohen's kappa 分母为 0，故 kappa=null；observed_agreement 仍如实报告。"
        else:
            kappa = (observed - expected) / (1.0 - expected)
            explanation = "Cohen's kappa 为扣除边际分布所期望一致后的描述性指标；不替代分歧裁决或临床/科研判断。"
    else:
        explanation = "本阶段没有成对判定，n=0，observed_agreement、expected_agreement 与 kappa 均为 null。"
    return {
        "stage": stage, "n_pairs": n, "categories": categories,
        "confusion_matrix": {"rows": "reviewer_1", "columns": "reviewer_2", "counts": matrix},
        "marginals": marginals,
        "observed_agreement": observed,
        "expected_agreement": expected,
        "kappa": kappa,
        "explanation": explanation,
    }


def pair_needs_arbitration(pair):
    """Decision agreement is insufficient when primary exclusion reasons differ."""
    first, second = pair
    if first["decision"] != second["decision"] or first["decision"] == "unclear":
        return True
    if first["decision"] == "exclude":
        first_reason = (first.get("criterion_id"), first.get("reason_code"))
        second_reason = (second.get("criterion_id"), second.get("reason_code"))
        if first_reason != second_reason:
            return True
    return False


def final_row(record_id, stage, pair, arbitration, version):
    agreed = not pair_needs_arbitration(pair) and pair[0]["decision"] in ("include", "exclude")
    if agreed and arbitration is not None:
        raise ScreeningError(f"{record_id}/{stage} 两名评审一致，不应以仲裁覆盖一致判定")
    if not agreed and arbitration is None:
        # Also catches two identical 'unclear' rows: uncertainty is not an
        # includable final decision and needs an explicit independent decision.
        raise ScreeningError(f"{record_id}/{stage} 未形成一致的 include/exclude，必须独立仲裁")
    decision = pair[0]["decision"] if agreed else arbitration["final_decision"]
    source = pair[0] if agreed else arbitration
    if decision == "exclude":
        if not source.get("criterion_id") or not source.get("reason_code") or not source.get("rationale"):
            raise ScreeningError(f"{record_id}/{stage} final exclude 缺少主理由、criterion_id 或 reason_code")
    row = {
        "final_decision_id": f"FINAL-{stage}-{record_id}",
        "record_id": record_id,
        "stage": stage,
        "decision": decision,
        "protocol_version": version,
        "basis": "reviewer_agreement" if agreed else "independent_arbitration",
        "reviewer_decision_ids": [d["decision_id"] for d in pair],
        "reviewer_decisions": [public(d) for d in pair],
        "criterion_id": source.get("criterion_id"),
        "reason_code": source.get("reason_code"),
        "primary_reason": source.get("rationale"),
        "arbitration_id": arbitration.get("arbitration_id") if arbitration else None,
        "arbitration": public(arbitration) if arbitration else None,
    }
    return row


def markdown_review(metrics, disagreements, finals, flow, audit, synthetic):
    lines = [
        "# 双人筛选与仲裁复核报告", "",
        "> **合成示例 / synthetic, illustrative**：不代表真实研究结论。" if synthetic else
        "> 本报告仅汇总所提供判定；脚本不代替模型或研究者做科研判定。", "",
        "## 协议与变更审计", "",
        f"- 基线版本：`{audit['baseline_protocol_version']}`；当前版本：`{audit['current_protocol_version']}`。",
        f"- 语义一致：`{str(audit['protocols_semantically_identical']).lower()}`；变更记录：{audit['change_record_ids'] or '无'}。",
        f"- 受影响记录：{audit['affected_record_ids'] or '无'}；重筛检查数：{len(audit['rescreening_checks'])}。", "",
        "## 每阶段一致性", "",
        "| 阶段 | 成对数 | 观察一致率 | 期望一致率 | Cohen's kappa | 解释 |",
        "|---|---:|---:|---:|---:|---|",
    ]
    for metric in metrics:
        def fmt(value):
            return "null" if value is None else f"{value:.6f}"
        lines.append(f"| {metric['stage']} | {metric['n_pairs']} | {fmt(metric['observed_agreement'])} | "
                     f"{fmt(metric['expected_agreement'])} | {fmt(metric['kappa'])} | {metric['explanation']} |")
    lines.extend(["", "## 逐条分歧矩阵", "",
                  "| 阶段 | 记录 | Reviewer 1 | Reviewer 2 | 仲裁者 | 最终判定 | 条款 | 仲裁理由 |",
                  "|---|---|---|---|---|---|---|---|"])
    if not disagreements:
        lines.append("| — | 无 | — | — | — | — | — | — |")
    for row in disagreements:
        arb = row["arbitration"]
        lines.append(
            f"| {row['stage']} | {row['record_id']} | {row['reviewer_1']['decision']} | "
            f"{row['reviewer_2']['decision']} | {arb['arbitrator_id']} | {arb['final_decision']} | "
            f"{arb['criterion_id']} | {arb['rationale']} |")
    lines.extend(["", "## Final decisions（可追溯）", "",
                  "| 阶段 | 记录 | 判定 | 依据 | 评审判定 ID | 仲裁 ID | 主理由 |",
                  "|---|---|---|---|---|---|---|"])
    for row in finals:
        lines.append(f"| {row['stage']} | {row['record_id']} | {row['decision']} | {row['basis']} | "
                     f"{', '.join(row['reviewer_decision_ids'])} | {row['arbitration_id'] or '—'} | {row['primary_reason']} |")
    counts = flow["prisma_counts"]
    lines.extend(["", "## PRISMA 计数", "",
                  "> identification_records 为输入 records.jsonl 的去重后题录清单大小。除该计数与全文获取状态外，下列筛选计数均由 final decisions 重算；未把 TA 排除或缺失 FT 判定计入纳入。", ""])
    for key, value in counts.items():
        lines.append(f"- `{key}`: {value}")
    lines.extend(["", "## 限制", "",
                  "- 一致不代表正确；kappa 不衡量条款本身有效性，也不解决证据偏倚。",
                  "- 未获取全文记录只进入 reports_not_retrieved，不进入全文合格性判定或最终纳入。",
                  "- 最终结论仍需质量评价、证据矩阵、冲突与研究空白支撑。", ""])
    return "\n".join(lines)


def run(args):
    case = load_json(args.case)
    reviewers = role_ids(case, "reviewers")
    arbitrators = role_ids(case, "arbitrators")
    if len(reviewers) != 2 or len(set(reviewers)) != 2:
        raise ScreeningError("必须恰好指定两名不同 reviewer")
    if not arbitrators or set(arbitrators) & set(reviewers):
        raise ScreeningError("arbitrators 必须非空且不得与 reviewers 混用角色")
    baseline = load_json(args.baseline_protocol)
    current = load_json(args.protocol)
    validate_protocol(baseline, "baseline protocol")
    validate_protocol(current, "current protocol")
    records_rows = read_jsonl(args.records)
    records = {}
    for row in records_rows:
        where = row.get("_source", "record")
        rid = require_text(row, "record_id", where)
        if rid in records:
            raise ScreeningError(f"records 中重复 record_id={rid}")
        require_text(row, "title", where)
        if row.get("retrieval_status", "not_applicable") not in ("available", "not_retrieved", "not_applicable"):
            raise ScreeningError(f"{where}.retrieval_status 仅允许 available/not_retrieved/not_applicable")
        records[rid] = public(row)
    if not records:
        raise ScreeningError("records 为空；应保留空检索/空筛选的 partial 说明，而非伪造 complete")

    decisions = []
    supplied_files = []
    for spec in args.reviewer:
        if "=" not in spec:
            raise ScreeningError("--reviewer 必须使用 REVIEWER_ID=JSONL_PATH")
        reviewer, path = spec.split("=", 1)
        if reviewer not in reviewers:
            raise ScreeningError(f"--reviewer 中未知角色 {reviewer}")
        supplied_files.append(reviewer)
        for row in read_jsonl(path):
            if row.get("reviewer_id") != reviewer:
                raise ScreeningError(f"{row.get('_source')} 与文件声明 reviewer={reviewer} 不符；独立文件不得混写")
            decisions.append(row)
    if sorted(supplied_files) != sorted(reviewers):
        raise ScreeningError("必须分别提供两名 reviewer 的独立 decisions 文件")
    changes = read_jsonl(args.changes) if args.changes else []
    arbitrations = read_jsonl(args.arbitrations) if args.arbitrations else []
    old_version, _ = validate_protocol(baseline, "baseline protocol")
    new_version, _ = validate_protocol(current, "current protocol")
    audit, _, affected, affected_stages = audit_protocol(
        baseline, current, changes, set(records), decisions)
    protocols = {old_version: baseline, new_version: current}
    seen_ids = set()
    for row in decisions:
        decision_id, _, _, _, _ = validate_decision(row, reviewers, set(protocols), records)
        if decision_id in seen_ids:
            raise ScreeningError(f"重复 decision_id={decision_id}")
        seen_ids.add(decision_id)
        check_criterion(row, protocols[row["protocol_version"]], row["stage"], row["_source"])
    arbitration_ids = set()
    for row in arbitrations:
        aid = require_text(row, "arbitration_id", row.get("_source", "arbitration"))
        if aid in arbitration_ids:
            raise ScreeningError(f"重复 arbitration_id={aid}")
        arbitration_ids.add(aid)

    # No out-of-scope or stale-version decisions can silently enter the run.
    for row in decisions:
        rid, stage = row["record_id"], row["stage"]
        if row["protocol_version"] not in (old_version, new_version):
            raise ScreeningError("未知协议版本")
        # Historical old rows for affected records are allowed only alongside
        # the verified rescreening rows; unrelated new rows are rejected.
        if not affected and row["protocol_version"] != new_version:
            raise ScreeningError(f"{rid}/{stage} 使用旧协议 {row['protocol_version']}，当前为 {new_version}")
        if affected and rid not in affected and row["protocol_version"] != old_version:
            raise ScreeningError(f"未受影响记录 {rid} 不应被无依据重筛到新版本")
        if affected and rid in affected and stage not in affected_stages and row["protocol_version"] != old_version:
            raise ScreeningError(f"{rid}/{stage} 不在影响范围内，不应使用新版本")

    finals = []
    disagreements = []
    stage_pairs = {"TA": [], "FT": []}
    for rid in records:
        ta_version = new_version if rid in affected and "TA" in affected_stages else old_version
        if not affected:
            ta_version = new_version
        ta_pair = choose_decisions(decisions, rid, "TA", reviewers, ta_version)
        stage_pairs["TA"].append(ta_pair)
        ta_arb = arbitration_for(arbitrations, rid, "TA", ta_version)
        if pair_needs_arbitration(ta_pair):
            validate_arbitration(ta_arb, ta_pair, arbitrators, reviewers, protocols[ta_version])
            disagreements.append({
                "stage": "TA", "record_id": rid,
                "reviewer_1": public(ta_pair[0]), "reviewer_2": public(ta_pair[1]),
                "arbitration": public(ta_arb),
            })
        ta_final = final_row(rid, "TA", ta_pair, ta_arb, ta_version)
        check_criterion(ta_final, protocols[ta_version], "TA", f"final {rid}/TA")
        finals.append(ta_final)
        ft_any = [d for d in decisions if d["record_id"] == rid and d["stage"] == "FT"]
        if ta_final["decision"] == "exclude":
            if ft_any:
                raise ScreeningError(f"{rid} 已在 TA 排除，却出现 FT 判定；禁止越阶段筛选")
            continue
        retrieval = records[rid].get("retrieval_status")
        if retrieval != "available":
            if retrieval != "not_retrieved":
                raise ScreeningError(f"{rid} TA 拟进入全文，但 retrieval_status 必须为 available/not_retrieved")
            if ft_any:
                raise ScreeningError(f"{rid} 全文未获取，不应存在 FT 判定")
            continue
        ft_version = new_version if rid in affected and "FT" in affected_stages else old_version
        if not affected:
            ft_version = new_version
        ft_pair = choose_decisions(decisions, rid, "FT", reviewers, ft_version)
        stage_pairs["FT"].append(ft_pair)
        ft_arb = arbitration_for(arbitrations, rid, "FT", ft_version)
        if pair_needs_arbitration(ft_pair):
            validate_arbitration(ft_arb, ft_pair, arbitrators, reviewers, protocols[ft_version])
            disagreements.append({
                "stage": "FT", "record_id": rid,
                "reviewer_1": public(ft_pair[0]), "reviewer_2": public(ft_pair[1]),
                "arbitration": public(ft_arb),
            })
        ft_final = final_row(rid, "FT", ft_pair, ft_arb, ft_version)
        check_criterion(ft_final, protocols[ft_version], "FT", f"final {rid}/FT")
        finals.append(ft_final)

    # Reject orphan arbitration rather than silently ignoring it.
    used_arbs = {row["arbitration_id"] for row in finals if row.get("arbitration_id")}
    for arb in arbitrations:
        if arb["arbitration_id"] not in used_arbs:
            raise ScreeningError(f"仲裁 {arb['arbitration_id']} 未对应实际分歧或版本不符，拒绝静默忽略")

    metrics = [kappa_metric(stage_pairs[stage], stage) for stage in STAGES]
    ta_finals = [f for f in finals if f["stage"] == "TA"]
    ft_finals = [f for f in finals if f["stage"] == "FT"]
    included_ids = [f["record_id"] for f in ft_finals if f["decision"] == "include"]
    flow = {
        "synthetic_notice": "合成示例 / synthetic, illustrative" if args.synthetic else None,
        "count_provenance": {
            "identification_records": "records.jsonl inventory",
            "all_screening_and_inclusion_counts": "final_decisions.jsonl",
            "reports_not_retrieved": "TA final include joined to records.retrieval_status",
        },
        "prisma_counts": {
            "identification_records": len(records),
            "records_screened_ta": len(ta_finals),
            "records_excluded_ta": sum(f["decision"] == "exclude" for f in ta_finals),
            "reports_sought_for_retrieval": sum(f["decision"] == "include" for f in ta_finals),
            "reports_not_retrieved": sum(f["decision"] == "include" and records[f["record_id"]].get("retrieval_status") == "not_retrieved" for f in ta_finals),
            "reports_assessed_for_eligibility_ft": len(ft_finals),
            "reports_excluded_ft": sum(f["decision"] == "exclude" for f in ft_finals),
            "studies_included": len(included_ids),
        },
        "included_record_ids": included_ids,
        "ft_exclusions": [{"record_id": f["record_id"], "criterion_id": f["criterion_id"],
                           "reason_code": f["reason_code"], "primary_reason": f["primary_reason"]}
                          for f in ft_finals if f["decision"] == "exclude"],
    }
    synthetic = bool(args.synthetic)
    out = Path(args.output_dir)
    out.mkdir(parents=True, exist_ok=True)
    for name, rows in (("final_decisions.jsonl", finals), ("disagreements.jsonl", disagreements)):
        with (out / name).open("w", encoding="utf-8") as handle:
            for row in rows:
                handle.write(json.dumps(row, ensure_ascii=False) + "\n")
    write_json(out / "agreement_metrics.json", {
        "synthetic_notice": "合成示例 / synthetic, illustrative" if synthetic else None,
        "method": "two-rater Cohen's kappa; null when denominator is zero or no pairs",
        "reviewer_ids": reviewers, "stages": metrics,
    })
    write_json(out / "flow.json", flow)
    write_json(out / "protocol_audit.json", audit)
    (out / "review.md").write_text(markdown_review(metrics, disagreements, finals, flow, audit, synthetic), encoding="utf-8")
    print(json.dumps({"status": "passed", "records": len(records), "final_decisions": len(finals),
                      "disagreements": len(disagreements), "included_record_ids": included_ids,
                      "output_dir": str(out)}, ensure_ascii=False))
    return 0


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--case", required=True)
    parser.add_argument("--records", required=True)
    parser.add_argument("--baseline-protocol", required=True)
    parser.add_argument("--protocol", required=True)
    parser.add_argument("--changes")
    parser.add_argument("--reviewer", action="append", required=True,
                        help="REVIEWER_ID=DECISIONS.jsonl; provide exactly twice")
    parser.add_argument("--arbitrations")
    parser.add_argument("--output-dir", required=True)
    parser.add_argument("--synthetic", action="store_true")
    args = parser.parse_args(argv)
    try:
        return run(args)
    except (ScreeningError, ValueError, OSError) as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
