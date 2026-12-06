#!/usr/bin/env python3
"""Compile only confirmed candidates into findings; retain every other decision."""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from audit_common import (
    COVERAGE_KEYS, DEFAULT_FIELDS, SYNTHETIC_BANNER, atomic_json, atomic_text,
    base_result, load_json, public_location, severity_level, utcnow,
)

FACET_LABELS = {
    "fact_check": "事实核验", "citation_support": "引用支持",
    "method_design": "方法设计", "statistical_reporting": "统计报告",
    "reasoning_chain": "论证链", "academic_norms": "学术规范",
    "cross_section": "跨章节对应",
}


def quote_block(text):
    return "\n".join("> " + line for line in str(text or "").splitlines())


def formal_finding(candidate):
    severity = dict(candidate["severity"])
    severity["level"] = severity_level(severity)
    return {
        "id": candidate["candidate_id"],
        "root_cause_id": candidate["root_cause_id"],
        "facet": candidate["facet"],
        "coverage_facets": candidate.get("coverage_facets", [candidate["facet"]]),
        "location": candidate["location"],
        "quote": candidate["quote"],
        "type": candidate["type"],
        "severity": severity,
        "rationale": candidate["verdict_reason"],
        "basis": {
            "allegation": candidate["allegation"],
            "author_role": candidate["author_role"],
            "context": candidate["context"],
            "evidence_spans": candidate["evidence_spans"],
            "innocent_reading": candidate["innocent_reading"],
            "counterevidence_check": candidate["counterevidence_check"],
            "alternative_rejection_basis": candidate["alternative_rejection_basis"],
            "adjudication": "confirmed",
        },
        "revision": candidate["revision"],
    }


def compact_decision(candidate):
    keys = [
        "candidate_id", "root_cause_id", "facet", "type", "location", "quote",
        "allegation", "author_role", "verdict", "original_verdict", "verdict_reason",
        "innocent_reading", "counterevidence_check", "pending_requirements",
        "quality_gate_decision", "quality_gate_reasons", "duplicate_of",
    ]
    return {key: candidate[key] for key in keys if key in candidate}


def render_finding(lines, finding):
    sev = finding["severity"]
    lines += [
        f"### {finding['id']}｜{finding['type']}｜{sev['level']}", "",
        f"- **root_cause_id**：`{finding['root_cause_id']}`",
        f"- **分面**：{FACET_LABELS[finding['facet']]}",
        f"- **位置**：{public_location(finding['location'])}",
        f"- **指控原文**：\n{quote_block(finding['quote'])}",
        f"- **指控与裁决理由**：{finding['rationale']}",
        f"- **上下文复核**：{finding['basis']['context']['scope_note']}",
        f"- **作者角色**：{finding['basis']['author_role']}",
        f"- **最强无辜解释**：{finding['basis']['innocent_reading']}",
        f"- **为何替代解释不成立**：{finding['basis']['alternative_rejection_basis']}",
        f"- **反证检查**：{finding['basis']['counterevidence_check']['summary']}",
        f"- **严重度三因素**：主结论影响={sev['main_conclusion_impact']}；可复现性影响={sev['reproducibility_impact']}；修复范围={sev['fixability']}。{sev['rationale']}",
        "- **逐条证据**：",
    ]
    for span in finding["basis"]["evidence_spans"]:
        lines.append(f"  - `{span['role']}` / `{span['passage_id']}` / {span.get('author_role', 'author')}：{span['relevance']}")
        lines.append(quote_block(span["quote"]))
    revision = finding["revision"]
    lines += [
        f"- **可执行修订**：对 `{revision.get('target_passage_id', finding['location']['passage_id'])}` 中下列 target_quote 执行 **{revision['action']}**：",
        quote_block(revision["target_quote"]),
    ]
    if revision["action"] == "request_evidence":
        lines.append(f"- **必须补充的证据**：{revision['required_evidence']}")
    else:
        lines += ["- **replacement_text**：", quote_block(revision.get("replacement_text", "")) if revision.get("replacement_text") else "  （空字符串：删除 target_quote）"]
    lines += [f"- **完成测试**：{revision['completion_test']}", ""]


def render_report(context, findings, candidates, coverage, document_review, status, uncertainties, gate):
    synthetic = bool(context.get("synthetic_example"))
    lines = [f"# 论文逻辑与论证审查报告：{context.get('case_id')}", ""]
    if synthetic:
        lines += [f"> **{SYNTHETIC_BANNER}**", ""]
    rejected = [c for c in candidates if c.get("verdict") == "rejected"]
    pending = [c for c in candidates if c.get("verdict") == "pending"]
    lines += [
        f"- **运行状态**：{status}",
        f"- **正式 findings**：{len(findings)}（仅 confirmed；允许为 0）",
        f"- **主动驳回**：{len(rejected)}；**待复核**：{len(pending)}",
        f"- **质量门**：{'通过' if gate.get('gate_passed') else '未通过'}；候选格式/覆盖错误 {gate.get('quality_failure_count', 0)} 项",
        f"- **逐段通读**：{document_review.get('status')}，{document_review.get('read_passages', 0)}/{document_review.get('total_passages', context.get('passage_count', 0))} passages",
        "", "## 覆盖矩阵", "",
        "| 分面 | 状态 | 说明 | 覆盖 passage 数 |", "| --- | --- | --- | ---: |",
    ]
    for facet in COVERAGE_KEYS:
        entry = coverage[facet]
        note = str(entry.get("note", "")).replace("|", "\\|").replace("\n", " ")
        lines.append(f"| {FACET_LABELS[facet]} | {entry['status']} | {note} | {len(entry.get('passage_ids', []))} |")
    lines += ["", "## 正式 findings（经对抗式裁决）", ""]
    if not findings:
        lines += ["没有候选同时通过指控证据、上下文、无辜解释、反证、裁决与修订质量门；不凑数。", ""]
    for finding in findings:
        render_finding(lines, finding)
    lines += ["## 被驳回候选（不进入正式 findings）", ""]
    if not rejected:
        lines += ["无。", ""]
    for candidate in rejected:
        lines += [
            f"### {candidate.get('candidate_id')}｜rejected", "",
            f"- **位置**：{public_location(candidate.get('location'))}",
            f"- **原指控**：{candidate.get('allegation', '')}",
            f"- **作者角色**：{candidate.get('author_role', '')}",
            f"- **最强无辜解释**：{candidate.get('innocent_reading', '')}",
            f"- **驳回依据**：{candidate.get('verdict_reason', '')}",
            f"- **反证检查**：{candidate.get('counterevidence_check', {}).get('summary', '')}", "",
        ]
    lines += ["## 待复核候选（不进入正式 findings）", ""]
    if not pending:
        lines += ["无。", ""]
    for candidate in pending:
        lines += [
            f"### {candidate.get('candidate_id')}｜pending", "",
            f"- **位置**：{public_location(candidate.get('location'))}",
            f"- **原指控**：{candidate.get('allegation', '')}",
            f"- **当前裁决理由**：{candidate.get('verdict_reason', '')}",
            f"- **仍缺材料/下一步**：",
        ]
        for requirement in candidate.get("pending_requirements", []):
            lines.append(f"  - {requirement}")
        lines.append("")
    lines += ["## 材料、抽取界限与不确定性", ""]
    for material in context.get("materials", []):
        lines.append(f"- `{material.get('source')}`：{material.get('status')}；{material.get('detail')}；passages={material.get('passage_count', 0)}")
    if context.get("missing_core_sections"):
        lines.append("- 未识别核心章节标题：" + ", ".join(context["missing_core_sections"]) + "；未猜测缺失内容。")
    for item in uncertainties:
        lines.append(f"- {item}")
    lines += ["", "## 方法边界", "",
              "本报告只交付通过对抗式裁决的问题；rejected 是反误报记录，pending 是材料或质量缺口。未进行查重、语言润色、参考文献格式评价或原始数据复算。", ""]
    return "\n".join(lines)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--work", default="/app/work")
    parser.add_argument("--output", default="/app/output")
    parser.add_argument("--contract-values", help="可选：自定义 output_contract 字段的 JSON object")
    args = parser.parse_args()
    work, output = Path(args.work), Path(args.output)
    output.mkdir(parents=True, exist_ok=True)
    try:
        context = load_json(work / "case_context.json")
        candidates = load_json(work / "gated_adjudications.json")["candidates"]
        coverage_document = load_json(work / "coverage.json")
        coverage = coverage_document["coverage"]
        document_review = coverage_document.get("document_review", {"status": "not_checked", "read_passage_ids": []})
        gate = load_json(work / "gate_summary.json")
        passage_sources = {}
        with (work / "passages.jsonl").open("r", encoding="utf-8", errors="replace") as handle:
            for line in handle:
                if line.strip():
                    passage = json.loads(line)
                    passage_sources[passage.get("passage_id")] = passage.get("source")
        for facet in COVERAGE_KEYS:
            if facet not in coverage:
                raise ValueError(f"coverage 缺 {facet}")
    except Exception as exc:
        print(f"finalize 无法读取完整裁决产物：{type(exc).__name__}: {exc}；保留 init 的 partial。", file=sys.stderr)
        return 2

    findings = [formal_finding(c) for c in candidates if c.get("verdict") == "confirmed"]
    rejected = [compact_decision(c) for c in candidates if c.get("verdict") == "rejected"]
    pending = [compact_decision(c) for c in candidates if c.get("verdict") == "pending"]
    uncertainties = list(context.get("uncertainty", []))
    for candidate in pending:
        uncertainties.append(f"{candidate.get('candidate_id')} pending：{candidate.get('verdict_reason')}")
    for facet in COVERAGE_KEYS:
        if coverage[facet]["status"] in {"pending", "not_checked"}:
            uncertainties.append(f"覆盖项 {facet}={coverage[facet]['status']}：{coverage[facet].get('note', '')}")
    if document_review.get("status") != "pass":
        uncertainties.append(f"逐段通读状态 {document_review.get('status')}：{document_review.get('note', '')}")
    if not gate.get("gate_passed"):
        uncertainties.append("质量门存在错误；相关候选已降为 pending，运行状态不能为 complete。")

    raw_for_contract = {"case_id": context.get("case_id", "unknown"),
                        "output_contract": context.get("original_output_contract")}
    result = base_result(raw_for_contract)
    contract_values_path = Path(args.contract_values) if args.contract_values else work / "contract_values.json"
    if contract_values_path.exists():
        try:
            extra = load_json(contract_values_path)
            if not isinstance(extra, dict):
                raise ValueError("contract_values.json 必须是 object")
            for key, value in extra.items():
                if key in result and key not in DEFAULT_FIELDS:
                    result[key] = value
                    result["null_reasons"].pop(key, None)
        except Exception as exc:
            uncertainties.append(f"contract_values 未采用：{exc}")

    complete = (
        gate.get("gate_passed") is True and not pending
        and document_review.get("status") == "pass"
        and all(coverage[f]["status"] in {"pass", "issues"} for f in COVERAGE_KEYS)
        and context.get("extraction_complete") is True
        and all(value is not None for key, value in result.items() if key not in {"null_reasons", "status"})
    )
    status = "complete" if complete else "partial"
    events = [
        "init_audit：先写 partial，再抽取 passages 并登记材料限制。",
        "Agent：逐条给出指控、上下文、最强无辜解释、反证检查与裁决。",
        f"adjudicate：confirmed={len(findings)}，rejected={len(rejected)}，pending={len(pending)}；root_cause_id 已去重。",
        "finalize：仅 confirmed 编译为正式 findings；所有其他候选保留在报告与 audit_trail。",
    ]
    report = render_report(context, findings, candidates, coverage, document_review, status, uncertainties, gate)
    used_by_source = {}
    for candidate in candidates:
        location = candidate.get("location") or {}
        source = location.get("source")
        pid = location.get("passage_id")
        if source and pid:
            used_by_source.setdefault(source, []).append(pid)
        spans = candidate.get("evidence_spans") if isinstance(candidate.get("evidence_spans"), list) else []
        for span in spans:
            if isinstance(span, dict) and span.get("passage_id"):
                span_source = passage_sources.get(span["passage_id"], source or "未知来源")
                used_by_source.setdefault(span_source, []).append(span["passage_id"])
    sources = []
    for material in context.get("materials", []):
        item = dict(material)
        item["audited_passage_ids"] = sorted(set(used_by_source.get(material.get("source"), [])))
        sources.append(item)
    result.update({
        "case_id": context.get("case_id"), "status": status,
        "review_report": report, "findings": findings, "sources": sources,
        "uncertainty": uncertainties, "change_log": events,
        "coverage": coverage, "document_review": document_review,
        "coverage_summary": coverage_document.get("summary", ""),
        "rejected_candidates": rejected, "pending_candidates": pending,
        "quality_gate": gate, "null_reasons": result.get("null_reasons", {}),
        "generated_at": utcnow(),
    })
    if context.get("synthetic_example"):
        result["synthetic_example"] = True
        result["disclaimer"] = SYNTHETIC_BANNER
    atomic_json(output / "result.json", result)
    atomic_text(output / "review_report.md", report)
    atomic_json(output / "audit_trail.json", {
        "schema_version": "evidence-audit-controller/1",
        "case_id": context.get("case_id"), "status": status,
        "synthetic_example": bool(context.get("synthetic_example")),
        "disclaimer": SYNTHETIC_BANNER if context.get("synthetic_example") else None,
        "extraction": {"materials": context.get("materials", []),
                       "section_presence": context.get("section_presence", {}),
                       "missing_core_sections": context.get("missing_core_sections", []),
                       "passage_count": context.get("passage_count", 0)},
        "candidate_decisions": candidates, "coverage": coverage,
        "document_review": document_review,
        "quality_gate": gate, "uncertainty": uncertainties, "change_log": events,
        "generated_at": utcnow(),
    })
    print(json.dumps({"status": status, "findings": len(findings),
                      "rejected": len(rejected), "pending": len(pending),
                      "gate_passed": gate.get("gate_passed"),
                      "output": str(output)}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
