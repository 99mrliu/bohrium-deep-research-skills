#!/usr/bin/env python3
"""Render an agent-authored multi-document semantic record without dependencies.

This program deliberately does not parse PDFs, infer findings, normalize numbers,
pool results, or create scientific claims. It validates and presents the record.
"""
from __future__ import annotations

import argparse
import html
import itertools
import json
import re
import sys
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional, Tuple

VERSION = "1.0.0"
FIELDS = (
    "research_object",
    "data_source",
    "method",
    "conditions",
    "metrics",
    "conclusions",
    "limitations",
)
FIELD_LABELS = {
    "research_object": "研究对象",
    "data_source": "数据来源",
    "method": "方法",
    "conditions": "实验条件",
    "metrics": "评价指标",
    "conclusions": "主要结论",
    "limitations": "局限性",
}
DIMENSIONS = ("task", "metric", "units", "material", "pollutant", "budget")
DIMENSION_LABELS = {
    "task": "任务",
    "metric": "指标口径",
    "units": "单位",
    "material": "材料",
    "pollutant": "污染物",
    "budget": "预算/剂量/时长",
}
CELL_STATUSES = {"reported", "not_reported", "unclear"}
COMPARABILITY_STATUSES = {"comparable", "not_comparable", "unclear"}
OVERALL_STATUSES = {
    "comparable",
    "partially_comparable",
    "noncomparable",
    "insufficient_evidence",
}
RELATIONSHIPS = {
    "consistent",
    "partially_consistent",
    "conflict",
    "noncomparable",
    "insufficient_evidence",
}
STATUS_LABELS = {
    "reported": "已报告",
    "not_reported": "未报告",
    "unclear": "不清楚",
    "comparable": "可比",
    "partially_comparable": "部分可比",
    "not_comparable": "不可比",
    "noncomparable": "不可比",
    "insufficient_evidence": "证据不足",
    "consistent": "一致",
    "partially_consistent": "部分一致",
    "conflict": "冲突",
    "success": "成功",
    "partial": "部分完成",
}
DEFAULT_CONTRACT = {
    "status": "",
    "sources": [],
    "uncertainty": [],
    "change_records": [],
    "html": "",
    "matrix": "",
    "review": "",
    "evidence": "",
    "comparability": [],
    "conflicts": [],
}


def dct(value: Any) -> Dict[str, Any]:
    return value if isinstance(value, dict) else {}


def lst(value: Any) -> List[Any]:
    return value if isinstance(value, list) else []


def txt(value: Any) -> str:
    if value is None:
        return ""
    if isinstance(value, str):
        return value
    if isinstance(value, (int, float, bool)):
        return str(value)
    return json.dumps(value, ensure_ascii=False, sort_keys=True)


def read_json(path: Path, label: str, issues: List[Dict[str, str]]) -> Dict[str, Any]:
    try:
        with path.open("r", encoding="utf-8") as handle:
            value = json.load(handle)
        if not isinstance(value, dict):
            issues.append(issue("error", label, "JSON 顶层必须是 object。"))
            return {}
        return value
    except FileNotFoundError:
        issues.append(issue("error", label, f"文件不存在：{path.name}"))
    except (OSError, UnicodeError, json.JSONDecodeError) as exc:
        issues.append(issue("error", label, f"无法读取 UTF-8 JSON：{exc}"))
    return {}


def issue(severity: str, path: str, message: str) -> Dict[str, str]:
    return {"severity": severity, "path": path, "message": message}


def esc(value: Any) -> str:
    return html.escape(txt(value), quote=True)


def md(value: Any) -> str:
    return (
        txt(value)
        .replace("&", "&amp;")
        .replace("<", "&lt;")
        .replace(">", "&gt;")
        .replace("|", "\\|")
        .replace("\r\n", " ")
        .replace("\n", " ")
        .strip()
    )


def slug(value: Any) -> str:
    result = re.sub(r"[^A-Za-z0-9_.:-]+", "-", txt(value)).strip("-")
    return result or "item"


def case_identifier(case: Dict[str, Any]) -> str:
    return txt(case.get("case_id"))


def declared_documents(workorder: Dict[str, Any]) -> List[Dict[str, str]]:
    raw = []
    for key in ("documents", "papers", "source_documents"):
        if isinstance(workorder.get(key), list):
            raw = workorder[key]
            break
    documents = []
    seen = set()
    for index, item in enumerate(raw):
        item = dct(item)
        doc_id = txt(
            item.get("document_id")
            or item.get("source_document_id")
            or item.get("id")
        )
        if not doc_id:
            doc_id = f"undeclared-{index + 1}"
        if doc_id in seen:
            continue
        seen.add(doc_id)
        documents.append(
            {
                "document_id": doc_id,
                "title": txt(item.get("title") or item.get("name") or doc_id),
                "path": txt(item.get("path") or item.get("file") or item.get("filename")),
            }
        )
    return documents


def semantic_documents(synthesis: Dict[str, Any]) -> List[Dict[str, Any]]:
    return [dct(item) for item in lst(synthesis.get("documents"))]


def validate_citation(
    citation: Any,
    path: str,
    declared_ids: set,
    issues: List[Dict[str, str]],
    expected_document: str = "",
) -> None:
    citation = dct(citation)
    source = txt(citation.get("source_document_id"))
    if not source:
        issues.append(issue("error", path + ".source_document_id", "来源文档 ID 不能为空。"))
    elif source not in declared_ids:
        issues.append(issue("error", path + ".source_document_id", f"来源 {source!r} 不在工单声明中。"))
    if expected_document and source and source != expected_document:
        issues.append(
            issue(
                "error",
                path + ".source_document_id",
                f"错来源：单元格属于 {expected_document!r}，却引用 {source!r}。",
            )
        )
    for key in ("paragraph_id", "quote", "locator"):
        if not txt(citation.get(key)).strip():
            issues.append(issue("error", path + "." + key, f"{key} 必须是非空字符串；未报告项也须给出检索范围定位。"))


def pair_key(ids: Iterable[Any]) -> Tuple[str, str]:
    values = sorted(txt(item) for item in ids)
    return (values[0], values[1]) if len(values) == 2 else ("", "")


def validate(
    case: Dict[str, Any],
    workorder: Dict[str, Any],
    synthesis: Dict[str, Any],
    declared: List[Dict[str, str]],
    issues: List[Dict[str, str]],
) -> None:
    case_id = case_identifier(case)
    if not case:
        issues.append(issue("error", "case", "case.json 缺失或无效。"))
    if not case_id:
        issues.append(issue("error", "case.case_id", "必须保留实际非空 case_id，不使用 id 或占位符替代。"))
    if not isinstance(case.get("output_contract"), dict) or not case.get("output_contract"):
        issues.append(issue("error", "case.output_contract", "原始 output_contract 必须是非空对象；默认合同只用于诚实 partial 交付。"))
    if not workorder:
        issues.append(issue("error", "workorder", "comparison-workorder.json 缺失或无效。"))
    if not synthesis:
        issues.append(issue("error", "synthesis", "synthesis.json 缺失或无效；渲染器不会代填论文语义。"))
        return
    if txt(synthesis.get("case_id")) != case_id:
        issues.append(issue("error", "synthesis.case_id", "语义记录 case_id 与实际 case 不一致。"))
    if not declared:
        issues.append(issue("error", "workorder.documents", "工单未声明 documents/papers/source_documents。"))
    declared_ids = {doc["document_id"] for doc in declared}
    docs = semantic_documents(synthesis)
    semantic_ids = [txt(doc.get("document_id")) for doc in docs]
    semantic_id_set = set(semantic_ids)
    if len(semantic_ids) != len(semantic_id_set):
        issues.append(issue("error", "synthesis.documents", "语义记录包含重复 document_id。"))
    for doc_id in sorted(declared_ids - semantic_id_set):
        issues.append(issue("error", "synthesis.documents", f"缺少声明论文 {doc_id}。"))
    for doc_id in sorted(semantic_id_set - declared_ids):
        issues.append(issue("error", "synthesis.documents", f"包含未声明论文 {doc_id}。"))
    for doc_index, doc in enumerate(docs):
        doc_id = txt(doc.get("document_id"))
        base = f"synthesis.documents[{doc_index}]"
        if not doc_id:
            issues.append(issue("error", base + ".document_id", "document_id 不能为空。"))
        fields = dct(doc.get("fields"))
        for field in FIELDS:
            cells = lst(fields.get(field))
            if not cells:
                issues.append(issue("error", f"{base}.fields.{field}", "七字段均须至少有一个证据单元格。"))
            for cell_index, raw_cell in enumerate(cells):
                path = f"{base}.fields.{field}[{cell_index}]"
                cell = dct(raw_cell)
                status = txt(cell.get("status"))
                if status not in CELL_STATUSES:
                    issues.append(issue("error", path + ".status", f"非法单元格状态 {status!r}。"))
                if status == "reported" and not txt(cell.get("value")).strip():
                    issues.append(issue("error", path + ".value", "reported 单元格的 value 不能为空。"))
                if status == "not_reported" and cell.get("value") is not None:
                    issues.append(issue("error", path + ".value", "not_reported 的 value 必须为 null。"))
                validate_citation(cell, path, declared_ids, issues, doc_id)
    comparisons = [dct(item) for item in lst(synthesis.get("comparability"))]
    seen_pairs = set()
    expected_pairs = set(itertools.combinations(sorted(declared_ids), 2))
    for index, comparison in enumerate(comparisons):
        base = f"synthesis.comparability[{index}]"
        pair = pair_key(lst(comparison.get("document_ids")))
        if not all(pair) or any(doc_id not in declared_ids for doc_id in pair):
            issues.append(issue("error", base + ".document_ids", "必须恰好包含两篇已声明论文。"))
            continue
        if pair in seen_pairs:
            issues.append(issue("error", base + ".document_ids", f"重复论文对 {pair}。"))
        seen_pairs.add(pair)
        if txt(comparison.get("overall")) not in OVERALL_STATUSES:
            issues.append(issue("error", base + ".overall", "非法总体可比性。"))
        if not txt(comparison.get("explanation")).strip():
            issues.append(issue("error", base + ".explanation", "须解释总体可比性。"))
        dimensions = dct(comparison.get("dimensions"))
        for dimension in DIMENSIONS:
            entry = dct(dimensions.get(dimension))
            path = f"{base}.dimensions.{dimension}"
            if txt(entry.get("status")) not in COMPARABILITY_STATUSES:
                issues.append(issue("error", path + ".status", "非法或缺失六维可比性状态。"))
            if not txt(entry.get("rationale")).strip():
                issues.append(issue("error", path + ".rationale", "六维判断均须给出理由。"))
            evidence = lst(entry.get("evidence"))
            if not evidence:
                issues.append(issue("error", path + ".evidence", "六维判断均须至少一条定位证据。"))
            for evidence_index, citation in enumerate(evidence):
                validate_citation(citation, f"{path}.evidence[{evidence_index}]", declared_ids, issues)
    for pair in sorted(expected_pairs - seen_pairs):
        issues.append(issue("error", "synthesis.comparability", f"缺少论文对 {pair} 的六维比较。"))
    relations = [dct(item) for item in lst(synthesis.get("relations"))]
    relation_pairs = set()
    for index, relation in enumerate(relations):
        base = f"synthesis.relations[{index}]"
        relationship = txt(relation.get("relationship"))
        if relationship not in RELATIONSHIPS:
            issues.append(issue("error", base + ".relationship", f"非法结论关系 {relationship!r}；允许值仅五类。"))
        pair = pair_key(lst(relation.get("document_ids")))
        if not all(pair) or any(doc_id not in declared_ids for doc_id in pair):
            issues.append(issue("error", base + ".document_ids", "结论关系必须关联两篇已声明论文。"))
        else:
            relation_pairs.add(pair)
        for key in ("topic", "rationale"):
            if not txt(relation.get(key)).strip():
                issues.append(issue("error", base + "." + key, f"{key} 不能为空。"))
        evidence = lst(relation.get("evidence"))
        if not evidence:
            issues.append(issue("error", base + ".evidence", "关系判断必须引用原文证据。"))
        for evidence_index, citation in enumerate(evidence):
            validate_citation(citation, f"{base}.evidence[{evidence_index}]", declared_ids, issues)
        for diff_index, raw_diff in enumerate(lst(relation.get("condition_differences"))):
            diff = dct(raw_diff)
            path = f"{base}.condition_differences[{diff_index}]"
            if not txt(diff.get("explanation")).strip():
                issues.append(issue("error", path + ".explanation", "条件差异解释不能为空。"))
            for evidence_index, citation in enumerate(lst(diff.get("evidence"))):
                validate_citation(citation, f"{path}.evidence[{evidence_index}]", declared_ids, issues)
    for pair in sorted(expected_pairs - relation_pairs):
        issues.append(issue("error", "synthesis.relations", f"缺少论文对 {pair} 的结论关系。"))
    synthesis_q = dct(synthesis.get("quantitative_synthesis"))
    if synthesis_q.get("status") != "not_performed":
        issues.append(issue("error", "synthesis.quantitative_synthesis.status", "本渲染器仅接受 not_performed，不执行自动池化或定量合并。"))


def blank_like(template: Any) -> Any:
    if isinstance(template, dict) and "type" in template:
        kind = template.get("type")
        return {"string": "", "array": [], "object": {}, "boolean": False}.get(kind, None)
    if isinstance(template, str):
        return ""
    if isinstance(template, list):
        return []
    if isinstance(template, dict):
        return {}
    if isinstance(template, bool):
        return False
    if isinstance(template, (int, float)):
        return None
    return ""


def field_kind(normalized: str) -> str:
    if normalized in {"status", "state", "runstatus", "resultstatus"}:
        return "status"
    if normalized in {"sources", "source", "sourcelist", "references", "documents"}:
        return "sources"
    if normalized in {"uncertainty", "uncertainties", "uncertaintynotes", "unknowns"}:
        return "uncertainty"
    if normalized in {"changerecords", "changelog", "changerecord", "provenance"}:
        return "change_records"
    if normalized in {"html", "htmlpath", "reporthtml", "comparisonhtml", "htmlreport"}:
        return "html"
    if normalized in {"matrix", "matrixpath", "comparisonmatrix", "comparisonmatrixmarkdown", "markdownmatrix", "comparisontable"}:
        return "matrix"
    if normalized in {"answer", "report", "comparisonreport", "synthesis", "mainresult", "result", "results"}:
        return "report"
    if normalized in {"review", "reviewpath", "reviewqueue", "reviewqueuemarkdown", "reviewfile"}:
        return "review"
    if normalized in {"evidence", "evidencepath", "evidenceindex", "evidencejson", "evidenceindexjson"}:
        return "evidence"
    if normalized in {"comparability", "comparabilityresults", "comparisondimensions", "sixdimensioncomparability"}:
        return "comparability"
    if normalized in {"conflicts", "conflict", "conflictrecords", "contradictions", "conclusionconflicts"}:
        return "conflicts"
    if normalized in {"artifacts", "outputfiles", "deliverables"}:
        return "artifacts"
    return ""


def coerce_known(value: Any, template: Any) -> Any:
    kind = template.get("type") if isinstance(template, dict) and "type" in template else ""
    if not kind and template is not None:
        if isinstance(template, str):
            kind = "string"
        elif isinstance(template, list):
            kind = "array"
        elif isinstance(template, dict):
            kind = "object"
    if kind == "string" and not isinstance(value, str):
        return json.dumps(value, ensure_ascii=False)
    if kind == "array" and not isinstance(value, list):
        return [value]
    if kind == "object" and not isinstance(value, dict):
        return {"value": value}
    return value


def contract_items(contract: Dict[str, Any]) -> List[Tuple[str, Any]]:
    properties = contract.get("properties")
    if isinstance(properties, dict) and (contract.get("type") == "object" or "required" in contract):
        return list(properties.items())
    return list(contract.items())


def make_result(
    case: Dict[str, Any],
    status: str,
    sources: List[Dict[str, str]],
    uncertainty: List[str],
    changes: List[Dict[str, Any]],
    synthesis: Dict[str, Any],
) -> Tuple[Dict[str, Any], List[str]]:
    contract = case.get("output_contract")
    if not isinstance(contract, dict) or not contract:
        contract = dict(DEFAULT_CONTRACT)
    relations = [dct(item) for item in lst(synthesis.get("relations"))]
    known = {
        "status": status,
        "sources": sources,
        "uncertainty": uncertainty,
        "change_records": changes,
        "html": "comparison.html",
        "matrix": "comparison-matrix.md",
        "report": "comparison-matrix.md",
        "review": "review-queue.md",
        "evidence": "evidence-index.json",
        "comparability": lst(synthesis.get("comparability")),
        "conflicts": [rel for rel in relations if rel.get("relationship") == "conflict"],
        "artifacts": ["comparison.html", "comparison-matrix.md", "review-queue.md", "evidence-index.json", "result.json"],
    }
    result: Dict[str, Any] = {"case_id": case_identifier(case)}
    unmapped = []
    for key, template in contract_items(contract):
        if key == "case_id":
            continue
        normalized = re.sub(r"[^a-z0-9]", "", key.lower())
        kind = field_kind(normalized)
        if kind:
            result[key] = coerce_known(known[kind], template)
        else:
            result[key] = blank_like(template)
            unmapped.append(key)
    return result, unmapped


def citation_entry(
    citation: Dict[str, Any],
    evidence_id: str,
    context: str,
    document_id: str = "",
    field: str = "",
    status: str = "",
    value: Any = None,
) -> Dict[str, Any]:
    return {
        "evidence_id": evidence_id,
        "context": context,
        "document_id": document_id or txt(citation.get("source_document_id")),
        "field": field,
        "status": status,
        "value": value,
        "source_document_id": txt(citation.get("source_document_id")),
        "paragraph_id": txt(citation.get("paragraph_id")),
        "quote": txt(citation.get("quote")),
        "locator": txt(citation.get("locator")),
    }


def build_evidence(synthesis: Dict[str, Any]) -> Tuple[List[Dict[str, Any]], Dict[int, List[str]]]:
    entries: List[Dict[str, Any]] = []
    cell_map: Dict[int, List[str]] = {}

    def add(citation: Any, context: str, **kwargs: Any) -> str:
        evidence_id = f"E{len(entries) + 1:04d}"
        entries.append(citation_entry(dct(citation), evidence_id, context, **kwargs))
        return evidence_id

    for doc in semantic_documents(synthesis):
        doc_id = txt(doc.get("document_id"))
        for field in FIELDS:
            for cell in lst(dct(doc.get("fields")).get(field)):
                eid = add(
                    cell,
                    f"{doc_id} / {FIELD_LABELS[field]}",
                    document_id=doc_id,
                    field=field,
                    status=txt(dct(cell).get("status")),
                    value=dct(cell).get("value"),
                )
                cell_map.setdefault(id(cell), []).append(eid)
    for comparison in [dct(item) for item in lst(synthesis.get("comparability"))]:
        comparison_id = txt(comparison.get("comparison_id"))
        for dimension in DIMENSIONS:
            entry = dct(dct(comparison.get("dimensions")).get(dimension))
            for citation in lst(entry.get("evidence")):
                add(citation, f"{comparison_id} / {DIMENSION_LABELS[dimension]}")
    for relation in [dct(item) for item in lst(synthesis.get("relations"))]:
        relation_id = txt(relation.get("relation_id"))
        for citation in lst(relation.get("evidence")):
            add(citation, f"{relation_id} / 关系证据")
        for diff in [dct(item) for item in lst(relation.get("condition_differences"))]:
            for citation in lst(diff.get("evidence")):
                add(citation, f"{relation_id} / 条件差异")
    return entries, cell_map


def evidence_links(ids: Iterable[str]) -> str:
    return " ".join(f'<a class="evidence-link" href="#{esc(eid)}">{esc(eid)}</a>' for eid in ids)


def citation_details(entry: Dict[str, Any], heading: str = "展开原文证据") -> str:
    eid = entry["evidence_id"]
    return f'''<details class="evidence-detail" id="{esc(eid)}">
<summary>{esc(heading)} <span class="mono">{esc(eid)}</span></summary>
<div class="evidence-body"><blockquote>{esc(entry.get("quote"))}</blockquote>
<dl><div><dt>来源</dt><dd class="mono">{esc(entry.get("source_document_id"))}</dd></div>
<div><dt>段落</dt><dd class="mono">{esc(entry.get("paragraph_id"))}</dd></div>
<div><dt>定位</dt><dd>{esc(entry.get("locator"))}</dd></div>
<div><dt>语境</dt><dd>{esc(entry.get("context"))}</dd></div></dl></div></details>'''


def render_cell(cell: Any, cell_map: Dict[int, List[str]]) -> str:
    cell = dct(cell)
    status = txt(cell.get("status")) or "unclear"
    value = cell.get("value")
    display = txt(value) if value is not None else STATUS_LABELS.get(status, status)
    eids = cell_map.get(id(cell), [])
    review = status in {"not_reported", "unclear"}
    quote = txt(cell.get("quote"))
    source = txt(cell.get("source_document_id"))
    paragraph = txt(cell.get("paragraph_id"))
    locator = txt(cell.get("locator"))
    detail = f'''<details class="cell-detail">
<summary><span class="status status-{esc(status)}">{esc(STATUS_LABELS.get(status, status))}</span><span>{esc(display)}</span></summary>
<div class="cell-evidence"><p class="review-flag">{'需复核缺失/含糊状态' if review else 'Agent 已填写；请抽查原文'}</p>
<blockquote>{esc(quote)}</blockquote><p class="locator mono">{esc(source)} · {esc(paragraph)}<br>{esc(locator)}</p>
{evidence_links(eids)}</div></details>'''
    return detail


def source_cards(sources: List[Dict[str, str]], synthesis: Dict[str, Any]) -> str:
    semantic_by_id = {txt(doc.get("document_id")): doc for doc in semantic_documents(synthesis)}
    cards = []
    for source in sources:
        doc_id = source["document_id"]
        doc = semantic_by_id.get(doc_id, {})
        cell_count = sum(len(lst(dct(doc.get("fields")).get(field))) for field in FIELDS)
        cards.append(f'''<article class="source-card filterable" data-kind="source" data-search="{esc(doc_id + ' ' + source.get('title', '') + ' ' + source.get('path', ''))}">
<h3>{esc(source.get('title') or doc_id)}</h3><p class="mono">{esc(doc_id)}</p>
<p><span class="tag">{cell_count} 个语义单元格</span><span class="tag">{'已覆盖' if doc else '缺少语义记录'}</span></p>
<p class="path">{esc(source.get('path') or '工单未提供路径')}</p></article>''')
    return "\n".join(cards) or '<p class="empty">无声明来源。</p>'


def review_items(
    synthesis: Dict[str, Any],
    issues: List[Dict[str, str]],
    unmapped: List[str],
) -> List[Dict[str, Any]]:
    items = [dct(item) for item in lst(synthesis.get("review_queue"))]
    for index, doc in enumerate(semantic_documents(synthesis)):
        doc_id = txt(doc.get("document_id"))
        for field in FIELDS:
            for cell_index, raw_cell in enumerate(lst(dct(doc.get("fields")).get(field))):
                cell = dct(raw_cell)
                status = txt(cell.get("status"))
                if status in {"not_reported", "unclear"}:
                    items.append(
                        {
                            "item_id": f"AUTO-CELL-{index + 1}-{field}-{cell_index + 1}",
                            "category": "missing_evidence" if status == "not_reported" else "unclear",
                            "severity": "info" if status == "not_reported" else "warning",
                            "status": "open",
                            "message": f"{doc_id} 的 {FIELD_LABELS[field]} 为 {STATUS_LABELS[status]}；按段落定位人工确认检索范围。",
                            "related_ids": [doc_id, field],
                        }
                    )
    for index, relation in enumerate([dct(item) for item in lst(synthesis.get("relations"))]):
        relationship = txt(relation.get("relationship"))
        if relationship in {"conflict", "insufficient_evidence"}:
            items.append(
                {
                    "item_id": f"AUTO-REL-{index + 1}",
                    "category": "conflict" if relationship == "conflict" else "unclear",
                    "severity": "warning",
                    "status": "open",
                    "message": f"{txt(relation.get('relation_id'))}：{STATUS_LABELS[relationship]}，复核条件差异与两侧引文。",
                    "related_ids": lst(relation.get("document_ids")),
                }
            )
    for index, comparison in enumerate([dct(item) for item in lst(synthesis.get("comparability"))]):
        if txt(comparison.get("overall")) == "insufficient_evidence":
            items.append(
                {
                    "item_id": f"AUTO-COMP-{index + 1}",
                    "category": "unclear",
                    "severity": "warning",
                    "status": "open",
                    "message": f"{txt(comparison.get('comparison_id'))} 证据不足，需人工补充阅读。",
                    "related_ids": lst(comparison.get("document_ids")),
                }
            )
    for index, problem in enumerate(issues):
        items.append(
            {
                "item_id": f"VALIDATION-{index + 1}",
                "category": "validation",
                "severity": "critical" if problem.get("severity") == "error" else "warning",
                "status": "open",
                "message": f"{problem.get('path')}: {problem.get('message')}",
                "related_ids": [],
            }
        )
    for key in unmapped:
        items.append(
            {
                "item_id": "CONTRACT-" + slug(key),
                "category": "validation",
                "severity": "warning",
                "status": "open",
                "message": f"output_contract 字段 {key} 无安全映射，已按模板类型留空。",
                "related_ids": [key],
            }
        )
    return items


def render_html(
    case_id: str,
    status: str,
    sources: List[Dict[str, str]],
    synthesis: Dict[str, Any],
    evidence: List[Dict[str, Any]],
    cell_map: Dict[int, List[str]],
    reviews: List[Dict[str, Any]],
    issues: List[Dict[str, str]],
) -> str:
    docs = semantic_documents(synthesis)
    doc_ids = [txt(doc.get("document_id")) for doc in docs]
    comparisons = [dct(item) for item in lst(synthesis.get("comparability"))]
    relations = [dct(item) for item in lst(synthesis.get("relations"))]
    conflicts = sum(rel.get("relationship") == "conflict" for rel in relations)
    open_reviews = sum(txt(item.get("status") or "open") == "open" for item in reviews)
    parts = []
    add = parts.append
    add("<!doctype html>")
    add('<html lang="zh-CN"><head><meta charset="utf-8">')
    add('<meta name="viewport" content="width=device-width,initial-scale=1">')
    add('<meta name="color-scheme" content="light">')
    add(f"<title>{esc(case_id)} · 多文档证据比较</title>")
    add("""<style>
:root{--ink:#15263b;--muted:#5c6b7d;--paper:#f5f7fa;--card:#fff;--line:#dbe3ec;--navy:#102a43;--blue:#176b87;--teal:#0d7c72;--amber:#9a5b00;--red:#a53434;--shadow:0 10px 30px rgba(16,42,67,.07)}
*{box-sizing:border-box}html{scroll-behavior:smooth}body{margin:0;background:var(--paper);color:var(--ink);font:15px/1.65 -apple-system,BlinkMacSystemFont,"Segoe UI","PingFang SC","Microsoft YaHei",sans-serif}a{color:var(--blue);text-underline-offset:3px}a:hover{color:var(--navy)}[hidden]{display:none!important}.skip{position:absolute;left:-999px;top:0;background:#fff;padding:10px;z-index:9}.skip:focus{left:10px}.hero{background:linear-gradient(130deg,#102a43,#174f63);color:#fff;padding:48px max(24px,calc((100vw - 1440px)/2)) 38px}.hero-inner{max-width:1440px;margin:auto}.eyebrow{text-transform:uppercase;letter-spacing:.14em;font-size:12px;font-weight:700;color:#9ed8df}.hero h1{font-size:clamp(27px,4vw,43px);line-height:1.2;margin:9px 0 13px;max-width:960px}.hero p{max-width:900px;color:#e2edf3;margin:0}.case{margin-top:20px;font:13px ui-monospace,SFMono-Regular,Consolas,monospace;color:#c8e6eb;overflow-wrap:anywhere;word-break:break-word}.wrap{max-width:1440px;margin:auto;padding:0 24px 60px}.metrics{display:grid;grid-template-columns:repeat(5,minmax(0,1fr));gap:12px;margin-top:-1px;padding:22px 0}.metric{background:var(--card);border:1px solid var(--line);border-radius:12px;padding:16px 18px;box-shadow:var(--shadow)}.metric strong{display:block;font-size:25px;line-height:1.2}.metric span{font-size:12px;color:var(--muted)}nav.toc{display:flex;gap:8px;flex-wrap:wrap;margin:4px 0 20px}nav.toc a{background:#fff;border:1px solid var(--line);border-radius:999px;padding:6px 13px;text-decoration:none;font-size:13px}.notice{border-left:4px solid var(--blue);background:#eaf4f7;border-radius:0 10px 10px 0;padding:13px 17px;margin:14px 0 24px}.notice.error{border-color:var(--red);background:#fff0f0}.toolbar{position:sticky;top:0;z-index:5;background:rgba(245,247,250,.96);backdrop-filter:blur(8px);padding:12px 0;border-bottom:1px solid var(--line);margin-bottom:24px}.filters{display:none;gap:10px;align-items:center;flex-wrap:wrap}.js .filters{display:flex}.search{flex:1 1 280px;position:relative}.search input{width:100%;border:1px solid #b9c8d5;border-radius:9px;background:#fff;color:var(--ink);padding:10px 13px;font:inherit}.filter-buttons{display:flex;gap:6px}.filter-buttons button{cursor:pointer;border:1px solid #b9c8d5;border-radius:8px;background:#fff;color:var(--ink);padding:9px 13px;font:inherit}.filter-buttons button[aria-pressed="true"]{background:var(--navy);border-color:var(--navy);color:#fff}.result-count{font-size:13px;color:var(--muted);min-width:110px}section{margin:36px 0}h2{font-size:23px;line-height:1.3;margin:0 0 7px}h3{line-height:1.4}.section-head{display:flex;align-items:end;justify-content:space-between;gap:16px;margin-bottom:14px}.section-head p{margin:0;color:var(--muted)}.table-scroll{overflow:auto;border:1px solid var(--line);border-radius:12px;background:#fff;box-shadow:var(--shadow)}table{border-collapse:separate;border-spacing:0;width:100%;min-width:800px}th,td{text-align:left;vertical-align:top;padding:14px;border-bottom:1px solid var(--line);min-width:240px}th{background:#edf2f6;font-size:13px;color:var(--navy)}th:first-child{position:sticky;left:0;z-index:2;min-width:140px;width:140px;background:#e7eef3}td:first-child{font-weight:700;background:#f5f8fa;position:sticky;left:0;z-index:1;min-width:140px;width:140px}tr:last-child td,tr:last-child th{border-bottom:0}details>summary{cursor:pointer}details>summary:focus-visible,a:focus-visible,button:focus-visible,input:focus-visible{outline:3px solid #e99b32;outline-offset:3px}.cell-detail>summary{display:flex;gap:7px;align-items:flex-start;list-style-position:outside}.cell-detail>summary::marker{color:var(--blue)}.cell-detail[open]>summary{margin-bottom:10px}.status{flex:0 0 auto;display:inline-block;border-radius:5px;padding:1px 6px;font-size:11px;font-weight:700;background:#e7eef3;color:var(--navy)}.status-reported,.status-comparable,.status-consistent{background:#e0f2ed;color:#096158}.status-not_reported,.status-unclear,.status-insufficient_evidence{background:#fff0d8;color:#855000}.status-conflict,.status-noncomparable,.status-not_comparable{background:#fde7e7;color:#922f2f}.status-partially_consistent,.status-partially_comparable{background:#e7edfa;color:#35518d}.cell-evidence,.evidence-body{background:#f7f9fb;border-radius:8px;padding:11px;margin-top:8px;font-size:13px}blockquote{border-left:3px solid #91aabd;margin:7px 0;padding:4px 0 4px 12px;color:#34495e;white-space:pre-wrap;overflow-wrap:anywhere}.locator,.path{font-size:12px;color:var(--muted);overflow-wrap:anywhere}.mono{font-family:ui-monospace,SFMono-Regular,Consolas,monospace}.evidence-link{display:inline-block;font-size:12px;margin:3px 4px 0 0}.review-flag{font-size:11px;color:var(--muted);margin:0}.grid{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:14px}.card{background:#fff;border:1px solid var(--line);border-radius:12px;padding:18px;box-shadow:var(--shadow);overflow-wrap:anywhere}.card h3{margin:4px 0 10px}.card-top{display:flex;justify-content:space-between;gap:12px;align-items:start}.pair{font-size:12px;color:var(--muted)}.dimension-list{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:8px;margin:12px 0}.dimension{border:1px solid var(--line);border-radius:8px;padding:9px}.dimension strong{display:block;font-size:12px}.dimension p{margin:5px 0;font-size:12px;color:var(--muted)}.condition{background:#fff8e9;border-radius:8px;padding:10px;margin:8px 0}.source-grid{display:grid;grid-template-columns:repeat(3,minmax(0,1fr));gap:14px}.source-card h3{margin:0}.tag{display:inline-block;background:#edf2f6;border-radius:5px;padding:2px 7px;margin:0 4px 4px 0;font-size:11px}.queue{list-style:none;padding:0;margin:0;display:grid;gap:10px}.queue li{background:#fff;border:1px solid var(--line);border-left:4px solid var(--amber);border-radius:9px;padding:13px 16px}.queue li.critical{border-left-color:var(--red)}.queue p{margin:5px 0}.evidence-list{display:grid;gap:9px}.evidence-list .evidence-detail{background:#fff;border:1px solid var(--line);border-radius:9px;padding:12px 15px}.evidence-detail>summary{font-weight:600}.evidence-body dl{margin:8px 0}.evidence-body dl div{display:grid;grid-template-columns:75px 1fr;gap:8px}.evidence-body dt{font-weight:700}.evidence-body dd{margin:0;overflow-wrap:anywhere}.empty{padding:18px;background:#fff;border:1px dashed #b9c8d5;border-radius:9px;color:var(--muted)}footer{border-top:1px solid var(--line);margin-top:42px;padding-top:20px;color:var(--muted);font-size:12px}.noscript{margin:8px 0;color:var(--muted)}
@media(max-width:1000px){.metrics{grid-template-columns:repeat(3,1fr)}.source-grid{grid-template-columns:1fr 1fr}}@media(max-width:720px){.hero{padding:32px 20px}.wrap{padding:0 14px 40px}.metrics{grid-template-columns:repeat(2,1fr);gap:8px}.metric:last-child{grid-column:1/-1}.grid,.source-grid,.dimension-list{grid-template-columns:1fr}.section-head{display:block}.toolbar{position:static}.result-count{width:100%}th,td{min-width:210px;padding:11px}.card{padding:14px}}
@media print{body{background:#fff;font-size:11px}.hero{background:#fff;color:#000;padding:10px 0}.hero p,.case,.eyebrow{color:#333}.toolbar,nav.toc,.skip{display:none!important}.wrap{max-width:none;padding:0}.card,.metric,.table-scroll{box-shadow:none;break-inside:avoid}.metrics{grid-template-columns:repeat(5,1fr)}details>.cell-evidence,details>.evidence-body{display:block}section{break-inside:auto}.table-scroll{overflow:visible}table{min-width:0;font-size:9px}th,td{min-width:0;padding:6px}th:first-child,td:first-child{position:static}a{color:#000}}
@media(prefers-reduced-motion:reduce){html{scroll-behavior:auto}}
</style></head><body>""")
    add('<a class="skip" href="#main">跳到主内容</a>')
    add(f'''<header class="hero"><div class="hero-inner"><div class="eyebrow">Offline evidence workspace</div><h1>多文档比较 · 证据复核台</h1>
<p>将 Agent 已阅读并填写的语义记录转换为可搜索、可筛选、可逐格展开的证据视图。本页不执行来源抽取、数值归一、自动池化或新定量结论。</p><div class="case">CASE / {esc(case_id)} · RENDERER / {esc(VERSION)}</div></div></header>''')
    add(f'''<main class="wrap" id="main"><div class="metrics" aria-label="结果概览">
<div class="metric"><strong>{len(sources)}</strong><span>声明来源</span></div><div class="metric"><strong>{len(evidence)}</strong><span>证据记录</span></div>
<div class="metric"><strong>{len(comparisons)}</strong><span>论文对六维比较</span></div><div class="metric"><strong>{conflicts}</strong><span>结论冲突</span></div>
<div class="metric"><strong>{open_reviews}</strong><span>待复核项</span></div></div>
<div class="notice{' error' if status == 'partial' else ''}"><strong>运行状态：{esc(STATUS_LABELS.get(status, status))}</strong><br>success 表示语义记录结构与引用校验通过，不代表科学结论已获独立证实。未报告、不可比和证据不足均保留，不转成 0 或事实。</div>
<nav class="toc" aria-label="页内导航"><a href="#matrix">共同字段矩阵</a><a href="#comparability">六维可比性</a><a href="#relations">结论关系</a><a href="#sources">来源清单</a><a href="#review">复核队列</a><a href="#evidence">证据索引</a></nav>
<div class="toolbar"><div class="filters" aria-label="搜索与筛选"><label class="search"><span class="skip">搜索全部内容</span><input id="search" type="search" placeholder="搜索论文、字段、引文、段落或结论…" autocomplete="off"></label>
<div class="filter-buttons" role="group" aria-label="内容筛选"><button type="button" data-filter="all" aria-pressed="true">全量</button><button type="button" data-filter="conflict" aria-pressed="false">冲突</button><button type="button" data-filter="review" aria-pressed="false">待复核</button></div><span class="result-count" id="result-count" role="status" aria-live="polite"></span></div><noscript><p class="noscript">当前未启用 JavaScript：全部内容仍可阅读，证据可通过原生“展开”控件查看；搜索与筛选不是阅读前提。</p></noscript></div>''')
    if issues:
        add('<section id="validation" aria-labelledby="validation-title"><h2 id="validation-title">验证与接管信息</h2><ul class="queue">')
        for problem in issues:
            add(f'<li class="critical filterable" data-kind="review" data-review="true" data-search="{esc(problem.get("path") + " " + problem.get("message"))}"><strong>{esc(problem.get("path"))}</strong><p>{esc(problem.get("message"))}</p></li>')
        add("</ul></section>")
    add('<section id="matrix" aria-labelledby="matrix-title"><div class="section-head"><div><h2 id="matrix-title">共同字段矩阵</h2><p>七字段逐格保留状态与来源；点击单元格展开原文。</p></div></div><div class="table-scroll"><table><thead><tr><th scope="col">共同字段</th>')
    for doc in docs:
        add(f'<th scope="col">{esc(doc.get("title") or doc.get("document_id"))}<br><span class="mono">{esc(doc.get("document_id"))}</span></th>')
    add("</tr></thead><tbody>")
    for field in FIELDS:
        row_text = [FIELD_LABELS[field]]
        review_row = False
        for doc in docs:
            cells = lst(dct(doc.get("fields")).get(field))
            for cell in cells:
                row_text.append(txt(dct(cell).get("value")))
                row_text.append(txt(dct(cell).get("quote")))
                if dct(cell).get("status") in {"not_reported", "unclear"}:
                    review_row = True
        add(f'<tr class="filterable" data-kind="matrix" data-review="{str(review_row).lower()}" data-search="{esc(" ".join(row_text))}"><td>{esc(FIELD_LABELS[field])}</td>')
        for doc in docs:
            cells = lst(dct(doc.get("fields")).get(field))
            add("<td>" + ("\n".join(render_cell(cell, cell_map) for cell in cells) if cells else '<span class="status status-unclear">缺少记录</span>') + "</td>")
        add("</tr>")
    add("</tbody></table></div></section>")
    add('<section id="comparability" aria-labelledby="comp-title"><div class="section-head"><div><h2 id="comp-title">六维可比性</h2><p>逐论文对检查 task / metric / units / material / pollutant / budget。</p></div></div><div class="grid">')
    for comparison in comparisons:
        pair = pair_key(lst(comparison.get("document_ids")))
        overall = txt(comparison.get("overall")) or "insufficient_evidence"
        search_text = json.dumps(comparison, ensure_ascii=False)
        add(f'''<article class="card filterable" data-kind="comparability" data-review="{str(overall == 'insufficient_evidence').lower()}" data-search="{esc(search_text)}"><div class="card-top"><div><div class="pair mono">{esc(comparison.get('comparison_id'))}</div><h3>{esc(' ↔ '.join(pair))}</h3></div><span class="status status-{esc(overall)}">{esc(STATUS_LABELS.get(overall, overall))}</span></div><p>{esc(comparison.get('explanation'))}</p><div class="dimension-list">''')
        for dimension in DIMENSIONS:
            entry = dct(dct(comparison.get("dimensions")).get(dimension))
            dim_status = txt(entry.get("status")) or "unclear"
            add(f'<div class="dimension"><strong>{esc(DIMENSION_LABELS[dimension])} <span class="status status-{esc(dim_status)}">{esc(STATUS_LABELS.get(dim_status, dim_status))}</span></strong><p>{esc(entry.get("rationale"))}</p><details><summary>判断证据</summary>')
            for citation in lst(entry.get("evidence")):
                add(f'<blockquote>{esc(dct(citation).get("quote"))}</blockquote><p class="locator mono">{esc(dct(citation).get("source_document_id"))} · {esc(dct(citation).get("paragraph_id"))}<br>{esc(dct(citation).get("locator"))}</p>')
            add("</details></div>")
        add("</div></article>")
    add('</div><p class="empty" data-empty hidden>当前筛选下没有可比性卡片。</p></section>')
    add('<section id="relations" aria-labelledby="relation-title"><div class="section-head"><div><h2 id="relation-title">结论关系卡</h2><p>一致、部分一致、冲突、不可比与证据不足均由 Agent 填写并附证据。</p></div></div><div class="grid">')
    for relation in relations:
        relationship = txt(relation.get("relationship")) or "insufficient_evidence"
        pair = pair_key(lst(relation.get("document_ids")))
        add(f'''<article class="card filterable" data-kind="relation" data-conflict="{str(relationship == 'conflict').lower()}" data-review="{str(relationship in {'conflict', 'insufficient_evidence'}).lower()}" data-search="{esc(json.dumps(relation, ensure_ascii=False))}"><div class="card-top"><div><div class="pair mono">{esc(relation.get('relation_id'))}</div><h3>{esc(relation.get('topic'))}</h3></div><span class="status status-{esc(relationship)}">{esc(STATUS_LABELS.get(relationship, relationship))}</span></div><p class="pair">{esc(' ↔ '.join(pair))}</p><p>{esc(relation.get('rationale'))}</p><details><summary>关系证据</summary>''')
        for citation in lst(relation.get("evidence")):
            add(f'<blockquote>{esc(dct(citation).get("quote"))}</blockquote><p class="locator mono">{esc(dct(citation).get("source_document_id"))} · {esc(dct(citation).get("paragraph_id"))}<br>{esc(dct(citation).get("locator"))}</p>')
        add("</details>")
        differences = lst(relation.get("condition_differences"))
        if differences:
            add("<h4>条件差异解释</h4>")
        for diff in differences:
            diff = dct(diff)
            add(f'<div class="condition"><strong>{esc(DIMENSION_LABELS.get(txt(diff.get("dimension")), txt(diff.get("dimension"))))}</strong><p>{esc(diff.get("explanation"))}</p><details><summary>差异证据</summary>')
            for citation in lst(diff.get("evidence")):
                add(f'<blockquote>{esc(dct(citation).get("quote"))}</blockquote><p class="locator mono">{esc(dct(citation).get("source_document_id"))} · {esc(dct(citation).get("paragraph_id"))}<br>{esc(dct(citation).get("locator"))}</p>')
            add("</details></div>")
        add("</article>")
    add('</div><p class="empty" data-empty hidden>当前筛选下没有结论关系卡。</p></section>')
    add(f'<section id="sources" aria-labelledby="sources-title"><h2 id="sources-title">来源清单</h2><p>仅列实际工单声明与语义覆盖，不从文件名推断论文内容。</p><div class="source-grid">{source_cards(sources, synthesis)}</div><p class="empty" data-empty hidden>当前筛选下没有来源。</p></section>')
    add(f'<section id="review" aria-labelledby="review-title"><div class="section-head"><div><h2 id="review-title">复核队列</h2><p>优先处理验证错误、冲突、不清楚与未报告；未报告不等于论文缺陷。</p></div><span class="tag">{open_reviews} 项开放</span></div><ul class="queue">')
    for index, item in enumerate(reviews):
        message = txt(item.get("message") or item.get("reason"))
        severity = txt(item.get("severity")) or "warning"
        add(f'''<li class="filterable {'critical' if severity == 'critical' else ''}" data-kind="review" data-review="true" data-search="{esc(message + ' ' + txt(item.get('item_id')))}"><strong>{esc(item.get('item_id') or f'REVIEW-{index + 1}')}</strong> <span class="tag">{esc(item.get('category') or 'other')}</span><span class="tag">{esc(item.get('status') or 'open')}</span><p>{esc(message)}</p><p class="pair mono">{esc(', '.join(txt(v) for v in lst(item.get('related_ids'))))}</p></li>''')
    if not reviews:
        add('<li class="filterable" data-kind="review" data-search="无待复核项"><strong>队列为空</strong><p>没有自动或 Agent 登记的开放复核项；仍建议抽样核对原文。</p></li>')
    add('</ul><p class="empty" data-empty hidden>当前筛选下没有复核项。</p></section>')
    add(f'<section id="evidence" aria-labelledby="evidence-title"><div class="section-head"><div><h2 id="evidence-title">完整证据索引</h2><p>{len(evidence)} 条记录；相同原文在不同判断语境中分别保留，避免丢失审计路径。</p></div></div><div class="evidence-list">')
    for entry in evidence:
        add(citation_details(entry, f"{entry.get('context')} · {entry.get('source_document_id')} / {entry.get('paragraph_id')}").replace('class="evidence-detail"', 'class="evidence-detail filterable" data-kind="evidence" data-search="' + esc(json.dumps(entry, ensure_ascii=False)) + '"', 1))
    if not evidence:
        add('<p class="empty">无证据记录。请回到 /app/work/synthesis.json 由 Agent 阅读实际材料后填写。</p>')
    add('</div><p class="empty" data-empty hidden>当前筛选下没有证据。</p></section>')
    add(f'''<footer><p>由 synthesis-renderer {esc(VERSION)} 本地生成。无网络请求、外部字体、CDN 或第三方依赖。语义责任属于填写 synthesis.json 的 Agent；渲染器只验证结构与呈现记录。</p><p>配套文件：comparison-matrix.md · review-queue.md · evidence-index.json · result.json</p></footer></main>''')
    add("""<script>
(function(){'use strict';document.documentElement.classList.add('js');
var search=document.getElementById('search'),buttons=Array.prototype.slice.call(document.querySelectorAll('[data-filter]')),items=Array.prototype.slice.call(document.querySelectorAll('.filterable')),count=document.getElementById('result-count'),mode='all';
function apply(){var q=search.value.trim().toLocaleLowerCase(),visible=0;items.forEach(function(el){var hay=(el.getAttribute('data-search')||el.textContent).toLocaleLowerCase(),modeOK=mode==='all'||(mode==='conflict'&&el.getAttribute('data-conflict')==='true')||(mode==='review'&&el.getAttribute('data-review')==='true'),queryOK=!q||hay.indexOf(q)!==-1,show=modeOK&&queryOK;el.hidden=!show;if(show){visible+=1;}});document.querySelectorAll('[data-empty]').forEach(function(el){var section=el.closest('section'),any=section.querySelector('.filterable:not([hidden])');el.hidden=!!any;});count.textContent=visible+' / '+items.length+' 项可见';}
buttons.forEach(function(button){button.addEventListener('click',function(){mode=button.getAttribute('data-filter');buttons.forEach(function(b){b.setAttribute('aria-pressed',String(b===button));});apply();});});search.addEventListener('input',apply);apply();})();
</script></body></html>""")
    return "\n".join(parts) + "\n"


def render_matrix_markdown(
    case_id: str,
    status: str,
    sources: List[Dict[str, str]],
    synthesis: Dict[str, Any],
    evidence: List[Dict[str, Any]],
    cell_map: Dict[int, List[str]],
) -> str:
    docs = semantic_documents(synthesis)
    lines = [
        f"# 多文档共同字段比较：{md(case_id)}",
        "",
        "> 本文件是 Agent 语义记录的离线渲染，不是来源抽取结果；不执行自动池化、跨条件数值平均或新定量结论。",
        "",
        f"- 状态：**{md(STATUS_LABELS.get(status, status))}**",
        "- 单元格状态：`reported` / `not_reported` / `unclear`。未报告不写作 0，不可比不强制排序。",
        "- 证据编号可跳转到 `comparison.html` 中同 ID 的原生 details 证据卡。",
        "",
        "## 共同字段矩阵",
        "",
        "| 字段 | " + " | ".join(md(doc.get("title") or doc.get("document_id")) + " (`" + md(doc.get("document_id")) + "`)" for doc in docs) + " |",
        "|---|" + "---|" * len(docs),
    ]
    for field in FIELDS:
        values = []
        for doc in docs:
            chunks = []
            for cell in lst(dct(doc.get("fields")).get(field)):
                cell = dct(cell)
                status = txt(cell.get("status")) or "unclear"
                value = cell.get("value") if cell.get("value") is not None else STATUS_LABELS.get(status, status)
                eids = cell_map.get(id(cell), [])
                links = " ".join(f"[{eid}](comparison.html#{eid})" for eid in eids)
                chunks.append(f"**{md(STATUS_LABELS.get(status, status))}**：{md(value)}<br>{links}")
            values.append("<br><br>".join(chunks) or "缺少记录")
        lines.append(f"| {md(FIELD_LABELS[field])} | " + " | ".join(values) + " |")
    lines.extend(["", "## 六维可比性", ""])
    for comparison in [dct(item) for item in lst(synthesis.get("comparability"))]:
        pair = pair_key(lst(comparison.get("document_ids")))
        lines.extend(
            [
                f"### {md(comparison.get('comparison_id'))}：{md(' ↔ '.join(pair))}",
                "",
                f"**总体：{md(STATUS_LABELS.get(txt(comparison.get('overall')), txt(comparison.get('overall'))))}。** {md(comparison.get('explanation'))}",
                "",
                "| 维度 | 判断 | 理由 | 原文证据 |",
                "|---|---|---|---|",
            ]
        )
        for dimension in DIMENSIONS:
            entry = dct(dct(comparison.get("dimensions")).get(dimension))
            cites = "<br>".join(
                f"{md(dct(c).get('quote'))} — `{md(dct(c).get('source_document_id'))}` / `{md(dct(c).get('paragraph_id'))}` / {md(dct(c).get('locator'))}"
                for c in lst(entry.get("evidence"))
            )
            lines.append(f"| {md(DIMENSION_LABELS[dimension])} | {md(STATUS_LABELS.get(txt(entry.get('status')), txt(entry.get('status'))))} | {md(entry.get('rationale'))} | {cites} |")
        lines.append("")
    lines.extend(["## 结论关系卡", ""])
    for relation in [dct(item) for item in lst(synthesis.get("relations"))]:
        lines.extend(
            [
                f"### {md(relation.get('relation_id'))}：{md(relation.get('topic'))}",
                "",
                f"- 论文对：`{md(' ↔ '.join(pair_key(lst(relation.get('document_ids')))))}`",
                f"- 关系：**{md(STATUS_LABELS.get(txt(relation.get('relationship')), txt(relation.get('relationship'))))}**",
                f"- 判断：{md(relation.get('rationale'))}",
                "- 关系证据：",
            ]
        )
        for citation in lst(relation.get("evidence")):
            citation = dct(citation)
            lines.append(f"  - “{md(citation.get('quote'))}” — `{md(citation.get('source_document_id'))}` / `{md(citation.get('paragraph_id'))}` / {md(citation.get('locator'))}")
        for diff in [dct(item) for item in lst(relation.get("condition_differences"))]:
            lines.append(f"- 条件差异（{md(diff.get('dimension'))}）：{md(diff.get('explanation'))}")
            for citation in lst(diff.get("evidence")):
                citation = dct(citation)
                lines.append(f"  - “{md(citation.get('quote'))}” — `{md(citation.get('source_document_id'))}` / `{md(citation.get('paragraph_id'))}` / {md(citation.get('locator'))}")
        lines.append("")
    lines.extend(["## 来源清单", "", "| document_id | 标题 | 工单路径 |", "|---|---|---|"])
    for source in sources:
        lines.append(f"| `{md(source['document_id'])}` | {md(source.get('title'))} | {md(source.get('path'))} |")
    lines.extend(["", "## 证据索引（完整）", ""])
    for entry in evidence:
        lines.extend(
            [
                f"### {entry['evidence_id']} · {md(entry.get('context'))}",
                "",
                f"> {md(entry.get('quote'))}",
                "",
                f"- 来源：`{md(entry.get('source_document_id'))}`；段落：`{md(entry.get('paragraph_id'))}`",
                f"- 定位：{md(entry.get('locator'))}",
                "",
            ]
        )
    return "\n".join(lines).rstrip() + "\n"


def render_review_markdown(case_id: str, status: str, reviews: List[Dict[str, Any]]) -> str:
    lines = [
        f"# 复核队列：{md(case_id)}",
        "",
        f"运行状态：**{md(STATUS_LABELS.get(status, status))}**。本队列是人工接管入口，不是自动纠错结果。",
        "",
        "## 建议顺序",
        "",
        "1. 先处理 `critical / validation`：修正错来源、缺失论文、非法枚举或 contract 未映射字段，再重渲染。",
        "2. 对冲突同时阅读两侧引文与条件差异；不得只凭数值大小覆盖任一论文。",
        "3. 对 `not_reported / unclear` 检查给出的检索范围；未报告不填 0，不清楚不猜值。",
        "4. 在语义 JSON 的 review_queue 中更新处置记录并追加 change_records，随后重新运行渲染命令。",
        "",
        f"## 开放项（{sum(txt(item.get('status') or 'open') == 'open' for item in reviews)}）",
        "",
    ]
    if not reviews:
        lines.extend(["无开放复核项。仍应按来源清单抽样核对。", ""])
    for index, item in enumerate(reviews):
        lines.extend(
            [
                f"### {md(item.get('item_id') or f'REVIEW-{index + 1}')}",
                "",
                f"- 类别：`{md(item.get('category') or 'other')}`；严重性：`{md(item.get('severity') or 'warning')}`；状态：`{md(item.get('status') or 'open')}`",
                f"- 事项：{md(item.get('message') or item.get('reason'))}",
                f"- 关联：{md(', '.join(txt(v) for v in lst(item.get('related_ids'))))}",
                "- 接管位置：编辑语义 JSON 对应字段；用 `comparison.html` 搜索上述 ID 并展开证据。",
                "",
            ]
        )
    return "\n".join(lines)


def write_text(path: Path, content: str) -> None:
    path.write_text(content, encoding="utf-8", newline="\n")


def emergency_outputs(output_dir: Path, case_id: str, message: str, case: Optional[Dict[str, Any]] = None) -> None:
    output_dir.mkdir(parents=True, exist_ok=True)
    note = f"# 渲染失败\n\n- case_id：{md(case_id)}\n- 状态：partial\n- 原因：{md(message)}\n- 接管：检查输入 JSON 后重跑 render_synthesis.py。\n"
    write_text(output_dir / "comparison-matrix.md", note)
    write_text(output_dir / "review-queue.md", note)
    safe = esc(message)
    write_text(output_dir / "comparison.html", f"<!doctype html><html lang=\"zh-CN\"><head><meta charset=\"utf-8\"><meta name=\"viewport\" content=\"width=device-width,initial-scale=1\"><title>渲染失败</title></head><body><main><h1>部分结果</h1><p>{safe}</p><p>请修正语义 JSON 后重跑；未生成科学结论。</p></main></body></html>\n")
    write_text(output_dir / "evidence-index.json", json.dumps({"case_id": case_id, "status": "partial", "evidence": [], "validation": [{"severity": "error", "path": "renderer", "message": message}]}, ensure_ascii=False, indent=2) + "\n")
    emergency_case = dict(case or {})
    emergency_case["case_id"] = case_id
    result, _ = make_result(
        emergency_case,
        "partial",
        [],
        [message],
        [{"action": "render_failed", "detail": message}],
        {},
    )
    write_text(output_dir / "result.json", json.dumps(result, ensure_ascii=False, indent=2) + "\n")


def run(args: argparse.Namespace) -> int:
    output_dir = Path(args.output_dir)
    output_dir.mkdir(parents=True, exist_ok=True)
    issues: List[Dict[str, str]] = []
    case_path = Path(args.case)
    case_id = ""
    case: Dict[str, Any] = {}
    try:
        if case_path.exists():
            try:
                case_id = case_identifier(json.loads(case_path.read_text(encoding="utf-8")))
            except Exception:
                pass
        case = read_json(case_path, "case", issues)
        case_id = case_identifier(case)
        workorder = read_json(Path(args.workorder), "workorder", issues)
        synthesis = read_json(Path(args.synthesis), "synthesis", issues)
        declared = declared_documents(workorder)
        validate(case, workorder, synthesis, declared, issues)
        errors = [item for item in issues if item["severity"] == "error"]
        uncertainty = [txt(item) for item in lst(synthesis.get("uncertainty"))]
        for doc in semantic_documents(synthesis):
            for field in FIELDS:
                for raw_cell in lst(dct(doc.get("fields")).get(field)):
                    cell = dct(raw_cell)
                    status = txt(cell.get("status"))
                    if status == "not_reported":
                        uncertainty.append(f"{txt(doc.get('document_id'))}.{field}: not_reported；{txt(cell.get('locator'))}")
                    elif status == "unclear":
                        uncertainty.append(f"{txt(doc.get('document_id'))}.{field}: unclear；{txt(cell.get('value'))}")
        for problem in issues:
            uncertainty.append(f"{problem['path']}: {problem['message']}")
        changes = [dct(item) for item in lst(synthesis.get("change_records"))]
        changes.append({"action": "render", "renderer": "synthesis-renderer", "version": VERSION, "detail": "仅渲染 Agent 语义记录；未进行自动池化或定量合并。"})
        preliminary_status = "partial" if errors else "success"
        result, unmapped = make_result(case, preliminary_status, declared, uncertainty, changes, synthesis)
        if unmapped:
            preliminary_status = "partial"
            for key in unmapped:
                message = f"output_contract.{key}: 无安全映射，按模板类型留空。"
                uncertainty.append(message)
                issues.append(issue("warning", "output_contract." + key, "未知字段已留空；状态降级为 partial。"))
            result, unmapped = make_result(case, preliminary_status, declared, uncertainty, changes, synthesis)
        status = preliminary_status
        reviews = review_items(synthesis, issues, unmapped)
        evidence, cell_map = build_evidence(synthesis)
        evidence_document = {
            "schema_version": "1.0.0",
            "case_id": case_id,
            "status": status,
            "renderer": {"name": "synthesis-renderer", "version": VERSION, "external_dependencies": []},
            "quantitative_synthesis": dct(synthesis.get("quantitative_synthesis")) or {"status": "not_performed", "reason": "输入无效；渲染器不代填。"},
            "sources": declared,
            "evidence": evidence,
            "validation": issues,
        }
        write_text(output_dir / "comparison.html", render_html(case_id, status, declared, synthesis, evidence, cell_map, reviews, issues))
        write_text(output_dir / "comparison-matrix.md", render_matrix_markdown(case_id, status, declared, synthesis, evidence, cell_map))
        write_text(output_dir / "review-queue.md", render_review_markdown(case_id, status, reviews))
        write_text(output_dir / "evidence-index.json", json.dumps(evidence_document, ensure_ascii=False, indent=2) + "\n")
        write_text(output_dir / "result.json", json.dumps(result, ensure_ascii=False, indent=2) + "\n")
        print(json.dumps({"case_id": case_id, "status": status, "errors": len(errors), "evidence": len(evidence), "review_items": len(reviews), "output_dir": str(output_dir)}, ensure_ascii=False))
        return 2 if errors or unmapped else 0
    except Exception as exc:  # Last-resort honest partial, never a fabricated success.
        message = f"渲染器异常：{type(exc).__name__}: {exc}"
        emergency_outputs(output_dir, case_id, message, case)
        print(json.dumps({"case_id": case_id, "status": "partial", "error": message}, ensure_ascii=False), file=sys.stderr)
        return 3


def parser() -> argparse.ArgumentParser:
    result = argparse.ArgumentParser(description="Validate and render an agent-authored synthesis JSON; standard library only.")
    result.add_argument("--case", required=True, help="Actual case.json containing case_id and output_contract")
    result.add_argument("--workorder", required=True, help="Actual comparison-workorder.json declaring all source documents")
    result.add_argument("--synthesis", required=True, help="Agent-authored semantic JSON, normally /app/work/synthesis.json")
    result.add_argument("--output-dir", required=True, help="Artifact directory, normally /app/output")
    result.add_argument("--version", action="version", version=VERSION)
    return result


def main() -> None:
    raise SystemExit(run(parser().parse_args()))


if __name__ == "__main__":
    main()
