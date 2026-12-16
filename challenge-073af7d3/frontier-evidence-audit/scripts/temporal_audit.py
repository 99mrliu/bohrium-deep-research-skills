#!/usr/bin/env python3
"""可复算的研究前沿时间审计；仅使用 Python 3 标准库。"""

import argparse
import csv
import datetime as dt
import hashlib
import json
import math
import re
import sys
import unicodedata
from collections import defaultdict
from copy import deepcopy
from difflib import SequenceMatcher
from pathlib import Path
from urllib.parse import unquote

VERSION = "1.0.0"
DATE_FIELDS = ("online", "print", "preprint", "first_public")
DATE_PRIORITIES = {
    "online": ("online", "first_public", "preprint", "print"),
    "print": ("print", "online", "first_public", "preprint"),
    "preprint": ("preprint", "first_public", "online", "print"),
    "first_public": ("first_public", "preprint", "online", "print"),
}
ARTIFACTS = {
    "normalized_records": "normalized_records.jsonl",
    "annual_counts": "annual_counts.csv",
    "topic_year_counts": "topic_year_counts.csv",
    "evidence_matrix": "evidence_matrix.csv",
    "audit": "audit.json",
    "review_outline": "review_outline.md",
    "result": "result.json",
}


class AuditError(Exception):
    pass


def no_duplicate_object(pairs):
    obj = {}
    for key, value in pairs:
        if key in obj:
            raise AuditError("JSON 对象含重复键: %s" % key)
        obj[key] = value
    return obj


def read_json(path):
    try:
        raw = Path(path).read_bytes()
    except OSError as exc:
        raise AuditError("无法读取 JSON %s: %s" % (path, exc.strerror or str(exc)))
    try:
        text = raw.decode("utf-8")
    except UnicodeDecodeError as exc:
        raise AuditError("JSON 必须是 UTF-8: %s (%s)" % (path, exc))
    try:
        return json.loads(text, object_pairs_hook=no_duplicate_object), hashlib.sha256(raw).hexdigest()
    except (json.JSONDecodeError, AuditError) as exc:
        raise AuditError("JSON 解析失败 %s: %s" % (path, exc))


def write_text(path, text):
    Path(path).write_text(text, encoding="utf-8", newline="\n")


def write_json(path, value):
    write_text(path, json.dumps(value, ensure_ascii=False, sort_keys=True, indent=2) + "\n")


def nonempty(value):
    if value is None:
        return False
    if isinstance(value, str):
        return bool(value.strip())
    if isinstance(value, (list, dict, tuple)):
        return bool(value)
    return True


def parse_date(value):
    """返回 (ISO 风格规范值, 年份)；仅接受年、年月、年月日。"""
    if isinstance(value, int) and not isinstance(value, bool):
        value = str(value)
    if not isinstance(value, str):
        return None
    text = value.strip()
    match = re.fullmatch(r"(\d{4})(?:-(\d{2})(?:-(\d{2}))?)?", text)
    if not match:
        return None
    year = int(match.group(1))
    if year < 1000:
        return None
    month = int(match.group(2)) if match.group(2) else None
    day = int(match.group(3)) if match.group(3) else None
    try:
        if month is not None:
            dt.date(year, month, day or 1)
    except ValueError:
        return None
    if day is not None:
        normalized = "%04d-%02d-%02d" % (year, month, day)
    elif month is not None:
        normalized = "%04d-%02d" % (year, month)
    else:
        normalized = "%04d" % year
    return normalized, year


def normalize_doi(value):
    if not isinstance(value, str):
        return ""
    text = unicodedata.normalize("NFKC", value).strip()
    text = unquote(text)
    text = re.sub(r"^\s*doi\s*:\s*", "", text, flags=re.I)
    text = re.sub(r"^https?://(?:dx\.)?doi\.org/", "", text, flags=re.I)
    text = text.split("#", 1)[0].split("?", 1)[0]
    return text.strip().strip("<>[]{} \t\r\n").rstrip(".,;:").casefold()


def normalize_title(value):
    if not isinstance(value, str):
        return ""
    text = unicodedata.normalize("NFKC", value).casefold()
    text = re.sub(r"[\W_]+", " ", text, flags=re.UNICODE)
    return " ".join(text.split())


def title_tokens(normalized_title):
    latin = re.findall(r"[a-z0-9]+", normalized_title)
    cjk = re.findall(r"[\u3400-\u4dbf\u4e00-\u9fff]", normalized_title)
    return set(latin + cjk)


def valid_citation(value):
    return (
        isinstance(value, (int, float))
        and not isinstance(value, bool)
        and math.isfinite(value)
        and value >= 0
    )


def get_date_values(record):
    dates = record.get("dates", {})
    if dates is None:
        dates = {}
    if not isinstance(dates, dict):
        dates = {}
    values = {}
    for field in DATE_FIELDS:
        found = False
        if field in dates:
            value = dates[field]
            found = True
        elif field + "_date" in record:
            value = record[field + "_date"]
            found = True
        elif field in record:
            value = record[field]
            found = True
        if found:
            values[field] = value
    if "year" in record:
        values["year"] = record["year"]
    elif "publication_year" in record:
        values["year"] = record["publication_year"]
    return values


def choose_date(record, basis, custom_priority, record_id, issues):
    raw_values = get_date_values(record)
    parsed = {}
    for field, raw in raw_values.items():
        result = parse_date(raw)
        parsed[field] = list(result) if result else None
        if raw is not None and not (isinstance(raw, str) and not raw.strip()) and result is None:
            issues.append({"record_id": record_id, "type": "invalid_date", "field": field, "raw_value": raw})
    selected_field = None
    if basis == "first_public" and not custom_priority:
        candidates = []
        for field in DATE_FIELDS:
            if parsed.get(field):
                candidates.append((parsed[field][0], DATE_PRIORITIES["first_public"].index(field), field))
        if candidates:
            _, _, selected_field = min(candidates)
    else:
        priority = custom_priority or DATE_PRIORITIES[basis]
        for field in priority:
            if parsed.get(field):
                selected_field = field
                break
    if selected_field is None and parsed.get("year"):
        selected_field = "year"
    if selected_field is None:
        return raw_values, parsed, None, None, None
    return (
        raw_values,
        parsed,
        selected_field,
        raw_values.get(selected_field),
        parsed[selected_field][1],
    )


def normalize_topics(value):
    if value is None:
        return []
    if isinstance(value, str):
        value = [value]
    if not isinstance(value, list):
        return []
    output = []
    seen = set()
    for item in value:
        if not isinstance(item, str) or not item.strip():
            continue
        topic = " ".join(item.strip().split())
        key = topic.casefold()
        if key not in seen:
            output.append(topic)
            seen.add(key)
    return output


def union_find_groups(records):
    parent = list(range(len(records)))
    root_dois = [{r["normalized_doi"]} if r["normalized_doi"] else set() for r in records]

    def root(index):
        while parent[index] != index:
            parent[index] = parent[parent[index]]
            index = parent[index]
        return index

    def union(a, b):
        ra, rb = root(a), root(b)
        if ra == rb:
            return
        # 标题不能桥接两个互不相同的非空 DOI；这种冲突只进入候选复核。
        if root_dois[ra] and root_dois[rb] and root_dois[ra].isdisjoint(root_dois[rb]):
            return
        new_root, old_root = min(ra, rb), max(ra, rb)
        parent[old_root] = new_root
        root_dois[new_root].update(root_dois[old_root])

    for key in ("normalized_doi", "normalized_title"):
        seen = {}
        for index, record in enumerate(records):
            value = record[key]
            if not value or (key == "normalized_title" and len(value) < 8):
                continue
            if value in seen:
                union(index, seen[value])
            else:
                seen[value] = index
    groups = defaultdict(list)
    for index in range(len(records)):
        groups[root(index)].append(index)
    return list(groups.values())


def deduplicate(records, basis, custom_priority):
    groups = union_find_groups(records)
    for group in groups:
        group.sort(key=lambda i: records[i]["record_id"])
        canonical_index = min(
            group,
            key=lambda i: (
                -int(bool(records[i]["normalized_doi"])),
                -int(records[i]["year"] is not None),
                -sum(nonempty(records[i].get(k)) for k in ("title", "topics", "source_locator"))
                -int(records[i]["citations"] is not None),
                records[i]["record_id"],
            ),
        )
        canonical_id = records[canonical_index]["record_id"]
        for index in group:
            records[index]["canonical_record_id"] = canonical_id
            records[index]["duplicate_status"] = "canonical" if index == canonical_index else "exact_duplicate"
            records[index]["duplicate_of"] = None if index == canonical_index else canonical_id
            records[index]["selected_date_source_record_id"] = records[index]["record_id"]
        # 日期是版本级证据：canonical 的计数日期可来自重复簇内更早版本，原值逐版本保留。
        canonical_record = records[canonical_index]
        canonical_record["version_date_values_original"] = {
            records[index]["record_id"]: records[index]["date_values_original"] for index in group
        }
        candidates = []
        if basis == "first_public" and not custom_priority:
            for index in group:
                for field in DATE_FIELDS:
                    parsed = records[index]["date_values_parsed"].get(field)
                    if parsed:
                        candidates.append((parsed[0], DATE_PRIORITIES["first_public"].index(field), records[index]["record_id"], index, field))
            chosen = min(candidates) if candidates else None
        else:
            chosen = None
            for field in custom_priority or DATE_PRIORITIES[basis]:
                field_candidates = []
                for index in group:
                    parsed = records[index]["date_values_parsed"].get(field)
                    if parsed:
                        field_candidates.append((parsed[0], records[index]["record_id"], index, field))
                if field_candidates:
                    chosen = min(field_candidates)
                    break
        if chosen is None:
            year_candidates = []
            for index in group:
                parsed = records[index]["date_values_parsed"].get("year")
                if parsed:
                    year_candidates.append((parsed[0], records[index]["record_id"], index, "year"))
            chosen = min(year_candidates) if year_candidates else None
        if chosen is not None:
            source_index, source_field = chosen[-2], chosen[-1]
            source_record = records[source_index]
            canonical_record["selected_date_field"] = source_field
            canonical_record["selected_date_original"] = source_record["date_values_original"].get(source_field)
            canonical_record["year"] = source_record["date_values_parsed"][source_field][1]
            canonical_record["selected_date_source_record_id"] = source_record["record_id"]
        else:
            canonical_record["selected_date_field"] = None
            canonical_record["selected_date_original"] = None
            canonical_record["year"] = None
    duplicate_groups = []
    for group in groups:
        if len(group) < 2:
            continue
        members = sorted(records[i]["record_id"] for i in group)
        reasons = set()
        for pos, left in enumerate(group):
            for right in group[pos + 1 :]:
                if records[left]["normalized_doi"] and records[left]["normalized_doi"] == records[right]["normalized_doi"]:
                    reasons.add("same_normalized_doi")
                if records[left]["normalized_title"] and records[left]["normalized_title"] == records[right]["normalized_title"]:
                    reasons.add("same_normalized_title")
        duplicate_groups.append({
            "canonical_record_id": records[group[0]]["canonical_record_id"],
            "member_record_ids": members,
            "match_reasons": sorted(reasons),
        })
    return sorted(duplicate_groups, key=lambda x: x["canonical_record_id"])


def near_duplicate_candidates(canonical_records):
    candidates = []
    ordered = sorted(canonical_records, key=lambda r: r["record_id"])
    for pos, left in enumerate(ordered):
        for right in ordered[pos + 1 :]:
            a, b = left["normalized_title"], right["normalized_title"]
            if len(a) < 12 or len(b) < 12:
                continue
            ratio = SequenceMatcher(None, a, b, autojunk=False).ratio()
            if ratio < 0.88:
                continue
            ta, tb = title_tokens(a), title_tokens(b)
            union = ta | tb
            jaccard = len(ta & tb) / len(union) if union else 0.0
            if jaccard < 0.45 and len(union) >= 2:
                continue
            candidates.append({
                "canonical_record_ids": [left["record_id"], right["record_id"]],
                "titles": [left["title"], right["title"]],
                "sequence_similarity": round(ratio, 6),
                "token_jaccard": round(jaccard, 6),
                "disposition": "candidate_only_not_merged",
            })
    candidates.sort(key=lambda x: x["canonical_record_ids"])
    return candidates


def infer_phases(years):
    if not years:
        return []
    low, high = min(years), max(years)
    span = high - low + 1
    count = min(3, span)
    width = int(math.ceil(span / float(count)))
    phases = []
    for index in range(count):
        start = low + index * width
        if start > high:
            break
        end = min(high, start + width - 1)
        if index == count - 1:
            end = high
        phases.append({
            "phase_id": "phase-%02d" % (index + 1),
            "label": "等宽数据阶段 %d" % (index + 1),
            "start_year": start,
            "end_year": end,
            "rationale": "按观察年份范围等宽划分；不是学科史分期判断。",
        })
    return phases


def validate_phases(analysis, years):
    raw = analysis.get("phases")
    if raw is None:
        return infer_phases(years), "inferred_equal_width"
    if not isinstance(raw, list):
        raise AuditError("analysis.phases 必须是数组")
    phases = []
    used = set()
    intervals = []
    for index, item in enumerate(raw):
        if not isinstance(item, dict):
            raise AuditError("analysis.phases[%d] 必须是对象" % index)
        start, end = item.get("start_year"), item.get("end_year")
        if not isinstance(start, int) or isinstance(start, bool) or not isinstance(end, int) or isinstance(end, bool) or start > end:
            raise AuditError("阶段 %d 的 start_year/end_year 必须是有效整数且 start<=end" % index)
        phase_id = item.get("phase_id") or "phase-%02d" % (index + 1)
        if not isinstance(phase_id, str) or not phase_id.strip() or phase_id in used:
            raise AuditError("阶段 phase_id 缺失或重复: %s" % phase_id)
        used.add(phase_id)
        for old_start, old_end, old_id in intervals:
            if max(start, old_start) <= min(end, old_end):
                raise AuditError("阶段年份重叠: %s 与 %s" % (old_id, phase_id))
        intervals.append((start, end, phase_id))
        phases.append({
            "phase_id": phase_id,
            "label": str(item.get("label") or phase_id),
            "start_year": start,
            "end_year": end,
            "rationale": item.get("rationale") or "由 analysis.phases 显式给定的年份边界。",
        })
    return sorted(phases, key=lambda p: (p["start_year"], p["end_year"], p["phase_id"])), "analysis_supplied"


def select_phase_representatives(phases, canonical_records, small_sample_threshold, max_per_phase):
    output = []
    assigned = defaultdict(list)
    for record in canonical_records:
        if record["year"] is None:
            continue
        for phase in phases:
            if phase["start_year"] <= record["year"] <= phase["end_year"]:
                assigned[phase["phase_id"]].append(record)
    for phase in phases:
        members = sorted(assigned[phase["phase_id"]], key=lambda r: r["record_id"])
        known_citations = sorted(r["citations"] for r in members if r["citations"] is not None)
        citation_percentiles = {}
        for record in members:
            if record["citations"] is None or not known_citations:
                citation_percentiles[record["record_id"]] = 0.0
            else:
                citation_percentiles[record["record_id"]] = sum(
                    value <= record["citations"] for value in known_citations
                ) / float(len(known_citations))
        remaining = list(members)
        covered_topics = set()
        selected = []
        while remaining and len(selected) < max_per_phase:
            all_topics = {topic for record in members for topic in record["topics"]}
            scored = []
            for record in remaining:
                new_topics = sorted(set(record["topics"]) - covered_topics)
                denominator = max(1, len(all_topics - covered_topics))
                coverage_gain = len(new_topics) / float(denominator)
                locator_score = int(nonempty(record["source_locator"]))
                citation_score = citation_percentiles[record["record_id"]]
                score = 0.45 * citation_score + 0.40 * coverage_gain + 0.15 * locator_score
                scored.append((score, record, new_topics, coverage_gain, citation_score, locator_score))
            score, chosen, new_topics, coverage_gain, citation_score, locator_score = max(
                scored, key=lambda item: (item[0], item[1]["record_id"])
            )
            # 反向 tie-break 在这里不需要；max 以 record_id 保证确定性。
            reasons = []
            if new_topics:
                reasons.append("新增主题覆盖: " + "、".join(new_topics))
            elif chosen["topics"]:
                reasons.append("该主题已被已选作品覆盖，进入其余指标比较")
            else:
                reasons.append("无主题标注，不贡献主题覆盖分")
            reasons.append("阶段内引用分位=%.3f（缺失时按0且不作高引声称）" % citation_score)
            reasons.append("证据定位完整度分=%d" % locator_score)
            selected.append({
                "record_id": chosen["record_id"],
                "title": chosen["title"],
                "year": chosen["year"],
                "topics": chosen["topics"],
                "citations": chosen["citations"],
                "citation_percentile_within_phase": round(citation_score, 6),
                "topic_coverage_gain": round(coverage_gain, 6),
                "source_locator_score": locator_score,
                "selection_score": round(score, 6),
                "selection_reasons": reasons,
            })
            covered_topics.update(chosen["topics"])
            remaining = [record for record in remaining if record["record_id"] != chosen["record_id"]]
        item = deepcopy(phase)
        item.update({
            "canonical_record_count": len(members),
            "small_sample_warning": len(members) < small_sample_threshold,
            "evidence_record_ids": [record["record_id"] for record in members],
            "uncovered_topics": sorted({topic for r in members for topic in r["topics"]} - covered_topics),
            "representative_works": selected,
        })
        output.append(item)
    assigned_ids = defaultdict(list)
    for phase in phases:
        for record in assigned[phase["phase_id"]]:
            assigned_ids[record["record_id"]].append(phase["phase_id"])
    dated_ids = {r["record_id"] for r in canonical_records if r["year"] is not None}
    coverage = {
        "unassigned_dated_record_ids": sorted(dated_ids - set(assigned_ids)),
        "multiply_assigned_record_ids": sorted(key for key, value in assigned_ids.items() if len(value) > 1),
        "covers_all_dated_canonical_records": set(assigned_ids) == dated_ids,
    }
    return output, coverage


def breakpoint_candidates(annual_rows, year_record_ids):
    counts = [row["canonical_record_count"] for row in annual_rows]
    years = [row["year"] for row in annual_rows]
    candidates = []
    for index in range(3, len(years) - 3):
        before = counts[index - 3 : index]
        after = counts[index : index + 3]
        before_mean = sum(before) / 3.0
        after_mean = sum(after) / 3.0
        delta = after_mean - before_mean
        threshold = max(2.0, 0.5 * (before_mean + 1.0))
        if abs(delta) < threshold:
            continue
        window_years = years[index - 3 : index + 3]
        evidence = sorted({rid for year in window_years for rid in year_record_ids.get(year, [])})
        candidates.append({
            "candidate_year": years[index],
            "before_years": years[index - 3 : index],
            "after_years": years[index : index + 3],
            "before_mean": round(before_mean, 6),
            "after_mean": round(after_mean, 6),
            "delta_after_minus_before": round(delta, 6),
            "relative_to_before_plus_one": round(delta / (1.0 + before_mean), 6),
            "rule_threshold": round(threshold, 6),
            "evidence_record_ids": evidence,
            "interpretation": "探索性拐点候选；未做显著性检验，不证明结构突变或因果。",
        })
    return candidates


def normalize_findings(analysis, key, finding_type, source_to_canonical, canonical_by_id):
    raw = analysis.get(key, [])
    if raw is None:
        raw = []
    if not isinstance(raw, list):
        raise AuditError("analysis.%s 必须是数组" % key)
    findings = []
    prefix = {"trend_findings": "trend", "evolution_findings": "evolution", "gap_statements": "gap"}[key]
    for index, item in enumerate(raw):
        label = "analysis.%s[%d]" % (key, index)
        if not isinstance(item, dict):
            raise AuditError(label + " 必须是对象")
        statement = item.get("statement")
        if not isinstance(statement, str) or not statement.strip():
            raise AuditError(label + " 缺少非空 statement")
        ids = item.get("evidence_record_ids")
        if not isinstance(ids, list) or not ids or any(not isinstance(x, str) or not x for x in ids):
            raise AuditError(label + " 必须提供非空 evidence_record_ids 字符串数组")
        canonical_ids = []
        for source_id in ids:
            if source_id not in source_to_canonical:
                raise AuditError(label + " 引用了不存在或不可解析的证据记录: " + source_id)
            canonical_id = source_to_canonical[source_id]
            if canonical_id not in canonical_ids:
                canonical_ids.append(canonical_id)
        locator = item.get("locator") or item.get("evidence_locator")
        basis = item.get("analysis_basis") or item.get("basis")
        if not nonempty(locator) and not nonempty(basis):
            raise AuditError(label + " 必须提供 locator 或 analysis_basis")
        if finding_type == "gap" and (not nonempty(item.get("scope")) or not nonempty(item.get("limitations"))):
            raise AuditError(label + " 的研究空白必须有 scope 与 limitations，禁止无界空白断言")
        records = [canonical_by_id[rid] for rid in canonical_ids]
        finding = deepcopy(item)
        finding.update({
            "finding_id": item.get("finding_id") or "%s-%02d" % (prefix, index + 1),
            "statement": statement.strip(),
            "evidence_record_ids": sorted(canonical_ids),
            "source_evidence_record_ids": ids,
            "supporting_record_years": sorted({r["year"] for r in records if r["year"] is not None}),
            "supporting_topics": sorted({topic for r in records for topic in r["topics"]}),
            "scope": item.get("scope") or "本次输入中去重后的 canonical 记录集合",
            "limitations": item.get("limitations") or "仅说明输入材料与所给分析依据可追溯，未独立证明叙事为真。",
            "validation_status": "traceable_references_resolved_narrative_not_independently_verified",
        })
        if finding_type == "gap":
            finding["bounded_statement"] = True
            finding["interpretation"] = "限定语料、时间与检索范围内的未发现/不足；不宣称整个领域不存在研究。"
        findings.append(finding)
    return findings


def contract_overlay(core, contract):
    result = deepcopy(core)
    unmapped = []
    aliases = {
        "trends": "trend_findings",
        "temporal_trends": "trend_findings",
        "trend_analysis": "trend_findings",
        "时间趋势": "trend_findings",
        "趋势分析": "trend_findings",
        "topic_evolution": "evolution_findings",
        "theme_evolution": "evolution_findings",
        "thematic_evolution": "evolution_findings",
        "主题演化": "evolution_findings",
        "phase_representatives": "phases",
        "representative_works": "phases",
        "research_phases": "phases",
        "分阶段代表作": "phases",
        "阶段代表作": "phases",
        "gaps": "research_gaps",
        "gap_analysis": "research_gaps",
        "研究空白": "research_gaps",
        "matrix": "evidence_matrix",
        "evidence_table": "evidence_matrix",
        "证据矩阵": "evidence_matrix",
        "uncertainty": "uncertainties",
        "uncertainty_notes": "uncertainties",
        "不确定性": "uncertainties",
        "yearly_counts": "annual_counts",
        "年度统计": "annual_counts",
        "topic_statistics": "topic_year_counts",
        "主题年度统计": "topic_year_counts",
        "review": "review_outline",
        "review_skeleton": "review_outline",
        "summary": "review_outline",
        "综述骨架": "review_outline",
        "statistics": "statistics",
        "protocol": "research_protocol",
        "research_scope": "research_protocol",
        "研究协议": "research_protocol",
    }
    for key, original in contract.items():
        target = key if key in core else aliases.get(key)
        if target:
            result[key] = deepcopy(core[target])
        else:
            # output_contract 的值通常是字段说明而非答案；只保留键，不把说明冒充结果。
            result[key] = None
            unmapped.append(key)
    return result, sorted(unmapped)


def make_uncertainties(unknown_ids, small_years, recent, near_candidates, missing_topic_ids, missing_citation_ids):
    items = []
    if unknown_ids:
        items.append({
            "uncertainty_id": "unknown-years",
            "type": "date_missing",
            "statement": "部分 canonical 记录缺有效年份，已排除出年度和阶段计数并单独列示。",
            "affected_record_ids": unknown_ids,
        })
    if small_years:
        items.append({
            "uncertainty_id": "small-year-samples",
            "type": "small_sample",
            "statement": "部分年度 canonical 记录数低于阈值，年度波动不宜解释为稳定趋势。",
            "affected_years": small_years,
        })
    if recent:
        items.append({
            "uncertainty_id": "recent-year-truncation",
            "type": "right_truncation",
            "statement": "最近观察年始终标记为潜在不完整；right_truncation_flag 另由 as_of/complete_through 信息触发。",
            "affected_years": [recent["most_recent_observed_year"]],
            "details": recent,
        })
    if near_candidates:
        items.append({
            "uncertainty_id": "near-duplicates",
            "type": "deduplication_review",
            "statement": "规范标题近似对仅列为候选，未合并、未计入完全重复；需人工核对版本关系。",
            "candidate_count": len(near_candidates),
        })
    if missing_topic_ids:
        items.append({
            "uncertainty_id": "missing-topics",
            "type": "topic_missing",
            "statement": "无主题记录不进入主题占比分子和分母，另行列示。",
            "affected_record_ids": missing_topic_ids,
        })
    if missing_citation_ids:
        items.append({
            "uncertainty_id": "missing-citations",
            "type": "citation_missing",
            "statement": "引用数缺失记录在代表作引用分位中按0参与选择，不表示真实引用为0。",
            "affected_record_ids": missing_citation_ids,
        })
    return items


def outline_markdown(case_id, synthetic, basis, protocol, annual_rows, topic_rows, trends, evolution, phases, gaps, breakpoints, uncertainties):
    lines = ["# 研究前沿与趋势综述骨架", "", "- case_id：`%s`" % case_id, "- 日期口径：`%s`；所有计数仅含 canonical 记录。" % basis]
    if synthetic:
        lines.insert(0, "> **SYNTHETIC / 虚构演示：以下记录、标识符与结论均非真实文献或真实研究结论。**")
    lines += ["", "## 0. 研究问题、范围与纳排协议", ""]
    for field in ("research_question", "scope", "sources_and_queries", "inclusion_criteria", "exclusion_criteria"):
        value = protocol.get(field) if isinstance(protocol, dict) else None
        lines.append("- **%s**：%s" % (field, json.dumps(value, ensure_ascii=False, sort_keys=True) if nonempty(value) else "未提供"))
    lines += ["", "## 1. 可复算时间趋势", "", "| 年份 | canonical 数 | 最近年潜在不完整 | 右截断标记 |", "|---:|---:|:---:|:---:|"]
    for row in annual_rows:
        lines.append("| %d | %d | %s | %s |" % (row["year"], row["canonical_record_count"], row["is_most_recent_observed_year"], row["right_truncation_flag"]))
    lines += ["", "### 趋势结论（证据可追溯，不等于独立事实核验）", ""]
    for item in trends:
        lines.append("- **%s** %s" % (item["finding_id"], item["statement"]))
        lines.append("  - evidence_record_ids：`%s`；依据：`%s`" % ("、".join(item["evidence_record_ids"]), json.dumps(item.get("analysis_basis") or item.get("basis") or item.get("locator") or item.get("evidence_locator"), ensure_ascii=False, sort_keys=True)))
    if not trends:
        lines.append("- 无已验证结构的趋势结论；状态应视为 partial，而非自动补写。")
    lines += ["", "### 探索性拐点候选", ""]
    if breakpoints:
        for item in breakpoints:
            lines.append("- %d：前3年均值 %.3f → 当年起3年均值 %.3f，Δ=%.3f；仅候选，无显著性/因果声称。" % (item["candidate_year"], item["before_mean"], item["after_mean"], item["delta_after_minus_before"]))
    else:
        lines.append("- 按预设规则未产生候选，或年份窗口不足；这不等于不存在变化。")
    lines += ["", "## 2. 主题演化", "", "占比分母 = 当年已标注 canonical 记录的**主题指派总数**；多主题记录贡献多次，单年占比合计为1。", ""]
    for item in evolution:
        lines.append("- **%s** %s" % (item["finding_id"], item["statement"]))
        lines.append("  - evidence_record_ids：`%s`；范围：%s" % ("、".join(item["evidence_record_ids"]), item["scope"]))
    if not evolution:
        lines.append("- 无已验证结构的主题演化结论。")
    lines += ["", "## 3. 分阶段代表作", "", "选择顺序为确定性的多指标贪心：45% 阶段内引用分位 + 40% 新增主题覆盖 + 15% 证据定位完整度；不是总引用排行榜。", ""]
    for phase in phases:
        lines.append("### %s（%d–%d，n=%d）" % (phase["label"], phase["start_year"], phase["end_year"], phase["canonical_record_count"]))
        lines.append("")
        for work in phase["representative_works"]:
            lines.append("- `%s`（%d）**%s**；主题：%s；score=%.3f。" % (work["record_id"], work["year"], work["title"], "、".join(work["topics"]) or "未标注", work["selection_score"]))
            lines.append("  - " + "；".join(work["selection_reasons"]))
        if phase["small_sample_warning"]:
            lines.append("- ⚠ 小样本阶段，代表性仅为本输入内的覆盖性选择。")
        lines.append("")
    lines += ["## 4. 有界研究空白", ""]
    for item in gaps:
        lines.append("- **%s** %s" % (item["finding_id"], item["statement"]))
        lines.append("  - 范围：%s" % item["scope"])
        lines.append("  - 限制：%s" % item["limitations"])
        lines.append("  - evidence_record_ids：`%s`" % "、".join(item["evidence_record_ids"]))
    if not gaps:
        lines.append("- 无满足有界结构要求的空白结论；禁止据“未检出”推断整个领域为空白。")
    lines += ["", "## 5. 不确定性与复核入口", ""]
    for item in uncertainties:
        lines.append("- **%s**：%s" % (item["type"], item["statement"]))
    lines += ["", "完整逐年记录 ID、主题年度表、去重谱系和逐结论依据见 CSV/JSON 伴生产物。所有叙事结论均为 `traceable_references_resolved_narrative_not_independently_verified`。", ""]
    return "\n".join(lines)


def process(case, records_payload, analysis, hashes):
    if not isinstance(case, dict):
        raise AuditError("case.json 顶层必须是对象")
    if not isinstance(analysis, dict):
        raise AuditError("analysis JSON 顶层必须是对象")
    case_id = case.get("case_id") or "unknown_case"
    if not isinstance(case_id, str):
        raise AuditError("case.case_id 必须是字符串")
    contract = case.get("output_contract", {})
    if not isinstance(contract, dict):
        raise AuditError("case.output_contract 必须是对象")
    raw_records = records_payload.get("records") if isinstance(records_payload, dict) else records_payload
    if not isinstance(raw_records, list):
        raise AuditError("records JSON 必须是数组或含 records 数组的对象")
    basis = case.get("question_date_basis", "online")
    if basis not in DATE_PRIORITIES:
        raise AuditError("question_date_basis 必须为 online/print/preprint/first_public")
    custom_priority = case.get("date_priority")
    if custom_priority is not None:
        if not isinstance(custom_priority, list) or not custom_priority or any(x not in DATE_FIELDS for x in custom_priority):
            raise AuditError("date_priority 必须是 DATE_FIELDS 的非空数组")
        custom_priority = list(custom_priority) + [x for x in DATE_PRIORITIES[basis] if x not in custom_priority]
    small_sample_threshold = case.get("small_sample_threshold", 5)
    if not isinstance(small_sample_threshold, int) or isinstance(small_sample_threshold, bool) or small_sample_threshold < 1:
        raise AuditError("small_sample_threshold 必须是正整数")
    max_per_phase = analysis.get("representative_selection", {}).get("max_per_phase", 3) if isinstance(analysis.get("representative_selection", {}), dict) else 3
    if not isinstance(max_per_phase, int) or isinstance(max_per_phase, bool) or not 1 <= max_per_phase <= 10:
        raise AuditError("representative_selection.max_per_phase 必须为1–10的整数")
    protocol = analysis.get("research_protocol", {})
    if not isinstance(protocol, dict):
        raise AuditError("analysis.research_protocol 必须是对象")
    protocol_fields = ("research_question", "scope", "sources_and_queries", "inclusion_criteria", "exclusion_criteria")
    missing_protocol_fields = [field for field in protocol_fields if not nonempty(protocol.get(field))]

    issues = []
    normalized = []
    seen_ids = set()
    for index, raw in enumerate(raw_records):
        if not isinstance(raw, dict):
            raise AuditError("records[%d] 必须是对象" % index)
        record_id = raw.get("record_id")
        if not isinstance(record_id, str) or not record_id.strip():
            raise AuditError("records[%d] 缺少非空 record_id；无法建立证据谱系" % index)
        record_id = record_id.strip()
        if record_id in seen_ids:
            raise AuditError("record_id 重复: " + record_id)
        seen_ids.add(record_id)
        raw_dates, parsed_dates, selected_field, selected_raw, year = choose_date(raw, basis, custom_priority, record_id, issues)
        citations = raw.get("citations", raw.get("citation_count"))
        if citations is not None and not valid_citation(citations):
            issues.append({"record_id": record_id, "type": "invalid_citations", "raw_value": citations})
            citations = None
        topics_value = raw.get("topics", raw.get("themes"))
        if topics_value is not None and not isinstance(topics_value, (list, str)):
            issues.append({"record_id": record_id, "type": "invalid_topics", "raw_value": topics_value})
        title = raw.get("title") if isinstance(raw.get("title"), str) else ""
        normalized.append({
            "record_id": record_id,
            "original_index": index,
            "title": title,
            "normalized_title": normalize_title(title),
            "doi_original": raw.get("doi"),
            "normalized_doi": normalize_doi(raw.get("doi")),
            "date_values_original": raw_dates,
            "date_values_parsed": parsed_dates,
            "selected_date_field": selected_field,
            "selected_date_original": selected_raw,
            "year": year,
            "topics": normalize_topics(topics_value),
            "citations": citations,
            "source_locator": raw.get("source_locator", raw.get("locator", raw.get("evidence_locator"))),
            "provenance": raw.get("provenance"),
        })
    duplicate_groups = deduplicate(normalized, basis, custom_priority)
    source_to_canonical = {r["record_id"]: r["canonical_record_id"] for r in normalized}
    canonical = sorted((r for r in normalized if r["duplicate_status"] == "canonical"), key=lambda r: r["record_id"])
    canonical_by_id = {r["record_id"]: r for r in canonical}
    near_candidates = near_duplicate_candidates(canonical)
    unknown_ids = sorted(r["record_id"] for r in canonical if r["year"] is None)
    missing_title_ids = sorted(r["record_id"] for r in canonical if not r["title"])
    missing_topic_ids = sorted(r["record_id"] for r in canonical if not r["topics"])
    missing_citation_ids = sorted(r["record_id"] for r in canonical if r["citations"] is None)

    dated = [r for r in canonical if r["year"] is not None]
    year_record_ids = defaultdict(list)
    for record in dated:
        year_record_ids[record["year"]].append(record["record_id"])
    for year in year_record_ids:
        year_record_ids[year].sort()
    years = list(range(min(year_record_ids), max(year_record_ids) + 1)) if year_record_ids else []
    as_of_raw = case.get("as_of_date") or case.get("question_date") or case.get("evidence_cutoff_date")
    as_of_parsed = parse_date(as_of_raw) if as_of_raw is not None else None
    complete_through = case.get("complete_through_year")
    if complete_through is not None and (not isinstance(complete_through, int) or isinstance(complete_through, bool)):
        raise AuditError("complete_through_year 必须是整数年份")
    recent = None
    if years:
        latest = years[-1]
        flag = bool((as_of_parsed and as_of_parsed[1] <= latest) or (complete_through is not None and complete_through < latest))
        reasons = ["最近观察年因检索与索引滞后始终视为潜在不完整"]
        if as_of_parsed and as_of_parsed[1] <= latest:
            reasons.append("as_of 日期年份不晚于最近观察年")
        if complete_through is not None and complete_through < latest:
            reasons.append("最近观察年晚于声明的 complete_through_year")
        recent = {
            "most_recent_observed_year": latest,
            "most_recent_observed_year_potentially_incomplete": True,
            "right_truncation_flag": flag,
            "as_of_date": as_of_raw,
            "complete_through_year": complete_through,
            "reasons": reasons,
        }
    annual_rows = []
    for year in years:
        is_recent = recent is not None and year == recent["most_recent_observed_year"]
        annual_rows.append({
            "year": year,
            "canonical_record_count": len(year_record_ids.get(year, [])),
            "evidence_record_ids": year_record_ids.get(year, []),
            "is_most_recent_observed_year": is_recent,
            "right_truncation_flag": bool(is_recent and recent["right_truncation_flag"]),
            "small_sample_warning": len(year_record_ids.get(year, [])) < small_sample_threshold,
        })

    topic_year = defaultdict(set)
    for record in dated:
        for topic in record["topics"]:
            topic_year[(record["year"], topic)].add(record["record_id"])
    topic_rows = []
    for year in years:
        denominator = sum(len(ids) for (y, _), ids in topic_year.items() if y == year)
        topics = sorted((topic for (y, topic) in topic_year if y == year), key=lambda x: (x.casefold(), x))
        for topic in topics:
            ids = sorted(topic_year[(year, topic)])
            topic_rows.append({
                "year": year,
                "topic": topic,
                "canonical_record_count": len(ids),
                "year_topic_assignment_denominator": denominator,
                "assignment_share_within_year": round(len(ids) / float(denominator), 6) if denominator else 0.0,
                "evidence_record_ids": ids,
            })
    small_years = [row["year"] for row in annual_rows if row["small_sample_warning"]]
    breakpoints = breakpoint_candidates(annual_rows, year_record_ids) if len(canonical) >= 6 else []
    phases, phase_source = validate_phases(analysis, sorted(year_record_ids))
    phases, phase_coverage = select_phase_representatives(phases, canonical, small_sample_threshold, max_per_phase)
    trends = normalize_findings(analysis, "trend_findings", "trend", source_to_canonical, canonical_by_id)
    evolution = normalize_findings(analysis, "evolution_findings", "evolution", source_to_canonical, canonical_by_id)
    gaps = normalize_findings(analysis, "gap_statements", "gap", source_to_canonical, canonical_by_id)
    findings = trends + evolution + gaps
    finding_ids = [item["finding_id"] for item in findings]
    if any(not isinstance(value, str) or not value.strip() for value in finding_ids) or len(set(finding_ids)) != len(finding_ids):
        raise AuditError("所有结论 finding_id 必须是非空且在趋势/演化/空白间全局唯一的字符串")
    evidence_matrix = []
    for item in findings:
        evidence_matrix.append({
            "conclusion_id": item["finding_id"],
            "conclusion_type": "trend" if item in trends else ("evolution" if item in evolution else "bounded_gap"),
            "statement": item["statement"],
            "scope": item["scope"],
            "evidence_record_ids": item["evidence_record_ids"],
            "supporting_record_years": item["supporting_record_years"],
            "locator": item.get("locator") or item.get("evidence_locator"),
            "analysis_basis": item.get("analysis_basis") or item.get("basis"),
            "limitations": item["limitations"],
            "validation_status": item["validation_status"],
        })
    uncertainties = make_uncertainties(unknown_ids, small_years, recent, near_candidates, missing_topic_ids, missing_citation_ids)
    limitations = [
        "统计只描述所给抽取记录，不自动代表完整领域；检索覆盖率与来源真实性需另行核验。",
        "规范标题近似重复只提示候选，不自动合并；完全重复由规范 DOI 或无冲突 DOI 的完全相同规范标题聚类，标题不能桥接不同非空 DOI。",
        "拐点规则是描述性候选生成器，不给出显著性、因果或预测结论。",
        "结论校验只验证结构、证据 ID 可解析及定位/分析依据存在，不独立验证叙事真伪。",
    ]
    partial_reasons = []
    if missing_protocol_fields:
        partial_reasons.append("研究协议缺字段: " + "、".join(missing_protocol_fields))
    if not canonical:
        partial_reasons.append("无可用 canonical 记录")
    if unknown_ids:
        partial_reasons.append("存在 unknown_year，未进入年度/阶段计数")
    if missing_title_ids:
        partial_reasons.append("存在缺标题 canonical 记录")
    if missing_topic_ids:
        partial_reasons.append("存在缺主题 canonical 记录")
    if missing_citation_ids:
        partial_reasons.append("存在引用数缺失，代表作选择的引用分位信息不完整")
    if not case.get("case_id"):
        partial_reasons.append("case_id 缺失，使用 unknown_case 占位")
    if issues:
        partial_reasons.append("存在无效日期、主题或引用字段")
    for key, label in (("trend_findings", "趋势"), ("evolution_findings", "主题演化"), ("gap_statements", "研究空白")):
        if not analysis.get(key):
            partial_reasons.append("未提供" + label + "结论")
    if dated and not phase_coverage["covers_all_dated_canonical_records"]:
        partial_reasons.append("显式阶段未覆盖全部有年份 canonical 记录")
    if not case.get("output_contract"):
        partial_reasons.append("case.json 未提供 output_contract")
    synthetic = case.get("synthetic") is True or str(case_id).casefold().startswith("synthetic")
    outline = outline_markdown(case_id, synthetic, basis, protocol, annual_rows, topic_rows, trends, evolution, phases, gaps, breakpoints, uncertainties)
    core = {
        "case_id": case_id,
        "status": "partial" if partial_reasons else "ok",
        "synthetic": synthetic,
        "question_date_basis": basis,
        "research_protocol": protocol,
        "canonical_record_count": len(canonical),
        "raw_record_count": len(normalized),
        "exact_duplicate_count": len(normalized) - len(canonical),
        "unknown_year_record_ids": unknown_ids,
        "annual_counts": annual_rows,
        "topic_year_counts": topic_rows,
        "trend_findings": trends,
        "evolution_findings": evolution,
        "phases": phases,
        "research_gaps": gaps,
        "breakpoint_candidates": breakpoints,
        "evidence_matrix": evidence_matrix,
        "uncertainties": uncertainties,
        "limitations": limitations,
        "partial_reasons": partial_reasons,
        "statistics": {
            "raw_records": len(normalized),
            "canonical_records": len(canonical),
            "dated_canonical_records": len(dated),
            "unknown_year_records": len(unknown_ids),
            "zero_filled_year_range": [years[0], years[-1]] if years else None,
            "topic_share_denominator": "每年已标注 canonical 记录的主题指派总数；多主题记录重复计入分母；无主题记录排除",
        },
        "review_outline": outline,
        "artifacts": ARTIFACTS,
        "provenance": {"input_sha256": hashes, "script_version": VERSION},
    }
    result, unmapped = contract_overlay(core, contract)
    if unmapped:
        result["unmapped_output_contract_fields"] = unmapped
        result["partial_reasons"] = partial_reasons + ["以下 output_contract 字段无安全语义映射，仅保留键并置 null: " + "、".join(unmapped)]
        if result["status"] == "ok":
            result["status"] = "partial"
    audit = {
        "audit_schema_version": VERSION,
        "case_id": case_id,
        "synthetic": synthetic,
        "status": result["status"],
        "configuration": {
            "question_date_basis": basis,
            "effective_date_priority": list(custom_priority or DATE_PRIORITIES[basis]),
            "first_public_rule": "未提供 date_priority 时，在 first_public/preprint/online/print 的有效日期中取最早值；同日按该优先序列决胜；显式 date_priority 优先于该特殊规则",
            "small_sample_threshold": small_sample_threshold,
            "representative_max_per_phase": max_per_phase,
            "representative_score": "0.45*citation_percentile_within_phase + 0.40*new_topic_coverage_gain + 0.15*source_locator_score",
            "near_duplicate_rule": "双方规范标题均至少12字符，canonical 间 SequenceMatcher>=0.88 且 token Jaccard>=0.45；仅候选不合并",
        },
        "input_sha256": hashes,
        "research_protocol_audit": {
            "value": protocol,
            "missing_fields": missing_protocol_fields,
            "note": "仅记录 Agent 声明的实际范围与操作，不把未执行的检索写成已执行。",
        },
        "deduplication": {
            "raw_record_count": len(normalized),
            "canonical_record_count": len(canonical),
            "exact_duplicate_count": len(normalized) - len(canonical),
            "canonical_rule": "完全重复簇内依次偏好有 DOI、有有效年份、元数据/定位较完整者，再以 record_id 字典序决胜",
            "duplicate_groups": duplicate_groups,
            "near_duplicate_candidates": near_candidates,
            "counting_rule": "所有年度、主题、阶段和证据矩阵统计只计 canonical_record_id 对应的 canonical 记录",
        },
        "date_audit": {
            "unknown_year_record_ids": unknown_ids,
            "invalid_or_incomplete_fields": issues,
            "selected_date_field_counts": {field: sum(r["selected_date_field"] == field for r in canonical) for field in DATE_FIELDS + ("year",)},
            "original_dates_retained_in": ARTIFACTS["normalized_records"],
            "version_cluster_rule": "canonical 的计数日期按同一口径从完全重复簇的全部版本中选择；未自定义优先序列时 first_public 取簇内最早有效公开日期，其他口径先选字段再取该字段最早日期；version_date_values_original 保留各版本原值",
        },
        "annual_audit": {
            "zero_filled_year_range": [years[0], years[-1]] if years else None,
            "zero_years": [row["year"] for row in annual_rows if row["canonical_record_count"] == 0],
            "unknown_year_excluded_from_counts": unknown_ids,
            "small_sample_years": small_years,
            "recent_year": recent,
            "breakpoint_algorithm": "对每个具有前后各3个日历年的内部年份t，比较mean(count[t-3:t])与mean(count[t:t+3])；|Δ|>=max(2,0.5*(before_mean+1))则列候选；无显著性检验",
            "breakpoint_candidates": breakpoints,
        },
        "topic_audit": {
            "share_denominator": core["statistics"]["topic_share_denominator"],
            "unlabeled_record_ids_excluded": missing_topic_ids,
            "rows": topic_rows,
        },
        "phase_audit": {
            "source": phase_source,
            "coverage": phase_coverage,
            "selection_is_not_total_citation_ranking": True,
            "phases": phases,
        },
        "conclusion_audit": {
            "finding_count": len(findings),
            "all_evidence_ids_resolved_to_canonical": True,
            "narratives_independently_verified": False,
            "evidence_matrix": evidence_matrix,
        },
        "uncertainties": uncertainties,
        "limitations": limitations,
        "partial_reasons": result.get("partial_reasons", partial_reasons),
        "unmapped_output_contract_fields": unmapped,
    }
    return normalized, annual_rows, topic_rows, evidence_matrix, audit, outline, result


def write_outputs(outdir, normalized, annual_rows, topic_rows, evidence_matrix, audit, outline, result):
    out = Path(outdir)
    out.mkdir(parents=True, exist_ok=True)
    with (out / ARTIFACTS["normalized_records"]).open("w", encoding="utf-8", newline="\n") as handle:
        for record in normalized:
            handle.write(json.dumps(record, ensure_ascii=False, sort_keys=True) + "\n")
    with (out / ARTIFACTS["annual_counts"]).open("w", encoding="utf-8", newline="") as handle:
        fields = ["year", "canonical_record_count", "evidence_record_ids", "is_most_recent_observed_year", "right_truncation_flag", "small_sample_warning"]
        writer = csv.DictWriter(handle, fieldnames=fields, lineterminator="\n")
        writer.writeheader()
        for row in annual_rows:
            item = dict(row)
            item["evidence_record_ids"] = ";".join(row["evidence_record_ids"])
            writer.writerow({key: item[key] for key in fields})
    with (out / ARTIFACTS["topic_year_counts"]).open("w", encoding="utf-8", newline="") as handle:
        fields = ["year", "topic", "canonical_record_count", "year_topic_assignment_denominator", "assignment_share_within_year", "evidence_record_ids"]
        writer = csv.DictWriter(handle, fieldnames=fields, lineterminator="\n")
        writer.writeheader()
        for row in topic_rows:
            item = dict(row)
            item["evidence_record_ids"] = ";".join(row["evidence_record_ids"])
            writer.writerow({key: item[key] for key in fields})
    with (out / ARTIFACTS["evidence_matrix"]).open("w", encoding="utf-8", newline="") as handle:
        fields = ["conclusion_id", "conclusion_type", "statement", "scope", "evidence_record_ids", "supporting_record_years", "locator", "analysis_basis", "limitations", "validation_status"]
        writer = csv.DictWriter(handle, fieldnames=fields, lineterminator="\n")
        writer.writeheader()
        for row in evidence_matrix:
            item = dict(row)
            item["evidence_record_ids"] = ";".join(row["evidence_record_ids"])
            item["supporting_record_years"] = ";".join(str(x) for x in row["supporting_record_years"])
            for key in ("locator", "analysis_basis"):
                if isinstance(item[key], (dict, list)):
                    item[key] = json.dumps(item[key], ensure_ascii=False, sort_keys=True)
                elif item[key] is None:
                    item[key] = ""
            writer.writerow({key: item[key] for key in fields})
    write_json(out / ARTIFACTS["audit"], audit)
    write_text(out / ARTIFACTS["review_outline"], outline)
    write_json(out / ARTIFACTS["result"], result)


def blocked_result(case, message):
    case = case if isinstance(case, dict) else {}
    case_id = case.get("case_id") if isinstance(case.get("case_id"), str) else "unknown_case"
    contract = case.get("output_contract") if isinstance(case.get("output_contract"), dict) else {}
    core = {
        "case_id": case_id,
        "status": "blocked",
        "error": {"type": "input_or_evidence_validation", "message": message},
        "artifacts": {"result": ARTIFACTS["result"]},
        "limitations": ["输入或证据结构校验失败；未生成或补造研究结论。"],
    }
    result, _ = contract_overlay(core, contract)
    return result


def main(argv=None):
    parser = argparse.ArgumentParser(description="前沿研究时间、去重、主题与证据可追溯性审计")
    parser.add_argument("--case", required=True, help="case.json")
    parser.add_argument("--records", required=True, help="Agent 抽取的 records JSON")
    parser.add_argument("--analysis", required=True, help="Agent 的分析与阶段 JSON")
    parser.add_argument("--task", help="可选 task.md，仅记录摘要哈希，不自动从中生成答案")
    parser.add_argument("--outdir", required=True, help="输出目录")
    parser.add_argument("--version", action="version", version=VERSION)
    args = parser.parse_args(argv)
    case = {}
    try:
        case, case_hash = read_json(args.case)
        records, records_hash = read_json(args.records)
        analysis, analysis_hash = read_json(args.analysis)
        hashes = {"case": case_hash, "records": records_hash, "analysis": analysis_hash}
        if args.task:
            try:
                task_bytes = Path(args.task).read_bytes()
                task_bytes.decode("utf-8")
            except (OSError, UnicodeDecodeError) as exc:
                raise AuditError("task.md 必须为可读 UTF-8 文本: %s" % exc)
            hashes["task"] = hashlib.sha256(task_bytes).hexdigest()
        outputs = process(case, records, analysis, hashes)
        write_outputs(args.outdir, *outputs)
        result = outputs[-1]
        print(json.dumps({"case_id": result["case_id"], "status": result["status"], "outdir": args.outdir}, ensure_ascii=False, sort_keys=True))
        return 0
    except AuditError as exc:
        try:
            out = Path(args.outdir)
            out.mkdir(parents=True, exist_ok=True)
            write_json(out / ARTIFACTS["result"], blocked_result(case, str(exc)))
        except OSError:
            pass
        print("ERROR: " + str(exc), file=sys.stderr)
        return 2
    except Exception as exc:
        message = "未预期异常 %s: %s；未伪造输出" % (type(exc).__name__, exc)
        try:
            out = Path(args.outdir)
            out.mkdir(parents=True, exist_ok=True)
            write_json(out / ARTIFACTS["result"], blocked_result(case, message))
        except OSError:
            pass
        print("ERROR: " + message, file=sys.stderr)
        return 3


if __name__ == "__main__":
    sys.exit(main())
