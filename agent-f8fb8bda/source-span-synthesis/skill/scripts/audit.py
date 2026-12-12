#!/usr/bin/env python3
"""Audit source spans, claim links, conflicts, contracts, and emit final artifacts."""
from __future__ import annotations

import argparse
import csv
import hashlib
import json
import re
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

DIMENSIONS = ("population", "intervention", "comparator", "outcome", "followup", "method")
GAP_TYPES = {"supplied-corpus-not-found", "search-gap", "evidence-limitation"}
MODES = {"review", "screening", "trend", "proposal", "mixed"}


def utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()


def write_json(path: Path, value: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name(path.name + ".tmp")
    temporary.write_text(json.dumps(value, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    temporary.replace(path)


def normalize(text: str) -> str:
    return re.sub(r"\s+", " ", text).strip()


def nonempty(value: Any) -> bool:
    if value is None:
        return False
    if isinstance(value, str):
        return bool(value.strip())
    if isinstance(value, (list, tuple, set, dict)):
        return bool(value) and all(nonempty(item) for item in (value.values() if isinstance(value, dict) else value))
    return True


def contract_present(value: Any) -> bool:
    """Only the contract field itself must be nonempty; nested optional empties are allowed."""
    if value is None:
        return False
    if isinstance(value, str):
        return bool(value.strip())
    if isinstance(value, (list, dict)):
        return bool(value)
    return True


def load_json(path: Path, label: str, errors: list[str], default: Any) -> Any:
    try:
        value = json.loads(path.read_text(encoding="utf-8-sig"))
        return value
    except Exception as exc:
        errors.append(f"{label} 读取失败: {exc}")
        return default


def collection(value: Any, key: str, label: str, errors: list[str]) -> list[dict[str, Any]]:
    if not isinstance(value, dict) or not isinstance(value.get(key), list):
        errors.append(f"{label} 必须是包含 {key} 数组的对象")
        return []
    result = []
    for index, item in enumerate(value[key]):
        if isinstance(item, dict):
            result.append(item)
        else:
            errors.append(f"{label}.{key}[{index}] 不是对象")
    return result


def unique_ids(items: list[dict[str, Any]], key: str, label: str, errors: list[str]) -> dict[str, dict[str, Any]]:
    indexed: dict[str, dict[str, Any]] = {}
    for index, item in enumerate(items):
        identifier = item.get(key)
        if not isinstance(identifier, str) or not identifier.strip():
            errors.append(f"{label}[{index}] 缺少非空 {key}")
            continue
        if identifier in indexed:
            errors.append(f"{label} 中 {key} 重复: {identifier}")
            continue
        indexed[identifier] = item
    return indexed


def contract_names(contract: Any, errors: list[str]) -> list[str]:
    names: list[str] = []
    if isinstance(contract, dict):
        names = [str(key) for key in contract]
    elif isinstance(contract, list):
        for index, item in enumerate(contract):
            if isinstance(item, str) and item.strip():
                names.append(item)
            elif isinstance(item, dict):
                name = item.get("name", item.get("field", item.get("key")))
                if isinstance(name, str) and name.strip():
                    names.append(name)
                else:
                    errors.append(f"output_contract[{index}] 缺少字段名")
            else:
                errors.append(f"output_contract[{index}] 无效")
    else:
        errors.append("case.json 缺少对象或数组形式的 output_contract")
    if not names:
        errors.append("output_contract 未声明字段")
    for name in sorted(set(names)):
        if names.count(name) > 1:
            errors.append(f"output_contract 字段重复: {name}")
    return names


def contract_spec(contract: Any, name: str) -> Any:
    if isinstance(contract, dict):
        return contract.get(name)
    if isinstance(contract, list):
        for item in contract:
            if item == name:
                return None
            if isinstance(item, dict) and item.get("name", item.get("field", item.get("key"))) == name:
                return item
    return None


def check_contract_type(name: str, value: Any, spec: Any, errors: list[str]) -> None:
    if not isinstance(spec, dict):
        return
    expected = spec.get("type")
    types = {
        "string": str, "array": list, "object": dict,
        "number": (int, float), "integer": int, "boolean": bool,
    }
    if expected in types:
        valid = isinstance(value, types[expected])
        if expected in {"number", "integer"} and isinstance(value, bool):
            valid = False
        if not valid:
            errors.append(f"contract.{name} 应为 {expected}，实际为 {type(value).__name__}")


def safe_text_path(work_dir: Path, relative: Any, source_id: str, errors: list[str]) -> Path | None:
    if not isinstance(relative, str) or not relative.strip():
        errors.append(f"{source_id} 缺少 extraction.text_path")
        return None
    candidate = Path(relative)
    if candidate.is_absolute():
        errors.append(f"{source_id} 的 text_path 必须是 work 相对路径")
        return None
    resolved = (work_dir / candidate).resolve()
    try:
        resolved.relative_to(work_dir.resolve())
    except ValueError:
        errors.append(f"{source_id} 的 text_path 越出 work 目录")
        return None
    return resolved


def quote_matches(normalized_text: str, quote: str) -> list[re.Match[str]]:
    return list(re.finditer(re.escape(quote), normalized_text))


def check_locator(locator: Any) -> bool:
    if not isinstance(locator, dict):
        return False
    return any(key in locator and locator.get(key) is not None for key in ("page", "paragraph", "char_start", "char_end"))


def audit_evidence(
    evidence: list[dict[str, Any]], sources: dict[str, dict[str, Any]], work_dir: Path,
    errors: list[str], warnings: list[str]
) -> tuple[dict[str, dict[str, Any]], dict[str, str]]:
    indexed = unique_ids(evidence, "evidence_id", "evidence", errors)
    statuses: dict[str, str] = {}
    text_cache: dict[str, tuple[str, str]] = {}
    for evidence_id, item in indexed.items():
        local_errors = len(errors)
        source_id = item.get("source_id")
        quote = item.get("quote")
        locator = item.get("locator")
        if not isinstance(source_id, str) or source_id not in sources:
            errors.append(f"{evidence_id} 的 source_id 无效: {source_id}")
            statuses[evidence_id] = "invalid-source"
            continue
        if not isinstance(quote, str) or not normalize(quote):
            errors.append(f"{evidence_id} 缺少非空逐字 quote")
            statuses[evidence_id] = "invalid-quote"
            continue
        if not nonempty(item.get("applicability")):
            errors.append(f"{evidence_id} 缺少非空 applicability 适用条件")
        if not check_locator(locator):
            errors.append(f"{evidence_id} 需要 page、paragraph 或字符 locator")
            statuses[evidence_id] = "invalid-locator"
            continue
        source = sources[source_id]
        extraction = source.get("extraction", {})
        if extraction.get("status") != "success":
            errors.append(f"{evidence_id} 引用未成功抽取的 {source_id}")
            statuses[evidence_id] = "invalid-extraction"
            continue
        if source_id not in text_cache:
            text_path = safe_text_path(work_dir, extraction.get("text_path"), source_id, errors)
            if text_path is None:
                statuses[evidence_id] = "invalid-text-path"
                continue
            try:
                raw = text_path.read_text(encoding="utf-8")
            except Exception as exc:
                errors.append(f"{source_id} 抽取文本读取失败: {exc}")
                statuses[evidence_id] = "invalid-text"
                continue
            expected_hash = extraction.get("extracted_sha256")
            if expected_hash:
                actual_hash = hashlib.sha256(raw.encode("utf-8")).hexdigest()
                if actual_hash != expected_hash:
                    errors.append(f"{source_id} 抽取文本 SHA256 与目录不符")
            text_cache[source_id] = (raw, normalize(raw))
        raw, normalized_text = text_cache[source_id]
        normalized_quote = normalize(quote)
        matches = quote_matches(normalized_text, normalized_quote)
        if not matches:
            errors.append(f"{evidence_id} 的 quote 在规范化抽取文本中不存在")
        page_map = extraction.get("page_map", [])
        page = locator.get("page")
        if page is not None:
            if not isinstance(page, int) or isinstance(page, bool) or page < 1:
                errors.append(f"{evidence_id} page 必须是正整数")
            elif isinstance(page_map, list) and page_map:
                selected = [p for p in page_map if isinstance(p, dict) and p.get("page") == page]
                if len(selected) != 1:
                    errors.append(f"{evidence_id} page={page} 不在页映射中")
                else:
                    span = selected[0]
                    page_text = raw[span.get("start", 0):span.get("end", 0)]
                    if normalize(page_text).find(normalized_quote) < 0:
                        errors.append(f"{evidence_id} 的 quote 不在声明的 page={page}")
            else:
                warnings.append(f"{evidence_id}: 来源无页映射，page 无法独立复核")
        paragraph = locator.get("paragraph")
        if paragraph is not None:
            paragraphs = re.split(r"(?:\r?\n)[ \t]*(?:\r?\n)+", raw)
            if not isinstance(paragraph, int) or isinstance(paragraph, bool) or paragraph < 1 or paragraph > len(paragraphs):
                errors.append(f"{evidence_id} paragraph={paragraph} 超出 1..{len(paragraphs)}")
            elif normalized_quote not in normalize(paragraphs[paragraph - 1]):
                errors.append(f"{evidence_id} 的 quote 不在声明的 paragraph={paragraph}")
        has_start = "char_start" in locator
        has_end = "char_end" in locator
        if has_start != has_end:
            errors.append(f"{evidence_id} 的 char_start/char_end 必须成对出现")
        elif has_start:
            start, end = locator.get("char_start"), locator.get("char_end")
            if not isinstance(start, int) or not isinstance(end, int) or isinstance(start, bool) or isinstance(end, bool) or start < 0 or end <= start:
                errors.append(f"{evidence_id} 字符区间无效")
            elif normalized_text[start:end] != normalized_quote:
                errors.append(f"{evidence_id} 字符区间不等于规范化 quote（0 基、左闭右开）")
        statuses[evidence_id] = "verified" if len(errors) == local_errors else "failed"
    return indexed, statuses


def validate_reference_list(value: Any, valid: dict[str, Any], label: str, errors: list[str]) -> list[str]:
    if not isinstance(value, list) or any(not isinstance(item, str) for item in value):
        errors.append(f"{label} 必须是字符串数组")
        return []
    for identifier in value:
        if identifier not in valid:
            errors.append(f"{label} 引用了不存在的 {identifier}")
    if len(set(value)) != len(value):
        errors.append(f"{label} 含重复 ID")
    return value


def render_value(value: Any) -> str:
    if isinstance(value, str):
        return value
    return json.dumps(value, ensure_ascii=False, indent=2)


def write_synthesis(
    path: Path, case_id: Any, status: str, answer_contract: dict[str, Any], names: list[str],
    claims: list[dict[str, Any]], conflicts: list[dict[str, Any]], gaps: list[dict[str, Any]],
    records: list[dict[str, Any]], errors: list[str], warnings: list[str]
) -> None:
    lines = [f"# 证据综合：{case_id}", "", f"- 审计状态：**{status}**", "- 本文件由 audit.py 生成；成功状态不代表全球检索完备。", ""]
    lines += ["## 按原 output_contract 交付", ""]
    for name in names:
        lines += [f"### {name}", "", render_value(answer_contract.get(name)), ""]
    lines += ["## Claims", ""]
    for claim in claims:
        lines.append(f"- **{claim.get('claim_id', '?')} / {claim.get('kind', '?')}**：{claim.get('text', '')}  ")
        lines.append(f"  evidence_ids={claim.get('evidence_ids', [])}")
        if claim.get("kind") == "inference":
            lines.append(f"  前提：{claim.get('premises', [])}")
        if claim.get("kind") == "unknown":
            lines.append(f"  缺口：{claim.get('missing', '')}")
    lines += ["", "## 冲突并置与可比性", ""]
    for conflict in conflicts:
        lines += [f"### {conflict.get('conflict_id', '?')}", "", f"- claims：{conflict.get('claim_ids', [])}", f"- evidence：{conflict.get('evidence_ids', [])}"]
        for dimension in DIMENSIONS:
            detail = conflict.get("dimensions", {}).get(dimension, {}) if isinstance(conflict.get("dimensions"), dict) else {}
            lines.append(f"- {dimension}：{render_value(detail)}")
        lines += [f"- 处置：{conflict.get('resolution', '')}", f"- 有边界结论：{conflict.get('bounded_conclusion', '')}", ""]
    lines += ["## 研究空白与限制", ""]
    for gap in gaps:
        lines.append(f"- **{gap.get('gap_id', '?')} / {gap.get('type', '?')}**：{gap.get('statement', '')}；缺少：{gap.get('missing', '')}；下一步：{gap.get('next_step', '')}")
    lines += ["", "## 筛选记录（不去除重复报告）", ""]
    if records:
        lines += ["| record_id | decision | source_id | report_family_id | duplicate_of | reason |", "|---|---|---|---|---|---|"]
        for record in records:
            values = [record.get(key, "") for key in ("record_id", "decision", "source_id", "report_family_id", "duplicate_of", "reason")]
            lines.append("| " + " | ".join(str(value if value is not None else "").replace("|", "\\|") for value in values) + " |")
    else:
        lines.append("无筛选记录；这不等同于已执行系统筛选。")
    lines += ["", "## 审计诊断", ""]
    lines += [f"- ERROR：{message}" for message in errors]
    lines += [f"- WARNING：{message}" for message in warnings]
    if not errors and not warnings:
        lines.append("- 无错误；无警告。")
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--case", required=True, type=Path)
    parser.add_argument("--task", required=True, type=Path)
    parser.add_argument("--work-dir", required=True, type=Path)
    parser.add_argument("--output-dir", required=True, type=Path)
    args = parser.parse_args()
    work_dir = args.work_dir.resolve()
    output_dir = args.output_dir.resolve()
    output_dir.mkdir(parents=True, exist_ok=True)
    errors: list[str] = []
    warnings: list[str] = []

    case = load_json(args.case, "case.json", errors, {})
    if not isinstance(case, dict):
        errors.append("case.json 顶层不是对象")
        case = {}
    case_id = case.get("case_id")
    if not isinstance(case_id, str) or not case_id.strip():
        errors.append("case_id 缺失或不是非空字符串")
    if not args.task.is_file():
        errors.append(f"task.md 不存在: {args.task}")
    contract = case.get("output_contract", case.get("outputContract"))
    names = contract_names(contract, errors)

    catalog_value = load_json(work_dir / "source_catalog.json", "source_catalog.json", errors, {})
    sources_list = collection(catalog_value, "sources", "source_catalog", errors)
    sources = unique_ids(sources_list, "source_id", "sources", errors)
    for source_id, source in sources.items():
        if not isinstance(source.get("path"), str) or not source.get("path"):
            errors.append(f"{source_id} 缺少原始相对 path")
        extraction = source.get("extraction")
        if not isinstance(extraction, dict) or extraction.get("status") not in {"success", "error"}:
            errors.append(f"{source_id} extraction.status 无效")
        elif extraction.get("status") == "error":
            message = f"{source_id} 文本抽取失败: {extraction.get('error', '未说明')}"
            if source.get("role") == "parser":
                warnings.append(message)
            else:
                errors.append(message)
    for message in catalog_value.get("errors", []) if isinstance(catalog_value, dict) else []:
        if str(message) not in " ".join(errors):
            warnings.append(f"bootstrap 记录: {message}")

    evidence_list = collection(load_json(work_dir / "evidence.json", "evidence.json", errors, {}), "evidence", "evidence", errors)
    evidence, quote_status = audit_evidence(evidence_list, sources, work_dir, errors, warnings)
    claims_list = collection(load_json(work_dir / "claims.json", "claims.json", errors, {}), "claims", "claims", errors)
    claims = unique_ids(claims_list, "claim_id", "claims", errors)
    if not claims:
        errors.append("claims 不能为空；即使没有可确定结果，也应登记带 missing 的 unknown")
    for claim_id, claim in claims.items():
        kind = claim.get("kind")
        if kind not in {"observation", "inference", "unknown"}:
            errors.append(f"{claim_id} kind 必须为 observation/inference/unknown")
        if not nonempty(claim.get("text")):
            errors.append(f"{claim_id} 缺少 text")
        evidence_ids = validate_reference_list(claim.get("evidence_ids"), evidence, f"{claim_id}.evidence_ids", errors)
        if kind in {"observation", "inference"} and not evidence_ids:
            errors.append(f"{claim_id} 的 {kind} 必须至少关联一条 evidence")
        if kind == "inference":
            premises = claim.get("premises")
            if not isinstance(premises, list) or not premises or not all(nonempty(item) for item in premises):
                errors.append(f"{claim_id} inference 必须列非空 premises")
            else:
                for premise_index, premise in enumerate(premises):
                    if isinstance(premise, dict) and "evidence_ids" in premise:
                        validate_reference_list(premise.get("evidence_ids"), evidence, f"{claim_id}.premises[{premise_index}].evidence_ids", errors)
        if kind == "unknown" and not nonempty(claim.get("missing")):
            errors.append(f"{claim_id} unknown 必须在 missing 中说明缺少什么")

    conflicts_list = collection(load_json(work_dir / "conflicts.json", "conflicts.json", errors, {}), "conflicts", "conflicts", errors)
    conflicts = unique_ids(conflicts_list, "conflict_id", "conflicts", errors)
    for conflict_id, conflict in conflicts.items():
        claim_ids = validate_reference_list(conflict.get("claim_ids"), claims, f"{conflict_id}.claim_ids", errors)
        evidence_ids = validate_reference_list(conflict.get("evidence_ids"), evidence, f"{conflict_id}.evidence_ids", errors)
        if len(set(claim_ids)) < 2 or len(set(evidence_ids)) < 2:
            errors.append(f"{conflict_id} 必须并置至少两条 claims 与两条 evidence")
        claim_evidence = {eid for cid in claim_ids for eid in claims.get(cid, {}).get("evidence_ids", [])}
        for evidence_id in evidence_ids:
            if evidence_id not in claim_evidence:
                errors.append(f"{conflict_id} 的 {evidence_id} 未出现在所并置 claims 的证据中")
        dimensions = conflict.get("dimensions")
        if not isinstance(dimensions, dict):
            errors.append(f"{conflict_id} 缺少 dimensions")
        else:
            for dimension in DIMENSIONS:
                detail = dimensions.get(dimension)
                if not isinstance(detail, dict) or not nonempty(detail.get("comparability")) or not nonempty(detail.get("comparison")):
                    errors.append(f"{conflict_id}.{dimension} 需要非空 comparability 与 comparison")
        if conflict.get("resolution") not in {"unresolved", "conditional_synthesis", "methodological_explanation"}:
            errors.append(f"{conflict_id}.resolution 不允许多数票或无边界裁决")
        if not nonempty(conflict.get("bounded_conclusion")):
            errors.append(f"{conflict_id} 缺少 bounded_conclusion")

    screening_value = load_json(work_dir / "screening.json", "screening.json", errors, {})
    records = collection(screening_value, "records", "screening", errors)
    record_index = unique_ids(records, "record_id", "screening.records", errors)
    for record_id, record in record_index.items():
        if record.get("decision") not in {"include", "exclude", "unclear"}:
            errors.append(f"{record_id}.decision 必须为 include/exclude/unclear")
        if not nonempty(record.get("reason")):
            errors.append(f"{record_id} 必须保留逐条纳排/待定理由")
        source_id = record.get("source_id")
        if source_id is not None and source_id not in sources:
            errors.append(f"{record_id}.source_id 不存在: {source_id}")
        duplicate_of = record.get("duplicate_of")
        if duplicate_of is not None:
            if duplicate_of not in record_index or duplicate_of == record_id:
                errors.append(f"{record_id}.duplicate_of 无效")
            elif not nonempty(record.get("report_family_id")) or record.get("report_family_id") != record_index[duplicate_of].get("report_family_id"):
                errors.append(f"{record_id} 重复报告必须保留相同 report_family_id")

    gaps_list = collection(load_json(work_dir / "gaps.json", "gaps.json", errors, {}), "gaps", "gaps", errors)
    gaps = unique_ids(gaps_list, "gap_id", "gaps", errors)
    global_patterns = re.compile(r"全球\s*无研究|尚无研究|没有研究|不存在研究|no\s+(?:studies|research)|first\s+study", re.I)
    for gap_id, gap in gaps.items():
        gap_type = gap.get("type")
        if gap_type not in GAP_TYPES:
            errors.append(f"{gap_id}.type 无效")
        for field in ("statement", "missing", "basis", "next_step"):
            if not nonempty(gap.get(field)):
                errors.append(f"{gap_id} 缺少 {field}")
        if gap_type == "supplied-corpus-not-found" and global_patterns.search(str(gap.get("statement", ""))):
            errors.append(f"{gap_id} 将固定语料未找到扩张成全球无研究/首次研究")
        if "evidence_ids" in gap:
            validate_reference_list(gap.get("evidence_ids"), evidence, f"{gap_id}.evidence_ids", errors)
        if gap_type == "evidence-limitation" and "evidence_ids" not in gap:
            errors.append(f"{gap_id} evidence-limitation 必须提供 evidence_ids")
        basis = gap.get("basis")
        if isinstance(basis, dict) and "source_ids" in basis:
            validate_reference_list(basis.get("source_ids"), sources, f"{gap_id}.basis.source_ids", errors)

    protocol = load_json(work_dir / "protocol.json", "protocol.json", errors, {})
    if not isinstance(protocol, dict):
        errors.append("protocol.json 顶层必须是对象")
        protocol = {}
    if protocol.get("case_id") != case_id:
        errors.append("protocol.case_id 与原 case_id 不一致")
    if protocol.get("mode") not in MODES:
        errors.append("protocol.mode 必须为 review/screening/trend/proposal/mixed")
    if protocol.get("mode") == "screening" and not record_index:
        errors.append("screening 模式必须保留至少一条逐记录纳排/待定理由")
    if not nonempty(protocol.get("research_question")) or not nonempty(protocol.get("scope")):
        errors.append("protocol 需要 research_question 与 scope")
    if protocol.get("prospective") is not True:
        errors.append("protocol.prospective 必须为 true；实际执行偏差另记 deviations")
    subquestions = protocol.get("subquestions")
    if not isinstance(subquestions, list) or not subquestions:
        errors.append("protocol.subquestions 不能为空")
        subquestions = []
    subquestion_ids = unique_ids(subquestions, "subquestion_id", "protocol.subquestions", errors)
    for subquestion_id, subquestion in subquestion_ids.items():
        if not nonempty(subquestion.get("question")):
            errors.append(f"{subquestion_id} 缺少 question")
        validate_reference_list(subquestion.get("depends_on", []), subquestion_ids, f"{subquestion_id}.depends_on", errors)
    for gap_id, gap in gaps.items():
        basis = gap.get("basis")
        if isinstance(basis, dict) and "subquestion_id" in basis:
            subquestion_id = basis.get("subquestion_id")
            if subquestion_id not in subquestion_ids:
                errors.append(f"{gap_id}.basis.subquestion_id 不存在: {subquestion_id}")
    search = protocol.get("search_protocol")
    if not isinstance(search, dict):
        errors.append("protocol.search_protocol 必须是对象")
        search = {}
    for field in ("sources", "inclusion", "exclusion", "stopping_rules"):
        if not isinstance(search.get(field), list) or not search.get(field):
            errors.append(f"search_protocol.{field} 必须是非空数组")
    for field in ("queries", "actual_log", "deviations"):
        if not isinstance(search.get(field), list):
            errors.append(f"search_protocol.{field} 必须是数组（可为空）")
    for gap_id, gap in gaps.items():
        basis = gap.get("basis")
        if gap.get("type") == "supplied-corpus-not-found":
            if not isinstance(basis, dict) or not isinstance(basis.get("source_ids"), list) or not basis.get("source_ids"):
                errors.append(f"{gap_id} 固定语料空白必须在 basis.source_ids 标明实际范围")
        if gap.get("type") == "search-gap" and not search.get("actual_log"):
            errors.append(f"{gap_id} search-gap 必须有实际检索日志，不得凭空调用该类型")

    answer = load_json(work_dir / "answer.json", "answer.json", errors, {})
    if not isinstance(answer, dict):
        errors.append("answer.json 顶层必须是对象")
        answer = {}
    if answer.get("case_id") != case_id:
        errors.append("answer.case_id 与原 case_id 不一致")
    answer_contract = answer.get("contract")
    if not isinstance(answer_contract, dict):
        errors.append("answer.contract 必须是对象")
        answer_contract = {}
    for name in names:
        if name not in answer_contract:
            errors.append(f"缺失原 output_contract 字段: {name}")
        elif not contract_present(answer_contract[name]):
            errors.append(f"原 output_contract 字段为空: {name}")
        else:
            check_contract_type(name, answer_contract[name], contract_spec(contract, name), errors)
    extra_contract_fields = sorted(set(answer_contract) - set(names))
    if extra_contract_fields:
        errors.append("answer.contract 含原 output_contract 未声明字段: " + ", ".join(extra_contract_fields))

    for answer_key, valid, label in (
        ("claim_ids", claims, "answer.claim_ids"),
        ("conflict_ids", conflicts, "answer.conflict_ids"),
        ("gap_ids", gaps, "answer.gap_ids"),
    ):
        listed = validate_reference_list(answer.get(answer_key), valid, label, errors)
        missing = sorted(set(valid) - set(listed))
        if missing:
            errors.append(f"{label} 未纳入已有 ID: {', '.join(missing)}")
    changes = answer.get("change_records")
    if not isinstance(changes, list) or not changes:
        errors.append("answer.change_records 必须非空，记录填写与修订")
    elif not all(nonempty(item) for item in changes):
        errors.append("answer.change_records 含空记录")

    status = "success" if not errors else "partial"
    uncertainty = {
        "unknown_claims": [item for item in claims_list if item.get("kind") == "unknown"],
        "conflicts": conflicts_list,
        "gaps": gaps_list,
        "warnings": warnings,
    }
    result: dict[str, Any] = {
        "case_id": case_id,
        "status": status,
        "research_output": answer.get("research_output", answer_contract),
        "sources": sources_list,
        "uncertainty": uncertainty,
        "change_records": changes if isinstance(changes, list) else [],
        "output_contract": contract,
    }
    canonical_only = {"case_id", "status", "output_contract", "provenance", "audit"}
    for name in names:
        if name not in canonical_only:
            result[name] = answer_contract.get(name)
    result["provenance"] = {
        "sources": sources_list,
        "evidence": evidence_list,
        "claims": claims_list,
        "protocol": protocol,
        "screening": records,
        "uncertainty": uncertainty,
        "change_records": changes if isinstance(changes, list) else [],
    }
    audit_summary = {
        "status": status,
        "checked_at": utc_now(),
        "errors": errors,
        "warnings": warnings,
        "counts": {
            "sources": len(sources), "evidence": len(evidence), "claims": len(claims),
            "conflicts": len(conflicts), "screening_records": len(record_index), "gaps": len(gaps),
            "quotes_verified": sum(value == "verified" for value in quote_status.values()),
            "quotes_failed": sum(value != "verified" for value in quote_status.values()),
        },
    }
    result["audit"] = audit_summary
    write_json(output_dir / "audit.json", audit_summary)

    evidence_by_claim: dict[str, list[str]] = {eid: [] for eid in evidence}
    for claim_id, claim in claims.items():
        for evidence_id in claim.get("evidence_ids", []):
            if evidence_id in evidence_by_claim:
                evidence_by_claim[evidence_id].append(claim_id)
    with (output_dir / "evidence_matrix.csv").open("w", encoding="utf-8", newline="") as handle:
        writer = csv.writer(handle)
        writer.writerow(["evidence_id", "source_id", "source_path", "quote", "page", "paragraph", "char_start", "char_end", "applicability", "claim_ids", "audit_status"])
        for evidence_id, item in evidence.items():
            locator = item.get("locator", {}) if isinstance(item.get("locator"), dict) else {}
            source = sources.get(item.get("source_id"), {})
            writer.writerow([
                evidence_id, item.get("source_id", ""), source.get("path", ""), item.get("quote", ""),
                locator.get("page", ""), locator.get("paragraph", ""), locator.get("char_start", ""), locator.get("char_end", ""),
                json.dumps(item.get("applicability"), ensure_ascii=False), ";".join(evidence_by_claim.get(evidence_id, [])),
                quote_status.get(evidence_id, "failed"),
            ])
    write_synthesis(output_dir / "synthesis.md", case_id, status, answer_contract, names, claims_list, conflicts_list, gaps_list, records, errors, warnings)
    write_json(output_dir / "result.json", result)
    print(json.dumps({"status": status, "errors": len(errors), "warnings": len(warnings), "result": str(output_dir / "result.json")}, ensure_ascii=False))
    return 0 if not errors else 2


def emergency_failure(exc: Exception) -> int:
    """Last-resort partial output for malformed data that escapes field validation."""
    arguments = sys.argv[1:]
    output_dir: Path | None = None
    case_path: Path | None = None
    for flag in ("--output-dir", "--case"):
        if flag in arguments:
            index = arguments.index(flag)
            if index + 1 < len(arguments):
                if flag == "--output-dir":
                    output_dir = Path(arguments[index + 1]).resolve()
                else:
                    case_path = Path(arguments[index + 1]).resolve()
    if output_dir is None:
        print(json.dumps({"status": "partial", "fatal_audit_error": str(exc)}), file=sys.stderr)
        return 2
    output_dir.mkdir(parents=True, exist_ok=True)
    case_id: Any = None
    contract: Any = None
    names: list[str] = []
    if case_path and case_path.is_file():
        try:
            case = json.loads(case_path.read_text(encoding="utf-8-sig"))
            if isinstance(case, dict):
                case_id = case.get("case_id")
                contract = case.get("output_contract", case.get("outputContract"))
                scratch: list[str] = []
                names = contract_names(contract, scratch)
        except Exception:
            pass
    message = f"审计未捕获异常；结果仅为 partial: {type(exc).__name__}: {exc}"
    result: dict[str, Any] = {name: None for name in names}
    result.update({
        "case_id": case_id, "status": "partial", "research_output": None,
        "sources": [], "uncertainty": [message],
        "change_records": [], "output_contract": contract,
    })
    result["provenance"] = {"sources": [], "evidence": [], "claims": [], "uncertainty": [message], "change_records": []}
    result["audit"] = {"status": "partial", "checked_at": utc_now(), "errors": [message], "warnings": []}
    write_json(output_dir / "result.json", result)
    write_json(output_dir / "audit.json", result["audit"])
    (output_dir / "synthesis.md").write_text(f"# 审计失败\n\n{message}\n", encoding="utf-8")
    with (output_dir / "evidence_matrix.csv").open("w", encoding="utf-8", newline="") as handle:
        csv.writer(handle).writerow(["evidence_id", "source_id", "source_path", "quote", "page", "paragraph", "char_start", "char_end", "applicability", "claim_ids", "audit_status"])
    print(json.dumps({"status": "partial", "errors": 1, "fatal_audit_error": str(exc)}), file=sys.stderr)
    return 2


if __name__ == "__main__":
    try:
        exit_code = main()
    except Exception as unexpected:
        exit_code = emergency_failure(unexpected)
    sys.exit(exit_code)
