#!/usr/bin/env python3
"""Audit source-bound literature search quality, screening, and omissions.

The tool executes no network requests. It consumes retained search-run responses,
uses declared scope rules, and emits a reproducible screening/coverage account.
"""
from __future__ import annotations

import argparse
import calendar
import csv
import hashlib
import json
import re
import sys
import unicodedata
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path


def read_json(path):
    with Path(path).open(encoding="utf-8") as stream:
        return json.load(stream)


def save_json(path, data):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")


def digest_file(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def pick(data, *names, default=None):
    for name in names:
        value = data.get(name)
        if value not in (None, "", []):
            return value
    return default


def norm_text(value):
    return " ".join(unicodedata.normalize("NFKC", str(value or "")).casefold().split())


def compact_title(value):
    if isinstance(value, list):
        value = value[0] if value else ""
    return "".join(character for character in norm_text(value) if character.isalnum())


def norm_doi(value):
    if not value:
        return None
    text = norm_text(value)
    text = re.sub(r"^(?:https?://(?:dx\.)?doi\.org/|doi:\s*)", "", text)
    match = re.search(r"10\.\d{4,9}/[^\s]+", text)
    return match.group(0).rstrip(".,;)])") if match else None


PUBLICATION_DATE_KEYS = ("issued", "published-print", "published-online", "published-other", "published", "firstPublicationDate", "electronicPublicationDate", "publication_date", "pubYear", "date")
INDEX_DATE_KEYS = ("indexed", "deposited", "created", "indexed_at", "indexDate", "firstIndexDate")
DEDUP_KEY_DEFINITION = (
    "Exact review key = 'doi:' + normalized DOI (NFKC casefold, URL/doi: prefix stripped) when a DOI exists; "
    "otherwise 'title:' + NFKC-casefolded alphanumeric-only title; otherwise the response locator. "
    "Exact keys only reduce duplicate screening workload; no preprint/version equivalence is inferred."
)
WINDOW_RELATION_DEFINITION = (
    "Window relation compares the retained indexing/deposit date (preferred) or publication date against "
    "[window.start, window.end) in UTC. Partial dates (year/month) are compared as full intervals; "
    "overlap with a window edge is reported as boundary_ambiguous, never silently rounded."
)


def parse_instant(text):
    if not text:
        return None
    try:
        parsed = datetime.fromisoformat(str(text).strip().replace("Z", "+00:00"))
    except ValueError:
        return None
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=timezone.utc)
    return parsed.astimezone(timezone.utc)


def date_interval(value):
    """Parse a retained date value into (start, end, display) in UTC, or None.

    Supports Crossref date-parts/date-time objects, ISO strings, and year-only
    values. Nothing is inferred when the retained value cannot be parsed.
    """
    if value in (None, "", [], {}):
        return None
    if isinstance(value, dict):
        parts = value.get("date-parts")
        if isinstance(parts, list) and parts and isinstance(parts[0], list) and parts[0]:
            return date_interval(parts[0])
        return date_interval(value.get("date-time") or value.get("raw"))
    if isinstance(value, (list, tuple)):
        numbers = [int(part) for part in value if isinstance(part, (int, float)) or (isinstance(part, str) and part.isdigit())]
        if not numbers:
            return None
        year = numbers[0]
        if not 1 <= year <= 9999:
            return None
        month = numbers[1] if len(numbers) > 1 and 1 <= numbers[1] <= 12 else None
        day = numbers[2] if len(numbers) > 2 and month and 1 <= numbers[2] <= 31 else None
        if month is None:
            start = datetime(year, 1, 1, tzinfo=timezone.utc)
            end = datetime(year, 12, 31, 23, 59, 59, tzinfo=timezone.utc)
            return start, end, f"{year:04d}"
        if day is None:
            start = datetime(year, month, 1, tzinfo=timezone.utc)
            end = datetime(year, month, calendar.monthrange(year, month)[1], 23, 59, 59, tzinfo=timezone.utc)
            return start, end, f"{year:04d}-{month:02d}"
        try:
            start = datetime(year, month, day, tzinfo=timezone.utc)
        except ValueError:
            return None
        return start, start.replace(hour=23, minute=59, second=59), f"{year:04d}-{month:02d}-{day:02d}"
    if isinstance(value, (int, float)):
        return date_interval([int(value)])
    text = str(value).strip()
    if "T" in text:
        instant = parse_instant(text)
        if instant:
            return instant, instant, text
    match = re.match(r"^(\d{4})(?:-(\d{1,2}))?(?:-(\d{1,2}))?", text)
    if not match:
        return None
    return date_interval([int(group) for group in match.groups() if group])


def first_date(candidate, keys):
    for key in keys:
        interval = date_interval(candidate.get(key))
        if interval:
            return interval[2], key
    return None, None


def classify_window(date_text, window):
    if not isinstance(window, dict) or not window.get("start") or not window.get("end"):
        return "window_undeclared"
    interval = date_interval(date_text)
    if not interval:
        return "date_unknown"
    window_start = parse_instant(window["start"])
    window_end = parse_instant(window["end"])
    if not window_start or not window_end:
        return "window_unparseable"
    start, end, _ = interval
    if end < window_start:
        return "before_window"
    if start >= window_end:
        return "after_window"
    if start >= window_start and end < window_end:
        return "within_window"
    return "boundary_ambiguous"


def author_names(candidate):
    names = []
    author = candidate.get("author")
    if isinstance(author, list):
        for entry in author:
            if isinstance(entry, dict):
                name = entry.get("name") or " ".join(part for part in (entry.get("given"), entry.get("family")) if part)
                if name:
                    names.append(str(name))
            elif entry:
                names.append(str(entry))
    elif isinstance(author, str) and author.strip():
        names.append(author.strip())
    if not names:
        authors = candidate.get("authors")
        if isinstance(authors, list):
            for entry in authors:
                if isinstance(entry, dict):
                    name = entry.get("name") or entry.get("fullName") or " ".join(part for part in (entry.get("given"), entry.get("family")) if part)
                    if name:
                        names.append(str(name))
                elif entry:
                    names.append(str(entry))
        elif isinstance(authors, str) and authors.strip():
            names.append(authors.strip())
    if not names:
        author_list = candidate.get("authorList")
        if isinstance(author_list, dict) and isinstance(author_list.get("author"), list):
            for entry in author_list["author"]:
                if isinstance(entry, dict):
                    name = entry.get("fullName") or " ".join(part for part in (entry.get("firstName"), entry.get("lastName")) if part)
                    if name:
                        names.append(str(name))
    if not names:
        author_string = candidate.get("authorString")
        if isinstance(author_string, str) and author_string.strip():
            names = [part.strip() for part in author_string.split(",") if part.strip()]
    return names


def extract_identity(candidate, title, doi):
    """Collect identity evidence already present in the retained record.

    Missing elements stay null and are listed in identity_gaps; nothing is
    fabricated and no identity element changes the screening decision.
    """
    authors = author_names(candidate)
    venue = pick(candidate, "container-title", "container_title", "journalTitle", "journal", "venue", "publisher")
    if isinstance(venue, list):
        venue = venue[0] if venue else None
    if isinstance(venue, dict):
        venue = pick(venue, "title", "name")
    journal_info = candidate.get("journalInfo")
    if not venue and isinstance(journal_info, dict):
        journal = journal_info.get("journal")
        if isinstance(journal, dict):
            venue = pick(journal, "title", "journalTitle")
    publication_date, publication_basis = first_date(candidate, PUBLICATION_DATE_KEYS)
    indexed_date, indexed_basis = first_date(candidate, INDEX_DATE_KEYS)
    source_ids = {}
    for label, keys in (("pmid", ("pmid", "PMID")), ("pmcid", ("pmcid", "PMCID")), ("arxiv", ("arxiv_id", "arXiv", "arxivid")), ("record_id", ("id", "record_id")), ("source_code", ("source",))):
        value = pick(candidate, *keys)
        if value not in (None, "", [], {}):
            source_ids[label] = value if isinstance(value, (dict, list)) else str(value)
    record_type = pick(candidate, "type", "pubType", "publication_type")
    if isinstance(record_type, list):
        record_type = "; ".join(str(item) for item in record_type)
    return {
        "doi": doi,
        "doi_url": "https://doi.org/" + doi if doi else None,
        "title": str(title),
        "authors": authors,
        "venue": str(venue) if venue else None,
        "publication_date": publication_date,
        "publication_date_basis": publication_basis,
        "indexed_date": indexed_date,
        "indexed_date_basis": indexed_basis,
        "source_ids": source_ids,
        "record_type": str(record_type) if record_type else None,
        "identity_gaps": [label for label, value in (("doi", doi), ("authors", authors), ("venue", venue), ("publication_date", publication_date)) if not value],
    }


def identity_report_lines(identity):
    lines = []
    if identity.get("doi_url"):
        lines.append(f"- DOI：[{identity['doi']}]({identity['doi_url']})")
    else:
        lines.append("- DOI：未提供（身份缺口，不补造）")
    lines.append(f"- 标题：{identity.get('title') or '未提供'}")
    authors = identity.get("authors") or []
    lines.append("- 作者：" + ("; ".join(authors) if authors else "未提供"))
    lines.append("- 期刊/来源：" + (identity.get("venue") or "未提供"))
    publication = identity.get("publication_date")
    lines.append("- 出版日期：" + (f"{publication}（保留字段 `{identity.get('publication_date_basis')}`）" if publication else "未提供"))
    indexed = identity.get("indexed_date")
    lines.append("- 入库/索引日期：" + (f"{indexed}（保留字段 `{identity.get('indexed_date_basis')}`）" if indexed else "未提供"))
    if identity.get("source_ids"):
        lines.append("- 来源记录号：" + json.dumps(identity["source_ids"], ensure_ascii=False, sort_keys=True))
    if identity.get("record_type"):
        lines.append(f"- 记录类型：{identity['record_type']}")
    if identity.get("identity_gaps"):
        lines.append("- 身份缺口：" + ", ".join(identity["identity_gaps"]))
    return lines


def raw_candidates(run):
    if isinstance(run.get("candidates"), list):
        return run["candidates"]
    response = run.get("response", run)
    if isinstance(response, dict) and isinstance(response.get("message"), dict):
        response = response["message"]
    if isinstance(response, dict):
        if isinstance(response.get("items"), list):
            return response["items"]
        if isinstance(response.get("resultList"), dict):
            return response["resultList"].get("result", [])
        if isinstance(response.get("results"), list):
            return response["results"]
    return []


def load_runs(path):
    payload = read_json(path)
    if isinstance(payload, list):
        runs = payload
    elif isinstance(payload.get("runs"), list):
        runs = payload["runs"]
    else:
        runs = [payload]
    normalized = []
    for index, run in enumerate(runs):
        if not isinstance(run, dict):
            continue
        copied = dict(run)
        copied["_path"] = str(path)
        copied["_pointer"] = f"{path}#/runs/{index}"
        copied["run_id"] = str(pick(copied, "run_id", "id", default=f"run-{index + 1}"))
        normalized.append(copied)
    return normalized


def extract_facets(scope):
    facets = []
    raw_facets = scope.get("facets", [])
    if isinstance(raw_facets, dict):
        raw_facets = [{"id": key, "terms": value} for key, value in raw_facets.items()]
    for index, facet in enumerate(raw_facets):
        if isinstance(facet, str):
            facets.append({"id": f"facet-{index + 1}", "label": facet, "terms": [facet], "required": True})
        elif isinstance(facet, dict):
            terms = pick(facet, "terms", "include", "synonyms", default=[])
            if isinstance(terms, str):
                terms = [terms]
            facets.append({"id": str(pick(facet, "id", "name", default=f"facet-{index + 1}")), "label": str(pick(facet, "label", "name", default=f"Facet {index + 1}")), "terms": [str(term) for term in terms], "required": facet.get("required", True)})
    if not facets:
        terms = pick(scope, "include_all", "required_terms", default=[])
        if isinstance(terms, str):
            terms = [terms]
        facets = [{"id": f"facet-{index + 1}", "label": term, "terms": [term], "required": True} for index, term in enumerate(terms)]
    return facets


def screening_decision(candidate, facets, exclusions, scope):
    supplied = candidate.get("screening")
    if isinstance(supplied, dict) and supplied.get("decision") in {"include", "exclude", "review"}:
        return {"decision": supplied["decision"], "criterion_ids": supplied.get("criterion_ids", ["supplied_assessment"]), "rationale": supplied.get("rationale", "Assessment supplied in the retained run; original wording retained."), "matched_facets": supplied.get("matched_facets", []), "evidence_fields": supplied.get("evidence_fields", ["supplied_assessment"]), "origin": "supplied_assessment"}
    title = candidate.get("title", "")
    if isinstance(title, list):
        title = title[0] if title else ""
    abstract = candidate.get("abstract", "") or candidate.get("abstractText", "")
    keywords = candidate.get("keywords", [])
    if isinstance(keywords, list):
        keywords = " ".join(str(item.get("value", item)) if isinstance(item, dict) else str(item) for item in keywords)
    fields = {"title": norm_text(title), "abstract": norm_text(abstract), "keywords": norm_text(keywords)}
    haystack = " ".join(fields.values())
    matched_exclusions = [term for term in exclusions if norm_text(term) and norm_text(term) in haystack]
    if matched_exclusions:
        return {"decision": "exclude", "criterion_ids": ["EXPLICIT_EXCLUSION"], "rationale": "Explicit exclusion term(s) present: " + ", ".join(matched_exclusions), "matched_facets": [], "evidence_fields": [name for name, text in fields.items() if any(norm_text(term) in text for term in matched_exclusions)], "origin": "declared_rule"}
    matched = []
    missing = []
    matched_fields = set()
    for facet in facets:
        hits = [term for term in facet["terms"] if norm_text(term) and norm_text(term) in haystack]
        if hits:
            matched.append({"facet_id": facet["id"], "terms": hits})
            matched_fields.update(name for name, text in fields.items() if any(norm_text(term) in text for term in hits))
        elif facet["required"]:
            missing.append(facet["id"])
    available_text = bool(norm_text(title) or norm_text(abstract) or norm_text(keywords))
    if not available_text:
        return {"decision": "review", "criterion_ids": ["METADATA_MISSING"], "rationale": "No title, abstract, or keywords are available for relevance screening.", "matched_facets": [], "evidence_fields": [], "origin": "conservative_fallback"}
    if not facets:
        return {"decision": "review", "criterion_ids": ["SCOPE_UNDECLARED"], "rationale": "No explicit inclusion facets or case-supplied decision; relevance is not guessed.", "matched_facets": [], "evidence_fields": sorted(matched_fields), "origin": "conservative_fallback"}
    if missing:
        if not abstract and scope.get("abstract_required_for_exclusion", True):
            return {"decision": "review", "criterion_ids": ["ABSTRACT_REQUIRED", "FACET_UNVERIFIED"], "rationale": "Required facet(s) not verified and abstract is unavailable: " + ", ".join(missing), "matched_facets": matched, "evidence_fields": sorted(matched_fields), "origin": "conservative_fallback"}
        return {"decision": "exclude", "criterion_ids": ["REQUIRED_FACET_ABSENT"], "rationale": "Required facet(s) absent from declared searchable text: " + ", ".join(missing), "matched_facets": matched, "evidence_fields": sorted(matched_fields), "origin": "declared_rule"}
    if not matched and scope.get("include_any"):
        include_any = scope["include_any"] if isinstance(scope["include_any"], list) else [scope["include_any"]]
        if not any(norm_text(term) in haystack for term in include_any):
            return {"decision": "review", "criterion_ids": ["INCLUDE_ANY_UNVERIFIED"], "rationale": "No declared include-any term was verified.", "matched_facets": [], "evidence_fields": [], "origin": "conservative_fallback"}
    if not abstract and scope.get("abstract_required_for_inclusion", False):
        return {"decision": "review", "criterion_ids": ["ABSTRACT_REQUIRED_FOR_INCLUSION"], "rationale": "Title/keyword facets matched, but this case requires abstract evidence for inclusion.", "matched_facets": matched, "evidence_fields": sorted(matched_fields), "origin": "conservative_fallback"}
    criterion_ids = [item["facet_id"] for item in matched]
    return {"decision": "include", "criterion_ids": criterion_ids, "rationale": "All required declared facets matched in retained source text.", "matched_facets": matched, "evidence_fields": sorted(matched_fields), "origin": "declared_rule"}


def required_contract_fields(contract):
    if isinstance(contract, list):
        return [entry if isinstance(entry, str) else entry.get("name") for entry in contract if isinstance(entry, str) or isinstance(entry, dict)]
    if not isinstance(contract, dict):
        return []
    names = []
    for key in ("required", "fields"):
        value = contract.get(key)
        if isinstance(value, list):
            names.extend(entry if isinstance(entry, str) else entry.get("name") for entry in value if isinstance(entry, (str, dict)))
    if isinstance(contract.get("properties"), dict):
        names.extend(contract["properties"].keys())
    if not names:
        names.extend(key for key in contract if not key.startswith("$"))
    return list(dict.fromkeys(name for name in names if name))


def satisfy_contract(result, contract, limitations):
    for name in required_contract_fields(contract):
        if name in result:
            continue
        token = name.lower()
        mapping = {"query": "research_question", "candidate": "candidates", "result": "included", "screen": "screening_log", "rank": "ranking_method", "source": "sources", "evidence": "replay", "coverage": "coverage", "omission": "omissions", "uncertain": "uncertainty", "limitation": "uncertainty", "change": "change_records", "count": "counts", "metric": "quality_comparison", "artifact": "artifacts", "status": "status"}
        target = next((value for key, value in mapping.items() if key in token), None)
        if target and target in result:
            result[name] = result[target]
        elif "case" in token and "id" in token:
            result[name] = result["case_id"]
        else:
            result[name] = [] if token.endswith("s") else None
            limitations.append(f"Output-contract field {name!r} lacks a supported value; left empty rather than inferred.")


def coverage_additions(runs, coverage, window, scope, candidate_rows, tracking):
    """Content-only coverage narrative appended after the baseline sections."""
    lines = ["", "## 查询族设计与覆盖说明", ""]
    families = {}
    for run in runs:
        family = str(pick(run, "query_family", "family", default="undeclared_family"))
        families.setdefault(family, []).append(run)
    if not families:
        lines.append("- 无保留运行；查询族设计无法陈述。")
    for family in sorted(families):
        lines.append(f"### 查询族 `{family}`")
        for run in families[family]:
            source = str(pick(run, "source", "database", default="undeclared_source"))
            query = pick(run, "query", "query_string", "request")
            lines.append(f"- 运行 `{run['run_id']}`（{source}）：`{query}`")
            purpose = pick(run, "purpose", "design_rationale", "design")
            concepts = pick(run, "concept_coverage", "concepts")
            contribution = pick(run, "expected_contribution", "expected_role")
            syntax = pick(run, "source_syntax", "syntax")
            lines.append(f"  - 目的：{purpose if purpose else '未随运行记录保留（内容缺口；建议在运行适配中补充 purpose 字段，不影响纳排判定）'}")
            if concepts:
                lines.append(f"  - 覆盖概念：{concepts if isinstance(concepts, str) else json.dumps(concepts, ensure_ascii=False, sort_keys=True)}")
            if syntax:
                lines.append(f"  - 来源语法：{syntax}")
            if contribution:
                lines.append(f"  - 预期补充作用：{contribution}")
        lines.append("")
    expected_sources = set(pick(scope, "expected_sources", "sources", default=[]))
    expected_families = set(pick(scope, "query_families", "expected_query_families", default=[]))
    all_sources = sorted({item["source"] for item in coverage} | expected_sources)
    all_families = sorted({item["query_family"] for item in coverage} | expected_families)
    lines.extend(["## 来源 × 查询族覆盖矩阵", ""])
    if all_sources and all_families:
        lines.append("| 来源 \\ 查询族 | " + " | ".join(all_families) + " |")
        lines.append("|---|" + "---|" * len(all_families))
        for source in all_sources:
            cells = []
            for family in all_families:
                matching = [item for item in coverage if item["source"] == source and item["query_family"] == family]
                if any(item["status"] == "success" for item in matching):
                    cells.append("成功(" + str(sum(item["candidate_count"] for item in matching if item["status"] == "success")) + " 候选)")
                elif matching:
                    cells.append("/".join(sorted({item["status"] for item in matching})) + "（缺口）")
                else:
                    cells.append("未运行" + ("（预期缺口）" if source in expected_sources and family in expected_families else ""))
            lines.append("| " + source + " | " + " | ".join(cells) + " |")
    else:
        lines.append("- 来源或查询族未声明，矩阵无法生成。")
    lines.extend(["", "## 窗口一致性", ""])
    if not window:
        lines.append("- 案例未声明时间窗；无法核对运行窗口一致性。")
    for item in coverage:
        if not window:
            break
        if item["window"] == window:
            lines.append(f"- 运行 `{item['run_id']}`：窗口与案例一致（{window.get('start')} → {window.get('end')}）。")
        else:
            lines.append(f"- 运行 `{item['run_id']}`：窗口 {item['window']} 与案例窗口不一致；跨窗边界与延迟入库条目需要补抓核对（已登记遗漏）。")
    lines.append("- 延迟入库说明：窗口关系优先使用保留的入库/索引日期（indexed/deposited/created），出版日期另行保留；两者不一致时不互相覆盖。")
    lines.extend(["", "## 候选身份证据完整度", ""])
    if candidate_rows:
        for field in ("doi", "authors", "venue", "publication_date", "indexed_date"):
            available = sum(bool(row["identity"].get(field)) for row in candidate_rows)
            lines.append(f"- {field}：{available}/{len(candidate_rows)} 条候选具备（缺失只登记为身份缺口，不补造）。")
    else:
        lines.append("- 无候选记录。")
    lines.extend(["", "## 追踪时间线", ""])
    for event in tracking["timeline"]:
        if event["event"] == "search_run":
            executed = event.get("executed_at") or "未保留执行时间"
            lines.append(f"- [{executed}] 运行 `{event['run_id']}`（{event['source']}/{event['query_family']}）：{event['status']}，候选 {event['candidate_count']}。")
        elif event["event"] == "snapshot_comparison":
            lines.append(f"- 快照比对：状态 {event['previous_snapshot_status']}；新增 {event['new_relative_to_snapshot']}、已见 {event['seen_in_previous']}、基线未知 {event['baseline_unknown']}、精确重复抑制 {event['exact_duplicates_suppressed']}。")
        else:
            lines.append(f"- {event['event']}：{event.get('at')}")
    return lines


def render_tracking_report(result, reviewed, candidate_rows, probes):
    """Readable novelty/relevance report; snapshot-relative claims only."""
    tracking = result["tracking"]
    window = result.get("window") or {}
    lines = [f"# 文献追踪与新颖性报告：{result['case_id']}", "",
             f"- 研究问题：{result.get('research_question') or '未声明'}",
             f"- 时间窗：{window.get('start', '未声明')} → {window.get('end', '未声明')}（UTC，左闭右开）",
             f"- 上一快照：{tracking['previous_snapshot_status']}" + (f"（sha256 {tracking['previous_snapshot'].get('sha256')}，{tracking['previous_snapshot'].get('item_count')} 条记录）" if tracking["previous_snapshot"].get("sha256") else ""),
             f"- 运行状态：{result['status']}；算法版本：{result['replay']['algorithm_version']}", "",
             "> 新颖性仅相对上一快照判定：`new_relative_to_snapshot` 不等于全球首次发表；预印本与正式版不做版本等价推断。", "",
             "## 汇总", "",
             f"- 原始候选 {result['counts'].get('raw_candidates', 0)} 条 → 精确审查单元 {result['counts'].get('unique_review_units', 0)} 个；精确重复抑制 {tracking['exact_duplicates_suppressed']} 条。",
             f"- 相对快照新增 {tracking['novelty_counts']['new_relative_to_snapshot']}；已见 {tracking['novelty_counts']['seen_in_previous']}；基线未知 {tracking['novelty_counts']['baseline_unknown']}。",
             f"- 纳入 {result['counts'].get('include', 0)}；排除 {result['counts'].get('exclude', 0)}；待复核 {result['counts'].get('review', 0)}。", ""]
    groups = [("新增文献（相对上一快照）", "new_relative_to_snapshot"), ("已见文献（上一快照已收录）", "seen_in_previous"), ("基线未知（快照缺失或损坏）", "baseline_unknown")]
    for heading, novelty in groups:
        members = [row for row in reviewed if row["novelty"] == novelty]
        lines.extend([f"## {heading}", ""])
        if not members:
            lines.extend(["（本组为空。）", ""])
            continue
        for row in members:
            lines.append(f"### {row['title'] or '（无标题）'}")
            lines.extend(identity_report_lines(row["identity"]))
            lines.append(f"- 纳排判定：**{row['screening']['decision']}**（{'; '.join(row['screening']['criterion_ids'])}）")
            lines.append(f"- 判定理由：{row['screening']['rationale']}")
            lines.append(f"- 新颖性依据：{row['novelty_basis']}")
            date_note = f"（使用 {row['date_basis']}）" if row.get("date_basis") else "（无可用日期）"
            lines.append(f"- 窗口关系：{row['window_relation']}{date_note}")
            lines.append(f"- 证据定位：`{row['locator']}`（运行 `{row['run_id']}`，来源 {row['source']}）")
            lines.append("")
    duplicates = [row for row in candidate_rows if row.get("duplicate_of")]
    lines.extend(["## 精确重复抑制", ""])
    if duplicates:
        lines.extend(["| 重复出现 | 链接到首个审查单元 | 去重键 |", "|---|---|---|"])
        for row in duplicates:
            lines.append(f"| `{row['locator']}` | `{row['duplicate_of']}` | `{row['exact_review_key']}` |")
    else:
        lines.append("（无精确重复。）")
    lines.extend(["", "## 待复核队列", ""])
    review_rows = [row for row in reviewed if row["screening"]["decision"] == "review"]
    if review_rows:
        for row in review_rows:
            lines.append(f"- `{row['locator']}` {row['title'] or '（无标题）'}：{row['screening']['rationale']}")
    else:
        lines.append("（无待复核条目。）")
    lines.extend(["", "## 已知文献回召探针", ""])
    if probes:
        for probe in probes:
            lines.append(f"- {probe['id']}：{'已回召' if probe['found_in_retained_candidates'] else '未回召，需检查查询词/来源/时间过滤/权限'}（{probe['match_basis'] or '无匹配'}）。")
    else:
        lines.append("（案例未提供已知文献探针。）")
    lines.extend(["", "## 查询族设计与来源覆盖", "",
                  "逐运行的查询族设计说明、来源 × 查询族覆盖矩阵、窗口一致性与身份证据完整度见 `coverage.md`；逐次运行的完整查询、窗口、状态与响应定位见 `replay.json`。", "",
                  "## 追踪时间线", ""])
    for event in tracking["timeline"]:
        if event["event"] == "search_run":
            executed = event.get("executed_at") or "未保留执行时间"
            lines.append(f"- [{executed}] 运行 `{event['run_id']}`（{event['source']}/{event['query_family']}）：{event['status']}，候选 {event['candidate_count']}。")
        elif event["event"] == "snapshot_comparison":
            lines.append(f"- 快照比对：状态 {event['previous_snapshot_status']}；新增 {event['new_relative_to_snapshot']}、已见 {event['seen_in_previous']}、基线未知 {event['baseline_unknown']}、精确重复抑制 {event['exact_duplicates_suppressed']}。")
        else:
            lines.append(f"- {event['event']}：{event.get('at')}")
    lines.extend(["", "## 边界声明", "",
                  "- 本报告只覆盖保留的查询响应与上一快照；不推断全球召回、不声称全球首次发表。",
                  "- 去重键定义：" + tracking["dedup_key_definition"],
                  "- 窗口关系定义：" + tracking["window_relation_definition"],
                  "- 下一窗口追踪：把本次输出的 `snapshot.json` 作为下一次运行的 `previous_snapshot`，即可复算增量。",
                  "- 遗漏与未完成项见 `result.json` 的 `omissions` 与 `coverage.md`。", ""])
    return "\n".join(lines)


def execute(args):
    case_path = Path(args.case).resolve()
    out_dir = Path(args.output).resolve()
    work_dir = Path(args.work).resolve() if args.work else out_dir
    out_dir.mkdir(parents=True, exist_ok=True)
    work_dir.mkdir(parents=True, exist_ok=True)
    case = read_json(case_path)
    def display_path(path):
        if args.relative_paths:
            try:
                return str(Path(path).resolve().relative_to(case_path.parent))
            except ValueError:
                return str(path)
        return str(path)
    case_id = str(pick(case, "case_id", "id", default=case_path.parent.name))
    limitations = []
    question = str(pick(case, "research_question", "question", "query", default=""))
    scope = pick(case, "scope", "search_scope", "subscription", default={})
    window = pick(case, "window", "time_window", default={})
    scaffold = {"case_id": case_id, "status": "partial", "candidates": [], "sources": [], "uncertainty": ["Search audit has not completed."], "change_records": []}
    satisfy_contract(scaffold, case.get("output_contract", {}), scaffold["uncertainty"])
    save_json(out_dir / "result.json", scaffold)
    run_value = args.runs or pick(case, "search_runs", "run_files", "sources")
    if isinstance(run_value, (str, Path)):
        run_value = [run_value]
    run_paths = []
    for value in run_value or []:
        value = pick(value, "path", "file") if isinstance(value, dict) else value
        if value:
            path = Path(value)
            run_paths.append((case_path.parent / path).resolve() if not path.is_absolute() else path.resolve())
    if not run_paths:
        raise ValueError("No retained search-run response declared; a successful empty search cannot be inferred.")
    runs = []
    sources = []
    for path in run_paths:
        try:
            loaded = load_runs(path)
            for run in loaded:
                run["_path"] = display_path(path)
                run["_pointer"] = run["_pointer"].replace(str(path), display_path(path), 1)
            runs.extend(loaded)
            sources.append({"path": display_path(path), "sha256": digest_file(path), "run_count": len(loaded), "status": "read"})
        except (OSError, json.JSONDecodeError) as error:
            sources.append({"path": display_path(path), "status": "failed", "error": str(error)})
            limitations.append(f"Unreadable search-run file {path}: {error}")
    facets = extract_facets(scope)
    exclusion_terms = pick(scope, "exclude_terms", "exclusions", default=[])
    if isinstance(exclusion_terms, str):
        exclusion_terms = [exclusion_terms]

    previous_value = args.previous or pick(case, "previous_snapshot", "baseline_snapshot")
    previous_keys = set()
    previous_status = "not_supplied"
    previous_info = {"status": previous_status}
    if previous_value:
        previous_path = Path(previous_value)
        previous_path = (case_path.parent / previous_path).resolve() if not previous_path.is_absolute() else previous_path.resolve()
        try:
            previous_payload = read_json(previous_path)
            if isinstance(previous_payload, dict):
                previous_payload = pick(previous_payload, "items", "records", "results", default=[])
            previous_item_count = len(previous_payload) if isinstance(previous_payload, list) else 0
            for item in previous_payload if isinstance(previous_payload, list) else []:
                doi = norm_doi(pick(item, "doi", "DOI"))
                title = compact_title(item.get("title"))
                if doi:
                    previous_keys.add("doi:" + doi)
                if title:
                    previous_keys.add("title:" + title)
            previous_status = "loaded"
            previous_info = {"status": "loaded", "path": display_path(previous_path), "sha256": digest_file(previous_path), "item_count": previous_item_count, "key_count": len(previous_keys)}
            sources.append({"path": display_path(previous_path), "sha256": digest_file(previous_path), "role": "previous_snapshot", "status": "read"})
        except (OSError, json.JSONDecodeError) as error:
            previous_status = "failed"
            previous_info = {"status": "failed", "path": display_path(previous_path), "error": str(error)}
            limitations.append(f"Previous snapshot could not be read: {error}")

    candidate_rows = []
    coverage = []
    executed_sources = set()
    executed_families = set()
    for run in runs:
        source = str(pick(run, "source", "database", default="undeclared_source"))
        family = str(pick(run, "query_family", "family", default="undeclared_family"))
        status = str(pick(run, "status", default="success" if raw_candidates(run) else "unknown"))
        query = pick(run, "query", "query_string", "request")
        if status == "success":
            executed_sources.add(source)
            executed_families.add(family)
        if status != "success":
            limitations.append(f"Run {run['run_id']} ({source}) was {status}; its result set is not claimed complete.")
        run_window = pick(run, "window", "time_window", default={})
        if window and run_window and run_window != window:
            limitations.append(f"Run {run['run_id']} window differs from case window; delayed/boundary coverage needs review.")
        candidates = raw_candidates(run)
        coverage.append({"run_id": run["run_id"], "source": source, "query_family": family, "query": query, "status": status, "candidate_count": len(candidates), "window": run_window or window, "response_locator": run["_pointer"], "error": run.get("error")})
        for index, candidate in enumerate(candidates):
            if not isinstance(candidate, dict):
                continue
            title = candidate.get("title", "")
            if isinstance(title, list):
                title = title[0] if title else ""
            doi = norm_doi(pick(candidate, "doi", "DOI"))
            candidate_rows.append({"candidate": candidate, "title": str(title), "doi": doi, "run_id": run["run_id"], "source": source, "query": query, "query_family": family, "locator": f"{run['_pointer']}/candidates/{index}", "screening": screening_decision(candidate, facets, exclusion_terms, scope), "identity": extract_identity(candidate, title, doi)})

    # Exact DOI/title grouping only reduces duplicate screening; it does not assert a version relationship.
    seen_units = {}
    reviewed = []
    duplicate_count = 0
    for row in candidate_rows:
        exact_key = "doi:" + row["doi"] if row["doi"] else "title:" + compact_title(row["title"]) if row["title"] else row["locator"]
        row["exact_review_key"] = exact_key
        row["baseline_membership"] = "unknown"
        if previous_status == "loaded":
            row["baseline_membership"] = "seen_in_previous" if exact_key in previous_keys or "title:" + compact_title(row["title"]) in previous_keys else "not_in_previous"
        if exact_key in seen_units:
            duplicate_count += 1
            row["duplicate_of"] = seen_units[exact_key]
            row["screening"]["review_action"] = "exact_duplicate_linked_not_double_counted"
        else:
            seen_units[exact_key] = row["locator"]
            row["duplicate_of"] = None
            reviewed.append(row)

    # Content-only enrichment: novelty classification and window relation never
    # alter screening decisions, ranking, limitations, or status semantics.
    for row in candidate_rows:
        membership = row["baseline_membership"]
        row["novelty"] = {"seen_in_previous": "seen_in_previous", "not_in_previous": "new_relative_to_snapshot"}.get(membership, "baseline_unknown")
        identity = row["identity"]
        if identity.get("indexed_date"):
            row["date_used"], row["date_basis"] = identity["indexed_date"], identity["indexed_date_basis"]
        else:
            row["date_used"], row["date_basis"] = identity.get("publication_date"), identity.get("publication_date_basis")
        row["window_relation"] = classify_window(row["date_used"], window)
        snapshot_sha = previous_info.get("sha256", "unavailable")
        if membership == "seen_in_previous":
            row["novelty_basis"] = f"Exact review key {row['exact_review_key']} present in previous snapshot (sha256 {snapshot_sha})."
        elif membership == "not_in_previous":
            row["novelty_basis"] = f"Exact review key {row['exact_review_key']} absent from previous snapshot (sha256 {snapshot_sha}); novelty is snapshot-relative, not global first publication."
        else:
            row["novelty_basis"] = "Previous snapshot unavailable; novelty relative to a baseline cannot be asserted."
    novelty_counts = Counter(row["novelty"] for row in reviewed)
    timeline = []
    if isinstance(window, dict) and window.get("start"):
        timeline.append({"event": "window_start", "at": window["start"]})
    for run in runs:
        timeline.append({"event": "search_run", "run_id": run["run_id"], "source": str(pick(run, "source", "database", default="undeclared_source")), "query_family": str(pick(run, "query_family", "family", default="undeclared_family")), "status": str(pick(run, "status", default="success" if raw_candidates(run) else "unknown")), "executed_at": pick(run, "executed_at", "started_at", "finished_at", "timestamp"), "candidate_count": len(raw_candidates(run))})
    if isinstance(window, dict) and window.get("end"):
        timeline.append({"event": "window_end", "at": window["end"]})
    timeline.append({"event": "snapshot_comparison", "previous_snapshot_status": previous_status, "previous_item_count": previous_info.get("item_count"), "new_relative_to_snapshot": novelty_counts.get("new_relative_to_snapshot", 0), "seen_in_previous": novelty_counts.get("seen_in_previous", 0), "baseline_unknown": novelty_counts.get("baseline_unknown", 0), "exact_duplicates_suppressed": duplicate_count})
    tracking = {"window": window, "previous_snapshot_status": previous_status, "previous_snapshot": previous_info, "timeline": timeline, "novelty_counts": {"new_relative_to_snapshot": novelty_counts.get("new_relative_to_snapshot", 0), "seen_in_previous": novelty_counts.get("seen_in_previous", 0), "baseline_unknown": novelty_counts.get("baseline_unknown", 0)}, "exact_duplicates_suppressed": duplicate_count, "dedup_key_definition": DEDUP_KEY_DEFINITION, "window_relation_definition": WINDOW_RELATION_DEFINITION, "next_snapshot": "snapshot.json"}
    snapshot = {"case_id": case_id, "window": window, "generated_by": "search-quality-auditor-1.1", "source_case_sha256": digest_file(case_path), "previous_snapshot_sha256": previous_info.get("sha256"), "item_count": len(reviewed), "key_count": len(seen_units), "items": [{"exact_review_key": row["exact_review_key"], "doi": row["doi"], "title": row["title"], "authors": row["identity"].get("authors"), "venue": row["identity"].get("venue"), "publication_date": row["identity"].get("publication_date"), "indexed_date": row["identity"].get("indexed_date"), "first_locator": row["locator"], "baseline_membership": row["baseline_membership"], "decision": row["screening"]["decision"]} for row in reviewed]}

    def rank_key(row):
        matched_count = len(row["screening"].get("matched_facets", []))
        metadata_count = sum(bool(row["candidate"].get(key)) for key in ("title", "abstract", "doi", "DOI"))
        return (row["screening"]["decision"] == "include", matched_count, metadata_count, row["title"])

    included = sorted((row for row in reviewed if row["screening"]["decision"] == "include"), key=rank_key, reverse=True)
    excluded = [row for row in reviewed if row["screening"]["decision"] == "exclude"]
    needs_review = [row for row in reviewed if row["screening"]["decision"] == "review"]

    known_items = pick(case, "known_items", "recall_probes", default=[])
    probes = []
    candidate_dois = {row["doi"] for row in candidate_rows if row["doi"]}
    candidate_titles = {compact_title(row["title"]) for row in candidate_rows if row["title"]}
    for probe in known_items:
        if not isinstance(probe, dict):
            continue
        doi = norm_doi(pick(probe, "doi", "DOI"))
        title = compact_title(probe.get("title"))
        found = bool(doi and doi in candidate_dois) or bool(title and title in candidate_titles)
        probes.append({"id": pick(probe, "id", "doi", "title"), "found_in_retained_candidates": found, "match_basis": "DOI" if doi and doi in candidate_dois else "normalized_title" if title and title in candidate_titles else None})
        if not found:
            limitations.append(f"Known-item probe {pick(probe, 'id', 'doi', 'title')} was not found; inspect query/source coverage without claiming global absence.")

    expected_sources = set(pick(scope, "expected_sources", "sources", default=[]))
    expected_families = set(pick(scope, "query_families", "expected_query_families", default=[]))
    for source in sorted(expected_sources - executed_sources):
        limitations.append(f"Expected source {source} has no successful retained run.")
    for family in sorted(expected_families - executed_families):
        limitations.append(f"Expected query family {family} has no successful retained run.")
    if previous_status != "loaded":
        limitations.append("Previous snapshot was not available; 'not previously seen' cannot be asserted.")
    if any(row["screening"]["decision"] == "review" for row in reviewed):
        limitations.append("Some records require relevance review because metadata or scope evidence is insufficient.")

    comparison = {"status": "not_estimated", "reason": "No verified same-window/source/budget baseline was supplied.", "current": {"unique_candidates": len(reviewed), "included": len(included), "exact_duplicate_candidates": duplicate_count, "successful_runs": sum(item["status"] == "success" for item in coverage), "known_item_recall": sum(item["found_in_retained_candidates"] for item in probes) / len(probes) if probes else None}}
    baseline = case.get("baseline_metrics")
    if isinstance(baseline, dict) and baseline.get("same_window_source_budget_verified") is True:
        comparison = {"status": "computed", "design": "Case-declared baseline with verified same window, sources, and budget", "current": comparison["current"], "baseline": baseline.get("metrics", {}), "delta": {key: comparison["current"].get(key) - value for key, value in baseline.get("metrics", {}).items() if isinstance(value, (int, float)) and isinstance(comparison["current"].get(key), (int, float))}}

    counts = Counter(row["screening"]["decision"] for row in reviewed)
    counts.update({"raw_candidates": len(candidate_rows), "unique_review_units": len(reviewed), "exact_duplicate_candidates": duplicate_count, "runs": len(runs), "known_items_found": sum(item["found_in_retained_candidates"] for item in probes), "known_items_total": len(probes), "new_relative_to_snapshot": novelty_counts.get("new_relative_to_snapshot", 0), "seen_in_previous": novelty_counts.get("seen_in_previous", 0), "baseline_unknown": novelty_counts.get("baseline_unknown", 0)})
    result = {
        "case_id": case_id,
        "research_question": question,
        "window": window,
        "scope": {"facets": facets, "exclusions": exclusion_terms, "raw": scope},
        "candidates": candidate_rows,
        "included": included,
        "excluded": excluded,
        "needs_review": needs_review,
        "incremental_results": [{"locator": row["locator"], "exact_review_key": row["exact_review_key"], "baseline_membership": row["baseline_membership"], "novelty": row["novelty"], "novelty_basis": row["novelty_basis"], "window_relation": row["window_relation"], "date_used": row["date_used"], "date_basis": row["date_basis"], "identity": {"doi": row["identity"].get("doi"), "doi_url": row["identity"].get("doi_url"), "title": row["identity"].get("title"), "authors": row["identity"].get("authors"), "venue": row["identity"].get("venue"), "publication_date": row["identity"].get("publication_date")}} for row in reviewed],
        "screening_log": [{"locator": row["locator"], **row["screening"]} for row in candidate_rows],
        "ranking_method": "Included first; then matched required-facet count, available metadata count, and title. This is relevance transparency, not scientific-quality scoring.",
        "coverage": coverage,
        "known_item_probes": probes,
        "omissions": list(dict.fromkeys(limitations)),
        "quality_comparison": comparison,
        "counts": dict(sorted(counts.items())),
        "status": "partial" if limitations else "complete",
        "sources": sources,
        "uncertainty": list(dict.fromkeys(limitations)),
        "change_records": [{"type": "exact_duplicate_link", "duplicate": row["locator"], "canonical": row["duplicate_of"]} for row in candidate_rows if row["duplicate_of"]] + [{"type": "supplied_screening_assessment", "locator": row["locator"], "decision": row["screening"]["decision"], "rationale": row["screening"]["rationale"]} for row in candidate_rows if row["screening"].get("origin") == "supplied_assessment"],
        "tracking": tracking,
        "artifacts": ["result.json", "screening.csv", "coverage.md", "replay.json", "tracking_report.md", "snapshot.json"],
    }
    save_json(out_dir / "snapshot.json", snapshot)
    replay = {"case_id": case_id, "input_case": {"path": display_path(case_path), "sha256": digest_file(case_path)}, "search_runs": coverage, "scope": result["scope"], "previous_snapshot_status": previous_status, "previous_snapshot": previous_info, "run_files": sources, "window": window, "dedup_key_definition": DEDUP_KEY_DEFINITION, "snapshot_export": {"path": "snapshot.json", "sha256": digest_file(out_dir / "snapshot.json"), "item_count": len(reviewed)}, "algorithm_version": "search-quality-auditor-1.1", "command": "python3 scripts/audit_search.py --case /input/case.json --output /app/output --work /app/work"}
    result["replay"] = replay
    satisfy_contract(result, case.get("output_contract", {}), limitations)
    result["uncertainty"] = list(dict.fromkeys(limitations))
    result["omissions"] = result["uncertainty"]
    result["status"] = "partial" if limitations else "complete"
    save_json(out_dir / "result.json", result)
    save_json(out_dir / "replay.json", replay)
    save_json(work_dir / "audit_state.json", {"case_id": case_id, "status": result["status"], "counts": result["counts"]})
    columns = ["locator", "run_id", "source", "doi", "title", "decision", "criterion_ids", "rationale", "baseline_membership", "duplicate_of", "doi_url", "authors", "venue", "publication_date", "indexed_date", "identity_gaps", "novelty", "window_relation"]
    with (out_dir / "screening.csv").open("w", encoding="utf-8", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=columns, lineterminator="\n")
        writer.writeheader()
        for row in candidate_rows:
            writer.writerow({"locator": row["locator"], "run_id": row["run_id"], "source": row["source"], "doi": row["doi"] or "", "title": row["title"], "decision": row["screening"]["decision"], "criterion_ids": ";".join(row["screening"]["criterion_ids"]), "rationale": row["screening"]["rationale"], "baseline_membership": row["baseline_membership"], "duplicate_of": row["duplicate_of"] or "", "doi_url": row["identity"].get("doi_url") or "", "authors": "; ".join(row["identity"].get("authors") or []), "venue": row["identity"].get("venue") or "", "publication_date": row["identity"].get("publication_date") or "", "indexed_date": row["identity"].get("indexed_date") or "", "identity_gaps": ";".join(row["identity"].get("identity_gaps") or []), "novelty": row["novelty"], "window_relation": row["window_relation"]})
    lines = [f"# 检索覆盖与遗漏审计：{case_id}", "", "本报告只覆盖保留的查询响应；不推断全球文献覆盖率。", "", "| Run | 来源 | 查询族 | 状态 | 候选数 | 查询 |", "|---|---|---|---|---:|---|"]
    for item in coverage:
        query_display = str(item["query"]).replace("|", "\\|")
        lines.append(f"| {item['run_id']} | {item['source']} | {item['query_family']} | {item['status']} | {item['candidate_count']} | {query_display} |")
    lines.extend(["", "## 已知文献回召探针", ""])
    lines.extend([f"- {probe['id']}：{'已回召' if probe['found_in_retained_candidates'] else '未回召，需检查覆盖'}（{probe['match_basis'] or '无匹配'}）。" for probe in probes])
    lines.extend(["", "## 遗漏边界与未完成项", ""] + [f"- {item}" for item in result["uncertainty"]])
    lines.extend(coverage_additions(runs, coverage, window, scope, candidate_rows, tracking))
    (out_dir / "coverage.md").write_text("\n".join(lines) + "\n", encoding="utf-8")
    (out_dir / "tracking_report.md").write_text(render_tracking_report(result, reviewed, candidate_rows, probes), encoding="utf-8")
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--case", required=True)
    parser.add_argument("--runs", action="append", help="Retained search-run JSON; repeatable")
    parser.add_argument("--previous", help="Previous snapshot JSON override")
    parser.add_argument("--output", required=True)
    parser.add_argument("--work")
    parser.add_argument("--relative-paths", action="store_true", help="Render evidence paths relative to the case directory for portable examples")
    args = parser.parse_args()
    try:
        result = execute(args)
    except Exception as error:
        print(f"search audit failed: {error}", file=sys.stderr)
        return 2
    print(json.dumps({"case_id": result["case_id"], "status": result["status"], "counts": result["counts"]}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
