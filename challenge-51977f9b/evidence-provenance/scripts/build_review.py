#!/usr/bin/env python3
"""仅格式化 Agent 提供的综述内容与已验证证据，不生成或改写科研事实。"""

import argparse
import json
import sys
from pathlib import Path

from common import ToolError, as_list, load_json, write_json, write_text


def md(value):
    if value is None:
        return "未提供"
    if not isinstance(value, (str, int, float, bool)):
        value = json.dumps(value, ensure_ascii=False, sort_keys=True)
    return str(value).replace("|", "\\|").replace("\r", "").replace("\n", "<br>")


def table(headers, rows):
    lines = ["| " + " | ".join(headers) + " |", "|" + "|".join(["---"] * len(headers)) + "|"]
    lines.extend("| " + " | ".join(md(cell) for cell in row) + " |" for row in rows)
    return "\n".join(lines)


def require_list(data, key):
    value = data.get(key)
    if not isinstance(value, list):
        raise ToolError(f"review input.{key} 必须是数组")
    return value


def render(review_input, evidence_report, identity_report):
    claims = require_list(review_input, "claims")
    if not claims:
        raise ToolError("至少提供一条 claim；没有证据支持的结论应写入 uncertainty，而非 claims")
    evidence = evidence_report.get("evidence", [])
    evidence_by_id = {item.get("evidence_id"): item for item in evidence}
    claim_ids = set()
    for claim in claims:
        if not isinstance(claim, dict):
            raise ToolError("每条 claim 必须是对象")
        for key in ("claim_id", "text", "claim_strength"):
            if not isinstance(claim.get(key), str) or not claim.get(key).strip():
                raise ToolError(f"claim 缺少非空 {key}")
        if claim["claim_id"] in claim_ids:
            raise ToolError(f"claim_id 重复: {claim['claim_id']}")
        claim_ids.add(claim["claim_id"])
        linked = claim.get("evidence_ids")
        if not isinstance(linked, list) or not linked:
            raise ToolError(f"{claim['claim_id']}: evidence_ids 必须是非空数组")
        for evidence_id in linked:
            unit = evidence_by_id.get(evidence_id)
            if unit is None or unit.get("verification_status") != "verified":
                raise ToolError(f"{claim['claim_id']}: 未找到已验证证据 {evidence_id}")
            if unit.get("claim_id") != claim["claim_id"]:
                raise ToolError(f"{evidence_id}: claim_id 与 {claim['claim_id']} 不一致")
            if unit.get("claim_strength") != claim["claim_strength"]:
                raise ToolError(f"{evidence_id}: claim_strength 与 claim 不一致")

    lines = []
    if review_input.get("synthetic") is True:
        lines.extend(["> **合成示例 / synthetic, illustrative：全部内容均为虚构，不是真实研究结论。**", ""])
    lines.extend([f"# {review_input.get('review_title', '证据综述')}", ""])
    lines.extend(["## 研究问题拆解", ""])
    lines.append(table(["要素", "预设内容"], [[x.get("element"), x.get("value")] for x in require_list(review_input, "question_decomposition")]))
    lines.extend(["", "## 可执行检索协议", ""])
    searches = review_input.get("search_protocol", {})
    lines.append(table(
        ["数据库/平台", "字段", "检索式", "日期", "限制", "意图"],
        [[x.get("database"), x.get("fields"), x.get("query"), x.get("search_date"), x.get("limits"), x.get("intent")]
         for x in as_list(searches.get("searches"))],
    ))
    if searches.get("empty_result_plan"):
        lines.extend(["", f"**空检索处置：** {searches['empty_result_plan']}"])
    lines.extend(["", "## 第一轮：题录筛选", ""])
    lines.append(table(
        ["record_id", "决定", "条款", "理由", "判定人"],
        [[x.get("record_id"), x.get("decision"), x.get("criterion"), x.get("reason"), x.get("reviewer")]
         for x in require_list(review_input, "title_screening")],
    ))
    lines.extend(["", "## 第二轮：全文筛选", ""])
    lines.append(table(
        ["record_id", "决定", "条款", "理由", "判定人"],
        [[x.get("record_id"), x.get("decision"), x.get("criterion"), x.get("reason"), x.get("reviewer")]
         for x in require_list(review_input, "full_text_screening")],
    ))
    lines.extend(["", "## 质量评价", ""])
    for item in require_list(review_input, "quality_assessment"):
        lines.append(f"### {md(item.get('source_id'))}：{md(item.get('overall'))}")
        lines.append(f"工具/量表：{md(item.get('tool'))}")
        lines.append(table(
            ["维度", "判断", "依据位置"],
            [[d.get("dimension"), d.get("judgement"), d.get("basis_locator")]
             for d in as_list(item.get("dimensions"))],
        ))
        lines.append(f"对综合的影响：{md(item.get('effect_on_synthesis'))}")
        lines.append("")
    lines.extend(["## 题录身份审计", ""])
    lines.append(json.dumps(identity_report.get("summary", {}), ensure_ascii=False))
    lines.extend(["", "审计只核查身份与冲突，不以模糊题名合并题录。", "", "## 关键论断与逐字证据", ""])
    for claim in claims:
        lines.append(f"### {claim['claim_id']}（{claim['claim_strength']}）")
        lines.append(claim["text"])
        lines.append("")
        for evidence_id in claim["evidence_ids"]:
            unit = evidence_by_id[evidence_id]
            loc = unit["locator"]
            lines.append(f"- **{evidence_id}** · source_id=`{unit['source_id']}` · 文件=`{unit['source_file']}` · 页={loc['page']} · chars=[{loc['start']},{loc['end']})")
            lines.append(f"  > {unit['quote']}")
        lines.append("")
    lines.extend(["## 不确定性与研究空白", ""])
    uncertainty = collect_uncertainty(review_input, evidence_report, identity_report)
    lines.extend(f"- {item}" if isinstance(item, str) else f"- {json.dumps(item, ensure_ascii=False)}" for item in uncertainty)
    for gap in as_list(review_input.get("research_gaps")):
        lines.append(f"- 研究空白：{gap}")
    lines.extend(["", "## 变更记录", ""])
    lines.extend(f"- {item}" for item in as_list(review_input.get("change_records")))
    lines.append("")
    return "\n".join(lines)


def collect_uncertainty(review_input, evidence_report, identity_report):
    items = []
    for item in as_list(review_input.get("uncertainty")):
        if item not in items:
            items.append(item)
    for unit in as_list(evidence_report.get("evidence")):
        for item in as_list(unit.get("required_uncertainty")):
            if item not in items:
                items.append(item)
    for conflict in as_list(identity_report.get("conflicts")):
        item = f"{conflict.get('conflict_id')}: 未解决题录冲突 {conflict.get('type')}；相关论断须限定并人工核验"
        if item not in items:
            items.append(item)
    return items


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--case", required=True)
    parser.add_argument("--review-input", required=True)
    parser.add_argument("--sources", required=True)
    parser.add_argument("--identity-audit", required=True)
    parser.add_argument("--evidence", required=True)
    parser.add_argument("--result", required=True, help="result_tool.py init 已生成的 partial 骨架；原地更新")
    parser.add_argument("--patch", help="自定义契约字段值 JSON；不得覆盖 case_id/status")
    parser.add_argument("--review", required=True, help="Markdown 输出路径")
    args = parser.parse_args(argv)
    try:
        case = load_json(args.case, "case")
        review_input = load_json(args.review_input, "综述输入")
        source_payload = load_json(args.sources, "来源目录")
        identity = load_json(args.identity_audit, "身份审计")
        evidence = load_json(args.evidence, "证据验证报告")
        result = load_json(args.result, "result 骨架")
        if not isinstance(result, dict) or not isinstance(case, dict):
            raise ToolError("case 与 result 必须是对象")
        if result.get("case_id") != case.get("case_id"):
            raise ToolError("result.case_id 与 case.case_id 不一致")
        if not evidence.get("ok"):
            raise ToolError("证据报告存在失败项；保留 partial，不得排版为已验证综述")
        text = render(review_input, evidence, identity)
        write_text(args.review, text)

        sources = source_payload.get("sources") if isinstance(source_payload, dict) else source_payload
        values = {
            "review": text,
            "review_markdown": text,
            "sources": sources,
            "claims": review_input["claims"],
            "conclusions": review_input["claims"],
            "evidence": evidence["evidence"],
            "evidence_matrix": evidence["evidence"],
            "uncertainty": collect_uncertainty(review_input, evidence, identity),
            "research_question": case.get("research_question"),
            "search_protocol": review_input.get("search_protocol"),
            "title_screening": review_input.get("title_screening"),
            "full_text_screening": review_input.get("full_text_screening"),
            "quality_assessment": review_input.get("quality_assessment"),
            "research_gaps": review_input.get("research_gaps", []),
        }
        for key, value in values.items():
            if key in result:
                result[key] = value
        if args.patch:
            patch = load_json(args.patch, "result patch")
            if not isinstance(patch, dict):
                raise ToolError("result patch 必须是对象")
            protected = {
                "case_id", "status", "review", "review_markdown", "sources", "claims",
                "conclusions", "evidence", "evidence_matrix", "uncertainty", "research_question",
                "search_protocol", "title_screening", "full_text_screening", "quality_assessment",
                "research_gaps", "change_records",
            }
            forbidden = sorted(protected.intersection(patch))
            if forbidden:
                raise ToolError(f"patch 仅用于自定义契约字段，不得覆盖核心字段: {forbidden}")
            result.update(patch)
        result["status"] = "partial"
        records = result.get("change_records")
        if not isinstance(records, list):
            records = []
        records.extend(as_list(review_input.get("change_records")))
        records.append("build_review.py: 已格式化输入内容；未生成科研事实，状态保持 partial，等待最终校验")
        result["change_records"] = records
        write_json(args.result, result)
        print(json.dumps({"ok": True, "review": str(Path(args.review)), "result": str(Path(args.result)), "status": "partial"}, ensure_ascii=False))
        return 0
    except ToolError as exc:
        print(json.dumps({"ok": False, "error": str(exc)}, ensure_ascii=False), file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
