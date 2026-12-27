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

VERSION = "2.1.0"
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
    "topic_trajectories": "topic_trajectories.csv",
    "date_basis_sensitivity": "date_basis_sensitivity.csv",
    "evolution_events": "evolution_events.csv",
    "frontier_screen": "frontier_screen.json",
    "evidence_coverage": "evidence_coverage.json",
    "evidence_matrix": "evidence_matrix.csv",
    "audit": "audit.json",
    "review_outline": "review_outline.md",
    "result": "result.json",
    "manifest": "artifact_manifest.json",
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
        return infer_phases(years), "inferred_equal_width", []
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
            "rationale": item.get("rationale") or "",
            "evidence_record_ids": item.get("evidence_record_ids") or [],
        })
    missing_rationales = [p["phase_id"] for p in phases if not nonempty(p.get("rationale"))]
    return sorted(phases, key=lambda p: (p["start_year"], p["end_year"], p["phase_id"])), "analysis_supplied", missing_rationales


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
        boundary_evidence_ids = phase.get("evidence_record_ids")
        item.update({
            "canonical_record_count": len(members),
            "small_sample_warning": len(members) < small_sample_threshold,
            "phase_record_ids": [record["record_id"] for record in members],
            "evidence_record_ids": boundary_evidence_ids if boundary_evidence_ids else [record["record_id"] for record in members],
            "boundary_evidence_supplied": bool(boundary_evidence_ids),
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


def build_topic_trajectories(years, topic_rows, annual_rows):
    """Zero-filled topic trajectories with explicit record and assignment denominators."""
    annual_by_year = {row["year"]: row for row in annual_rows}
    topics = sorted({row["topic"] for row in topic_rows}, key=lambda x: (x.casefold(), x))
    recent_years = years[-3:] if years else []
    trajectories = []
    for topic in topics:
        counts = []
        evidence = []
        for year in years:
            row = next((r for r in topic_rows if r["year"] == year and r["topic"] == topic), None)
            count = row["canonical_record_count"] if row else 0
            ids = row["evidence_record_ids"] if row else []
            denominator = annual_by_year[year]["canonical_record_count"]
            counts.append({"year": year, "count": count, "canonical_record_denominator": denominator,
                           "record_share": round(count / float(denominator), 6) if denominator else 0.0,
                           "evidence_record_ids": ids})
            evidence.extend(ids)
        active = [item["year"] for item in counts if item["count"]]
        peak = max((item["count"] for item in counts), default=0)
        trajectories.append({
            "topic": topic,
            "counts_by_year": counts,
            "total_topic_assignments": sum(item["count"] for item in counts),
            "active_years": active,
            "active_year_count": len(active),
            "first_active_year": active[0] if active else None,
            "last_active_year": active[-1] if active else None,
            "peak_count": peak,
            "peak_years": [item["year"] for item in counts if item["count"] == peak and peak],
            "recent_window_years": recent_years,
            "recent_window_count": sum(item["count"] for item in counts if item["year"] in recent_years),
            "recent_active_year_count": sum(bool(item["count"]) for item in counts if item["year"] in recent_years),
            "evidence_record_ids": sorted(set(evidence)),
            "interpretation": "描述性轨迹；零值表示本输入该年无该主题标注，不证明主题在领域内不存在。",
        })
    return trajectories


def year_from_raw_dates(raw_values, basis, custom_priority):
    """Recompute one record's year under an alternate date basis without mutating source values."""
    parsed = {field: parse_date(raw_values.get(field)) for field in DATE_FIELDS + ("year",)}
    if basis == "first_public" and not custom_priority:
        candidates = [(parsed[field][0], idx, field) for idx, field in enumerate(DATE_FIELDS) if parsed.get(field)]
        chosen = min(candidates) if candidates else None
    else:
        chosen = None
        for field in custom_priority or DATE_PRIORITIES[basis]:
            if parsed.get(field):
                chosen = (parsed[field][0], field)
                break
    if chosen is None and parsed.get("year"):
        chosen = (parsed["year"][0], "year")
    if chosen is None:
        return None, None, None
    field = chosen[-1]
    return parsed[field][1], field, raw_values.get(field)


def build_date_basis_sensitivity(canonical, basis, custom_priority, selected_years):
    """Expose how online/print/preprint/first_public choices move the same canonical records."""
    by_basis = {name: defaultdict(list) for name in DATE_PRIORITIES}
    record_shifts = []
    for record in canonical:
        versions = record.get("version_date_values_original") or {record["record_id"]: record["date_values_original"]}
        for name in DATE_PRIORITIES:
            choices = []
            priority = custom_priority or DATE_PRIORITIES[name]
            for source_id, values in versions.items():
                year, field, raw = year_from_raw_dates(values, name, custom_priority)
                if year is not None:
                    field_rank = priority.index(field) if field in priority else len(priority)
                    choices.append((field_rank, year, source_id, field, raw))
            if choices:
                _, year, source_id, field, raw = min(choices)
                by_basis[name][year].append(record["record_id"])
                if name != basis and year != record["year"]:
                    record_shifts.append({
                        "record_id": record["record_id"], "alternate_basis": name,
                        "alternate_year": year, "selected_year": record["year"],
                        "date_source_record_id": source_id, "selected_date_field": field,
                        "selected_date_original": raw,
                    })
    all_years = sorted(set(selected_years) | {year for counts in by_basis.values() for year in counts})
    rows = []
    for year in all_years:
        ids_by_basis = {name: sorted(by_basis[name].get(year, [])) for name in DATE_PRIORITIES}
        counts = {name: len(ids) for name, ids in ids_by_basis.items()}
        rows.append({
            "year": year,
            "selected_basis": basis,
            "selected_count": len(by_basis[basis].get(year, [])),
            "online_count": counts["online"], "print_count": counts["print"],
            "preprint_count": counts["preprint"], "first_public_count": counts["first_public"],
            "count_range_across_bases": max(counts.values()) - min(counts.values()),
            "evidence_record_ids": sorted({rid for ids in ids_by_basis.values() for rid in ids}),
            "record_ids_by_basis": ids_by_basis,
        })
    return rows, sorted(record_shifts, key=lambda x: (x["record_id"], x["alternate_basis"]))


def validate_basis(basis, annual_rows, topic_rows, breakpoints, label):
    """Recompute numeric references in analysis_basis instead of trusting narrative numbers."""
    if not isinstance(basis, dict):
        return
    source = str(basis.get("source") or "")
    annual = {row["year"]: row["canonical_record_count"] for row in annual_rows}
    if "counts" in basis and "years" not in basis:
        raise AuditError(label + " 的 analysis_basis.counts 缺少对应 years，无法复算")
    if "years" in basis and "counts" in basis and "topic_year_counts.csv" not in source:
        years, counts = basis.get("years"), basis.get("counts")
        if not isinstance(years, list) or not isinstance(counts, list) or len(years) != len(counts):
            raise AuditError(label + " 的 analysis_basis.years/counts 必须是等长数组")
        expected = [annual.get(year) for year in years]
        if any(year not in annual for year in years) or counts != expected:
            raise AuditError(label + " 的 analysis_basis.counts 与 annual_counts.csv 不一致: expected=%s actual=%s" % (expected, counts))
    if "topic_year_counts.csv" in source and "topic" in basis and "years" in basis:
        topic = basis.get("topic")
        years, counts = basis.get("years"), basis.get("counts")
        if not isinstance(years, list) or not isinstance(counts, list) or len(years) != len(counts):
            raise AuditError(label + " 的主题 analysis_basis.years/counts 必须是等长数组")
        lookup = {(row["year"], row["topic"]): row["canonical_record_count"] for row in topic_rows}
        expected = [lookup.get((year, topic), 0) if year in annual else None for year in years]
        if any(year not in annual for year in years) or counts != expected:
            raise AuditError(label + " 的主题 analysis_basis.counts 与 topic_year_counts.csv 不一致: expected=%s actual=%s" % (expected, counts))
    if "breakpoint_candidates" in source and "candidate_year" in basis:
        point = next((p for p in breakpoints if p["candidate_year"] == basis.get("candidate_year")), None)
        if point is None:
            raise AuditError(label + " 引用了不存在的拐点候选年份")
        for key in ("before_mean", "after_mean", "delta_after_minus_before"):
            if key in basis and (not isinstance(basis[key], (int, float)) or isinstance(basis[key], bool) or abs(basis[key] - point[key]) > 1e-6):
                raise AuditError(label + " 的拐点依据 %s 与 audit.json 不一致" % key)
        if "delta" in basis and (not isinstance(basis["delta"], (int, float)) or isinstance(basis["delta"], bool) or abs(basis["delta"] - point["delta_after_minus_before"]) > 1e-6):
            raise AuditError(label + " 的拐点依据 delta 与 audit.json 不一致")


def normalize_evolution_events(analysis, canonical_by_id, source_to_canonical, annual_rows, topic_rows, breakpoints, known_topics):
    raw = analysis.get("evolution_events", [])
    if raw is None:
        raw = []
    if not isinstance(raw, list):
        raise AuditError("analysis.evolution_events 必须是数组")
    events = []
    used = set()
    allowed = {"emerge", "merge", "split", "decline", "relabel", "shift", "persist"}
    for index, item in enumerate(raw):
        label = "analysis.evolution_events[%d]" % index
        if not isinstance(item, dict):
            raise AuditError(label + " 必须是对象")
        event_id = item.get("event_id") or "event-%02d" % (index + 1)
        if not isinstance(event_id, str) or not event_id.strip() or event_id in used:
            raise AuditError(label + " 的 event_id 缺失或重复")
        used.add(event_id)
        event_type = item.get("event_type")
        if event_type not in allowed:
            raise AuditError(label + " 的 event_type 必须是 emerge/merge/split/decline/relabel/shift/persist")
        statement = item.get("statement")
        if not isinstance(statement, str) or not statement.strip():
            raise AuditError(label + " 缺少非空 statement")
        when = item.get("when")
        if not isinstance(when, dict):
            raise AuditError(label + " 必须提供 when={start_year,end_year}，不能只说主题发生变化")
        start, end = when.get("start_year"), when.get("end_year")
        if not isinstance(start, int) or isinstance(start, bool) or not isinstance(end, int) or isinstance(end, bool) or start > end:
            raise AuditError(label + " 的 when 年份无效")
        why = item.get("why")
        if not isinstance(why, str) or not why.strip():
            raise AuditError(label + " 必须提供非空 why；原因未确定时明确写‘材料未说明机制，原因未确定’")
        ids = item.get("evidence_record_ids")
        if not isinstance(ids, list) or not ids or any(not isinstance(x, str) or not x for x in ids):
            raise AuditError(label + " 必须提供非空 evidence_record_ids")
        canonical_ids = []
        for rid in ids:
            if rid not in source_to_canonical:
                raise AuditError(label + " 引用了不存在的记录: " + rid)
            cid = source_to_canonical[rid]
            if cid not in canonical_ids:
                canonical_ids.append(cid)
        records = [canonical_by_id[cid] for cid in canonical_ids]
        in_window = [r for r in records if r["year"] is not None and start <= r["year"] <= end]
        if not in_window:
            raise AuditError(label + " 的证据记录不在 when 指定年份窗口内")
        from_topics = normalize_topics(item.get("from_topics"))
        to_topics = normalize_topics(item.get("to_topics"))
        unknown_topics = sorted((set(from_topics) | set(to_topics)) - set(known_topics))
        if unknown_topics:
            raise AuditError(label + " 引用了未在 records 主题中出现的主题: " + "、".join(unknown_topics))
        if event_type in {"merge", "split", "relabel", "shift"} and (not from_topics or not to_topics):
            raise AuditError(label + " 的 %s 事件必须同时给出 from_topics 与 to_topics" % event_type)
        if event_type == "emerge" and not to_topics:
            raise AuditError(label + " 的 emerge 事件必须提供 to_topics")
        endpoint_topics = set(from_topics) | set(to_topics)
        if endpoint_topics:
            endpoint_ids = sorted(r["record_id"] for r in records if endpoint_topics.intersection(r["topics"]))
            if not endpoint_ids:
                raise AuditError(label + " 的证据记录未承载任何 claimed from_topics/to_topics 主题端点")
            for side, topics in (("from_topics", from_topics), ("to_topics", to_topics)):
                if topics and not any(set(topics).intersection(r["topics"]) for r in records):
                    raise AuditError(label + " 的 %s 缺少承载该端点主题的窗口内证据" % side)
        else:
            endpoint_ids = []
        basis = item.get("analysis_basis") or item.get("basis")
        locator = item.get("locator") or item.get("evidence_locator")
        if not nonempty(basis) and not nonempty(locator):
            raise AuditError(label + " 必须提供 locator 或 analysis_basis")
        validate_basis(basis, annual_rows, topic_rows, breakpoints, label)
        events.append({
            "event_id": event_id,
            "event_type": event_type,
            "statement": statement.strip(),
            "when": {"start_year": start, "end_year": end},
            "from_topics": from_topics,
            "to_topics": to_topics,
            "why": why.strip(),
            "mechanism_status": item.get("mechanism_status") or "inference_not_independently_verified",
            "alternative_explanations": item.get("alternative_explanations") or [],
            "evidence_record_ids": sorted(canonical_ids),
            "source_evidence_record_ids": ids,
            "in_window_evidence_record_ids": sorted(r["record_id"] for r in in_window),
            "topic_endpoint_evidence": {
                topic: sorted(r["record_id"] for r in records if topic in r["topics"])
                for topic in sorted(endpoint_topics)
            },
            "evidence_by_year": {
                str(year): sorted(r["record_id"] for r in in_window if r["year"] == year)
                for year in sorted({r["year"] for r in in_window})
            },
            "locator": locator,
            "analysis_basis": basis,
            "limitations": item.get("limitations") or "仅由所给记录支持；未独立核验因果机制。",
            "supports_finding_ids": item.get("supports_finding_ids") or [],
            "validation_status": "structured_event_evidence_resolved_mechanism_not_proven",
        })
    return events


def build_frontier_screen(analysis, trajectories, canonical_by_id, source_to_canonical, recent_years, min_recent_records, min_active_years):
    raw = analysis.get("frontier_candidates", [])
    if raw is None:
        raw = []
    if not isinstance(raw, list):
        raise AuditError("analysis.frontier_candidates 必须是数组")
    by_topic = {item["topic"]: item for item in trajectories}
    screened = []
    used = set()
    for index, item in enumerate(raw):
        label = "analysis.frontier_candidates[%d]" % index
        if not isinstance(item, dict):
            raise AuditError(label + " 必须是对象")
        topic = item.get("topic")
        if not isinstance(topic, str) or topic not in by_topic:
            raise AuditError(label + " 的 topic 必须存在于 records 的主题轨迹")
        candidate_id = item.get("candidate_id") or "frontier-%02d" % (index + 1)
        if not isinstance(candidate_id, str) or not candidate_id.strip() or candidate_id in used:
            raise AuditError(label + " 的 candidate_id 缺失或重复")
        used.add(candidate_id)
        rationale = item.get("rationale")
        if not isinstance(rationale, str) or not rationale.strip():
            raise AuditError(label + " 必须提供 rationale，不能把高引用或新词自动称为前沿")
        trajectory = by_topic[topic]
        recent_ids = sorted({rid for cell in trajectory["counts_by_year"] if cell["year"] in recent_years for rid in cell["evidence_record_ids"]})
        eligible = len(recent_ids) >= min_recent_records and trajectory["recent_active_year_count"] >= min_active_years
        raw_near_misses = item.get("near_miss_records", [])
        if not isinstance(raw_near_misses, list):
            raise AuditError(label + " 的 near_miss_records 必须是数组")
        near_misses = []
        for entry in raw_near_misses:
            if not isinstance(entry, dict) or entry.get("record_id") not in source_to_canonical or not nonempty(entry.get("why_not")):
                raise AuditError(label + " 的近失记录必须是已解析 record_id + 非空 why_not")
            source_id = entry["record_id"]
            near_misses.append({
                "record_id": source_id, "canonical_record_id": source_to_canonical[source_id],
                "why_not": entry["why_not"], "record_year": canonical_by_id[source_to_canonical[source_id]]["year"],
                "record_topics": canonical_by_id[source_to_canonical[source_id]]["topics"],
            })
        near_miss_ids = item.get("near_miss_record_ids", [])
        if not isinstance(near_miss_ids, list) or any(not isinstance(rid, str) or rid not in source_to_canonical for rid in near_miss_ids):
            raise AuditError(label + " 的 near_miss_record_ids 含未知记录")
        recent_cells = [cell for cell in trajectory["counts_by_year"] if cell["year"] in recent_years]
        recent_counts = [cell["count"] for cell in recent_cells]
        recent_change = recent_counts[-1] - recent_counts[0] if recent_counts else 0
        recent_direction = "increase" if recent_change > 0 else ("decrease" if recent_change < 0 else "flat_or_mixed")
        screened.append({
            "candidate_id": candidate_id,
            "topic": topic,
            "rationale": rationale.strip(),
            "research_question": item.get("research_question") or "",
            "screening_status": "recent_activity_supported_candidate" if eligible else "insufficient_recent_activity_evidence",
            "recent_window_years": recent_years,
            "recent_record_count": len(recent_ids),
            "recent_active_year_count": trajectory["recent_active_year_count"],
            "minimum_recent_records": min_recent_records,
            "minimum_recent_active_years": min_active_years,
            "trajectory_summary": {key: trajectory[key] for key in ("active_years", "first_active_year", "last_active_year", "peak_years", "total_topic_assignments")},
            "evidence_record_ids": recent_ids,
            "analysis_basis": {"source": "topic_trajectories.csv", "topic": topic, "metric": "recent_window_distinct_canonical_records", "years": recent_years, "count": len(recent_ids)},
            "recent_trajectory": {
                "years": recent_years, "counts": recent_counts,
                "last_minus_first": recent_change, "descriptive_direction": recent_direction,
                "boundary": "仅描述近期计数方向；未做显著性检验，不区分检索滞后与真实变化。",
            },
            "near_miss_records": near_misses,
            "near_miss_record_ids": sorted(set(near_miss_ids)),
            "screen_checks": {
                "distinct_recent_records_met": len(recent_ids) >= min_recent_records,
                "recent_active_years_met": trajectory["recent_active_year_count"] >= min_active_years,
                "near_miss_references_resolved": bool(near_misses),
                "all_recent_evidence_carries_topic": all(topic in canonical_by_id[rid]["topics"] for rid in recent_ids),
            },
            "counterevidence_or_near_misses": item.get("counterevidence_or_near_misses") or [],
            "boundary": item.get("boundary") or "仅限本输入语料、日期口径与主题标注；不是领域级前沿认证。",
            "limitations": item.get("limitations") or "近期活跃只表示值得继续核查，不证明增长显著、方法优越或存在全域研究空白。",
            "review_required": True,
        })
    return screened


def build_evidence_coverage(findings, events, phases, frontiers, years, topic_rows, partial_reasons):
    def summary(items, when_why=False):
        total = len(items)
        with_ids = sum(bool(item.get("evidence_record_ids")) for item in items)
        with_basis = sum(bool(item.get("locator") or item.get("analysis_basis")) for item in items)
        result = {"count": total, "with_evidence_ids": with_ids, "with_locator_or_basis": with_basis,
                  "evidence_id_coverage": round(with_ids / float(total), 6) if total else 0.0}
        if when_why:
            result["with_when_why"] = sum(bool(item.get("when") and item.get("why")) for item in items)
        return result
    phase_items = [{"evidence_record_ids": p.get("evidence_record_ids", []), "locator": p.get("rationale")} for p in phases]
    return {
        "schema_version": VERSION,
        "coverage_by_product": {
            "trend_findings": summary([f for f in findings if f["conclusion_type"] == "trend"]),
            "evolution_findings": summary([f for f in findings if f["conclusion_type"] == "evolution"], True),
            "bounded_gaps": summary([f for f in findings if f["conclusion_type"] == "bounded_gap"]),
            "evolution_events": summary(events, True),
            "phases": summary(phase_items),
            "frontier_candidates": summary(frontiers),
        },
        "topic_year_grid": {
            "year_range": [years[0], years[-1]] if years else None,
            "distinct_topics": len({row["topic"] for row in topic_rows}),
            "observed_nonzero_cells": len(topic_rows),
            "zero_cells_materialized_in_topic_trajectories": (len({row["topic"] for row in topic_rows}) * len(years) - len(topic_rows)),
            "denominator_rule": "record_share=该主题记录数/当年canonical记录数；assignment_share=该主题记录数/当年主题指派总数；二者不得混用。",
        },
        "partial_reasons": list(partial_reasons),
        "verification_boundary": "覆盖统计证明结构与引用闭合，不独立证明叙事、来源真实性或领域完整性。",
    }


def calibrate_claims(findings):
    """Flag unbounded language; never silently rewrite the scientific claim."""
    markers = ("无人研究", "首次提出", "快速增长", "显著", "彻底解决", "证明", "领域已", "完全空白")
    issues = []
    for item in findings:
        text = item["statement"]
        hits = []
        for marker in markers:
            start = 0
            while True:
                pos = text.find(marker, start)
                if pos < 0:
                    break
                prefix = text[max(0, pos - 6):pos]
                if not any(neg in prefix for neg in ("不", "未", "并非", "不等于", "不能")):
                    hits.append(marker)
                    break
                start = pos + len(marker)
        hedged = any(word in text for word in ("候选", "提示", "可能", "待核查", "未确定", "本输入", "本样本", "范围内"))
        if hits and not hedged:
            issues.append({"finding_id": item["finding_id"], "statement": text, "markers": hits,
                           "action": "补范围、替代解释与不确定性，或降级为候选/推断；脚本不改写结论。"})
    return issues


def normalize_findings(analysis, key, finding_type, source_to_canonical, canonical_by_id, annual_rows, topic_rows, breakpoints):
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
        validate_basis(basis, annual_rows, topic_rows, breakpoints, label)
        records = [canonical_by_id[rid] for rid in canonical_ids]
        if isinstance(basis, dict) and "years" in basis and isinstance(basis.get("years"), list):
            evidence_years = {r["year"] for r in records}
            missing_years = [year for year in basis["years"] if year not in evidence_years]
            if missing_years:
                raise AuditError(label + " 的证据记录未覆盖 analysis_basis.years: %s" % missing_years)
        if isinstance(basis, dict) and ("before_years" in basis or "after_years" in basis):
            evidence_years = {r["year"] for r in records}
            cited_years = list(basis.get("before_years", [])) + list(basis.get("after_years", []))
            missing_years = [year for year in cited_years if year not in evidence_years]
            if missing_years:
                raise AuditError(label + " 的证据记录未覆盖拐点窗口年份: %s" % missing_years)
        if isinstance(basis, dict) and "record_ids" in basis:
            nested_ids = basis.get("record_ids")
            if not isinstance(nested_ids, list) or any(not isinstance(x, str) or x not in source_to_canonical for x in nested_ids):
                raise AuditError(label + " 的 analysis_basis.record_ids 含未知记录")
        # Year coverage alone is insufficient: cited IDs must carry the counted topic/year.
        if isinstance(basis, dict) and isinstance(basis.get("years"), list) and isinstance(basis.get("counts"), list):
            for year, count in zip(basis["years"], basis["counts"]):
                if not isinstance(count, int) or isinstance(count, bool) or count < 0:
                    raise AuditError(label + " 的 analysis_basis.counts 必须为非负整数")
                if "topic_year_counts.csv" in str(basis.get("source") or "") and "topic" in basis:
                    matching = [r for r in records if r["year"] == year and basis["topic"] in r["topics"]]
                else:
                    matching = [r for r in records if r["year"] == year]
                if len(matching) < count:
                    raise AuditError(label + " 的证据记录未承载所引用年份/主题的计数: year=%s count=%s matching=%s" % (year, count, len(matching)))
        if finding_type == "gap" and (not nonempty(item.get("scope")) or not nonempty(item.get("limitations"))):
            raise AuditError(label + " 的研究空白必须有 scope 与 limitations，禁止无界空白断言")
        when = item.get("when")
        why = item.get("why")
        if finding_type == "evolution":
            if not isinstance(when, dict):
                raise AuditError(label + " 的主题演化必须有 when={start_year,end_year}")
            start, end = when.get("start_year"), when.get("end_year")
            if not isinstance(start, int) or isinstance(start, bool) or not isinstance(end, int) or isinstance(end, bool) or start > end:
                raise AuditError(label + " 的主题演化 when 年份无效")
            if not isinstance(why, str) or not why.strip():
                raise AuditError(label + " 的主题演化必须有非空 why；未确定机制时明确披露")
            if not any(r["year"] is not None and start <= r["year"] <= end for r in records):
                raise AuditError(label + " 的主题演化证据不在 when 年份窗口内")
        claim_type = item.get("claim_type") or ("inference" if finding_type in {"trend", "evolution"} else "bounded_absence")
        if claim_type not in {"material_fact", "computed_observation", "inference", "bounded_absence", "uncertain"}:
            raise AuditError(label + " 的 claim_type 无效")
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
            "claim_type": claim_type,
            "when": when,
            "why": why,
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
        "topic_trajectories": "topic_trajectories",
        "主题轨迹": "topic_trajectories",
        "frontier": "frontier_screen",
        "frontier_candidates": "frontier_screen",
        "研究前沿": "frontier_screen",
        "前沿候选": "frontier_screen",
        "evolution_events": "evolution_events",
        "主题事件": "evolution_events",
        "evidence_coverage": "evidence_coverage",
        "证据覆盖": "evidence_coverage",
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
        if target and target in core:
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


def outline_markdown(case_id, synthetic, basis, protocol, annual_rows, topic_rows, trajectories, trends, evolution, events, frontiers, phases, gaps, breakpoints, uncertainties, evidence_coverage, date_sensitivity):
    lines = ["# 研究前沿与趋势综述骨架", "", "- case_id：`%s`" % case_id, "- 日期口径：`%s`；所有计数仅含 canonical 记录。" % basis]
    if synthetic:
        lines.insert(0, "> **SYNTHETIC / 虚构演示：以下记录、标识符与结论均非真实文献或真实研究结论。**")
    zero_years = [row["year"] for row in annual_rows if not row["canonical_record_count"]]
    lines += ["", "## 执行摘要（先读）", "",
              "- 范围：%d 条有年份 canonical，%d–%d 年；日期口径 `%s`。零值年：%s。" % (sum(row["canonical_record_count"] for row in annual_rows), annual_rows[0]["year"] if annual_rows else 0, annual_rows[-1]["year"] if annual_rows else 0, basis, "、".join(map(str, zero_years)) or "无"),
              "- 时间证据：%d 条趋势、%d 条演化结论、%d 个结构化事件、%d 个前沿候选、%d 个有界空白；所有结论进入逐结论证据矩阵，事件回链到演化结论。" % (len(trends), len(evolution), len(events), len(frontiers), len(gaps)),
              "- 前沿筛查：%s。" % ("；".join("%s=%s（近期 %d 条/%d 活跃年）" % (item["topic"], item["screening_status"], item["recent_record_count"], item["recent_active_year_count"]) for item in frontiers) or "无候选"),
              "- 阅读边界：年度/主题计数与日期口径可复算；主题事件和前沿仍是待核查叙事，不是因果、显著性或领域级认证。"]
    lines += ["", "## 0. 研究问题、范围与纳排协议", ""]
    for field in ("research_question", "scope", "sources_and_queries", "inclusion_criteria", "exclusion_criteria"):
        value = protocol.get(field) if isinstance(protocol, dict) else None
        lines.append("- **%s**：%s" % (field, json.dumps(value, ensure_ascii=False, sort_keys=True) if nonempty(value) else "未提供"))
    lines += ["", "## 1. 可复算时间趋势", "", "| 年份 | canonical 数 | 最近年潜在不完整 | 右截断标记 |", "|---:|---:|:---:|:---:|"]
    for row in annual_rows:
        lines.append("| %d | %d | %s | %s |" % (row["year"], row["canonical_record_count"], row["is_most_recent_observed_year"], row["right_truncation_flag"]))
    lines += ["", "### 日期口径敏感性（同一 canonical 集合）", "", "| 年份 | online | print | preprint | first_public | 极差 |", "|---:|---:|---:|---:|---:|---:|"]
    for row in date_sensitivity:
        lines.append("| %d | %d | %d | %d | %d | %d |" % (row["year"], row["online_count"], row["print_count"], row["preprint_count"], row["first_public_count"], row["count_range_across_bases"]))
    lines.append("口径变化可能移动版本记录年份；逐记录来源与 ID 见 `date_basis_sensitivity.csv`，不能把单一日期字段当唯一真实时间。")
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
    lines += ["### 主题轨迹（含补零年份）", "", "| 主题 | 活跃年 | 首/末活跃年 | 峰值年 | 近3年记录数 |", "|---|---:|---|---|---:|"]
    for item in trajectories:
        lines.append("| %s | %s | %s/%s | %s | %s |" % (item["topic"], item["active_year_count"], item["first_active_year"], item["last_active_year"], "、".join(str(x) for x in item["peak_years"]), item["recent_window_count"]))
    lines += ["", "### 结构化演化事件", ""]
    for event in events:
        lines.append("- **%s [%s] %d–%d**：%s；why：%s；证据：`%s`。" % (event["event_id"], event["event_type"], event["when"]["start_year"], event["when"]["end_year"], event["statement"], event["why"], "、".join(event["evidence_record_ids"])))
        lines.append("  - 主题端点证据：`%s`；逐年证据：`%s`。" % (json.dumps(event["topic_endpoint_evidence"], ensure_ascii=False, sort_keys=True), json.dumps(event["evidence_by_year"], ensure_ascii=False, sort_keys=True)))
    if not events:
        lines.append("- 无结构化事件；不能只凭术语共现宣称合并、分裂或衰退。")
    lines += ["", "### 前沿候选筛查", ""]
    for item in frontiers:
        lines.append("- **%s / %s**：%s；状态=%s；近期证据=`%s`；边界=%s。" % (item["candidate_id"], item["topic"], item["rationale"], item["screening_status"], "、".join(item["evidence_record_ids"]), item["boundary"]))
        lines.append("  - 近期轨迹=%s，末年-首年=%s；近失记录=%s；门槛检查=`%s`。" % (item["recent_trajectory"]["counts"], item["recent_trajectory"]["last_minus_first"], json.dumps(item["near_miss_records"], ensure_ascii=False, sort_keys=True), json.dumps(item["screen_checks"], ensure_ascii=False, sort_keys=True)))
    if not frontiers:
        lines.append("- 无前沿候选；不得把最新年份或高被引文献自动称为前沿。")
    lines += ["", "### 演化结论", ""]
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
    lines += ["", "## 6. 证据覆盖与剩余不确定性", "", "- 逐产品证据覆盖率：`%s`。" % json.dumps(evidence_coverage["coverage_by_product"], ensure_ascii=False, sort_keys=True), "- 数值依据已与年度/主题/拐点产物对账；结构与引用闭合不等于科学叙事已独立核验。", "", "完整逐年记录 ID、主题轨迹、结构化事件、前沿筛查、去重谱系和逐结论依据见 CSV/JSON 伴生产物。所有叙事结论均为 `traceable_references_resolved_narrative_not_independently_verified`。", ""]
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
    frontier_min_recent_records = case.get("frontier_min_recent_records", 2)
    frontier_min_active_years = case.get("frontier_min_active_years", 2)
    if not isinstance(frontier_min_recent_records, int) or isinstance(frontier_min_recent_records, bool) or frontier_min_recent_records < 1:
        raise AuditError("frontier_min_recent_records 必须是正整数")
    if not isinstance(frontier_min_active_years, int) or isinstance(frontier_min_active_years, bool) or not 1 <= frontier_min_active_years <= 3:
        raise AuditError("frontier_min_active_years 必须是1–3的整数")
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
    date_sensitivity, date_record_shifts = build_date_basis_sensitivity(canonical, basis, custom_priority, years)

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
    phases, phase_source, missing_phase_rationales = validate_phases(analysis, sorted(year_record_ids))
    phases, phase_coverage = select_phase_representatives(phases, canonical, small_sample_threshold, max_per_phase)
    for phase in phases:
        phase_ids = phase.get("evidence_record_ids", [])
        if not isinstance(phase_ids, list) or any(not isinstance(rid, str) or rid not in source_to_canonical for rid in phase_ids):
            raise AuditError("阶段 %s 的 evidence_record_ids 含未知记录" % phase["phase_id"])
        phase["evidence_record_ids"] = sorted({source_to_canonical[rid] for rid in phase_ids})
        if any(canonical_by_id[rid]["year"] is None or not phase["start_year"] <= canonical_by_id[rid]["year"] <= phase["end_year"] for rid in phase["evidence_record_ids"]):
            raise AuditError("阶段 %s 的证据记录不在阶段年份窗口内" % phase["phase_id"])
    trends = normalize_findings(analysis, "trend_findings", "trend", source_to_canonical, canonical_by_id, annual_rows, topic_rows, breakpoints)
    evolution = normalize_findings(analysis, "evolution_findings", "evolution", source_to_canonical, canonical_by_id, annual_rows, topic_rows, breakpoints)
    gaps = normalize_findings(analysis, "gap_statements", "gap", source_to_canonical, canonical_by_id, annual_rows, topic_rows, breakpoints)
    trajectories = build_topic_trajectories(years, topic_rows, annual_rows)
    known_topics = {item["topic"] for item in trajectories}
    events = normalize_evolution_events(analysis, canonical_by_id, source_to_canonical, annual_rows, topic_rows, breakpoints, known_topics)
    frontiers = build_frontier_screen(analysis, trajectories, canonical_by_id, source_to_canonical, years[-3:], frontier_min_recent_records, frontier_min_active_years)
    findings = trends + evolution + gaps
    finding_ids = [item["finding_id"] for item in findings]
    if any(not isinstance(value, str) or not value.strip() for value in finding_ids) or len(set(finding_ids)) != len(finding_ids):
        raise AuditError("所有结论 finding_id 必须是非空且在趋势/演化/空白间全局唯一的字符串")
    for event in events:
        unknown = [fid for fid in event["supports_finding_ids"] if fid not in finding_ids]
        if unknown:
            raise AuditError("evolution event %s 引用了不存在的 finding_id: %s" % (event["event_id"], "、".join(unknown)))
    finding_by_id = {item["finding_id"]: item for item in findings}
    for item in evolution:
        item["supporting_event_ids"] = sorted(event["event_id"] for event in events if item["finding_id"] in event["supports_finding_ids"])
    for event in events:
        for finding_id in event["supports_finding_ids"]:
            finding = finding_by_id[finding_id]
            overlap_years = set(event["evidence_by_year"]) & {str(year) for year in finding["supporting_record_years"]}
            overlap_topics = set(event["topic_endpoint_evidence"]) & set(finding["supporting_topics"])
            if not overlap_years or not overlap_topics:
                raise AuditError("evolution event %s 与结论 %s 缺少共同年份/主题证据" % (event["event_id"], finding_id))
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
            "claim_type": item["claim_type"],
            "when": item.get("when"),
            "why": item.get("why"),
            "supporting_event_ids": item.get("supporting_event_ids", []),
            "validation_status": item["validation_status"],
        })
    for item in frontiers:
        evidence_years = sorted({canonical_by_id[rid]["year"] for rid in item["evidence_record_ids"] if canonical_by_id[rid]["year"] is not None})
        evidence_matrix.append({
            "conclusion_id": item["candidate_id"], "conclusion_type": "frontier_candidate",
            "statement": item["rationale"], "scope": item["boundary"],
            "evidence_record_ids": item["evidence_record_ids"], "supporting_record_years": evidence_years,
            "locator": None, "analysis_basis": item["analysis_basis"],
            "limitations": item["limitations"], "claim_type": "inference", "when": None, "why": None,
            "supporting_event_ids": [],
            "validation_status": "traceable_recent_activity_candidate_not_frontier_certification",
        })
    uncertainties = make_uncertainties(unknown_ids, small_years, recent, near_candidates, missing_topic_ids, missing_citation_ids)
    claim_calibration_issues = calibrate_claims(findings)
    if claim_calibration_issues:
        uncertainties.append({
            "uncertainty_id": "unbounded-claim-language",
            "type": "claim_calibration",
            "statement": "部分结论包含无界措辞且缺少候选/范围限定；需人工降级或补充证据。",
            "finding_ids": [item["finding_id"] for item in claim_calibration_issues],
        })
    gap_evidence_audit = []
    for item in gaps:
        exclusion = item.get("exclusion_evidence")
        if isinstance(exclusion, dict) and isinstance(exclusion.get("near_miss_records"), list):
            for entry in exclusion["near_miss_records"]:
                if isinstance(entry, dict) and entry.get("record_id") not in source_to_canonical:
                    raise AuditError("研究空白 %s 的近失记录不存在: %s" % (item["finding_id"], entry.get("record_id")))
        queries_ok = isinstance(exclusion, dict) and nonempty(exclusion.get("queries"))
        near_misses = exclusion.get("near_miss_records", []) if isinstance(exclusion, dict) else []
        near_misses_ok = isinstance(near_misses, list) and bool(near_misses) and all(
            isinstance(entry, dict) and entry.get("record_id") in source_to_canonical and nonempty(entry.get("why_not")) for entry in near_misses
        )
        gap_evidence_audit.append({
            "finding_id": item["finding_id"],
            "claim_type": item["claim_type"],
            "has_queries": queries_ok,
            "has_reasoned_near_misses": near_misses_ok,
            "status": "bounded_absence_supported" if queries_ok and near_misses_ok else "evidence_limited_or_unresolved",
            "note": "排除证据支持有界检索判断；不把未检出直接升级为全域空白。",
        })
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
    if missing_phase_rationales:
        partial_reasons.append("阶段缺少边界依据: " + "、".join(missing_phase_rationales))
    missing_phase_evidence = [p["phase_id"] for p in phases if not p.get("boundary_evidence_supplied")]
    if missing_phase_evidence:
        partial_reasons.append("阶段缺少证据记录: " + "、".join(missing_phase_evidence))
    if not protocol.get("frontier_definition"):
        partial_reasons.append("研究协议未定义前沿判定口径、近期窗口与最低证据要求")
    if not analysis.get("frontier_candidates"):
        partial_reasons.append("未提供结构化前沿候选筛查")
    if any(item["screening_status"] != "recent_activity_supported_candidate" for item in frontiers):
        partial_reasons.append("至少一个前沿候选的近期活动证据不足，已保留但不得称为已证实前沿")
    if any(not item["screen_checks"]["near_miss_references_resolved"] for item in frontiers):
        partial_reasons.append("至少一个前沿候选缺少有理由的近失/反证记录，仅凭近期活动不能确认前沿")
    if not analysis.get("evolution_events"):
        partial_reasons.append("未提供结构化主题事件（when/why/证据/替代解释）")
    if claim_calibration_issues:
        partial_reasons.append("存在需要降级或补强的不确定/无界结论措辞")
    if any(item["status"] != "bounded_absence_supported" for item in gap_evidence_audit):
        partial_reasons.append("至少一条研究空白缺少完整查询与有理由近失记录，仅可按证据有限/待核查表述")
    if not case.get("output_contract"):
        partial_reasons.append("case.json 未提供 output_contract")
    evidence_coverage = build_evidence_coverage(evidence_matrix, events, phases, frontiers, years, topic_rows, partial_reasons)
    synthetic = case.get("synthetic") is True or str(case_id).casefold().startswith("synthetic")
    outline = outline_markdown(case_id, synthetic, basis, protocol, annual_rows, topic_rows, trajectories, trends, evolution, events, frontiers, phases, gaps, breakpoints, uncertainties, evidence_coverage, date_sensitivity)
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
        "topic_trajectories": trajectories,
        "date_basis_sensitivity": date_sensitivity,
        "trend_findings": trends,
        "evolution_findings": evolution,
        "evolution_events": events,
        "phases": phases,
        "frontier_screen": frontiers,
        "research_gaps": gaps,
        "breakpoint_candidates": breakpoints,
        "evidence_matrix": evidence_matrix,
        "evidence_coverage": evidence_coverage,
        "claim_calibration_issues": claim_calibration_issues,
        "gap_evidence_audit": gap_evidence_audit,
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
            "topic_trajectory_denominator": "record_share 的分母为当年有有效年份的 canonical 总数；零值仅表示本输入无该主题标注。",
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
            "frontier_window_years": 3,
            "frontier_min_recent_records": frontier_min_recent_records,
            "frontier_min_recent_active_years": frontier_min_active_years,
            "frontier_rule": "最近三个日历年至少两条distinct canonical且至少两个活跃年；仅生成可复核候选，不认证领域前沿",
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
            "date_basis_sensitivity": {
                "rows": date_sensitivity,
                "record_shifts_from_selected_basis": date_record_shifts,
                "boundary": "同一 canonical 集合在四种日期口径下的计数对比；自定义 date_priority 对所有口径生效。未知年记录不进入计数。",
            },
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
            "missing_rationales": missing_phase_rationales,
            "missing_boundary_evidence_record_ids": [p["phase_id"] for p in phases if not p.get("boundary_evidence_supplied")],
            "selection_is_not_total_citation_ranking": True,
            "phases": phases,
        },
        "frontier_audit": {
            "definition_from_protocol": protocol.get("frontier_definition"),
            "candidates": frontiers,
            "not_a_novelty_or_quality_ranking": True,
        },
        "evolution_event_audit": {
            "events": events,
            "required_structure": ["event_type", "when.start_year", "when.end_year", "why", "evidence_record_ids", "locator_or_analysis_basis"],
            "mechanism_boundary": "why 可以是已支持解释或明确未确定；事件结构不证明因果。",
        },
        "conclusion_audit": {
            "finding_count": len(findings),
            "all_evidence_ids_resolved_to_canonical": True,
            "narratives_independently_verified": False,
            "numeric_basis_recomputed_against": ["annual_counts.csv", "topic_year_counts.csv", "audit.json#/annual_audit/breakpoint_candidates"],
            "claim_calibration_issues": claim_calibration_issues,
            "gap_evidence_audit": gap_evidence_audit,
            "evidence_matrix": evidence_matrix,
        },
        "evidence_coverage": evidence_coverage,
        "uncertainties": uncertainties,
        "limitations": limitations,
        "partial_reasons": result.get("partial_reasons", partial_reasons),
        "unmapped_output_contract_fields": unmapped,
    }
    return normalized, annual_rows, topic_rows, trajectories, events, frontiers, evidence_coverage, evidence_matrix, date_sensitivity, audit, outline, result


def write_outputs(outdir, normalized, annual_rows, topic_rows, trajectories, events, frontiers, evidence_coverage, evidence_matrix, date_sensitivity, audit, outline, result):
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
    with (out / ARTIFACTS["topic_trajectories"]).open("w", encoding="utf-8", newline="") as handle:
        fields = ["topic", "total_topic_assignments", "active_year_count", "first_active_year", "last_active_year", "peak_count", "peak_years", "recent_window_count", "recent_active_year_count", "counts_by_year", "evidence_record_ids"]
        writer = csv.DictWriter(handle, fieldnames=fields, lineterminator="\n")
        writer.writeheader()
        for row in trajectories:
            item = dict(row)
            item["peak_years"] = ";".join(str(x) for x in row["peak_years"])
            item["counts_by_year"] = json.dumps(row["counts_by_year"], ensure_ascii=False, sort_keys=True)
            item["evidence_record_ids"] = ";".join(row["evidence_record_ids"])
            writer.writerow({key: item[key] for key in fields})
    with (out / ARTIFACTS["date_basis_sensitivity"]).open("w", encoding="utf-8", newline="") as handle:
        fields = ["year", "selected_basis", "selected_count", "online_count", "print_count", "preprint_count", "first_public_count", "count_range_across_bases", "evidence_record_ids", "record_ids_by_basis"]
        writer = csv.DictWriter(handle, fieldnames=fields, lineterminator="\n")
        writer.writeheader()
        for row in date_sensitivity:
            item = dict(row)
            item["evidence_record_ids"] = ";".join(row["evidence_record_ids"])
            item["record_ids_by_basis"] = json.dumps(row["record_ids_by_basis"], ensure_ascii=False, sort_keys=True)
            writer.writerow(item)
    with (out / ARTIFACTS["evolution_events"]).open("w", encoding="utf-8", newline="") as handle:
        fields = ["event_id", "event_type", "statement", "start_year", "end_year", "from_topics", "to_topics", "why", "mechanism_status", "evidence_record_ids", "topic_endpoint_evidence", "evidence_by_year", "locator", "analysis_basis", "alternative_explanations", "limitations", "supports_finding_ids", "validation_status"]
        writer = csv.DictWriter(handle, fieldnames=fields, lineterminator="\n")
        writer.writeheader()
        for row in events:
            item = {
                "event_id": row["event_id"], "event_type": row["event_type"], "statement": row["statement"],
                "start_year": row["when"]["start_year"], "end_year": row["when"]["end_year"],
                "from_topics": ";".join(row["from_topics"]), "to_topics": ";".join(row["to_topics"]),
                "why": row["why"], "mechanism_status": row["mechanism_status"],
                "evidence_record_ids": ";".join(row["evidence_record_ids"]),
                "topic_endpoint_evidence": json.dumps(row["topic_endpoint_evidence"], ensure_ascii=False, sort_keys=True),
                "evidence_by_year": json.dumps(row["evidence_by_year"], ensure_ascii=False, sort_keys=True), "locator": row["locator"],
                "analysis_basis": row["analysis_basis"], "alternative_explanations": row["alternative_explanations"],
                "limitations": row["limitations"], "supports_finding_ids": ";".join(row["supports_finding_ids"]),
                "validation_status": row["validation_status"],
            }
            for key in ("locator", "analysis_basis", "alternative_explanations"):
                if isinstance(item[key], (dict, list)):
                    item[key] = json.dumps(item[key], ensure_ascii=False, sort_keys=True)
                elif item[key] is None:
                    item[key] = ""
            writer.writerow(item)
    write_json(out / ARTIFACTS["frontier_screen"], {"schema_version": VERSION, "candidates": frontiers, "boundary": "近期活动候选筛查，不是领域级前沿认证。"})
    write_json(out / ARTIFACTS["evidence_coverage"], evidence_coverage)
    with (out / ARTIFACTS["evidence_matrix"]).open("w", encoding="utf-8", newline="") as handle:
        fields = ["conclusion_id", "conclusion_type", "statement", "scope", "evidence_record_ids", "supporting_record_years", "locator", "analysis_basis", "limitations", "claim_type", "when", "why", "supporting_event_ids", "validation_status"]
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
            for key in ("when", "supporting_event_ids"):
                if isinstance(item[key], (dict, list)):
                    item[key] = json.dumps(item[key], ensure_ascii=False, sort_keys=True)
                elif item[key] is None:
                    item[key] = ""
            writer.writerow({key: item[key] for key in fields})
    write_json(out / ARTIFACTS["audit"], audit)
    write_text(out / ARTIFACTS["review_outline"], outline)
    write_json(out / ARTIFACTS["result"], result)
    manifest = {"schema_version": VERSION, "case_id": result["case_id"], "status": result["status"], "artifacts": {}}
    for key, filename in sorted(ARTIFACTS.items()):
        if key == "manifest":
            continue
        payload = (out / filename).read_bytes()
        manifest["artifacts"][filename] = {"bytes": len(payload), "sha256": hashlib.sha256(payload).hexdigest()}
    write_json(out / ARTIFACTS["manifest"], manifest)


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
