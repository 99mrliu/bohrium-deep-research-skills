#!/usr/bin/env python3
"""Validate final contract coverage, traceability, quality and evidence links.

On any failure result.json is deliberately left as status=partial with explicit
validation errors. No scientific judgement, quality rating or evidence link is
invented by this script.
"""

import argparse
import json
import math
import sys
from pathlib import Path

from adjudicate import kappa_metric
from init_result import (
    case_identifier, deep_merge, extract_contract_fields, get_path,
    load_json, missing_value, write_json,
)


def read_jsonl(path):
    rows = []
    with Path(path).open("r", encoding="utf-8") as handle:
        for number, line in enumerate(handle, 1):
            if line.strip():
                value = json.loads(line)
                if not isinstance(value, dict):
                    raise ValueError(f"{path}:{number} 必须是对象")
                rows.append(value)
    return rows


def role_ids(case, key):
    rows = case.get("screening_roles", {}).get(key, [])
    result = []
    for row in rows:
        if isinstance(row, str):
            result.append(row)
        elif isinstance(row, dict):
            result.append(row.get("id") or row.get("reviewer_id") or row.get("arbitrator_id"))
    return [x for x in result if isinstance(x, str) and x]


def nonempty_text(row, key):
    return isinstance(row.get(key), str) and bool(row[key].strip())


def validate_screening(case, out):
    errors = []
    required = ["final_decisions.jsonl", "disagreements.jsonl", "agreement_metrics.json",
                "flow.json", "protocol_audit.json", "review.md"]
    for name in required:
        if not (out / name).is_file():
            errors.append(f"缺少筛选必要产物: {name}")
    if errors:
        return {}, [], errors
    try:
        finals = read_jsonl(out / "final_decisions.jsonl")
        disagreements = read_jsonl(out / "disagreements.jsonl")
        metrics = load_json(out / "agreement_metrics.json")
        flow = load_json(out / "flow.json")
        audit = load_json(out / "protocol_audit.json")
        if (out / "review.md").stat().st_size == 0:
            errors.append("review.md 为空")
    except (OSError, json.JSONDecodeError, ValueError) as exc:
        return {}, [], [f"筛选产物不可读: {exc}"]
    reviewer_order = role_ids(case, "reviewers")
    reviewers = set(reviewer_order)
    arbitrators = set(role_ids(case, "arbitrators"))
    if len(reviewers) != 2 or reviewers & arbitrators:
        errors.append("case 角色必须为两名 reviewer 且与 arbitrators 分离")
    if audit.get("status") != "passed" or audit.get("baseline_provided") is not True:
        errors.append("协议基线/变更审计未通过")
    final_keys = set()
    disagreement_keys = {(row.get("record_id"), row.get("stage")) for row in disagreements}
    arbitrated_keys = set()
    included = []
    for row in finals:
        where = f"final {row.get('record_id')}/{row.get('stage')}"
        key = (row.get("record_id"), row.get("stage"))
        if key in final_keys:
            errors.append(f"{where} 重复")
        final_keys.add(key)
        if row.get("decision") not in ("include", "exclude"):
            errors.append(f"{where} 非最终 include/exclude")
        if not nonempty_text(row, "protocol_version") or not nonempty_text(row, "primary_reason"):
            errors.append(f"{where} 缺 protocol_version 或 primary_reason")
        pair = row.get("reviewer_decisions")
        if not isinstance(pair, list) or len(pair) != 2:
            errors.append(f"{where} 未内嵌两条 reviewer decisions")
            continue
        ids = [p.get("decision_id") for p in pair]
        actual_reviewers = [p.get("reviewer_id") for p in pair]
        if len(set(ids)) != 2 or ids != row.get("reviewer_decision_ids"):
            errors.append(f"{where} reviewer_decision_ids 与判定轨迹不匹配")
        if set(actual_reviewers) != reviewers:
            errors.append(f"{where} 必须恰好来自两名指定 reviewer")
        if row.get("stage") not in ("TA", "FT"):
            errors.append(f"{where} 阶段必须为 TA/FT")
        for p in pair:
            if p.get("decision") not in ("include", "exclude", "unclear"):
                errors.append(f"{where} 的 reviewer decision 类别无效")
            if p.get("record_id") != row.get("record_id") or p.get("stage") != row.get("stage"):
                errors.append(f"{where} 的 reviewer decision 记录/阶段错配")
            if p.get("protocol_version") != row.get("protocol_version"):
                errors.append(f"{where} 的 reviewer decision 协议版本错配")
            if p.get("decision") == "exclude" and (not p.get("criterion_id") or not p.get("rationale")):
                errors.append(f"{where} 的 reviewer exclude 缺主理由或 criterion_id")
        basis = row.get("basis")
        if basis == "reviewer_agreement":
            if len({p.get("decision") for p in pair}) != 1 or pair[0].get("decision") != row.get("decision"):
                errors.append(f"{where} 标为一致判定但 reviewer 决定不一致")
            if row.get("decision") == "exclude" and len({
                    (p.get("criterion_id"), p.get("reason_code")) for p in pair}) != 1:
                errors.append(f"{where} 同为 exclude 但主排除条款/理由码不同，必须仲裁")
            if row.get("arbitration") is not None:
                errors.append(f"{where} 一致判定不应被仲裁覆盖")
        elif basis == "independent_arbitration":
            arbitrated_keys.add(key)
            arb = row.get("arbitration")
            if not isinstance(arb, dict):
                errors.append(f"{where} 分歧没有仲裁对象")
                continue
            if arb.get("arbitrator_id") not in arbitrators or arb.get("arbitrator_id") in reviewers:
                errors.append(f"{where} 仲裁者不独立或未登记")
            if arb.get("final_decision") != row.get("decision") or not nonempty_text(arb, "rationale"):
                errors.append(f"{where} 仲裁决定/理由与 final 不符")
            if (arb.get("record_id"), arb.get("stage"), arb.get("protocol_version")) != (
                    row.get("record_id"), row.get("stage"), row.get("protocol_version")):
                errors.append(f"{where} 仲裁记录/阶段/协议版本与 final 不符")
            if not arb.get("criterion_id") or not arb.get("arbitration_id"):
                errors.append(f"{where} 仲裁缺条款定位或 arbitration_id")
            if sorted(arb.get("reviewer_decision_ids", [])) != sorted(ids):
                errors.append(f"{where} 仲裁未引用原两条评审判定")
        else:
            errors.append(f"{where} basis 无效")
        if row.get("decision") == "exclude" and (not row.get("criterion_id") or not row.get("reason_code")):
            errors.append(f"{where} final exclude 缺 criterion_id/reason_code")
        if row.get("stage") == "FT" and row.get("decision") == "include":
            included.append(row.get("record_id"))
    if arbitrated_keys != disagreement_keys:
        errors.append(f"分歧矩阵键 {sorted(disagreement_keys)} 与仲裁 final 键 {sorted(arbitrated_keys)} 不一致")
    ta_by_record = {row.get("record_id"): row for row in finals if row.get("stage") == "TA"}
    for record_id, stage in sorted(k for k in final_keys if k[1] == "FT"):
        ta = ta_by_record.get(record_id)
        if ta is None:
            errors.append(f"{record_id} 有 FT final 却无 TA final")
        elif ta.get("decision") != "include":
            errors.append(f"{record_id} TA final 不是 include，却存在 FT final")
    # Engine has already enforced gating and missing-FT failures; finalizer also
    # requires flow counts to agree with the actual final rows it can recompute.
    counts = flow.get("prisma_counts", {})
    expected = {
        "records_screened_ta": sum(k[1] == "TA" for k in final_keys),
        "records_excluded_ta": sum(r.get("stage") == "TA" and r.get("decision") == "exclude" for r in finals),
        "reports_sought_for_retrieval": sum(r.get("stage") == "TA" and r.get("decision") == "include" for r in finals),
        "reports_assessed_for_eligibility_ft": sum(k[1] == "FT" for k in final_keys),
        "reports_excluded_ft": sum(r.get("stage") == "FT" and r.get("decision") == "exclude" for r in finals),
        "studies_included": len(included),
    }
    for key, value in expected.items():
        if counts.get(key) != value:
            errors.append(f"PRISMA {key}={counts.get(key)!r} 与 final decisions 重算值 {value} 不符")
    if (counts.get("reports_sought_for_retrieval") !=
            (counts.get("reports_assessed_for_eligibility_ft") or 0) + (counts.get("reports_not_retrieved") or 0)):
        errors.append("PRISMA 寻求全文数不等于 FT 评估数加未获取全文数")
    if flow.get("included_record_ids") != included:
        errors.append(
            f"flow.included_record_ids={flow.get('included_record_ids')!r} 与 final decisions 重算值 {included!r} 不符")

    stages = {m.get("stage"): m for m in metrics.get("stages", [])} if isinstance(metrics, dict) else {}
    if isinstance(metrics, dict) and metrics.get("reviewer_ids") != reviewer_order:
        errors.append("agreement_metrics.reviewer_ids 与 case 中两名 reviewer 的顺序不一致")

    def same_number(actual, expected):
        if actual is None or expected is None:
            return actual is None and expected is None
        if isinstance(actual, bool) or not isinstance(actual, (int, float)):
            return False
        return math.isclose(float(actual), float(expected), rel_tol=1e-12, abs_tol=1e-12)

    for stage in ("TA", "FT"):
        metric = stages.get(stage)
        if not metric:
            errors.append(f"缺 {stage} agreement metrics")
            continue
        pairs = []
        for row in finals:
            if row.get("stage") != stage:
                continue
            pair = row.get("reviewer_decisions")
            if (isinstance(pair, list) and len(pair) == 2
                    and {p.get("reviewer_id") for p in pair} == reviewers
                    and all(p.get("decision") in ("include", "exclude", "unclear") for p in pair)):
                pairs.append(tuple(sorted(pair, key=lambda p: reviewer_order.index(p["reviewer_id"]))))
        recomputed = kappa_metric(pairs, stage)
        if metric.get("n_pairs") != recomputed["n_pairs"]:
            errors.append(f"{stage} n_pairs 与 final decisions 重算值不符")
        for key in ("observed_agreement", "expected_agreement", "kappa"):
            if not same_number(metric.get(key), recomputed[key]):
                errors.append(f"{stage} {key}={metric.get(key)!r} 与 final decisions 重算值 {recomputed[key]!r} 不符")
        for key in ("confusion_matrix", "marginals"):
            if metric.get(key) != recomputed[key]:
                errors.append(f"{stage} {key} 与 final decisions 重算值不符")
        if metric.get("kappa") is None and not nonempty_text(metric, "explanation"):
            errors.append(f"{stage} kappa=null 缺解释")
    screening = {
        "final_decisions": finals,
        "disagreement_matrix": disagreements,
        "agreement_metrics": metrics,
        "prisma_counts": counts,
        "protocol_audit": audit,
        "included_record_ids": included,
        "artifacts": {name: name for name in required},
    }
    return screening, included, errors


def validate_quality(quality, included):
    errors = []
    if not isinstance(quality, list):
        return ["quality_assessments 必须是列表"]
    by_record = {}
    for index, row in enumerate(quality):
        where = f"quality_assessments[{index}]"
        if not isinstance(row, dict):
            errors.append(f"{where} 必须是对象")
            continue
        rid = row.get("record_id")
        if rid not in included:
            errors.append(f"{where} 的 record_id={rid} 不在 FT final include 集合")
        if rid in by_record:
            errors.append(f"{where} 重复评价 {rid}")
        by_record[rid] = row
        for key in ("tool", "overall_rating", "impact_on_conclusions"):
            if not nonempty_text(row, key):
                errors.append(f"{where} 缺 {key}")
        dimensions = row.get("dimensions")
        if not isinstance(dimensions, list) or not dimensions:
            errors.append(f"{where} 缺逐维度质量评价")
            continue
        for dim in dimensions:
            if not isinstance(dim, dict) or not all(nonempty_text(dim, k) for k in
                    ("dimension", "rating", "justification", "evidence_location")):
                errors.append(f"{where} 每个维度均需 dimension/rating/justification/evidence_location")
    for rid in included:
        if rid not in by_record:
            errors.append(f"纳入研究 {rid} 缺质量评价")
    return errors


def validate_claims(claims, evidence, included, sources):
    errors = []
    source_by_id = {}
    if not isinstance(sources, list) or not sources:
        errors.append("sources 必须为非空来源注册表，且证据须以 source_id 回链")
    else:
        for index, row in enumerate(sources):
            where = f"sources[{index}]"
            if not isinstance(row, dict) or not nonempty_text(row, "source_id"):
                errors.append(f"{where} 缺 source_id")
                continue
            source_id = row["source_id"]
            if source_id in source_by_id:
                errors.append(f"重复 source_id={source_id}")
            if not any(nonempty_text(row, key) for key in
                       ("location", "path", "url", "uri", "source_locator")):
                errors.append(f"{where} 缺可访问 location/path/url/uri/source_locator")
            source_by_id[source_id] = row
    if not isinstance(claims, list) or not claims:
        errors.append("claims 必须为非空列表，且每条结论需证据链接")
    if not isinstance(evidence, list) or not evidence:
        errors.append("evidence_matrix 必须为非空列表")
        return errors
    if not isinstance(claims, list):
        claims = []
    evidence_by_id = {}
    for index, row in enumerate(evidence):
        if not isinstance(row, dict) or not nonempty_text(row, "evidence_id") or not nonempty_text(row, "record_id"):
            errors.append(f"evidence_matrix[{index}] 缺 evidence_id/record_id")
            continue
        if row["evidence_id"] in evidence_by_id:
            errors.append(f"重复 evidence_id={row['evidence_id']}")
        if row["record_id"] not in included:
            errors.append(f"证据 {row['evidence_id']} 未链接到 FT final include 研究")
        if not nonempty_text(row, "source_locator") or not isinstance(row.get("comparable_fields"), dict) or not row["comparable_fields"]:
            errors.append(f"证据 {row['evidence_id']} 缺 source_locator 或 comparable_fields")
        source_id = row.get("source_id")
        if not nonempty_text(row, "source_id"):
            errors.append(f"证据 {row['evidence_id']} 缺 source_id")
        elif source_id not in source_by_id:
            errors.append(f"证据 {row['evidence_id']} 引用未登记 source_id={source_id}")
        else:
            source_records = source_by_id[source_id].get("record_ids")
            if source_records is not None and (not isinstance(source_records, list)
                                               or row["record_id"] not in source_records):
                errors.append(f"证据 {row['evidence_id']} 的 record_id 不在来源 {source_id} 的 record_ids 中")
        evidence_by_id[row["evidence_id"]] = row
    evidenced_records = {row.get("record_id") for row in evidence if isinstance(row, dict)}
    for rid in included:
        if rid not in evidenced_records:
            errors.append(f"纳入研究 {rid} 缺证据矩阵记录")
    claim_ids = set()
    for index, row in enumerate(claims):
        where = f"claims[{index}]"
        if not isinstance(row, dict):
            errors.append(f"{where} 必须是对象")
            continue
        cid = row.get("claim_id")
        if not nonempty_text(row, "claim_id") or cid in claim_ids:
            errors.append(f"{where} claim_id 缺失或重复")
        claim_ids.add(cid)
        if not nonempty_text(row, "statement") or not nonempty_text(row, "claim_type"):
            errors.append(f"{where} 缺 statement/claim_type")
        links = row.get("evidence_links")
        if not isinstance(links, list) or not links:
            errors.append(f"{where} 无证据链接")
            continue
        for link in links:
            if not isinstance(link, dict) or link.get("record_id") not in included:
                errors.append(f"{where} 有无效 record_id 链接")
                continue
            ev = evidence_by_id.get(link.get("evidence_id"))
            if not ev or ev.get("record_id") != link.get("record_id"):
                errors.append(f"{where} evidence_id 与 record_id 不匹配")
        if row.get("claim_type") != "material_fact" and not nonempty_text(row, "uncertainty"):
            errors.append(f"{where} 为推断/建议时必须说明 uncertainty")
    return errors


def validate_search(search):
    if not isinstance(search, dict) or not isinstance(search.get("searches"), list) or not search["searches"]:
        return ["search_strategy.searches 不能为空"]
    errors = []
    for index, row in enumerate(search["searches"]):
        if not isinstance(row, dict):
            errors.append(f"searches[{index}] 必须是对象")
            continue
        for key in ("database", "query", "fields", "search_date", "limits"):
            if not nonempty_text(row, key):
                errors.append(f"searches[{index}] 缺可执行检索字段 {key}")
        if not nonempty_text(row, "intent"):
            errors.append(f"searches[{index}] 缺检索式意图 intent")
    return errors


def display(value):
    if value is None:
        return "未提供"
    if isinstance(value, str):
        return value
    return json.dumps(value, ensure_ascii=False, sort_keys=True)


def markdown_cell(value):
    return display(value).replace("|", "\\|").replace("\r", " ").replace("\n", "<br>")


def list_rows(value):
    return value if isinstance(value, list) else []


def dict_rows(value):
    return [row for row in list_rows(value) if isinstance(row, dict)]


def render_synthesis(case, result):
    """Render only supplied/validated fields; never infer scientific content."""
    status = result.get("status", "partial")
    lines = [
        "# 系统性文献综述：证据综合与复核", "",
        f"- case_id：`{case_identifier(case)}`",
        f"- 运行状态：**{status}**",
        "- 本报告由 `finalize_result.py` 从实际 result 字段确定性生成；脚本不补充科学判断。", "",
    ]
    if result.get("synthetic_notice"):
        lines.extend([f"> {result['synthetic_notice']}", ""])
    question = case.get("research_question", case.get("question"))
    lines.extend(["## 研究问题与主结果", "", f"**研究问题**：{display(question or '未在 case.json 单列；以实际 task.md 为准。')}", ""])
    review = result.get("review")
    if isinstance(review, dict):
        for key, value in review.items():
            lines.extend([f"### {key}", "", display(value), ""])
    else:
        lines.extend([display(review), ""])

    lines.extend(["## 检索策略", "",
                  "| 数据库/数据源 | 检索日期 | 字段 | 限制 | 完整检索式 | 意图 |",
                  "|---|---|---|---|---|---|"])
    search_strategy = result.get("search_strategy")
    searches = search_strategy.get("searches", []) if isinstance(search_strategy, dict) else []
    if not isinstance(searches, list):
        searches = []
    searches = dict_rows(searches)
    for row in searches:
        lines.append("| " + " | ".join(markdown_cell(row.get(key)) for key in
                     ("database", "search_date", "fields", "limits", "query", "intent")) + " |")
    if not searches:
        lines.append("| 未提供 | — | — | — | — | — |")

    screening = result.get("screening", {})
    if not isinstance(screening, dict):
        screening = {}
    lines.extend(["", "## 筛选与纳入集", "", f"纳入记录：`{display(screening.get('included_record_ids', []))}`", ""])
    counts = screening.get("prisma_counts", {})
    if not isinstance(counts, dict):
        counts = {}
    if counts:
        lines.extend(["| PRISMA 指标 | 数量 |", "|---|---:|"])
        for key, value in counts.items():
            lines.append(f"| {markdown_cell(key)} | {markdown_cell(value)} |")
    lines.extend(["", "逐条评审、分歧、协议审计及一致性见 `review.md`、`final_decisions.jsonl`、`disagreements.jsonl`、`agreement_metrics.json` 与 `protocol_audit.json`。", ""])

    lines.extend(["## 纳入研究质量评价", ""])
    for row in dict_rows(result.get("quality_assessments")):
        lines.extend([f"### {display(row.get('record_id'))}", "",
                      f"- 工具：{display(row.get('tool'))}",
                      f"- 总体评级：{display(row.get('overall_rating'))}",
                      f"- 对结论的影响：{display(row.get('impact_on_conclusions'))}", "",
                      "| 维度 | 评级 | 依据 | 来源定位 |", "|---|---|---|---|"])
        for dim in dict_rows(row.get("dimensions")):
            lines.append("| " + " | ".join(markdown_cell(dim.get(key)) for key in
                         ("dimension", "rating", "justification", "evidence_location")) + " |")
        lines.append("")

    lines.extend(["## 证据矩阵", "",
                  "| evidence_id | record_id | source_id | 原文定位 | 可比较字段 |",
                  "|---|---|---|---|---|"])
    for row in dict_rows(result.get("evidence_matrix")):
        lines.append("| " + " | ".join(markdown_cell(row.get(key)) for key in
                     ("evidence_id", "record_id", "source_id", "source_locator", "comparable_fields")) + " |")

    lines.extend(["", "## 综合结论与证据回链", ""])
    for row in dict_rows(result.get("claims")):
        links = [f"{link.get('record_id')}/{link.get('evidence_id')}"
                 for link in dict_rows(row.get("evidence_links"))]
        lines.extend([f"### {display(row.get('claim_id'))}", "",
                      display(row.get("statement")), "",
                      f"- 类型：`{display(row.get('claim_type'))}`",
                      f"- 证据链接：{display(links)}",
                      f"- 不确定性：{display(row.get('uncertainty'))}", ""])

    def add_list_section(title, value):
        lines.extend([f"## {title}", ""])
        rows = value if isinstance(value, list) else [value]
        if not rows or missing_value(value):
            lines.extend(["未提供。", ""])
            return
        for row in rows:
            lines.append(f"- {display(row)}")
        lines.append("")

    add_list_section("冲突证据", result.get("conflicts"))
    add_list_section("研究空白", result.get("research_gaps"))
    add_list_section("不确定性", result.get("uncertainty"))
    add_list_section("限制", result.get("limitations"))

    lines.extend(["## 来源注册表", "", "| source_id | 可访问位置 | 关联记录 | 说明 |", "|---|---|---|---|"])
    for row in dict_rows(result.get("sources")):
        location = next((row.get(key) for key in ("location", "path", "url", "uri", "source_locator")
                         if nonempty_text(row, key)), None)
        lines.append("| " + " | ".join(markdown_cell(value) for value in
                     (row.get("source_id"), location, row.get("record_ids"), row.get("note"))) + " |")
    lines.append("")
    if status != "complete" or result.get("validation_errors"):
        add_list_section("校验错误", result.get("validation_errors"))
    return "\n".join(lines).rstrip() + "\n"


def write_synthesis(out, case, result):
    result["synthesis_artifact"] = "synthesis.md"
    (out / "synthesis.md").write_text(render_synthesis(case, result), encoding="utf-8")


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--case", required=True)
    parser.add_argument("--output-dir", required=True)
    parser.add_argument("--values", help="JSON object merged into partial result; supplies review/contract fields")
    parser.add_argument("--quality")
    parser.add_argument("--claims")
    parser.add_argument("--evidence-matrix")
    parser.add_argument("--search-strategy")
    args = parser.parse_args(argv)
    out = Path(args.output_dir)
    result_path = out / "result.json"
    try:
        case = load_json(args.case)
        cid = case_identifier(case)
        result = load_json(result_path)
        if not isinstance(result, dict):
            raise ValueError("result.json 必须是对象")
        if args.values:
            values = load_json(args.values)
            if not isinstance(values, dict):
                raise ValueError("--values 必须是 JSON 对象")
            deep_merge(result, values)
        for arg, key, loader in (
            (args.quality, "quality_assessments", load_json),
            (args.claims, "claims", load_json),
            (args.evidence_matrix, "evidence_matrix", read_jsonl),
            (args.search_strategy, "search_strategy", load_json),
        ):
            if arg:
                result[key] = loader(arg)
        submitted_case_id = result.get("case_id")
        result["case_id"] = cid
        result["status"] = "partial"  # remains partial unless every check passes
        screening, included, errors = validate_screening(case, out)
        if screening:
            result["screening"] = screening
        errors.extend(validate_quality(result.get("quality_assessments"), included))
        errors.extend(validate_claims(result.get("claims"), result.get("evidence_matrix"), included,
                                      result.get("sources")))
        errors.extend(validate_search(result.get("search_strategy")))
        uncertainty = result.get("uncertainty")
        if missing_value(uncertainty):
            errors.append("uncertainty 不得为空；应列出冲突、偏倚、研究空白和无法确定项")
        for key in ("conflicts", "research_gaps"):
            if missing_value(result.get(key)):
                errors.append(f"{key} 不得为空；无发现也须说明检索范围与限制")
        fields = extract_contract_fields(case.get("output_contract", []))
        for path in fields:
            if missing_value(get_path(result, path)):
                errors.append(f"output_contract 字段未覆盖: {path}")
        if submitted_case_id != cid:
            errors.append(f"result case_id={submitted_case_id!r} 与输入 {cid!r} 不一致或缺失")
        if errors:
            result["validation_errors"] = sorted(set(errors))
            limits = result.get("limitations")
            if not isinstance(limits, list):
                limits = []
            limits.append("最终校验未通过；结果保持 partial，不得解释为已完成系统综述。")
            result["limitations"] = list(dict.fromkeys(limits))
            write_synthesis(out, case, result)
            write_json(result_path, result)
            for error in result["validation_errors"]:
                print(f"ERROR: {error}", file=sys.stderr)
            return 2
        result["status"] = "complete"
        result["validation_errors"] = []
        result["validation"] = {
            "contract_coverage": "passed", "contract_fields": fields,
            "case_id_match": True, "final_decision_traceability": "passed",
            "quality_assessment": "passed", "claim_evidence_links": "passed",
            "source_registry": "passed", "flow_recomputation": "passed",
            "agreement_recomputation": "passed", "uncertainty_present": True,
            "readable_synthesis": "synthesis.md",
        }
        write_synthesis(out, case, result)
        write_json(result_path, result)
        print(json.dumps({"status": "complete", "case_id": cid,
                          "contract_fields": len(fields), "included_records": included,
                          "result": str(result_path)}, ensure_ascii=False))
        return 0
    except (OSError, ValueError, json.JSONDecodeError) as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        try:
            if result_path.is_file():
                result = load_json(result_path)
                result["status"] = "partial"
                result["validation_errors"] = [str(exc)]
                write_json(result_path, result)
        except Exception:
            pass
        return 2


if __name__ == "__main__":
    sys.exit(main())
