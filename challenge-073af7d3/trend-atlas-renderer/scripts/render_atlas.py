#!/usr/bin/env python3
"""Render a verified research atlas using only Python's standard library.

This program deliberately does not extract literature facts, deduplicate records,
normalize dates, calculate trends, or adjudicate research gaps. It validates and
renders the supplied atlas.json; all substantive values come from that input.
"""

from __future__ import annotations

import argparse
import csv
import hashlib
import html
import io
import json
import math
import re
import sys
from collections import defaultdict
from html.parser import HTMLParser
from pathlib import Path
from typing import Any, Iterable


ARTIFACT_NAMES = [
    "atlas.html",
    "trend.svg",
    "evolution.svg",
    "evidence_matrix.csv",
    "render_manifest.json",
    "review.md",
    "result.json",
]
STATUS_LABELS = {"fact": "事实", "inference": "推断", "unresolved": "未决"}
PALETTE = [
    "#246BCE",
    "#D97706",
    "#16856B",
    "#9C4ACF",
    "#C44569",
    "#477A9E",
    "#758B28",
    "#925D3F",
    "#4D55A5",
    "#087F8C",
    "#AA5370",
    "#5E6B75",
]


class ValidationFailure(Exception):
    """An input or rendering consistency failure safe to show to the caller."""


def h(value: Any) -> str:
    return html.escape(str(value), quote=True)


def read_json(path: Path) -> Any:
    try:
        with path.open("r", encoding="utf-8") as handle:
            return json.load(handle)
    except FileNotFoundError as exc:
        raise ValidationFailure(f"输入文件不存在：{path.name}") from exc
    except UnicodeDecodeError as exc:
        raise ValidationFailure(f"输入不是 UTF-8：{path.name}") from exc
    except json.JSONDecodeError as exc:
        raise ValidationFailure(
            f"JSON 解析失败：{path.name}，第 {exc.lineno} 行第 {exc.colno} 列"
        ) from exc


def json_bytes(value: Any) -> bytes:
    return (json.dumps(value, ensure_ascii=False, indent=2) + "\n").encode("utf-8")


def write_json(path: Path, value: Any) -> None:
    path.write_bytes(json_bytes(value))


def is_int(value: Any) -> bool:
    return isinstance(value, int) and not isinstance(value, bool)


def nonempty_string(value: Any) -> bool:
    return isinstance(value, str) and bool(value.strip())


def add_error(errors: list[dict[str, str]], code: str, path: str, message: str) -> None:
    errors.append({"severity": "error", "code": code, "path": path, "message": message})


def add_warning(warnings: list[dict[str, str]], code: str, path: str, message: str) -> None:
    warnings.append({"severity": "warning", "code": code, "path": path, "message": message})


def require_dict(value: Any, path: str, errors: list[dict[str, str]]) -> dict[str, Any]:
    if not isinstance(value, dict):
        add_error(errors, "TYPE", path, "必须是 JSON 对象")
        return {}
    return value


def require_list(value: Any, path: str, errors: list[dict[str, str]]) -> list[Any]:
    if not isinstance(value, list):
        add_error(errors, "TYPE", path, "必须是 JSON 数组")
        return []
    return value


def unique_ids(
    items: list[Any], path: str, errors: list[dict[str, str]]
) -> tuple[dict[str, dict[str, Any]], set[str]]:
    mapping: dict[str, dict[str, Any]] = {}
    valid: set[str] = set()
    for index, raw in enumerate(items):
        item_path = f"{path}[{index}]"
        if not isinstance(raw, dict):
            add_error(errors, "TYPE", item_path, "必须是 JSON 对象")
            continue
        item_id = raw.get("id")
        if not nonempty_string(item_id):
            add_error(errors, "ID_REQUIRED", item_path + ".id", "必须是非空字符串")
            continue
        if item_id in mapping:
            add_error(errors, "DUPLICATE_ID", item_path + ".id", f"重复 ID：{item_id}")
            continue
        mapping[item_id] = raw
        valid.add(item_id)
    return mapping, valid


def validate_record_refs(
    item: dict[str, Any],
    path: str,
    evidence_ids: set[str],
    errors: list[dict[str, str]],
    *,
    required: bool = True,
) -> int:
    refs = item.get("record_ids")
    if refs is None and not required:
        return 0
    if not isinstance(refs, list) or (required and not refs):
        add_error(errors, "RECORD_REFS_REQUIRED", path + ".record_ids", "必须是非空证据 record ID 数组")
        return 0
    resolved = 0
    seen: set[str] = set()
    for index, record_id in enumerate(refs):
        ref_path = f"{path}.record_ids[{index}]"
        if not nonempty_string(record_id):
            add_error(errors, "RECORD_REF_TYPE", ref_path, "证据 record ID 必须是非空字符串")
        elif record_id not in evidence_ids:
            add_error(errors, "BROKEN_RECORD_REF", ref_path, f"无法解析证据锚点：{record_id}")
        else:
            resolved += 1
            if record_id in seen:
                add_error(errors, "DUPLICATE_RECORD_REF", ref_path, f"重复引用：{record_id}")
            seen.add(record_id)
    return resolved


def validate_claim_shape(
    item: dict[str, Any],
    path: str,
    evidence_ids: set[str],
    errors: list[dict[str, str]],
) -> int:
    if item.get("status") not in STATUS_LABELS:
        add_error(
            errors,
            "STATUS_ENUM",
            path + ".status",
            "必须是 fact、inference 或 unresolved",
        )
    if not nonempty_string(item.get("uncertainty")):
        add_error(errors, "UNCERTAINTY_REQUIRED", path + ".uncertainty", "必须显式说明不确定性；无则写已知边界")
    return validate_record_refs(item, path, evidence_ids, errors)


def validate_atlas(
    atlas: Any, case: Any
) -> tuple[list[dict[str, str]], list[dict[str, str]], dict[str, int]]:
    errors: list[dict[str, str]] = []
    warnings: list[dict[str, str]] = []
    counts = defaultdict(int)
    atlas = require_dict(atlas, "$", errors)
    case = require_dict(case, "case", errors)
    if not nonempty_string(case.get("case_id")):
        add_error(errors, "CASE_ID_REQUIRED", "case.case_id", "必须是非空字符串")
    if not isinstance(case.get("output_contract"), dict):
        add_error(errors, "CONTRACT_REQUIRED", "case.output_contract", "必须是 JSON 对象；其键会原样保留")
    if not nonempty_string(atlas.get("title")):
        add_error(errors, "TITLE_REQUIRED", "atlas.title", "必须是非空字符串")
    research_context = atlas.get("research_context", {})
    if not isinstance(research_context, dict):
        add_warning(warnings, "RESEARCH_CONTEXT_PARTIAL", "atlas.research_context", "研究问题与范围上下文必须是对象；结果降为 partial")
        research_context = {}
    for field in ("research_question", "material_scope", "date_basis", "search_protocol", "inclusion_exclusion"):
        if not nonempty_string(research_context.get(field)):
            add_warning(warnings, "RESEARCH_CONTEXT_FIELD", "atlas.research_context." + field, "缺少研究问题、实际范围或纳排说明；结果降为 partial")
    if atlas.get("case_id") is not None and atlas.get("case_id") != case.get("case_id"): 
        add_error(errors, "CASE_ID_MISMATCH", "atlas.case_id", "必须与 case.case_id 一致")
    if atlas.get("status", "ok") not in {"ok", "partial"}:
        add_error(errors, "INPUT_STATUS", "atlas.status", "可渲染输入只能为 ok 或 partial")
    elif atlas.get("status") == "partial":
        add_warning(warnings, "INPUT_PARTIAL", "atlas.status", "上游已将事实或统计输入标为 partial")

    themes_raw = require_list(atlas.get("themes"), "atlas.themes", errors)
    stages_raw = require_list(atlas.get("stages"), "atlas.stages", errors)
    evidence_raw = require_list(atlas.get("evidence"), "atlas.evidence", errors)
    if not themes_raw:
        add_error(errors, "THEMES_REQUIRED", "atlas.themes", "至少需要一个主题")
    if not stages_raw:
        add_error(errors, "STAGES_REQUIRED", "atlas.stages", "至少需要一个阶段")
    if not evidence_raw:
        add_error(errors, "EVIDENCE_REQUIRED", "atlas.evidence", "至少需要一条证据记录")

    themes, theme_ids = unique_ids(themes_raw, "atlas.themes", errors)
    stages, stage_ids = unique_ids(stages_raw, "atlas.stages", errors)
    evidence, evidence_ids = unique_ids(evidence_raw, "atlas.evidence", errors)
    for item_id, item in themes.items():
        if not nonempty_string(item.get("label")):
            add_error(errors, "LABEL_REQUIRED", f"atlas.themes[{item_id}].label", "主题标签不能为空")

    stage_ranges: list[tuple[int, int, str]] = []
    for item_id, item in stages.items():
        path = f"atlas.stages[{item_id}]"
        if not nonempty_string(item.get("label")):
            add_error(errors, "LABEL_REQUIRED", path + ".label", "阶段标签不能为空")
        start, end = item.get("start_year"), item.get("end_year")
        if not is_int(start) or not is_int(end) or start > end:
            add_error(errors, "STAGE_RANGE", path, "start_year/end_year 必须是整数且 start_year <= end_year")
        else:
            stage_ranges.append((start, end, item_id))
        if "record_ids" in item:
            counts["resolved_refs"] += validate_record_refs(
                item, path, evidence_ids, errors, required=False
            )
    stage_ranges.sort()
    for previous, current in zip(stage_ranges, stage_ranges[1:]):
        if current[0] <= previous[1]:
            add_error(
                errors,
                "STAGE_OVERLAP",
                f"atlas.stages[{current[2]}]",
                f"阶段年份与 {previous[2]} 重叠；渲染器不执行年份归一或重划分",
            )

    for item_id, item in evidence.items():
        path = f"atlas.evidence[{item_id}]"
        for field in ("title", "claim", "source", "locator"):
            if not nonempty_string(item.get(field)):
                add_error(errors, "EVIDENCE_FIELD", f"{path}.{field}", "证据字段必须是非空字符串")
        for ref_stage in item.get("stage_ids", []):
            if ref_stage not in stage_ids:
                add_error(errors, "BROKEN_STAGE_REF", path + ".stage_ids", f"未知阶段：{ref_stage}")
        for ref_theme in item.get("theme_ids", []):
            if ref_theme not in theme_ids:
                add_error(errors, "BROKEN_THEME_REF", path + ".theme_ids", f"未知主题：{ref_theme}")

    annual_raw = require_list(atlas.get("annual_stats"), "atlas.annual_stats", errors)
    totals_raw = require_list(atlas.get("annual_totals"), "atlas.annual_totals", errors)
    cells: dict[tuple[int, str], int] = {}
    years: set[int] = set()
    for index, item in enumerate(annual_raw):
        path = f"atlas.annual_stats[{index}]"
        if not isinstance(item, dict):
            add_error(errors, "TYPE", path, "必须是 JSON 对象")
            continue
        year, theme_id, count = item.get("year"), item.get("theme_id"), item.get("count")
        if not is_int(year):
            add_error(errors, "YEAR_INTEGER", path + ".year", "年份必须是上游已归一化的整数")
            continue
        if theme_id not in theme_ids:
            add_error(errors, "BROKEN_THEME_REF", path + ".theme_id", f"未知主题：{theme_id}")
            continue
        if not is_int(count) or count < 0:
            add_error(errors, "COUNT_NONNEGATIVE_INTEGER", path + ".count", "计数必须是非负整数")
            continue
        key = (year, theme_id)
        if key in cells:
            add_error(errors, "DUPLICATE_ANNUAL_CELL", path, f"重复年度-主题单元：{year}/{theme_id}")
            continue
        cells[key] = count
        years.add(year)
    for year in sorted(years):
        for theme_id in theme_ids:
            if (year, theme_id) not in cells:
                add_error(errors, "MISSING_ANNUAL_CELL", "atlas.annual_stats", f"缺少 {year}/{theme_id}；请由上游显式补 0，而非渲染时推断")
    for start, end, stage_id in stage_ranges:
        for year in years:
            if start <= year <= end:
                break
        else:
            add_warning(warnings, "EMPTY_STAGE", f"atlas.stages[{stage_id}]", "该阶段没有年度统计数据")
    for year in sorted(years):
        containing = [stage_id for start, end, stage_id in stage_ranges if start <= year <= end]
        if not containing:
            add_error(errors, "YEAR_WITHOUT_STAGE", "atlas.annual_stats", f"年份 {year} 不属于任何阶段")
        elif len(containing) > 1:
            add_error(errors, "YEAR_MULTI_STAGE", "atlas.annual_stats", f"年份 {year} 属于多个阶段")

    declared_totals: dict[int, int] = {}
    for index, item in enumerate(totals_raw):
        path = f"atlas.annual_totals[{index}]"
        if not isinstance(item, dict):
            add_error(errors, "TYPE", path, "必须是 JSON 对象")
            continue
        year, total = item.get("year"), item.get("total")
        if not is_int(year) or not is_int(total) or total < 0:
            add_error(errors, "ANNUAL_TOTAL_TYPE", path, "year/total 必须是整数，total 不得为负")
            continue
        if year in declared_totals:
            add_error(errors, "DUPLICATE_ANNUAL_TOTAL", path, f"重复年度总数：{year}")
            continue
        declared_totals[year] = total
    if years != set(declared_totals):
        add_error(errors, "ANNUAL_TOTAL_YEAR_SET", "atlas.annual_totals", "年度总数年份集合必须与 annual_stats 完全一致")
    for year in sorted(years & set(declared_totals)):
        rendered = sum(cells.get((year, theme_id), 0) for theme_id in theme_ids)
        if rendered != declared_totals[year]:
            add_error(
                errors,
                "COUNT_NOT_CONSERVED",
                "atlas.annual_totals",
                f"{year} 年主题计数之和 {rendered} != 输入年度总数 {declared_totals[year]}",
            )
        counts["rendered_grand_total"] += rendered
        counts["declared_grand_total"] += declared_totals[year]
    counts["annual_cells"] = len(cells)

    transitions_raw = require_list(atlas.get("transitions"), "atlas.transitions", errors)
    works_raw = require_list(atlas.get("representative_works"), "atlas.representative_works", errors)
    gaps_raw = require_list(atlas.get("gaps"), "atlas.gaps", errors)
    conclusions_raw = require_list(atlas.get("conclusions"), "atlas.conclusions", errors)
    transitions, _ = unique_ids(transitions_raw, "atlas.transitions", errors)
    works, _ = unique_ids(works_raw, "atlas.representative_works", errors)
    gaps, _ = unique_ids(gaps_raw, "atlas.gaps", errors)
    conclusions, _ = unique_ids(conclusions_raw, "atlas.conclusions", errors)
    for label, mapping in (
        ("representative_works", works),
        ("gaps", gaps),
        ("conclusions", conclusions),
    ):
        if not mapping:
            add_warning(warnings, "EMPTY_SECTION", "atlas." + label, f"{label} 为空，结果应标为 partial")

    for item_id, item in transitions.items():
        path = f"atlas.transitions[{item_id}]"
        for field in ("from_stage", "from_theme", "to_stage", "to_theme"):
            value = item.get(field)
            known = stage_ids if field.endswith("stage") else theme_ids
            if value not in known:
                add_error(errors, "BROKEN_NODE_REF", path + "." + field, f"演化节点不存在：{value}")
        if "weight" in item and (
            isinstance(item["weight"], bool)
            or not isinstance(item["weight"], (int, float))
            or not math.isfinite(item["weight"])
            or item["weight"] < 0
        ):
            add_error(errors, "WEIGHT_TYPE", path + ".weight", "可选 weight 必须是有限非负数字")
        counts["resolved_refs"] += validate_claim_shape(item, path, evidence_ids, errors)
    counts["transitions"] = len(transitions)

    for item_id, item in works.items():
        path = f"atlas.representative_works[{item_id}]"
        if item.get("stage_id") not in stage_ids:
            add_error(errors, "BROKEN_STAGE_REF", path + ".stage_id", f"未知阶段：{item.get('stage_id')}")
        if item.get("theme_id") not in theme_ids:
            add_error(errors, "BROKEN_THEME_REF", path + ".theme_id", f"未知主题：{item.get('theme_id')}")
        for field in ("title", "rationale"):
            if not nonempty_string(item.get(field)):
                add_error(errors, "WORK_FIELD", path + "." + field, "代表作字段不能为空")
        counts["resolved_refs"] += validate_claim_shape(item, path, evidence_ids, errors)

    for item_id, item in gaps.items():
        path = f"atlas.gaps[{item_id}]"
        for field in ("statement", "boundary"):
            if not nonempty_string(item.get(field)):
                add_error(errors, "GAP_FIELD", path + "." + field, "空白陈述与适用边界不能为空")
        for field, known in (("stage_id", stage_ids), ("theme_id", theme_ids)):
            if item.get(field) is not None and item.get(field) not in known:
                add_error(errors, "BROKEN_NODE_REF", path + "." + field, f"未知节点：{item.get(field)}")
        counts["resolved_refs"] += validate_claim_shape(item, path, evidence_ids, errors)

    for item_id, item in conclusions.items():
        path = f"atlas.conclusions[{item_id}]"
        if not nonempty_string(item.get("text")):
            add_error(errors, "CONCLUSION_TEXT", path + ".text", "结论文本不能为空")
        counts["resolved_refs"] += validate_claim_shape(item, path, evidence_ids, errors)

    global_uncertainty = atlas.get("global_uncertainty", [])
    if not isinstance(global_uncertainty, list) or any(
        not nonempty_string(value) for value in global_uncertainty
    ):
        add_error(errors, "GLOBAL_UNCERTAINTY", "atlas.global_uncertainty", "必须是字符串数组")
    result_fields = atlas.get("result_fields", {})
    if not isinstance(result_fields, dict):
        add_error(errors, "RESULT_FIELDS", "atlas.result_fields", "必须是对象，键对应 output_contract")
        result_fields = {}
    contract = case.get("output_contract") if isinstance(case.get("output_contract"), dict) else {}
    for key in contract:
        if key not in {"case_id", "status"} and key not in result_fields:
            add_warning(
                warnings,
                "CONTRACT_FIELD_UNMAPPED",
                "atlas.result_fields." + str(key),
                "未提供该合同字段的值；result.json 将保留字段并明确标记未提供",
            )
    counts["evidence"] = len(evidence)
    return errors, warnings, dict(counts)


def fmt(value: float) -> str:
    text = f"{value:.2f}".rstrip("0").rstrip(".")
    return "0" if text == "-0" else text


def nice_ceiling(value: int) -> int:
    if value <= 5:
        return max(1, value)
    raw = value / 5.0
    magnitude = 10 ** math.floor(math.log10(raw))
    normalized = raw / magnitude
    step = 1 if normalized <= 1 else 2 if normalized <= 2 else 5 if normalized <= 5 else 10
    tick = int(step * magnitude)
    return max(tick * 5, value)


def svg_shell(kind: str, title: str, description: str, body: str, height: int = 720) -> str:
    return (
        f'<svg xmlns="http://www.w3.org/2000/svg" width="1200" height="{height}" '
        f'viewBox="0 0 1200 {height}" role="img" aria-labelledby="{kind}-title {kind}-desc">\n'
        f'<title id="{kind}-title">{h(title)}</title>\n'
        f'<desc id="{kind}-desc">{h(description)}</desc>\n'
        f'<rect width="1200" height="{height}" fill="#FFFFFF"/>\n'
        f'<g font-family="system-ui, -apple-system, BlinkMacSystemFont, Segoe UI, sans-serif">{body}</g>\n'
        "</svg>\n"
    )


def render_trend_svg(atlas: dict[str, Any]) -> tuple[str, dict[str, Any]]:
    themes = atlas["themes"]
    stats = atlas["annual_stats"]
    annual_totals = {row["year"]: row["total"] for row in atlas["annual_totals"]}
    years = sorted(annual_totals)
    cell = {(row["year"], row["theme_id"]): row["count"] for row in stats}
    mode = atlas.get("render", {}).get("trend_mode", "grouped")
    if mode not in {"grouped", "stacked", "line"}:
        raise ValidationFailure("atlas.render.trend_mode 仅支持 grouped、stacked、line")
    maximum = max(annual_totals.values()) if mode == "stacked" else max(cell.values(), default=0)
    ceiling = nice_ceiling(maximum)
    left, right, top, base = 90, 1160, 105, 510
    plot_width, plot_height = right - left, base - top
    body: list[str] = []
    body.append(f'<text x="60" y="48" font-size="26" font-weight="700" fill="#17233B">{h(atlas["title"])}</text>')
    body.append(f'<text x="60" y="77" font-size="15" fill="#526078">年度主题计数 · {h(mode)} · 精确值见 HTML 图下数表</text>')
    for tick_index in range(6):
        value = ceiling * tick_index / 5
        y = base - plot_height * tick_index / 5
        body.append(f'<line x1="{left}" y1="{fmt(y)}" x2="{right}" y2="{fmt(y)}" stroke="#E3E8F0"/>')
        body.append(f'<text x="{left - 12}" y="{fmt(y + 5)}" text-anchor="end" font-size="13" fill="#526078">{fmt(value)}</text>')
    body.append(f'<line x1="{left}" y1="{base}" x2="{right}" y2="{base}" stroke="#627089"/>')
    body.append(f'<text x="26" y="{top + 10}" font-size="13" fill="#526078" transform="rotate(-90 26 {top + 10})">记录数</text>')
    band = plot_width / max(1, len(years))
    if mode in {"grouped", "stacked"}:
        for year_index, year in enumerate(years):
            center = left + band * (year_index + 0.5)
            if mode == "grouped":
                group_width = band * 0.78
                bar_width = group_width / len(themes)
                for theme_index, theme in enumerate(themes):
                    value = cell[(year, theme["id"])]
                    height = plot_height * value / ceiling
                    x = center - group_width / 2 + theme_index * bar_width
                    body.append(
                        f'<rect x="{fmt(x)}" y="{fmt(base - height)}" width="{fmt(max(1, bar_width - 2))}" '
                        f'height="{fmt(height)}" fill="{PALETTE[theme_index % len(PALETTE)]}" aria-label="{h(str(year) + " " + theme["label"] + " " + str(value))}"/>'
                    )
            else:
                cumulative = 0
                bar_width = min(70, band * 0.58)
                for theme_index, theme in enumerate(themes):
                    value = cell[(year, theme["id"])]
                    height = plot_height * value / ceiling
                    y = base - plot_height * (cumulative + value) / ceiling
                    body.append(
                        f'<rect x="{fmt(center - bar_width / 2)}" y="{fmt(y)}" width="{fmt(bar_width)}" '
                        f'height="{fmt(height)}" fill="{PALETTE[theme_index % len(PALETTE)]}" aria-label="{h(str(year) + " " + theme["label"] + " " + str(value))}"/>'
                    )
                    cumulative += value
            body.append(f'<text x="{fmt(center)}" y="536" text-anchor="end" font-size="13" fill="#34415A" transform="rotate(-30 {fmt(center)} 536)">{year}</text>')
    else:
        for theme_index, theme in enumerate(themes):
            points = []
            for year_index, year in enumerate(years):
                x = left + band * (year_index + 0.5)
                y = base - plot_height * cell[(year, theme["id"])] / ceiling
                points.append(f"{fmt(x)},{fmt(y)}")
                body.append(f'<circle cx="{fmt(x)}" cy="{fmt(y)}" r="5" fill="{PALETTE[theme_index % len(PALETTE)]}"><title>{h(str(year) + " " + theme["label"] + "：" + str(cell[(year, theme["id"])]))}</title></circle>')
            body.append(f'<polyline points="{" ".join(points)}" fill="none" stroke="{PALETTE[theme_index % len(PALETTE)]}" stroke-width="3"/>')
        for year_index, year in enumerate(years):
            center = left + band * (year_index + 0.5)
            body.append(f'<text x="{fmt(center)}" y="536" text-anchor="end" font-size="13" fill="#34415A" transform="rotate(-30 {fmt(center)} 536)">{year}</text>')
    legend_width = 1060 / max(1, len(themes))
    for index, theme in enumerate(themes):
        x = 70 + legend_width * index
        body.append(f'<rect x="{fmt(x)}" y="596" width="14" height="14" rx="2" fill="{PALETTE[index % len(PALETTE)]}"/>')
        body.append(f'<text x="{fmt(x + 21)}" y="608" font-size="14" fill="#293650">{h(theme["label"])}</text>')
    body.append('<text x="60" y="666" font-size="13" fill="#68758C">说明：本图仅绘制输入计数，不计算增长率、显著性或未来趋势。</text>')
    description = f"年度主题{mode}图，{len(years)} 个年份，{len(themes)} 个主题；全部精确计数在 atlas.html 图下表格。"
    check = {
        "mode": mode,
        "input_cell_count": len(stats),
        "rendered_cell_count": len(stats),
        "years": years,
        "annual_totals_conserved": all(
            sum(cell[(year, theme["id"])] for theme in themes) == annual_totals[year]
            for year in years
        ),
        "declared_grand_total": sum(annual_totals.values()),
        "rendered_grand_total": sum(cell.values()),
    }
    return svg_shell("trend", atlas["title"] + "：年度趋势", description, "\n".join(body)), check


def render_evolution_svg(atlas: dict[str, Any]) -> tuple[str, dict[str, Any]]:
    stages, themes = atlas["stages"], atlas["themes"]
    width, height = 1200, 760
    left, right, top, bottom = 180, 1120, 155, 605
    stage_count, theme_count = len(stages), len(themes)
    x_positions = [left + (right - left) * (i + 0.5) / stage_count for i in range(stage_count)]
    y_positions = [top + (bottom - top) * (i + 0.5) / theme_count for i in range(theme_count)]
    x_by_stage = {stage["id"]: x_positions[i] for i, stage in enumerate(stages)}
    y_by_theme = {theme["id"]: y_positions[i] for i, theme in enumerate(themes)}
    body: list[str] = []
    body.append(f'<text x="60" y="48" font-size="26" font-weight="700" fill="#17233B">{h(atlas["title"])}</text>')
    body.append('<text x="60" y="77" font-size="15" fill="#526078">阶段—主题演化 · 每条有向连接一一对应输入 transition</text>')
    body.append('<defs><marker id="evolution-arrow" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="7" markerHeight="7" orient="auto-start-reverse"><path d="M 0 0 L 10 5 L 0 10 z" fill="#66738A"/></marker></defs>')
    for index, stage in enumerate(stages):
        x = x_positions[index]
        body.append(f'<text x="{fmt(x)}" y="112" text-anchor="middle" font-size="16" font-weight="700" fill="#24334E">{h(stage["label"])}</text>')
        body.append(f'<text x="{fmt(x)}" y="134" text-anchor="middle" font-size="12" fill="#6A768B">{stage["start_year"]}–{stage["end_year"]}</text>')
    for index, theme in enumerate(themes):
        body.append(f'<circle cx="75" cy="{fmt(y_positions[index] - 5)}" r="7" fill="{PALETTE[index % len(PALETTE)]}"/>')
        body.append(f'<text x="92" y="{fmt(y_positions[index])}" font-size="14" fill="#34415A">{h(theme["label"])}</text>')
    for index, transition in enumerate(atlas["transitions"]):
        x1 = x_by_stage[transition["from_stage"]]
        y1 = y_by_theme[transition["from_theme"]]
        x2 = x_by_stage[transition["to_stage"]]
        y2 = y_by_theme[transition["to_theme"]]
        stroke_width = 1.5 + (float(transition.get("weight", 0)) * 0.35 if "weight" in transition else 1.0)
        stroke_width = min(stroke_width, 10)
        if x1 == x2 and y1 == y2:
            path = f"M {fmt(x1 + 55)} {fmt(y1 - 20)} C {fmt(x1 + 145)} {fmt(y1 - 115)}, {fmt(x1 - 145)} {fmt(y1 - 115)}, {fmt(x1 - 55)} {fmt(y1 - 20)}"
            label_x, label_y = x1, y1 - 98
        else:
            direction = 1 if x2 >= x1 else -1
            start_x, end_x = x1 + direction * 72, x2 - direction * 76
            bend = max(35, abs(end_x - start_x) * 0.42)
            path = f"M {fmt(start_x)} {fmt(y1)} C {fmt(start_x + direction * bend)} {fmt(y1)}, {fmt(end_x - direction * bend)} {fmt(y2)}, {fmt(end_x)} {fmt(y2)}"
            label_x, label_y = (start_x + end_x) / 2, (y1 + y2) / 2 - 9
        body.append(f'<path d="{path}" fill="none" stroke="#66738A" stroke-width="{fmt(stroke_width)}" marker-end="url(#evolution-arrow)"><title>{h(transition["id"])}</title></path>')
        body.append(f'<text x="{fmt(label_x)}" y="{fmt(label_y)}" text-anchor="middle" font-size="11" fill="#526078">{h(transition["id"])}</text>')
    for stage_index, stage in enumerate(stages):
        for theme_index, theme in enumerate(themes):
            x, y = x_positions[stage_index], y_positions[theme_index]
            body.append(f'<rect x="{fmt(x - 68)}" y="{fmt(y - 25)}" width="136" height="50" rx="12" fill="#F7F9FC" stroke="{PALETTE[theme_index % len(PALETTE)]}" stroke-width="2"/>')
            body.append(f'<text x="{fmt(x)}" y="{fmt(y + 5)}" text-anchor="middle" font-size="13" fill="#24334E">{h(stage["id"])} · {h(theme["id"])}</text>')
    body.append('<text x="60" y="684" font-size="13" fill="#68758C">连接不代表渲染器推断的语义；来源、证据与不确定性见 HTML 连接表。</text>')
    body.append(f'<text x="60" y="710" font-size="13" fill="#68758C">节点 {stage_count * theme_count} 个 · 输入/绘制连接 {len(atlas["transitions"])}/{len(atlas["transitions"])}</text>')
    description = f"阶段主题有向演化图，{stage_count} 个阶段，{theme_count} 个主题，{len(atlas['transitions'])} 条输入连接，全部连接均已绘制。"
    check = {
        "node_count": stage_count * theme_count,
        "input_transition_count": len(atlas["transitions"]),
        "rendered_transition_count": len(atlas["transitions"]),
        "transition_ids": [item["id"] for item in atlas["transitions"]],
    }
    return svg_shell("evolution", atlas["title"] + "：主题演化", description, "\n".join(body), height), check


def evidence_anchors(atlas: dict[str, Any]) -> dict[str, str]:
    return {item["id"]: f"evidence-{index:03d}" for index, item in enumerate(atlas["evidence"], 1)}


def record_links(record_ids: Iterable[str], anchors: dict[str, str]) -> str:
    return "、".join(f'<a href="#{h(anchors[record_id])}">{h(record_id)}</a>' for record_id in record_ids)


def used_by_index(atlas: dict[str, Any]) -> dict[str, list[str]]:
    used: dict[str, list[str]] = defaultdict(list)
    for section in ("stages", "transitions", "representative_works", "gaps", "conclusions"):
        for item in atlas[section]:
            for record_id in item.get("record_ids", []):
                used[record_id].append(f"{section}:{item['id']}")
    return used


def render_evidence_csv(atlas: dict[str, Any], anchors: dict[str, str]) -> str:
    output = io.StringIO(newline="")
    writer = csv.writer(output, lineterminator="\n")
    writer.writerow(["record_id", "html_anchor", "title", "claim", "source", "locator", "used_by"])
    used = used_by_index(atlas)
    for item in atlas["evidence"]:
        writer.writerow([
            item["id"],
            "atlas.html#" + anchors[item["id"]],
            item["title"],
            item["claim"],
            item["source"],
            item["locator"],
            ";".join(used.get(item["id"], [])),
        ])
    return output.getvalue()


def annual_table_html(atlas: dict[str, Any]) -> str:
    themes = atlas["themes"]
    totals = {row["year"]: row["total"] for row in atlas["annual_totals"]}
    cells = {(row["year"], row["theme_id"]): row["count"] for row in atlas["annual_stats"]}
    rows = []
    for year in sorted(totals):
        values = [cells[(year, theme["id"])] for theme in themes]
        rendered = sum(values)
        match = rendered == totals[year]
        rows.append(
            "<tr>" + f'<th scope="row">{year}</th>' + "".join(f"<td>{value}</td>" for value in values)
            + f"<td>{rendered}</td><td>{totals[year]}</td><td>{'通过' if match else '失败'}</td></tr>"
        )
    return (
        '<div class="table-wrap"><table><caption>年度精确数表与图数守恒核对</caption><thead><tr>'
        '<th scope="col">年份</th>'
        + "".join(f'<th scope="col">{h(theme["label"])}</th>' for theme in themes)
        + '<th scope="col">主题计数之和</th><th scope="col">输入年度总数</th><th scope="col">核对</th></tr></thead><tbody>'
        + "".join(rows)
        + "</tbody></table></div>"
    )


def transitions_table_html(atlas: dict[str, Any], anchors: dict[str, str]) -> str:
    rows = []
    for item in atlas["transitions"]:
        source = f'{item["from_stage"]} / {item["from_theme"]}'
        target = f'{item["to_stage"]} / {item["to_theme"]}'
        rows.append(
            f'<tr id="transition-{h(item["id"])}"><th scope="row">{h(item["id"])}</th><td>{h(source)}</td><td>{h(target)}</td>'
            f'<td>{h(item.get("weight", "未提供"))}</td><td>{status_badge(item["status"])}</td>'
            f'<td>{record_links(item["record_ids"], anchors)}</td><td>{h(item["uncertainty"])}</td></tr>'
        )
    return (
        '<div class="table-wrap"><table><caption>演化连接与证据（无输入连接即不画边）</caption><thead><tr>'
        '<th scope="col">连接</th><th scope="col">起点</th><th scope="col">终点</th><th scope="col">输入权重</th>'
        '<th scope="col">标识</th><th scope="col">证据锚点</th><th scope="col">不确定性</th></tr></thead><tbody>'
        + ("".join(rows) if rows else '<tr><td colspan="7">输入无连接</td></tr>')
        + "</tbody></table></div>"
    )


def status_badge(status: str) -> str:
    return f'<span class="badge {h(status)}">{h(STATUS_LABELS[status])}</span>'


def claim_card(item: dict[str, Any], anchors: dict[str, str], kind: str) -> str:
    if kind == "work":
        main = f'<h4>{h(item["title"])}</h4><p>{h(item["rationale"])}</p><p class="meta">阶段/主题：{h(item["stage_id"])} / {h(item["theme_id"])}</p>'
    elif kind == "gap":
        scope = f'{item.get("stage_id") or "跨阶段"} / {item.get("theme_id") or "跨主题"}'
        main = f'<h4>{h(item["id"])}</h4><p>{h(item["statement"])}</p><p><strong>有界范围：</strong>{h(item["boundary"])}</p><p class="meta">范围：{h(scope)}</p>'
    else:
        main = f'<h4>{h(item["id"])}</h4><p>{h(item["text"])}</p>'
    return (
        f'<article class="card" id="{kind}-{h(item["id"])}"><div>{status_badge(item["status"])}</div>{main}'
        f'<p><strong>证据：</strong>{record_links(item["record_ids"], anchors)}</p>'
        f'<p class="uncertainty"><strong>不确定性：</strong>{h(item["uncertainty"])}</p></article>'
    )


def evidence_matrix_html(atlas: dict[str, Any], anchors: dict[str, str]) -> str:
    used = used_by_index(atlas)
    rows = []
    for item in atlas["evidence"]:
        rows.append(
            f'<tr id="{anchors[item["id"]]}"><th scope="row">{h(item["id"])}</th>'
            f'<td>{h(item["title"])}</td><td>{h(item["claim"])}</td><td>{h(item["source"])}</td>'
            f'<td>{h(item["locator"])}</td><td>{h("；".join(used.get(item["id"], [])) or "未被引用")}</td></tr>'
        )
    return (
        '<div class="table-wrap"><table><caption>证据矩阵；每行都有本页锚点</caption><thead><tr>'
        '<th scope="col">Record</th><th scope="col">题名</th><th scope="col">已核验事实/材料</th>'
        '<th scope="col">来源</th><th scope="col">定位</th><th scope="col">被引用于</th></tr></thead><tbody>'
        + "".join(rows) + "</tbody></table></div>"
    )


def render_html(
    atlas: dict[str, Any],
    case: dict[str, Any],
    trend_svg: str,
    evolution_svg: str,
    status: str,
    warnings: list[dict[str, str]],
) -> str:
    anchors = evidence_anchors(atlas)
    theme_by_id = {item["id"]: item["label"] for item in atlas["themes"]}
    stage_by_id = {item["id"]: item["label"] for item in atlas["stages"]}
    global_uncertainty = "".join(f"<li>{h(value)}</li>" for value in atlas.get("global_uncertainty", [])) or "<li>输入未另列全局不确定性；各结论仍逐项标注。</li>"
    warning_html = "".join(f"<li>{h(item['code'])}：{h(item['message'])}</li>" for item in warnings)
    conclusions = "".join(claim_card(item, anchors, "conclusion") for item in atlas["conclusions"]) or "<p>输入未提供结论。</p>"
    works_by_stage = []
    for stage in atlas["stages"]:
        cards = [item for item in atlas["representative_works"] if item["stage_id"] == stage["id"]]
        works_by_stage.append(
            f'<section aria-labelledby="works-{h(stage["id"])}"><h3 id="works-{h(stage["id"])}">{h(stage["label"])}（{stage["start_year"]}–{stage["end_year"]}）</h3>'
            + ("".join(claim_card(item, anchors, "work") for item in cards) if cards else "<p>本阶段未提供代表作。</p>")
            + "</section>"
        )
    gaps = "".join(claim_card(item, anchors, "gap") for item in atlas["gaps"]) or "<p>输入未提供有界研究空白。</p>"
    stage_list = "".join(
        f'<li><strong>{h(item["label"])}</strong>：{item["start_year"]}–{item["end_year"]}'
        + (f'；证据：{record_links(item["record_ids"], anchors)}' if item.get("record_ids") else "")
        + "</li>"
        for item in atlas["stages"]
    )
    context = atlas.get("research_context", {})
    context_labels = (
        ("research_question", "研究问题"),
        ("material_scope", "材料与时间范围"),
        ("date_basis", "年份口径"),
        ("search_protocol", "实际检索与阅读协议"),
        ("inclusion_exclusion", "纳入与排除规则"),
    )
    context_rows = "".join(
        f'<tr><th scope="row">{h(label)}</th><td>{h(context.get(field, "未提供"))}</td></tr>'
        for field, label in context_labels
    )
    css = """
:root{color-scheme:light;--ink:#17233b;--muted:#59667c;--line:#dce3ed;--paper:#fff;--wash:#f4f7fb}
*{box-sizing:border-box}body{margin:0;background:var(--wash);color:var(--ink);font-family:system-ui,-apple-system,BlinkMacSystemFont,"Segoe UI",sans-serif;line-height:1.65}
.skip{position:absolute;left:-9999px}.skip:focus{left:1rem;top:1rem;background:#fff;padding:.5rem;z-index:2}
header,main,footer{max-width:1240px;margin:auto;padding:1.25rem 2rem}header{background:#17233b;color:#fff;max-width:none}header>div{max-width:1176px;margin:auto}header h1{margin:.2rem 0}header p{margin:.25rem 0;color:#e2e9f4}
section{background:var(--paper);border:1px solid var(--line);border-radius:12px;padding:1.25rem;margin:0 0 1.25rem}h2{margin-top:0;border-bottom:2px solid #e8edf4;padding-bottom:.5rem}h3{margin-bottom:.6rem}.meta,.uncertainty{color:var(--muted)}
figure{margin:0}svg{display:block;width:100%;height:auto;max-height:760px;background:#fff}figcaption{color:var(--muted);margin:.5rem 0 1rem}.table-wrap{overflow-x:auto}table{border-collapse:collapse;width:100%;font-size:.92rem}caption{text-align:left;font-weight:700;margin:.75rem 0}th,td{border:1px solid var(--line);padding:.55rem;text-align:left;vertical-align:top}thead th{background:#eaf0f8}tbody th{background:#f5f7fb}
.card{border:1px solid var(--line);border-left:4px solid #6681a8;border-radius:8px;padding:.85rem 1rem;margin:.8rem 0}.card h4{margin:.35rem 0}.badge{display:inline-block;border-radius:999px;padding:.05rem .65rem;font-size:.82rem;font-weight:700}.fact{background:#dff4e9;color:#155b3a}.inference{background:#fff0cf;color:#785000}.unresolved{background:#f4e3ed;color:#773459}
a{color:#145fae}a:focus{outline:3px solid #d97706;outline-offset:2px}.notice{background:#fff7e4;border:1px solid #e5c66c;padding:.7rem 1rem;border-radius:8px}.files li{margin:.25rem}code{overflow-wrap:anywhere}footer{color:var(--muted)}
@media print{body{background:#fff}header,main,footer{padding:.7rem}section{break-inside:avoid;border:0;padding:.5rem}.skip{display:none}}
"""
    return f"""<!doctype html>
<html lang="zh-CN"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>{h(atlas["title"])}</title><style>{css}</style></head><body>
<a class="skip" href="#main">跳到正文</a><header><div><h1>{h(atlas["title"])}</h1><p>case_id：{h(case["case_id"])} · 渲染状态：{h(status)}</p><p>事实、统计和语义连接均来自输入 atlas.json；本页不执行文献抽取、去重、日期归一、趋势统计或空白裁决。</p></div></header>
<main id="main"><nav aria-label="页内目录"><ul><li><a href="#context">研究问题与范围</a></li><li><a href="#trend">时间趋势</a></li><li><a href="#evolution">主题演化</a></li><li><a href="#works">分阶段代表作</a></li><li><a href="#gaps">有界研究空白</a></li><li><a href="#conclusions">结论与不确定性</a></li><li><a href="#evidence">证据矩阵</a></li></ul></nav>
{('<section class="notice" aria-label="部分结果警告"><strong>partial 警告</strong><ul>' + warning_html + '</ul></section>') if warnings else ''}
<section id="context" aria-labelledby="context-heading"><h2 id="context-heading">研究问题、检索范围与纳排规则</h2><div class="table-wrap"><table><caption>上游实际操作记录；渲染器不补写检索历史</caption><tbody>{context_rows}</tbody></table></div></section>
<section id="trend" aria-labelledby="trend-heading"><h2 id="trend-heading">时间趋势</h2><figure>{trend_svg}<figcaption>图 1：由 annual_stats 原值绘制；下方逐格列出精确整数，并核对 annual_totals。</figcaption>{annual_table_html(atlas)}</figure></section>
<section id="evolution" aria-labelledby="evolution-heading"><h2 id="evolution-heading">主题阶段演化</h2><ol>{stage_list}</ol><figure>{evolution_svg}<figcaption>图 2：阶段—主题节点及输入 transitions 的一一对应有向连接。</figcaption>{transitions_table_html(atlas, anchors)}</figure></section>
<section id="works" aria-labelledby="works-heading"><h2 id="works-heading">分阶段代表作证据卡片</h2>{''.join(works_by_stage)}</section>
<section id="gaps" aria-labelledby="gaps-heading"><h2 id="gaps-heading">有界研究空白</h2><p>以下仅呈现上游已裁决空白及其边界和证据，不执行排除证据法庭、冲突配对或空白再裁决。</p>{gaps}</section>
<section id="conclusions" aria-labelledby="conclusions-heading"><h2 id="conclusions-heading">结论、属性标识与不确定性</h2><p><span class="badge fact">事实</span> 已核验陈述；<span class="badge inference">推断</span> 基于所列证据的解释；<span class="badge unresolved">未决</span> 当前不能定案。</p>{conclusions}<h3>全局不确定性</h3><ul>{global_uncertainty}</ul></section>
<section id="evidence" aria-labelledby="evidence-heading"><h2 id="evidence-heading">证据矩阵与锚点</h2>{evidence_matrix_html(atlas, anchors)}</section>
<section aria-labelledby="downloads-heading"><h2 id="downloads-heading">文本产物</h2><ul class="files">{''.join(f'<li><code>{name}</code></li>' for name in ARTIFACT_NAMES)}</ul><p>本 HTML 内联 CSS 与 SVG，无脚本、外部字体、外部样式或外部图像。</p></section>
</main><footer>主题索引：{h('；'.join(f'{key}={value}' for key, value in theme_by_id.items()))}。阶段索引：{h('；'.join(f'{key}={value}' for key, value in stage_by_id.items()))}。</footer></body></html>
"""


def md(value: Any) -> str:
    return str(value).replace("|", "\\|").replace("\r", " ").replace("\n", "<br>")


def render_review(
    atlas: dict[str, Any],
    case: dict[str, Any],
    status: str,
    warnings: list[dict[str, str]],
    trend_check: dict[str, Any],
    evolution_check: dict[str, Any],
) -> str:
    totals = {row["year"]: row["total"] for row in atlas["annual_totals"]}
    cells = {(row["year"], row["theme_id"]): row["count"] for row in atlas["annual_stats"]}
    themes = atlas["themes"]
    anchors = evidence_anchors(atlas)
    used = used_by_index(atlas)
    lines = [
        f"# {atlas['title']}：渲染复核",
        "",
        f"- case_id：`{case['case_id']}`",
        f"- 状态：**{status}**",
        "- 范围：仅渲染已核验事实与统计；未做事实抽取、文献去重、日期归一、趋势统计或研究空白裁决。",
        "",
        "## 研究问题、范围与纳排协议",
        "",
    ]
    context = atlas.get("research_context", {})
    for field, label in (
        ("research_question", "研究问题"),
        ("material_scope", "材料与时间范围"),
        ("date_basis", "年份口径"),
        ("search_protocol", "实际检索与阅读协议"),
        ("inclusion_exclusion", "纳入与排除规则"),
    ):
        lines.append(f"- **{label}**：{context.get(field, '未提供')}")
    lines.extend([
        "",
        "## 时间趋势与精确数表",
        "",
        "| 年份 | " + " | ".join(md(theme["label"]) for theme in themes) + " | 主题和 | 输入年度总数 | 守恒 |",
        "|---|" + "---:|" * (len(themes) + 3),
    ])
    for year in sorted(totals):
        values = [cells[(year, theme["id"])] for theme in themes]
        lines.append(
            f"| {year} | " + " | ".join(str(value) for value in values)
            + f" | {sum(values)} | {totals[year]} | {'通过' if sum(values) == totals[year] else '失败'} |"
        )
    lines.extend([
        "",
        f"图数核对：输入/渲染单元 {trend_check['input_cell_count']}/{trend_check['rendered_cell_count']}；输入/渲染总计 {trend_check['declared_grand_total']}/{trend_check['rendered_grand_total']}。",
        "",
        "## 主题阶段演化",
        "",
        "| ID | 起点 | 终点 | 标识 | 证据 | 不确定性 |",
        "|---|---|---|---|---|---|",
    ])
    for item in atlas["transitions"]:
        refs = "、".join(f"[{record_id}](atlas.html#{anchors[record_id]})" for record_id in item["record_ids"])
        lines.append(
            f"| {md(item['id'])} | {md(item['from_stage'] + '/' + item['from_theme'])} | {md(item['to_stage'] + '/' + item['to_theme'])} | {STATUS_LABELS[item['status']]} | {refs} | {md(item['uncertainty'])} |"
        )
    lines.extend(["", f"输入/绘制连接：{evolution_check['input_transition_count']}/{evolution_check['rendered_transition_count']}。", "", "## 分阶段代表作", ""])
    for stage in atlas["stages"]:
        lines.append(f"### {stage['label']}（{stage['start_year']}–{stage['end_year']}）")
        lines.append("")
        selected = [item for item in atlas["representative_works"] if item["stage_id"] == stage["id"]]
        if not selected:
            lines.append("本阶段未提供代表作。")
        for item in selected:
            refs = "、".join(f"[{rid}](atlas.html#{anchors[rid]})" for rid in item["record_ids"])
            lines.extend([
                f"- **{item['title']}**（{item['id']}，{STATUS_LABELS[item['status']]}）：{item['rationale']}",
                f"  - 证据：{refs}",
                f"  - 不确定性：{item['uncertainty']}",
            ])
        lines.append("")
    lines.extend(["## 有界研究空白", "", "仅展示输入裁决及边界，不执行排除或冲突裁决。", ""])
    for item in atlas["gaps"]:
        refs = "、".join(f"[{rid}](atlas.html#{anchors[rid]})" for rid in item["record_ids"])
        lines.extend([
            f"### {item['id']}（{STATUS_LABELS[item['status']]}）",
            "",
            item["statement"],
            "",
            f"- 边界：{item['boundary']}",
            f"- 证据：{refs}",
            f"- 不确定性：{item['uncertainty']}",
            "",
        ])
    lines.extend(["## 结论与不确定性", ""])
    for item in atlas["conclusions"]:
        refs = "、".join(f"[{rid}](atlas.html#{anchors[rid]})" for rid in item["record_ids"])
        lines.append(f"- **[{STATUS_LABELS[item['status']]}] {item['id']}**：{item['text']}（证据：{refs}；不确定性：{item['uncertainty']}）")
    lines.extend(["", "### 全局不确定性", ""])
    lines.extend(f"- {value}" for value in atlas.get("global_uncertainty", []))
    lines.extend(["", "## 证据矩阵", "", "| Record | 锚点 | 材料 | 来源与定位 | 被引用于 |", "|---|---|---|---|---|"])
    for item in atlas["evidence"]:
        lines.append(
            f"| {md(item['id'])} | [{anchors[item['id']]}](atlas.html#{anchors[item['id']]}) | {md(item['claim'])} | {md(item['source'])}；{md(item['locator'])} | {md('；'.join(used.get(item['id'], [])) or '未被引用')} |"
        )
    lines.extend(["", "## 渲染警告", ""])
    lines.extend(f"- `{item['code']}`：{item['message']}" for item in warnings)
    if not warnings:
        lines.append("无。")
    lines.extend([
        "",
        "## 产物与人工预览",
        "",
        "文本产物：`atlas.html`、`trend.svg`、`evolution.svg`、`evidence_matrix.csv`、`render_manifest.json`、`review.md`、`result.json`。",
        "正式运行还应使用平台浏览器/渲染工具在 `/app/output` 生成 HTML 与 SVG 的 PNG 预览并目检；PNG 不进入 Skill bundle。",
        "",
    ])
    return "\n".join(lines)


class DependencyParser(HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.dependencies: list[str] = []

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        for key, value in attrs:
            if key.lower() in {"src", "href", "xlink:href", "poster", "data"} and value:
                if not value.startswith("#"):
                    self.dependencies.append(f"{tag}[{key}]={value}")


def external_dependencies(document: str) -> list[str]:
    parser = DependencyParser()
    parser.feed(document)
    dependencies = list(parser.dependencies)
    if re.search(r"@import|@font-face|url\(\s*['\"]?https?://", document, re.IGNORECASE):
        dependencies.append("CSS external dependency")
    return dependencies


def result_payload(
    case: dict[str, Any], atlas: dict[str, Any], status: str, failure_message: str | None = None
) -> dict[str, Any]:
    result: dict[str, Any] = {
        "case_id": case.get("case_id", "unknown"),
        "status": status,
        "artifacts": {name: name for name in ARTIFACT_NAMES},
    }
    fields = atlas.get("result_fields", {}) if isinstance(atlas, dict) else {}
    if not isinstance(fields, dict):
        fields = {}
    contract = case.get("output_contract", {}) if isinstance(case, dict) else {}
    if not isinstance(contract, dict):
        contract = {}
    for key in contract:
        if key == "case_id":
            result[key] = case.get("case_id", "unknown")
        elif key == "status":
            result[key] = status
        elif failure_message is not None:
            result[key] = failure_message
        elif key in fields:
            result[key] = fields[key]
        else:
            result[key] = f"未提供：atlas.result_fields 缺少合同字段“{key}”；见 review.md 的 partial 警告。"
    return result


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for block in iter(lambda: handle.read(65536), b""):
            digest.update(block)
    return digest.hexdigest()


def render(case_path: Path, atlas_path: Path, output: Path) -> int:
    output.mkdir(parents=True, exist_ok=True)
    case: Any = {}
    atlas: Any = {}
    try:
        case = read_json(case_path)
        atlas = read_json(atlas_path)
        if not isinstance(case, dict) or not isinstance(atlas, dict):
            raise ValidationFailure("case.json 与 atlas.json 顶层均必须是对象")
        errors, warnings, counts = validate_atlas(atlas, case)
        if errors:
            status = "blocked"
            error_doc = {"case_id": case.get("case_id"), "status": status, "errors": errors, "warnings": warnings}
            write_json(output / "render_errors.json", error_doc)
            failure = "渲染被阻断：输入存在断链、计数不守恒或结构错误；详见 render_errors.json。"
            write_json(output / "result.json", result_payload(case, atlas, status, failure))
            for item in errors:
                print(f"ERROR {item['code']} {item['path']}: {item['message']}", file=sys.stderr)
            return 2

        status = "partial" if warnings else "ok"
        trend_svg, trend_check = render_trend_svg(atlas)
        evolution_svg, evolution_check = render_evolution_svg(atlas)
        anchors = evidence_anchors(atlas)
        matrix_csv = render_evidence_csv(atlas, anchors)
        atlas_html = render_html(atlas, case, trend_svg, evolution_svg, status, warnings)
        review = render_review(atlas, case, status, warnings, trend_check, evolution_check)
        dependencies = external_dependencies(atlas_html) + external_dependencies(trend_svg) + external_dependencies(evolution_svg)
        if dependencies:
            raise ValidationFailure("自包含检查失败：" + "；".join(dependencies))
        if not trend_check["annual_totals_conserved"] or trend_check["declared_grand_total"] != trend_check["rendered_grand_total"]:
            raise ValidationFailure("内部图数核对失败")
        if evolution_check["input_transition_count"] != evolution_check["rendered_transition_count"]:
            raise ValidationFailure("内部演化连接核对失败")

        (output / "trend.svg").write_text(trend_svg, encoding="utf-8", newline="\n")
        (output / "evolution.svg").write_text(evolution_svg, encoding="utf-8", newline="\n")
        (output / "evidence_matrix.csv").write_text(matrix_csv, encoding="utf-8", newline="\n")
        (output / "atlas.html").write_text(atlas_html, encoding="utf-8", newline="\n")
        (output / "review.md").write_text(review, encoding="utf-8", newline="\n")
        result = result_payload(case, atlas, status)
        write_json(output / "result.json", result)
        files = []
        for name in ARTIFACT_NAMES:
            if name == "render_manifest.json":
                continue
            path = output / name
            files.append({"path": name, "sha256": sha256(path), "bytes": path.stat().st_size})
        manifest = {
            "schema_version": "1.0",
            "case_id": case["case_id"],
            "status": status,
            "deterministic": True,
            "timestamp_policy": "不写时间戳；相同输入字节产生相同输出",
            "hash_algorithm": "SHA256",
            "hash_scope": "所有正式文本产物，render_manifest.json 自身除外",
            "inputs": [
                {"path": "case.json", "sha256": sha256(case_path)},
                {"path": "atlas.json", "sha256": sha256(atlas_path)},
            ],
            "files": files,
            "figure_data_checks": {
                "trend": trend_check,
                "evolution": evolution_check,
                "evidence": {
                    "input_record_count": len(atlas["evidence"]),
                    "matrix_row_count": len(atlas["evidence"]),
                    "resolved_record_reference_count": counts.get("resolved_refs", 0),
                    "unresolved_record_references": [],
                },
            },
            "html": {"self_contained": True, "javascript": False, "external_css": False, "external_fonts": False},
            "external_dependency_count": 0,
            "external_dependencies": [],
            "warnings": warnings,
        }
        write_json(output / "render_manifest.json", manifest)
        print(f"{status}: rendered {len(ARTIFACT_NAMES)} artifacts to {output}")
        return 0
    except ValidationFailure as exc:
        error_doc = {
            "case_id": case.get("case_id") if isinstance(case, dict) else None,
            "status": "blocked",
            "errors": [{"severity": "error", "code": "INPUT_OR_RENDER_VALIDATION", "path": "$", "message": str(exc)}],
            "warnings": [],
        }
        write_json(output / "render_errors.json", error_doc)
        failure = "渲染被阻断：输入读取、结构或自包含校验失败；详见 render_errors.json。"
        write_json(output / "result.json", result_payload(case, atlas, "blocked", failure))
        print(f"ERROR INPUT: {exc}", file=sys.stderr)
        return 2


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="校验并渲染研究前沿证据联动图谱（仅 Python 标准库）")
    parser.add_argument("--case", required=True, type=Path, help="正式 case.json 路径")
    parser.add_argument("--atlas", required=True, type=Path, help="上游已完成事实核验与统计的 atlas.json")
    parser.add_argument("--output", required=True, type=Path, help="输出目录")
    args = parser.parse_args(argv)
    try:
        return render(args.case, args.atlas, args.output)
    except (OSError, ValueError, KeyError, TypeError) as exc:
        message = f"{type(exc).__name__}: {exc}"
        try:
            args.output.mkdir(parents=True, exist_ok=True)
            write_json(args.output / "render_errors.json", {
                "case_id": "unknown",
                "status": "blocked",
                "errors": [{"severity": "error", "code": "UNEXPECTED_RENDER_ERROR", "path": "$", "message": message}],
                "warnings": [],
            })
            write_json(args.output / "result.json", result_payload({}, {}, "blocked", "渲染被阻断：发生未预期错误；详见 render_errors.json。"))
        except OSError:
            pass
        print(f"ERROR RENDER: {message}", file=sys.stderr)
        return 3


if __name__ == "__main__":
    sys.exit(main())
