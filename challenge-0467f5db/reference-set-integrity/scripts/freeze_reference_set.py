#!/usr/bin/env python3
"""Freeze an explicit known-relevant reference set and audit local query coverage.

Python 3 standard library only. No network access and no PDF full-text extraction.
Exit codes: 0 complete, 2 partial, 3 fatal output/contract failure.
"""

import argparse
import csv
import difflib
import hashlib
import json
import os
from pathlib import Path
import re
import sys
import unicodedata
from urllib.parse import unquote

RULE_VERSION = "reference-identity-v1.0"
SCHEMA_VERSION = "canonical-reference-audit-v1.0"
GENERATOR = "freeze_reference_set.py/1.0"
NOTICE = "合成示例，非正式案例结果"

REFERENCE_KEYS = {
    "reference_set", "known_references", "seed_references", "retained_references",
    "known_related_references", "known_relevant_references", "included_references",
    "reference_graph", "known_reference_graph", "eligible_references",
    "known_reference", "seed_reference", "retained_reference",
}
QUERY_CONTAINER_KEYS = {
    "queries", "query_runs", "iterations", "search_iterations", "local_imports",
    "local_import_states", "supplemental_iterations", "supplemental_queries",
    "baseline_iterations", "search_history",
}
HIT_KEYS = {
    "hits", "query_hits", "candidates", "results", "records", "items", "works",
    "imported_records", "result", "retrieved_records", "local_results",
}
DOI_KEYS = {"doi", "doi_url", "doiu", "article_doi"}
PMID_KEYS = {"pmid", "pubmed_id", "pubmed_identifier"}
PMCID_KEYS = {"pmcid", "pmc_id", "pubmed_central_id"}
ARXIV_KEYS = {"arxiv", "arxiv_id", "arxiv_identifier"}
TITLE_KEYS = {"title", "article_title", "work_title", "publication_title", "name"}
AUTHOR_KEYS = {"authors", "author", "author_list", "authorlist", "authorstring", "author_string", "creators", "first_author", "firstauthor"}
YEAR_KEYS = {"year", "publication_year", "pub_year", "pubyear", "published_year", "publication_date", "published", "date", "date_parts", "dateparts"}
QUERY_ID_KEYS = {"query_id", "search_id", "run_id", "iteration_query_id"}
QUERY_TEXT_KEYS = {"query", "query_string", "search_query", "search_string", "term", "query_text"}
PHASE_KEYS = {"phase", "stage", "iteration_type", "search_phase"}
ITERATION_KEYS = {"iteration", "iteration_id", "round", "round_id"}
SOURCE_KEYS = {"source", "database", "provider", "source_database", "endpoint"}
FIELDS_KEYS = {"searched_fields", "search_fields", "fields", "field_scope"}
WINDOW_KEYS = {"time_window", "date_range", "publication_window", "date_window"}


def norm_key(value):
    return re.sub(r"[^a-z0-9]+", "_", str(value).strip().lower()).strip("_")


def norm_text(value):
    if value is None:
        return ""
    text = unicodedata.normalize("NFKC", str(value)).casefold()
    return "".join(ch for ch in text if unicodedata.category(ch)[0] in {"L", "N"})


def as_bool(value):
    if isinstance(value, bool):
        return value
    if isinstance(value, (int, float)):
        return bool(value)
    if isinstance(value, str):
        if value.strip().lower() in {"true", "yes", "y", "1", "retracted", "unavailable"}:
            return True
        if value.strip().lower() in {"false", "no", "n", "0", "available", "not_retracted"}:
            return False
    return None


def clean_scalar(value):
    if value is None:
        return ""
    if isinstance(value, (dict, list)):
        return ""
    return str(value).strip()


def direct_items(record):
    if not isinstance(record, dict):
        return []
    return [(norm_key(k), v) for k, v in record.items()]


def direct_value(record, aliases):
    if not isinstance(record, dict):
        return None
    wanted = {norm_key(x) for x in aliases}
    for key, value in direct_items(record):
        if key in wanted and value not in (None, "", [], {}):
            return value
    identifiers = record.get("identifiers")
    if isinstance(identifiers, dict):
        for key, value in direct_items(identifiers):
            if key in wanted and value not in (None, "", [], {}):
                return value
    return None


def normalize_doi(value):
    text = unquote(clean_scalar(value)).strip().lower()
    text = re.sub(r"^doi\s*:\s*", "", text)
    text = re.sub(r"^https?://(?:dx\.)?doi\.org/", "", text)
    text = re.sub(r"^doi\.org/", "", text)
    text = text.strip().strip("<>[]{}\"'").rstrip(".,;:)")
    text = re.sub(r"\s+", "", text)
    if not text:
        return ""
    if not re.match(r"^10\.\d{4,9}/\S+$", text):
        return ""
    return text


def normalize_number_id(value, prefix=""):
    """Normalize only syntactically valid numeric IDs; never strip arbitrary letters."""
    text = clean_scalar(value).lower().strip()
    if prefix == "pmc":
        text = re.sub(r"^https?://(?:www\.)?ncbi\.nlm\.nih\.gov/pmc/articles/", "", text)
        text = re.sub(r"^(?:pmcid|pmc)\s*:\s*", "", text).strip().strip("/")
        text = re.sub(r"^pmc", "", text)
        return "PMC" + text if re.fullmatch(r"\d+", text) else ""
    text = re.sub(r"^https?://(?:www\.)?pubmed\.ncbi\.nlm\.nih\.gov/", "", text)
    text = re.sub(r"^pmid\s*:\s*", "", text).strip().strip("/")
    return text if re.fullmatch(r"\d+", text) else ""


def normalize_arxiv(value):
    text = clean_scalar(value).lower()
    text = re.sub(r"^arxiv\s*:\s*", "", text)
    text = re.sub(r"^https?://(?:www\.)?arxiv\.org/(?:abs|pdf)/", "", text)
    text = re.sub(r"\.pdf$", "", text).strip()
    return text if re.match(r"^(?:\d{4}\.\d{4,5}(?:v\d+)?|[a-z.-]+/\d{7}(?:v\d+)?)$", text) else ""


def normalize_year(value):
    if isinstance(value, (dict, list)):
        value = json.dumps(value, ensure_ascii=False)
    match = re.search(r"(?<!\d)(1[0-9]{3}|20[0-9]{2}|21[0-9]{2})(?!\d)", clean_scalar(value))
    return match.group(1) if match else ""


def author_name(value):
    if isinstance(value, dict):
        for key in ("name", "full_name", "display_name", "literal"):
            found = direct_value(value, {key})
            if found:
                return clean_scalar(found)
        family = clean_scalar(direct_value(value, {"family", "last_name", "surname"}))
        given = clean_scalar(direct_value(value, {"given", "first_name", "forename"}))
        return (family + " " + given).strip()
    return clean_scalar(value)


def first_author(value):
    if isinstance(value, list):
        return norm_text(author_name(value[0])) if value else ""
    if isinstance(value, dict):
        return norm_text(author_name(value))
    text = clean_scalar(value)
    if not text:
        return ""
    first = re.split(r"\s*(?:;|\||\band\b|&|,)\s*", text, maxsplit=1, flags=re.I)[0]
    return norm_text(first)


def looks_like_record(obj):
    if not isinstance(obj, dict):
        return False
    keys = {norm_key(k) for k in obj}
    identity = DOI_KEYS | PMID_KEYS | PMCID_KEYS | ARXIV_KEYS | TITLE_KEYS
    return bool(keys & identity) or "identifiers" in keys


def json_path_key(path, key):
    return path + "." + str(key) if path else "$." + str(key)


def sha256_file(path):
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for block in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def load_inputs(input_dir):
    sources = []
    documents = []
    uncertainty = []
    if not input_dir.exists():
        return sources, documents, ["输入目录不存在：%s" % input_dir]
    for path in sorted(input_dir.rglob("*"), key=lambda p: str(p.relative_to(input_dir))):
        if path.is_symlink():
            uncertainty.append("跳过符号链接输入：%s" % path)
            continue
        if not path.is_file():
            continue
        rel = path.relative_to(input_dir).as_posix()
        entry = {"path": rel, "sha256": sha256_file(path), "bytes": path.stat().st_size,
                 "format": path.suffix.lower().lstrip(".") or "unknown", "parse_status": "not_tabular"}
        suffix = path.suffix.lower()
        try:
            if suffix == ".json":
                with path.open("r", encoding="utf-8-sig") as handle:
                    data = json.load(handle)
                documents.append({"source": rel, "locator": "$", "data": data})
                entry["parse_status"] = "parsed"
            elif suffix == ".jsonl":
                count = 0
                with path.open("r", encoding="utf-8-sig") as handle:
                    for line_no, line in enumerate(handle, 1):
                        if not line.strip():
                            continue
                        try:
                            data = json.loads(line)
                            documents.append({"source": rel, "locator": "$[line=%d]" % line_no, "data": data})
                            count += 1
                        except (json.JSONDecodeError, UnicodeError) as exc:
                            uncertainty.append("JSONL 行解析失败 %s:%d：%s" % (rel, line_no, exc))
                entry["parse_status"] = "parsed"
                entry["records"] = count
            elif suffix == ".csv":
                count = 0
                with path.open("r", encoding="utf-8-sig", newline="") as handle:
                    reader = csv.DictReader(handle)
                    for row_no, row in enumerate(reader, 2):
                        row = {k: v for k, v in row.items() if k is not None}
                        row["__csv_row"] = row_no
                        documents.append({"source": rel, "locator": "$[row=%d]" % row_no, "data": row})
                        count += 1
                entry["parse_status"] = "parsed"
                entry["records"] = count
            elif suffix == ".pdf":
                uncertainty.append("未读取 PDF 全文：%s；仅使用其他可解析材料，未声称全文核阅。" % rel)
        except (OSError, UnicodeError, json.JSONDecodeError, csv.Error) as exc:
            entry["parse_status"] = "error"
            entry["error"] = str(exc)
            uncertainty.append("输入解析失败 %s：%s" % (rel, exc))
        sources.append(entry)
    return sources, documents, uncertainty


def provenance(source, locator, raw_id=""):
    item = {"source_file": source, "locator": locator}
    if raw_id:
        item["raw_record_id"] = str(raw_id)
    return item


def make_record(data, source, locator):
    doi = normalize_doi(direct_value(data, DOI_KEYS))
    pmid = normalize_number_id(direct_value(data, PMID_KEYS))
    pmcid = normalize_number_id(direct_value(data, PMCID_KEYS), "pmc")
    arxiv = normalize_arxiv(direct_value(data, ARXIV_KEYS))
    title = clean_scalar(direct_value(data, TITLE_KEYS))
    authors = direct_value(data, AUTHOR_KEYS)
    year = normalize_year(direct_value(data, YEAR_KEYS))
    raw_id = clean_scalar(direct_value(data, {"reference_id", "work_id", "record_id", "id", "key"}))
    retracted = as_bool(direct_value(data, {"retracted", "is_retracted", "retraction_status"})) is True
    unavailable = as_bool(direct_value(data, {"fulltext_unavailable", "full_text_unavailable", "no_fulltext"})) is True
    available_value = as_bool(direct_value(data, {"fulltext_available", "full_text_available", "has_fulltext"}))
    if available_value is False:
        unavailable = True
    excluded = any(as_bool(direct_value(data, keys)) is True for keys in ({"excluded"}, {"exclude"}))
    excluded = excluded or any(as_bool(direct_value(data, keys)) is False for keys in ({"eligible"}, {"include"}, {"relevant"}, {"known_relevant"}))
    version = clean_scalar(direct_value(data, {"version", "publication_stage", "work_version", "record_version"}))
    return {
        "raw_id": raw_id, "doi": doi, "pmid": pmid, "pmcid": pmcid, "arxiv": arxiv,
        "title": title, "title_norm": norm_text(title), "first_author_norm": first_author(authors),
        "authors_display": authors if isinstance(authors, (str, list)) else clean_scalar(authors),
        "year": year, "version": version, "retracted": retracted,
        "fulltext_unavailable": unavailable, "excluded": excluded,
        "exclusion_reason": clean_scalar(direct_value(data, {"exclusion_reason", "exclude_reason"})),
        "inclusion_reason": clean_scalar(direct_value(data, {"inclusion_reason", "known_relevance_reason", "rationale"})),
        "provenance": provenance(source, locator, raw_id),
    }


def collect_reference_records(obj, source, path, output):
    if isinstance(obj, list):
        for index, value in enumerate(obj):
            collect_reference_records(value, source, "%s[%d]" % (path, index), output)
    elif isinstance(obj, dict):
        if looks_like_record(obj):
            output.append(make_record(obj, source, path))
        else:
            for key, value in obj.items():
                collect_reference_records(value, source, json_path_key(path, key), output)


def scan_references(data, source, locator):
    output = []
    if isinstance(data, dict) and norm_key(data.get("context", data.get("record_role", ""))) in REFERENCE_KEYS:
        if looks_like_record(data):
            return [make_record(data, source, locator)]
    if isinstance(data, dict) and as_bool(data.get("known_relevant")) is True and looks_like_record(data):
        return [make_record(data, source, locator)]

    def walk(obj, path):
        if isinstance(obj, dict):
            for key, value in obj.items():
                nk = norm_key(key)
                child = json_path_key(path, key)
                if nk in REFERENCE_KEYS:
                    collect_reference_records(value, source, child, output)
                elif nk != "output_contract":
                    walk(value, child)
        elif isinstance(obj, list):
            for index, value in enumerate(obj):
                walk(value, "%s[%d]" % (path, index))
    walk(data, locator)
    return output


def phase_value(value, default="baseline"):
    text = clean_scalar(value).lower()
    if any(word in text for word in ("supplement", "repair", "local", "import", "followup", "after", "补检")):
        return "supplemental"
    if any(word in text for word in ("baseline", "initial", "before", "原始")):
        return "baseline"
    return default


def query_meta_from_dict(data, inherited, source, path):
    meta = dict(inherited) if inherited is not None else {}
    anchors = QUERY_ID_KEYS | QUERY_TEXT_KEYS | PHASE_KEYS | ITERATION_KEYS
    present = {norm_key(k) for k in data}
    active = inherited is not None or bool(present & anchors)
    if not active:
        return None
    if "_fallback_path" not in meta:
        meta["_fallback_path"] = "%s:%s" % (source, path)
    for target, aliases in (("query_id", QUERY_ID_KEYS), ("query_text", QUERY_TEXT_KEYS),
                            ("phase_raw", PHASE_KEYS), ("iteration", ITERATION_KEYS),
                            ("source", SOURCE_KEYS), ("searched_fields", FIELDS_KEYS),
                            ("time_window", WINDOW_KEYS)):
        value = direct_value(data, aliases)
        if value not in (None, "", [], {}):
            meta[target] = value
    return meta


def canonical_query(meta, source, path):
    fallback = meta.get("_fallback_path", "%s:%s" % (source, path))
    query_id = clean_scalar(meta.get("query_id")) or "query:" + fallback
    phase = phase_value(meta.get("phase_raw"), meta.get("_default_phase", "baseline"))
    iteration = clean_scalar(meta.get("iteration"))
    fields = meta.get("searched_fields", "")
    window = meta.get("time_window", "")
    return {
        "query_id": query_id, "phase": phase, "iteration": iteration,
        "query_text": clean_scalar(meta.get("query_text")),
        "source": clean_scalar(meta.get("source")),
        "searched_fields": fields if isinstance(fields, (str, list, dict)) else clean_scalar(fields),
        "time_window": window if isinstance(window, (str, list, dict)) else clean_scalar(window),
        "definition_locator": fallback,
    }


def scan_queries(data, source, locator):
    hits = []
    queries = {}
    if isinstance(data, dict) and "__csv_row" in data:
        keys = {norm_key(k) for k in data}
        if keys & (QUERY_ID_KEYS | QUERY_TEXT_KEYS | PHASE_KEYS | ITERATION_KEYS) and looks_like_record(data):
            meta = query_meta_from_dict(data, {}, source, locator)
            query = canonical_query(meta, source, locator)
            queries[query["query_id"]] = query
            record = make_record(data, source, locator)
            record["query"] = query
            record["uid"] = source + ":" + locator
            hits.append(record)
        return hits, list(queries.values())

    def add_query(meta, path):
        query = canonical_query(meta, source, path)
        key = query["query_id"]
        if key not in queries:
            queries[key] = query
        else:
            for field, value in query.items():
                if queries[key].get(field) in (None, "", [], {}) and value not in (None, "", [], {}):
                    queries[key][field] = value
        return query

    def emit_hits(obj, path, meta):
        if isinstance(obj, list):
            for index, value in enumerate(obj):
                emit_hits(value, "%s[%d]" % (path, index), meta)
        elif isinstance(obj, dict):
            if looks_like_record(obj):
                query = add_query(meta, path)
                record = make_record(obj, source, path)
                record["query"] = query
                record["uid"] = source + ":" + path
                hits.append(record)
            else:
                for key, value in obj.items():
                    emit_hits(value, json_path_key(path, key), meta)

    def walk(obj, path, inherited=None):
        if isinstance(obj, list):
            for index, value in enumerate(obj):
                walk(value, "%s[%d]" % (path, index), inherited)
            return
        if not isinstance(obj, dict):
            return
        meta = query_meta_from_dict(obj, inherited, source, path)
        if meta is not None and ({norm_key(k) for k in obj} & (QUERY_ID_KEYS | QUERY_TEXT_KEYS | PHASE_KEYS | ITERATION_KEYS)):
            add_query(meta, path)
        for key, value in obj.items():
            nk = norm_key(key)
            child = json_path_key(path, key)
            if nk in QUERY_CONTAINER_KEYS:
                child_meta = dict(meta) if meta is not None else {}
                if nk in {"local_imports", "local_import_states", "supplemental_iterations", "supplemental_queries"}:
                    child_meta["_default_phase"] = "supplemental"
                walk(value, child, child_meta)
            elif nk in HIT_KEYS and meta is not None:
                emit_hits(value, child, meta)
            elif nk not in {"output_contract"}:
                walk(value, child, meta)
    walk(data, locator)
    return hits, list(queries.values())


def strong_ids(record):
    return {key: record[key] for key in ("doi", "pmid", "pmcid", "arxiv") if record.get(key)}


def shared_ids(a, b):
    ids_a, ids_b = strong_ids(a), strong_ids(b)
    return {key: ids_a[key] for key in ids_a.keys() & ids_b.keys() if ids_a[key] == ids_b[key]}


def contradictory_ids(a, b):
    ids_a, ids_b = strong_ids(a), strong_ids(b)
    return sorted(key for key in ids_a.keys() & ids_b.keys() if ids_a[key] != ids_b[key])


def identity_conflict(a, b):
    reasons = []
    if a["title_norm"] and b["title_norm"] and a["title_norm"] != b["title_norm"]:
        reasons.append("same_identifier_but_title_conflict")
    contradictions = contradictory_ids(a, b)
    if contradictions:
        reasons.append("identifier_conflict:" + ",".join(contradictions))
    if a["version"] and b["version"] and norm_text(a["version"]) != norm_text(b["version"]):
        reasons.append("version_conflict_no_automatic_preprint_vor_merge")
    return reasons


def metadata_equivalent(a, b):
    return bool(a["title_norm"] and a["first_author_norm"] and a["year"] and
                a["title_norm"] == b["title_norm"] and
                a["first_author_norm"] == b["first_author_norm"] and a["year"] == b["year"])


def build_identity_groups(records):
    groups = []
    decisions = []

    def new_group(record):
        group = {"records": [record], "conflicts": [], "decision_indices": []}
        groups.append(group)
        return group

    for record in records:
        exact = [g for g in groups if any(shared_ids(record, old) for old in g["records"])]
        conflicted = []
        compatible = []
        for group in exact:
            reasons = []
            for old in group["records"]:
                if shared_ids(record, old):
                    reasons.extend(identity_conflict(record, old))
            if reasons:
                conflicted.append((group, sorted(set(reasons))))
            else:
                compatible.append(group)
        if conflicted:
            group = new_group(record)
            for other, reasons in conflicted:
                detail = {"type": "identity_conflict", "reasons": reasons,
                          "new_record": record["provenance"],
                          "against_records": [r["provenance"] for r in other["records"]],
                          "action": "kept_separate_and_marked_unresolved"}
                decisions.append(detail)
                group["conflicts"].extend(reasons)
                other["conflicts"].extend(reasons)
            continue
        if compatible:
            target = compatible[0]
            target["records"].append(record)
            for extra in compatible[1:]:
                target["records"].extend(extra["records"])
                target["conflicts"].extend(extra["conflicts"])
                groups.remove(extra)
            decisions.append({"type": "duplicate_merge", "rule": "shared_strong_identifier",
                              "merged_record": record["provenance"],
                              "all_provenance": [r["provenance"] for r in target["records"]]})
            continue
        same_title_conflict = []
        for other in groups:
            for old in other["records"]:
                same_title = record["title_norm"] and record["title_norm"] == old["title_norm"]
                reasons = []
                if same_title and contradictory_ids(record, old):
                    reasons.append("same_title_but_identifier_conflict:" + ",".join(contradictory_ids(record, old)))
                if same_title and record["version"] and old["version"] and norm_text(record["version"]) != norm_text(old["version"]):
                    reasons.append("version_conflict_no_automatic_preprint_vor_merge")
                if reasons:
                    same_title_conflict.append((other, reasons))
        if same_title_conflict:
            group = new_group(record)
            for other, reasons in same_title_conflict:
                decisions.append({"type": "identity_conflict", "reasons": sorted(set(reasons)),
                                  "new_record": record["provenance"],
                                  "against_records": [r["provenance"] for r in other["records"]],
                                  "action": "kept_separate_and_marked_unresolved"})
                group["conflicts"].extend(reasons)
                other["conflicts"].extend(reasons)
            continue
        equivalents = [g for g in groups if any(metadata_equivalent(record, old) and not identity_conflict(record, old)
                                                for old in g["records"])]
        if equivalents:
            target = equivalents[0]
            target["records"].append(record)
            for extra in equivalents[1:]:
                target["records"].extend(extra["records"])
                groups.remove(extra)
            decisions.append({"type": "duplicate_merge", "rule": "exact_title_first_author_year",
                              "merged_record": record["provenance"],
                              "all_provenance": [r["provenance"] for r in target["records"]]})
        else:
            new_group(record)

    ledger = []
    for index, group in enumerate(groups, 1):
        records_in_group = group["records"]
        first = records_in_group[0]
        unresolved_reasons = sorted(set(group["conflicts"]))
        if not first["title_norm"] and not strong_ids(first):
            unresolved_reasons.append("insufficient_identity_metadata")
        all_excluded = all(r["excluded"] for r in records_in_group)
        mixed_exclusion = any(r["excluded"] for r in records_in_group) and not all_excluded
        exclusion_reason = next((r["exclusion_reason"] for r in records_in_group if r["exclusion_reason"]), "")
        if all_excluded and not exclusion_reason:
            exclusion_reason = "explicit_case_or_record_exclusion"
        entry = {
            "reference_id": "REF-%04d" % index,
            "identity_status": "unresolved" if unresolved_reasons else "resolved",
            "unresolved_reasons": unresolved_reasons,
            "eligible": not all_excluded,
            "exclusion_reason": exclusion_reason,
            "eligibility_conflict": mixed_exclusion,
            "doi": next((r["doi"] for r in records_in_group if r["doi"]), ""),
            "pmid": next((r["pmid"] for r in records_in_group if r["pmid"]), ""),
            "pmcid": next((r["pmcid"] for r in records_in_group if r["pmcid"]), ""),
            "arxiv": next((r["arxiv"] for r in records_in_group if r["arxiv"]), ""),
            "title": next((r["title"] for r in records_in_group if r["title"]), ""),
            "title_norm": first["title_norm"],
            "first_author_norm": next((r["first_author_norm"] for r in records_in_group if r["first_author_norm"]), ""),
            "authors_display": next((r["authors_display"] for r in records_in_group if r["authors_display"]), ""),
            "year": next((r["year"] for r in records_in_group if r["year"]), ""),
            "version": next((r["version"] for r in records_in_group if r["version"]), ""),
            "inclusion_reason": next((r["inclusion_reason"] for r in records_in_group if r["inclusion_reason"]), "explicit known-relevant reference context"),
            "usability_flags": {
                "retracted": any(r["retracted"] for r in records_in_group),
                "fulltext_unavailable": any(r["fulltext_unavailable"] for r in records_in_group),
                "note": "Usability flags do not change eligibility without an explicit exclusion rule."
            },
            "provenance": [r["provenance"] for r in records_in_group],
            "raw_record_count": len(records_in_group),
        }
        ledger.append(entry)
        if mixed_exclusion:
            decisions.append({"type": "eligibility_conflict", "reference_id": entry["reference_id"],
                              "action": "retained_in_denominator_pending_case_review",
                              "provenance": entry["provenance"]})
        if unresolved_reasons:
            decisions.append({"type": "unresolved_identity", "reference_id": entry["reference_id"],
                              "reasons": unresolved_reasons, "provenance": entry["provenance"],
                              "counting_rule": "retained_if_eligible; strict_hits_forced_to_zero"})
    return ledger, decisions


def id_priority(key):
    return {"doi": 4, "pmid": 3, "pmcid": 2, "arxiv": 1}.get(key, 0)


def match_record(reference, hit):
    shared = shared_ids(reference, hit)
    contradictions = contradictory_ids(reference, hit)
    unresolved = reference["identity_status"] == "unresolved"
    if shared:
        key = sorted(shared, key=id_priority, reverse=True)[0]
        if unresolved or contradictions:
            return {"strength": "candidate", "rule": "exact_identifier_identity_unresolved",
                    "score": 1.0, "evidence": "Shared %s=%s but identity is unresolved/conflicting." % (key, shared[key])}
        return {"strength": "strict", "rule": key + "_exact", "score": 1.0,
                "evidence": "Normalized %s exact match: %s" % (key, shared[key])}
    same_title = reference["title_norm"] and reference["title_norm"] == hit["title_norm"]
    same_author = reference["first_author_norm"] and reference["first_author_norm"] == hit["first_author_norm"]
    same_year = reference["year"] and reference["year"] == hit["year"]
    if same_title and contradictions:
        return {"strength": "candidate", "rule": "same_title_identifier_conflict", "score": 1.0,
                "evidence": "Same normalized title but conflicting identifiers: " + ",".join(contradictions)}
    if same_title and same_author and same_year and not unresolved:
        return {"strength": "strict", "rule": "title_first_author_year_exact", "score": 1.0,
                "evidence": "Exact normalized title + first author + publication year; no shared identifier required."}
    ratio = 0.0
    if reference["title_norm"] and hit["title_norm"]:
        ratio = difflib.SequenceMatcher(None, reference["title_norm"], hit["title_norm"]).ratio()
    if ratio >= 0.88 and (same_author or same_year):
        return {"strength": "candidate", "rule": "near_title_candidate_not_strict", "score": ratio,
                "evidence": "Title similarity %.6f with author/year support; automatic strict hit forbidden." % ratio}
    if same_title and (same_author or same_year or not hit["first_author_norm"] or not hit["year"]):
        return {"strength": "candidate", "rule": "exact_title_incomplete_metadata", "score": 1.0,
                "evidence": "Exact title but strict triad evidence is incomplete or reference identity unresolved."}
    return None


def ratio(numerator, denominator):
    return numerator / denominator if denominator else None


def metric_block(numerator, denominator):
    return {"numerator": numerator, "denominator": denominator, "coverage": ratio(numerator, denominator)}


def residual_recommendation(reference):
    if reference["identity_status"] == "unresolved":
        return "先人工解决身份冲突；不得以未决身份提高严格覆盖率。"
    if reference["doi"]:
        return "仅通过平台提供的本地接口按规范 DOI 精确补检：doi:\"%s\"；保存原始响应后重跑。" % reference["doi"]
    if reference["title"]:
        return "仅通过平台提供的本地接口按精确标题补检，并核对第一作者和年份：title:\"%s\"。" % reference["title"].replace('"', "'")
    return "身份元数据不足；先向原始参考来源补证，不生成猜测标识符。"


def apply_case_exclusions(ledger, case):
    rules = {}
    if isinstance(case, dict):
        for key in ("reference_policy", "exclusion_rules"):
            if isinstance(case.get(key), dict):
                rules.update({norm_key(k): v for k, v in case[key].items()})
    exclude_retracted = as_bool(rules.get("exclude_retracted")) is True
    exclude_unavailable = as_bool(rules.get("exclude_fulltext_unavailable")) is True
    decisions = []
    if not (exclude_retracted or exclude_unavailable):
        return decisions
    for reference in ledger:
        if not reference["eligible"]:
            continue
        reasons = []
        if exclude_retracted and reference["usability_flags"]["retracted"]:
            reasons.append("case_explicit_exclude_retracted")
        if exclude_unavailable and reference["usability_flags"]["fulltext_unavailable"]:
            reasons.append("case_explicit_exclude_fulltext_unavailable")
        if reasons:
            reference["eligible"] = False
            reference["exclusion_reason"] = ";".join(reasons)
            decisions.append({"type": "case_explicit_exclusion", "reference_id": reference["reference_id"],
                              "reasons": reasons, "provenance": reference["provenance"]})
    return decisions


def contract_fields(contract):
    fields = []
    errors = []

    def add(value):
        if isinstance(value, str) and value.strip():
            name = value.strip()
            if name not in fields:
                fields.append(name)
        elif isinstance(value, dict):
            name = value.get("name", value.get("field", value.get("key")))
            if isinstance(name, str) and name.strip() and name.strip() not in fields:
                fields.append(name.strip())

    if contract is None:
        return fields, errors
    if isinstance(contract, list):
        for item in contract:
            if isinstance(item, dict) and not any(k in item for k in ("name", "field", "key")):
                errors.append("output_contract list 中存在无法识别的字段描述，已保留审计限制。")
            add(item)
        return fields, errors
    if not isinstance(contract, dict):
        return fields, ["output_contract 不是 list/dict；未编造字段。"]
    wrapper_keys = {"required_fields", "required", "fields", "properties", "list", "items"}
    if not (set(contract) & wrapper_keys):
        for key in contract:
            add(key)
        return fields, errors
    for key in ("required_fields", "required", "list", "items"):
        value = contract.get(key)
        if isinstance(value, list):
            for item in value:
                add(item)
        elif isinstance(value, dict):
            for name in value:
                add(name)
        elif isinstance(value, str):
            add(value)
    for key in ("fields", "properties"):
        value = contract.get(key)
        if isinstance(value, dict):
            for name in value:
                add(name)
        elif isinstance(value, list):
            for item in value:
                add(item)
        elif isinstance(value, str):
            add(value)
    return fields, errors


def map_contract_field(name, canonical):
    key = norm_key(name)
    direct = {
        "case_id": "case_id", "status": "status", "sources": "sources", "source": "sources",
        "uncertainty": "uncertainty", "uncertainties": "uncertainty", "change_log": "change_log",
        "coverage": "coverage", "coverage_metrics": "coverage", "strict_coverage": "coverage",
        "missed_references": "missed_references", "residual_references": "missed_references",
        "residual_gaps": "missed_references", "unmatched_references": "missed_references",
        "unresolved_identities": "unresolved_identities", "identity_decisions": "identity_decisions",
        "repair_register": "repair_register", "repairs": "repairs", "hit_matrix": "hit_matrix",
        "reference_ledger": "reference_ledger", "denominator_manifest": "denominator_manifest",
        "coverage_report": "coverage_report", "queries": "queries", "candidates": "candidates",
        "notice": "notice",
    }
    if key in direct:
        return True, canonical.get(direct[key])
    if key in {"coverage_before", "baseline_coverage", "initial_coverage", "strict_coverage_before"}:
        return True, canonical["coverage"]["before"]["strict"]["coverage"]
    if key in {"coverage_after", "final_coverage", "strict_coverage_after"}:
        return True, canonical["coverage"]["after"]["strict"]["coverage"]
    if key in {"verified_hits", "verified_hits_after", "strict_hits"}:
        return True, canonical["coverage"]["after"]["strict"]["numerator"]
    if key in {"verified_hits_before", "baseline_verified_hits"}:
        return True, canonical["coverage"]["before"]["strict"]["numerator"]
    if key in {"denominator", "eligible_unique_works", "eligible_reference_count"}:
        return True, canonical["coverage"]["denominator"]
    if key in {"residual_count", "missed_count"}:
        return True, canonical["coverage"]["after"]["residual_count"]
    if key in {"repair_count", "delta_count"}:
        return True, canonical["coverage"]["delta_verified_hits"]
    return False, None


def json_dump(path, data):
    with path.open("w", encoding="utf-8", newline="\n") as handle:
        json.dump(data, handle, ensure_ascii=False, indent=2, sort_keys=True)
        handle.write("\n")


def write_jsonl(path, rows):
    with path.open("w", encoding="utf-8", newline="\n") as handle:
        for row in rows:
            handle.write(json.dumps(row, ensure_ascii=False, sort_keys=True) + "\n")


def csv_text(value):
    if isinstance(value, (dict, list)):
        return json.dumps(value, ensure_ascii=False, sort_keys=True)
    return value


def write_matrix(path, rows, fieldnames):
    with path.open("w", encoding="utf-8-sig", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=fieldnames, extrasaction="ignore")
        writer.writeheader()
        for row in rows:
            writer.writerow({key: csv_text(row.get(key, "")) for key in fieldnames})


def render_report(result, ledger, queries, matrix_rows, repair, identity):
    coverage = result["coverage"]
    notice = result.get("notice")
    lines = []
    if notice:
        lines.extend(["# %s" % notice, "", "> 本报告仅演示可复跑计算，不代表任何正式案例、真实数据库覆盖或全文核阅。", ""])
    lines.extend(["# Reference-set integrity / 检索覆盖率与遗漏审计", "",
                  "- case_id: `%s`" % result["case_id"], "- status: **%s**" % result["status"],
                  "- identity rules: `%s`" % RULE_VERSION,
                  "- 严格口径：verified unique works / frozen eligible unique works；未决身份留在分母但严格命中固定为 0。",
                  "- raw_naive 仅是对照：原始候选观察数（含重复与近似候选）/ 同一冻结分母，可能大于 1，不能作为正式覆盖率。", ""])
    before, after = coverage["before"], coverage["after"]
    lines.extend(["## 可复算结果", "", "| 指标 | 分子 | 分母 | 覆盖率 |", "|---|---:|---:|---:|",
                  "| strict before | %d | %d | %s |" % (before["strict"]["numerator"], coverage["denominator"], fmt(before["strict"]["coverage"])),
                  "| strict after | %d | %d | %s |" % (after["strict"]["numerator"], coverage["denominator"], fmt(after["strict"]["coverage"])),
                  "| raw_naive before（非正式） | %d | %d | %s |" % (before["raw_naive"]["numerator"], coverage["denominator"], fmt(before["raw_naive"]["coverage"])),
                  "| raw_naive after（非正式） | %d | %d | %s |" % (after["raw_naive"]["numerator"], coverage["denominator"], fmt(after["raw_naive"]["coverage"])), "",
                  "补检净增严格命中：**%d**；补检后残余：**%d**。补检增量仅来自此前未覆盖且本轮有严格匹配的参考。" % (coverage["delta_verified_hits"], after["residual_count"]), ""])
    lines.extend(["## 查询与逐条证据", "", "查询定义及响应定位保存在 `result.json` 与 `hit_matrix.csv`。空结果只表示本地材料无命中，不证明来源库未收录。", "",
                  "| query_id | phase | iteration | source | query |", "|---|---|---|---|---|"])
    for query in queries:
        lines.append("| %s | %s | %s | %s | %s |" % tuple(md(query.get(k, "")) for k in ("query_id", "phase", "iteration", "source", "query_text")))
    lines.extend(["", "## 冻结参考逐条状态", "", "| reference | DOI/PMID | identity | usable flags | before | after | 结论 |", "|---|---|---|---|---:|---:|---|"])
    before_ids = set(repair["before"]["verified_reference_ids"])
    after_ids = set(repair["after"]["verified_reference_ids"])
    for ref in ledger:
        if not ref["eligible"]:
            conclusion = "显式排除：" + ref["exclusion_reason"]
        elif ref["reference_id"] not in after_ids:
            conclusion = "残余漏检/未决：" + residual_recommendation(ref)
        else:
            conclusion = "verified"
        flags = []
        if ref["usability_flags"]["retracted"]:
            flags.append("retracted")
        if ref["usability_flags"]["fulltext_unavailable"]:
            flags.append("fulltext_unavailable")
        lines.append("| %s %s | %s | %s | %s | %s | %s | %s |" % (
            ref["reference_id"], md(ref["title"]), md(ref["doi"] or ref["pmid"] or ref["pmcid"] or ref["arxiv"]),
            ref["identity_status"], md(",".join(flags) or "none"),
            "1" if ref["reference_id"] in before_ids else "0", "1" if ref["reference_id"] in after_ids else "0", md(conclusion)))
    lines.extend(["", "## 补检登记", ""])
    if repair["repairs"]:
        for item in repair["repairs"]:
            lines.append("- `%s`：`%s` / `%s`；delta=1；证据：%s" % (item["reference_id"], item["query_id"], item["match_rule"], md(item["evidence"])))
    else:
        lines.append("- 无经验证的新覆盖增量。未把重复确认、近似候选或换词空转计为 delta。")
    lines.extend(["", "## 身份与可用性", "",
                  "identity_decisions.json 记录 %d 条决策；重复合并保留全部 provenance。撤稿和全文不可用仅作 usability 标志，除非案例显式排除，否则不离开分母。" % len(identity["decisions"]), ""])
    if result["missed_references"]:
        lines.append("逐条残余与定向本地补检建议见 `repair_register.json.residual`；不得据此声称已联网检索。")
    if result["uncertainty"]:
        lines.extend(["", "## 不确定性 / 限制", ""] + ["- " + item for item in result["uncertainty"]])
    lines.extend(["", "## 复核入口", "",
                  "1. 用 denominator_manifest.json 中输入 SHA-256、原始 provenance 和计数重冻结分母。",
                  "2. 在 hit_matrix.csv 按 reference_id/query_id 复核 match_rule；近似候选必须不是 strict。",
                  "3. 检查 strict after = strict before + delta_verified_hits，并逐条核对 repair_register。",
                  "4. 重跑脚本并比较七个输出；除路径随调用目录变化外，计数与判定应一致。", ""])
    return "\n".join(lines)


def fmt(value):
    return "null" if value is None else ("%.6f" % value)


def md(value):
    return clean_scalar(value).replace("|", "\\|").replace("\n", " ") if not isinstance(value, (dict, list)) else json.dumps(value, ensure_ascii=False).replace("|", "\\|")


def parse_args():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input", default="/input", help="Input directory containing actual case and local materials")
    parser.add_argument("--work", default="/app/work", help="Work directory for source manifest and local supplements")
    parser.add_argument("--output", default="/app/output", help="Final result directory")
    return parser.parse_args()


def main():
    args = parse_args()
    input_dir, work_dir, output_dir = Path(args.input), Path(args.work), Path(args.output)
    try:
        work_dir.mkdir(parents=True, exist_ok=True)
        output_dir.mkdir(parents=True, exist_ok=True)
    except OSError as exc:
        print("FATAL: cannot create work/output directories: %s" % exc, file=sys.stderr)
        return 3

    uncertainty = []
    change_log = ["启动：只扫描本地输入；未联网、未读取 PDF 全文、未生成远程覆盖结论。"]
    case = {}
    case_id = "unknown_case"
    sources = []
    notice = ""
    requested_fields = []
    ledger = []
    identity = {"rule_version": RULE_VERSION, "decisions": []}
    queries = []
    repair = {"before": {"verified_reference_ids": []}, "after": {"verified_reference_ids": []},
              "repairs": [], "residual": []}
    matrix_rows = []
    candidates = []
    status = "partial"
    coverage = {"denominator": 0, "delta_verified_hits": 0,
                "before": {"strict": metric_block(0, 0), "raw_naive": metric_block(0, 0), "residual_count": 0},
                "after": {"strict": metric_block(0, 0), "raw_naive": metric_block(0, 0), "residual_count": 0}}

    def build_result():
        result = {
            "case_id": case_id, "status": status, "notice": notice,
            "coverage": coverage, "missed_references": repair.get("residual", []),
            "unresolved_identities": [{"reference_id": r["reference_id"], "reasons": r["unresolved_reasons"],
                                       "provenance": r["provenance"]} for r in ledger if r["eligible"] and r["identity_status"] == "unresolved"],
            "sources": sources, "uncertainty": list(dict.fromkeys(uncertainty)), "change_log": change_log,
            "queries": queries, "candidates": candidates,
            "identity_decisions": identity, "repair_register": repair,
            "artifacts": {name: str(output_dir / filename) for name, filename in (
                ("coverage_report", "coverage_report.md"), ("reference_ledger", "reference_ledger.jsonl"),
                ("denominator_manifest", "denominator_manifest.json"), ("identity_decisions", "identity_decisions.json"),
                ("hit_matrix", "hit_matrix.csv"), ("repair_register", "repair_register.json"))},
            "contract_fields_emitted": requested_fields,
        }
        canonical = dict(result)
        canonical.update({"reference_ledger": str(output_dir / "reference_ledger.jsonl"),
                          "denominator_manifest": str(output_dir / "denominator_manifest.json"),
                          "identity_decisions": identity, "hit_matrix": str(output_dir / "hit_matrix.csv"),
                          "repair_register": repair, "coverage_report": str(output_dir / "coverage_report.md"),
                          "repairs": repair.get("repairs", [])})
        unknown = []
        for field in requested_fields:
            recognized, value = map_contract_field(field, canonical)
            if field not in result:
                result[field] = value if recognized else None
            if not recognized:
                unknown.append(field)
        if unknown:
            result["status"] = "partial"
            result["unknown_output_contract_fields"] = unknown
            result["uncertainty"] = list(dict.fromkeys(result["uncertainty"] + [
                "output_contract 字段无法可靠映射，已保留为 null：" + ", ".join(unknown)]))
        return result

    def save_state(early=False):
        result = build_result()
        json_dump(output_dir / "result.json", result)
        for reference in ledger:
            if notice:
                reference["notice"] = notice
        write_jsonl(output_dir / "reference_ledger.jsonl", ledger)
        json_dump(output_dir / "identity_decisions.json", identity)
        json_dump(output_dir / "repair_register.json", repair)
        counts = {"raw_records": sum(r["raw_record_count"] for r in ledger), "unique_works": len(ledger),
                  "excluded_unique_works": sum(not r["eligible"] for r in ledger),
                  "eligible_unique_works": sum(r["eligible"] for r in ledger)}
        counts["countable"] = counts["eligible_unique_works"]
        counts["unresolved"] = sum(r["eligible"] and r["identity_status"] == "unresolved" for r in ledger)
        manifest = {"case_id": case_id, "notice": notice, "schema_version": SCHEMA_VERSION,
                    "identity_rule_version": RULE_VERSION, "generator": GENERATOR,
                    "denominator_rule": "Only explicit known-relevant contexts; query hits/candidates never create references. Eligible unresolved identities remain in denominator.",
                    "strict_hit_rule": "Normalized strong-ID exact OR exact normalized title+first-author+year; resolved identities only.",
                    "input_sources": sources, "counts": counts, "frozen_ledger": "reference_ledger.jsonl",
                    "ledger_sha256": sha256_file(output_dir / "reference_ledger.jsonl"),
                    "early_partial": early}
        json_dump(output_dir / "denominator_manifest.json", manifest)
        fields = ["notice", "reference_id", "query_id", "phase", "iteration", "query_text", "query_source",
                  "searched_fields", "time_window", "verified_hit", "match_strength", "match_rule", "hit_count",
                  "hit_locations", "evidence", "identity_status"]
        write_matrix(output_dir / "hit_matrix.csv", matrix_rows, fields)
        report = render_report(result, ledger, queries, matrix_rows, repair, identity)
        (output_dir / "coverage_report.md").write_text(report, encoding="utf-8")
        return result

    try:
        sources, documents, load_uncertainty = load_inputs(input_dir)
        uncertainty.extend(load_uncertainty)
        case_doc = next((d for d in documents if d["source"] == "case.json" and isinstance(d["data"], dict)), None)
        if case_doc:
            case = case_doc["data"]
            case_id = clean_scalar(case.get("case_id")) or clean_scalar(case.get("id")) or "unknown_case"
            notice = clean_scalar(case.get("notice"))
        json_dump(work_dir / "source_manifest.json", {"generator": GENERATOR, "input_root": str(input_dir),
                                                       "sources": sources, "uncertainty": load_uncertainty,
                                                       "notice": notice, "network_access": "not_used"})
        if case_doc:
            if "output_contract" in case:
                requested_fields, contract_errors = contract_fields(case.get("output_contract"))
                uncertainty.extend(contract_errors)
            change_log.append("读取实际 case.json；动态提取 output_contract 字段，不使用合同中的示例值填充结果。")
        else:
            uncertainty.append("未找到可解析的 /input/case.json；case_id 使用 unknown_case，未编造 output_contract。")
        early = build_result()
        early["status"] = "partial"
        early["uncertainty"] = list(dict.fromkeys(early["uncertainty"] + ["早期保存：身份冻结和覆盖计算尚未完成。"]))
        json_dump(output_dir / "result.json", early)
        (output_dir / "coverage_report.md").write_text((notice + "\n\n" if notice else "") +
            "# 早期 partial\n\n身份冻结和覆盖计算尚未完成；请查看 result.json 的 uncertainty。\n", encoding="utf-8")

        references = []
        hits = []
        query_map = {}
        for document in documents:
            references.extend(scan_references(document["data"], document["source"], document["locator"]))
            found_hits, found_queries = scan_queries(document["data"], document["source"], document["locator"])
            hits.extend(found_hits)
            for query in found_queries:
                if query["query_id"] not in query_map:
                    query_map[query["query_id"]] = query
                else:
                    for key, value in query.items():
                        if query_map[query["query_id"]].get(key) in (None, "", [], {}) and value not in (None, "", [], {}):
                            query_map[query["query_id"]][key] = value
        queries = sorted(query_map.values(), key=lambda q: (q["phase"], q["iteration"], q["query_id"], q["definition_locator"]))
        ledger, decisions = build_identity_groups(references)
        decisions.extend(apply_case_exclusions(ledger, case))
        identity = {"rule_version": RULE_VERSION, "notice": notice, "decisions": decisions}
        change_log.append("冻结分母：%d 条原始参考记录 -> %d 个唯一身份；查询候选未用于补充分母。" % (len(references), len(ledger)))
        change_log.append("身份治理：%d 条决策；冲突身份不静默合并，版本不自动合并。" % len(decisions))

        eligible = [r for r in ledger if r["eligible"]]
        denominator = len(eligible)
        cells = {(r["reference_id"], q["query_id"]): [] for r in eligible for q in queries}
        raw_before_uids, raw_after_uids = set(), set()
        conflict_hit_evidence = []
        for hit in hits:
            query_id = hit["query"]["query_id"]
            matches = []
            for ref in eligible:
                match = match_record(ref, hit)
                if match:
                    enriched = dict(match)
                    enriched["reference_id"] = ref["reference_id"]
                    matches.append(enriched)
                    if (ref["reference_id"], query_id) in cells:
                        cells[(ref["reference_id"], query_id)].append((hit, match))
                    if match["rule"] == "same_title_identifier_conflict":
                        conflict_hit_evidence.append({"reference_id": ref["reference_id"], "hit": hit["provenance"],
                                                      "evidence": match["evidence"]})
            if matches:
                raw_after_uids.add(hit["uid"])
                if hit["query"]["phase"] == "baseline":
                    raw_before_uids.add(hit["uid"])
        if conflict_hit_evidence:
            identity["decisions"].extend({"type": "query_reference_identity_conflict", **item} for item in conflict_hit_evidence)
            uncertainty.append("查询候选与参考记录存在同标题标识冲突；相关命中未判严格，状态保持 partial。")

        before_ids, after_ids = set(), set()
        for ref in eligible:
            for query in queries:
                observations = cells[(ref["reference_id"], query["query_id"])]
                strict = [x for x in observations if x[1]["strength"] == "strict"]
                candidates_only = [x for x in observations if x[1]["strength"] == "candidate"]
                chosen = sorted(strict or candidates_only, key=lambda x: (-x[1].get("score", 0), x[0]["uid"]))
                best = chosen[0][1] if chosen else None
                verified = bool(strict)
                if verified:
                    after_ids.add(ref["reference_id"])
                    if query["phase"] == "baseline":
                        before_ids.add(ref["reference_id"])
                evidence = [x[1]["evidence"] + " @ " + x[0]["provenance"]["source_file"] + ":" + x[0]["provenance"]["locator"] for x in chosen]
                matrix_rows.append({
                    "notice": notice, "reference_id": ref["reference_id"], "query_id": query["query_id"],
                    "phase": query["phase"], "iteration": query["iteration"], "query_text": query["query_text"],
                    "query_source": query["source"], "searched_fields": query["searched_fields"],
                    "time_window": query["time_window"], "verified_hit": str(verified).lower(),
                    "match_strength": best["strength"] if best else "none", "match_rule": best["rule"] if best else "no_local_match",
                    "hit_count": len(observations), "hit_locations": [x["provenance"] for x, _ in observations],
                    "evidence": evidence, "identity_status": ref["identity_status"]})
        candidates = [{"query_id": h["query"]["query_id"], "phase": h["query"]["phase"],
                       "doi": h["doi"], "pmid": h["pmid"], "pmcid": h["pmcid"], "title": h["title"],
                       "authors": h["authors_display"], "year": h["year"], "provenance": h["provenance"]} for h in hits]

        repairs = []
        non_delta = []
        for ref in eligible:
            if ref["reference_id"] in before_ids:
                continue
            supplemental_strict = []
            supplemental_other = []
            for query in queries:
                if query["phase"] != "supplemental":
                    continue
                observations = cells[(ref["reference_id"], query["query_id"])]
                for hit, match in observations:
                    item = {"reference_id": ref["reference_id"], "query_id": query["query_id"],
                            "match_rule": match["rule"], "evidence": match["evidence"],
                            "provenance": hit["provenance"]}
                    if match["strength"] == "strict":
                        supplemental_strict.append(item)
                    else:
                        supplemental_other.append(item)
            if supplemental_strict:
                primary = sorted(supplemental_strict, key=lambda x: (x["query_id"], x["provenance"]["locator"]))[0]
                primary.update({"before_verified": False, "after_verified": True, "delta": 1,
                                "confirming_hits": [x for x in supplemental_strict if x is not primary]})
                repairs.append(primary)
            non_delta.extend(dict(item, delta=0, reason="candidate_not_verified") for item in supplemental_other)
        residual = []
        for ref in eligible:
            if ref["reference_id"] in after_ids:
                continue
            related_cells = [row for row in matrix_rows if row["reference_id"] == ref["reference_id"] and row["hit_count"]]
            residual.append({"reference_id": ref["reference_id"], "title": ref["title"], "doi": ref["doi"],
                             "pmid": ref["pmid"], "identity_status": ref["identity_status"],
                             "reason": "identity_unresolved" if ref["identity_status"] == "unresolved" else
                                       ("approximate_or_conflicting_candidate_only" if related_cells else "no_verified_local_match"),
                             "observed_candidate_evidence": [{"query_id": row["query_id"], "match_rule": row["match_rule"],
                                                              "hit_locations": row["hit_locations"]} for row in related_cells],
                             "queries_checked": [{"query_id": q["query_id"], "phase": q["phase"], "source": q["source"],
                                                  "searched_fields": q["searched_fields"], "time_window": q["time_window"]} for q in queries],
                             "attribution_limit": "Local non-match is not evidence of source non-indexing or irrelevance.",
                             "provenance": ref["provenance"], "recommended_local_repair": residual_recommendation(ref)})
        repair = {"notice": notice, "delta_rule": "Only a resolved strict match for a reference absent from baseline verified IDs has delta=1.",
                  "before": {"strict_verified_hits": len(before_ids), "verified_reference_ids": sorted(before_ids)},
                  "after": {"strict_verified_hits": len(after_ids), "verified_reference_ids": sorted(after_ids)},
                  "delta_verified_hits": len(repairs), "repairs": repairs,
                  "non_delta_supplemental_evidence": non_delta, "residual": residual,
                  "supplemental_executed_from_local_materials": any(q["phase"] == "supplemental" for q in queries),
                  "live_remote_search_executed": False}
        coverage = {"denominator": denominator, "delta_verified_hits": len(repairs),
                    "before": {"strict": metric_block(len(before_ids), denominator),
                               "raw_naive": metric_block(len(raw_before_uids), denominator),
                               "strict_minus_raw_naive": ratio(len(before_ids) - len(raw_before_uids), denominator),
                               "residual_count": denominator - len(before_ids)},
                    "after": {"strict": metric_block(len(after_ids), denominator),
                              "raw_naive": metric_block(len(raw_after_uids), denominator),
                              "strict_minus_raw_naive": ratio(len(after_ids) - len(raw_after_uids), denominator),
                              "residual_count": denominator - len(after_ids)}}
        change_log.append("覆盖计算：before=%d/%d，after=%d/%d；raw_naive 仅作未去重/含近似候选对照。" %
                          (len(before_ids), denominator, len(after_ids), denominator))
        change_log.append("本地补检净增：%d；残余：%d。没有联网或虚构补检响应。" % (len(repairs), len(residual)))
        if not references:
            uncertainty.append("显式已知相关参考记录为空；无法建立分母，结果必须 partial。")
        if denominator == 0:
            uncertainty.append("eligible unique works 为 0；覆盖率保留 null 而不是 0 或 1。")
        if not queries:
            uncertainty.append("没有可识别查询/迭代/本地导入状态；不能计算查询命中，结果 partial。")
        unresolved_count = sum(r["identity_status"] == "unresolved" for r in eligible)
        if unresolved_count:
            uncertainty.append("%d 个 eligible 身份未决；保留在分母且不计严格命中。" % unresolved_count)
        if any(r["eligibility_conflict"] for r in ledger):
            uncertainty.append("重复来源间纳排标志不一致；暂留分母并需案例级人工裁决。")
        if not any(q["phase"] == "supplemental" for q in queries):
            uncertainty.append("材料中没有补充检索/本地导入轮；未执行补检，after=before。此限制本身不阻止 complete。")
        if any(r["usability_flags"]["retracted"] or r["usability_flags"]["fulltext_unavailable"] for r in eligible):
            uncertainty.append("撤稿/全文不可用仅按 usability 标志披露；未据此自动判不相关或删除分母。")
        if uncertainty and any("解析失败" in x or "行解析失败" in x for x in uncertainty):
            change_log.append("检测到输入解析异常；异常已披露且未被掩盖。")
        status = "complete"
        if (not references or denominator == 0 or not queries or unresolved_count or conflict_hit_evidence or
                any(r["eligibility_conflict"] for r in ledger) or
                any("解析失败" in x or "行解析失败" in x or "未找到可解析" in x or "无法识别" in x for x in uncertainty)):
            status = "partial"
        result = save_state()
        # Unknown contract fields are applied inside build_result and always force partial.
        if result["status"] == "partial":
            status = "partial"
            result = save_state()
        print(json.dumps({"case_id": case_id, "status": result["status"],
                          "strict_before": coverage["before"]["strict"]["coverage"],
                          "strict_after": coverage["after"]["strict"]["coverage"],
                          "residual": coverage["after"]["residual_count"]}, ensure_ascii=False))
        return 0 if result["status"] == "complete" else 2
    except Exception as exc:
        status = "partial"
        uncertainty.append("运行异常已保留为 partial：%s: %s" % (type(exc).__name__, exc))
        change_log.append("异常中断；未把失败步骤写成完成。已尽力保存当前冻结状态和部分产物。")
        try:
            save_state()
        except Exception as write_exc:
            print("FATAL: cannot write partial contract outputs: %s (after %s)" % (write_exc, exc), file=sys.stderr)
            return 3
        print(json.dumps({"case_id": case_id, "status": "partial", "error": str(exc)}, ensure_ascii=False))
        return 2


if __name__ == "__main__":
    sys.exit(main())
