#!/usr/bin/env python3
"""对真实 UTF-8 原文文本执行逐字 quote 验证并计算 Unicode 字符 offsets。"""

import argparse
import json
import sys
from pathlib import Path

from common import ToolError, load_json, write_json

AVAILABILITY = {"full_text", "abstract_only", "unavailable"}
STRENGTHS = {"strong", "qualified", "hypothesis"}


def page_spans(text):
    """返回由换页符分隔的页范围；页码从 1 开始，offset 为码点索引。"""
    spans = []
    start = 0
    pages = text.split("\f")
    for page, segment in enumerate(pages, start=1):
        end = start + len(segment)
        spans.append((page, start, end))
        start = end + 1
    return spans


def page_for_offset(spans, offset):
    for page, start, end in spans:
        if start <= offset <= end:
            return page
    return None


def occurrence_starts(text, quote):
    starts = []
    cursor = 0
    while True:
        found = text.find(quote, cursor)
        if found < 0:
            return starts
        starts.append(found)
        cursor = found + 1


def load_catalog(payload):
    sources = payload.get("sources") if isinstance(payload, dict) else payload
    if not isinstance(sources, list) or not sources:
        raise ToolError("来源目录必须是非空数组，或含非空 sources 数组的对象")
    catalog = {}
    for index, source in enumerate(sources):
        if not isinstance(source, dict):
            raise ToolError(f"sources[{index}] 必须是对象")
        source_id = source.get("source_id")
        if not isinstance(source_id, str) or not source_id.strip():
            raise ToolError(f"sources[{index}].source_id 必须是非空字符串")
        if source_id in catalog:
            raise ToolError(f"source_id 重复: {source_id}")
        availability = source.get("availability")
        metadata_status = source.get("metadata_status", "clear")
        if availability not in AVAILABILITY:
            raise ToolError(f"{source_id}: availability 必须是 {sorted(AVAILABILITY)} 之一")
        if metadata_status not in {"clear", "metadata_conflict"}:
            raise ToolError(f"{source_id}: metadata_status 必须是 clear 或 metadata_conflict")
        file_name = source.get("file_name")
        text_path = source.get("text_path")
        if not isinstance(file_name, str) or not file_name or Path(file_name).name != file_name:
            raise ToolError(f"{source_id}: file_name 必须是不含目录的真实文件名")
        if not isinstance(text_path, str) or not text_path:
            raise ToolError(f"{source_id}: text_path 必须是非空字符串")
        catalog[source_id] = dict(source)
    return catalog


def load_units(payload):
    units = payload.get("evidence") if isinstance(payload, dict) else payload
    if not isinstance(units, list) or not units:
        raise ToolError("证据输入必须是非空数组，或含非空 evidence 数组的对象")
    seen = set()
    for index, unit in enumerate(units):
        if not isinstance(unit, dict):
            raise ToolError(f"evidence[{index}] 必须是对象")
        evidence_id = unit.get("evidence_id")
        if not isinstance(evidence_id, str) or not evidence_id.strip():
            raise ToolError(f"evidence[{index}].evidence_id 必须是非空字符串")
        if evidence_id in seen:
            raise ToolError(f"evidence_id 重复: {evidence_id}")
        seen.add(evidence_id)
    return units


def verify_unit(unit, source, text, spans):
    evidence_id = unit["evidence_id"]
    errors = []
    source_file = unit.get("source_file")
    if source_file != source["file_name"]:
        errors.append(f"source_file 必须逐字等于来源目录 file_name={source['file_name']!r}")
    quote = unit.get("quote")
    if not isinstance(quote, str) or not quote:
        errors.append("quote 必须是非空字符串")
    locator = unit.get("locator")
    if not isinstance(locator, dict):
        errors.append("locator 必须是对象")
        locator = {}
    strength = unit.get("claim_strength")
    if strength not in STRENGTHS:
        errors.append(f"claim_strength 必须是 {sorted(STRENGTHS)} 之一")
    availability = source["availability"]
    metadata_status = source["metadata_status"]
    if availability == "unavailable":
        errors.append("全文与摘要均不可得，不能形成已验证 evidence unit")
    if availability == "abstract_only" and strength == "strong":
        errors.append("仅摘要可得时禁止 strong 论断；改为 qualified/hypothesis 并登记 uncertainty")
    if metadata_status == "metadata_conflict" and strength == "strong":
        errors.append("metadata_conflict 未解决时禁止 strong 论断；改为 qualified/hypothesis 并登记 uncertainty")

    starts = occurrence_starts(text, quote) if isinstance(quote, str) and quote else []
    expected_start = locator.get("start", locator.get("start_offset"))
    if expected_start is not None and (not isinstance(expected_start, int) or isinstance(expected_start, bool) or expected_start < 0):
        errors.append("locator.start 必须是非负整数（Unicode 码点、0 基）")
        expected_start = None
    expected_end = locator.get("end", locator.get("end_offset"))
    if expected_end is not None and (not isinstance(expected_end, int) or isinstance(expected_end, bool) or expected_end < 0):
        errors.append("locator.end 必须是非负整数（开区间端点）")
        expected_end = None
    expected_page = locator.get("page")
    if expected_page is not None and (not isinstance(expected_page, int) or isinstance(expected_page, bool) or expected_page < 1):
        errors.append("locator.page 必须是从 1 开始的整数")
        expected_page = None

    candidates = list(starts)
    if expected_start is not None:
        candidates = [start for start in candidates if start == expected_start]
    if expected_page is not None:
        candidates = [start for start in candidates if page_for_offset(spans, start) == expected_page]
    selected = None
    if not starts and isinstance(quote, str) and quote:
        errors.append("quote 不是来源文本的精确子串；不得通过空白归一化、改写或翻译使其通过")
    elif not candidates:
        errors.append("quote 出现位置与 locator.start/page 不符")
    elif len(candidates) > 1:
        errors.append(f"quote 有 {len(candidates)} 个候选位置；必须用 start 或 page 消歧")
    else:
        selected = candidates[0]

    end = selected + len(quote) if selected is not None else None
    actual_page = page_for_offset(spans, selected) if selected is not None else None
    if selected is not None and expected_end is not None and expected_end != end:
        errors.append(f"locator.end={expected_end} 与逐字 quote 计算值 {end} 不符")

    required_uncertainty = []
    if availability == "abstract_only":
        required_uncertainty.append(f"{evidence_id}: 仅摘要可得；结论须限于摘要明示内容，不能推断全文方法、数据或局限")
    if metadata_status == "metadata_conflict":
        required_uncertainty.append(f"{evidence_id}: 题录 metadata_conflict 未解决；来源身份与结论强度均须保留限定")

    verified = not errors
    result = {
        "evidence_id": evidence_id,
        "claim_id": unit.get("claim_id"),
        "claim_strength": strength,
        "source_id": source["source_id"],
        "source_file": source["file_name"],
        "availability": availability,
        "metadata_status": metadata_status,
        "quote": quote,
        "status": "verified" if verified else "failed",
        "verification_status": "verified" if verified else "failed",
        "locator": {
            "source_file": source["file_name"],
            "start": selected,
            "end": end,
            "offset_unit": "unicode_codepoint",
            "offset_base": 0,
            "end_exclusive": True,
            "page": actual_page,
            "section": locator.get("section"),
            "quote_occurrences_in_text": len(starts),
        },
        "required_uncertainty": required_uncertainty,
        "errors": errors,
    }
    if unit.get("claim_id") is not None and not isinstance(unit.get("claim_id"), str):
        result["errors"].append("claim_id 若提供则必须是字符串")
        result["status"] = result["verification_status"] = "failed"
    return result


def verify(payload_sources, payload_evidence, catalog_path):
    catalog = load_catalog(payload_sources)
    units = load_units(payload_evidence)
    base = Path(catalog_path).resolve().parent
    text_cache = {}
    verified_units = []
    checks = []
    for unit in units:
        evidence_id = unit["evidence_id"]
        source_id = unit.get("source_id")
        source = catalog.get(source_id)
        if source is None:
            verified_units.append({
                "evidence_id": evidence_id, "claim_id": unit.get("claim_id"),
                "source_id": source_id, "source_file": unit.get("source_file"),
                "status": "failed", "verification_status": "failed",
                "locator": unit.get("locator"), "quote": unit.get("quote"),
                "required_uncertainty": [], "errors": ["source_id 不在来源目录中"],
            })
            checks.append({"id": evidence_id, "ok": False, "message": "未知 source_id"})
            continue
        raw_path = Path(source["text_path"])
        text_path = raw_path if raw_path.is_absolute() else base / raw_path
        key = str(text_path.resolve())
        if key not in text_cache:
            try:
                text_cache[key] = text_path.read_text(encoding="utf-8")
            except (OSError, UnicodeError) as exc:
                raise ToolError(f"{source_id}: 无法读取 UTF-8 来源文本 {text_path}: {exc}") from exc
        text = text_cache[key]
        result = verify_unit(unit, source, text, page_spans(text))
        verified_units.append(result)
        checks.append({
            "id": evidence_id, "ok": result["verification_status"] == "verified",
            "source_id": source_id, "message": "; ".join(result["errors"]) or "精确 quote 与 locator 验证通过",
        })
    ok = all(item["verification_status"] == "verified" for item in verified_units)
    return {
        "schema_version": "1.0",
        "tool": "evidence_verify.py",
        "ok": ok,
        "offset_convention": "Unicode codepoint; start 为 0 基，end 为开区间；page 由 U+000C 换页符确定",
        "summary": {
            "evidence_units": len(verified_units),
            "verified": sum(item["verification_status"] == "verified" for item in verified_units),
            "failed": sum(item["verification_status"] != "verified" for item in verified_units),
        },
        "evidence": verified_units,
        "checks": checks,
    }


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--sources", required=True, help="来源目录 JSON；text_path 相对该文件所在目录")
    parser.add_argument("--evidence", required=True, help="待验证 evidence unit JSON")
    parser.add_argument("--output", required=True, help="验证报告 JSON 输出路径")
    args = parser.parse_args(argv)
    try:
        report = verify(
            load_json(args.sources, "来源目录"),
            load_json(args.evidence, "证据输入"),
            args.sources,
        )
        write_json(args.output, report)
        print(json.dumps({"ok": report["ok"], "output": str(Path(args.output)), "summary": report["summary"]}, ensure_ascii=False))
        return 0 if report["ok"] else 2
    except ToolError as exc:
        print(json.dumps({"ok": False, "error": str(exc)}, ensure_ascii=False), file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
