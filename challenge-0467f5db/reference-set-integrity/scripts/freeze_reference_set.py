#!/usr/bin/env python3
"""Freeze an explicit known-relevant reference set and audit local query coverage.

Python 3 standard library only. No network access and no direct PDF extraction.
Exit codes: 0 complete, 2 partial, 3 fatal output/contract failure.
"""

import argparse
import csv
import difflib
import hashlib
import json
from pathlib import Path
import posixpath
import re
import sys
import unicodedata
from urllib.parse import unquote

RULE_VERSION = "reference-identity-v3.1"
SCHEMA_VERSION = "canonical-reference-audit-v3.1"
GENERATOR = "freeze_reference_set.py/3.1"
NOTICE = "合成示例，非正式案例结果"

REFERENCE_KEYS = {
    "reference_set", "known_references", "known_reference_set", "seed_references",
    "retained_references", "known_related_references", "known_relevant_references",
    "included_references", "reference_graph", "known_reference_graph",
    "eligible_references", "known_reference", "seed_reference", "retained_reference",
}
QUERY_CONTAINER_KEYS = {
    "queries", "query_runs", "iterations", "search_iterations", "local_imports",
    "local_import_states", "supplemental_iterations", "supplemental_queries",
    "baseline_iterations", "search_history", "supplemental_search",
}
HIT_KEYS = {
    "hits", "query_hits", "candidates", "candidate_papers", "results", "records",
    "items", "works", "imported_records", "result", "retrieved_records",
    "local_results", "search_results", "screening_results",
}
QUERY_ANCESTOR_KEYS = QUERY_CONTAINER_KEYS | HIT_KEYS | {
    "query", "response", "screening", "search_response", "query_response",
}
DOI_KEYS = {"doi", "doi_url", "doiu", "article_doi"}
PMID_KEYS = {"pmid", "pubmed_id", "pubmed_identifier"}
PMCID_KEYS = {"pmcid", "pmc_id", "pubmed_central_id"}
ARXIV_KEYS = {"arxiv", "arxiv_id", "arxiv_identifier"}
TITLE_KEYS = {"title", "article_title", "work_title", "publication_title", "name"}
AUTHOR_KEYS = {"authors", "author", "author_list", "authorlist", "authorstring", "author_string", "creators", "first_author", "firstauthor"}
YEAR_KEYS = {"year", "publication_year", "pub_year", "pubyear", "published_year", "publication_date", "published", "date", "date_parts", "dateparts"}
ABSTRACT_KEYS = {"abstract", "abstract_text", "summary_text"}
RELEVANCE_KEYS = {"relevance_status", "relevance"}
SCREENING_DECISION_KEYS = {"screening_decision", "screening_status", "decision"}
SCREENING_RATIONALE_KEYS = {"screening_rationale", "relevance_rationale", "relevance_basis", "rationale"}
EVIDENCE_LOCATOR_KEYS = {"evidence_locator", "screening_evidence_locator", "review_evidence_locator"}
QUERY_ID_KEYS = {"query_id", "search_id", "run_id", "iteration_query_id"}
QUERY_TEXT_KEYS = {"query", "query_string", "search_query", "search_string", "term", "query_text"}
PHASE_KEYS = {"phase", "stage", "iteration_type", "search_phase"}
ITERATION_KEYS = {"iteration", "iteration_id", "round", "round_id"}
SOURCE_KEYS = {"source", "database", "provider", "source_database", "endpoint"}
FIELDS_KEYS = {"searched_fields", "search_fields", "fields", "field_scope"}
WINDOW_KEYS = {"time_window", "date_range", "publication_window", "date_window"}
RESPONSE_STATUS_KEYS = {"response_status", "http_status", "status_code", "status"}
ERROR_KEYS = {"error", "errors", "exception", "timeout", "timed_out"}
TARGET_KEYS = {"target_reference_ids", "reference_ids"}
ORIGINAL_PROVENANCE_KEYS = {"original_provenance", "source_provenance"}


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


def stable_run_uid(query_source, phase, iteration, query_id, definition_locator):
    """Join definitions with responses, while separating explicit execution phases.

    Distinct repeated executions must carry distinct iteration values. A generated
    fallback query_id already contains its definition locator when no ID exists.
    """
    raw = "\0".join((query_source, phase, iteration, query_id))
    if not iteration:
        raw += "\0" + "single-observed-run"
    if query_id.startswith("query:"):
        raw += "\0" + definition_locator
    return "RUN-" + hashlib.sha256(raw.encode("utf-8")).hexdigest()[:24]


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
                entry["parse_status"] = "requires_external_pdf_inspection"
                uncertainty.append("脚本未直接解析 PDF：%s；必须由 Agent 实际检查并生成带原文定位的 canonical sidecar，否则结果 partial。" % rel)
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


def original_provenance(data):
    value = direct_value(data, ORIGINAL_PROVENANCE_KEYS)
    return dict(value) if isinstance(value, dict) else {}


def original_prov_value(original, aliases):
    if not isinstance(original, dict):
        return None
    return direct_value(original, aliases)


def valid_original_provenance(original):
    if not isinstance(original, dict):
        return False
    source_file = clean_scalar(original_prov_value(original, {"source_file", "original_source_file"}))
    source_hash = clean_scalar(original_prov_value(original, {"sha256", "source_sha256", "source_file_sha256"}))
    locator = original_prov_value(original, {"locator", "json_locator", "page", "page_number", "pages"})
    excerpt = clean_scalar(original_prov_value(original, {"excerpt", "original_excerpt", "text_excerpt"}))
    return bool(source_file and re.fullmatch(r"[0-9a-fA-F]{64}", source_hash) and
                locator not in (None, "", [], {}) and excerpt)


def valid_sidecar_reference(data):
    role = norm_key(data.get("record_role", data.get("context", ""))) if isinstance(data, dict) else ""
    return bool(role in REFERENCE_KEYS and as_bool(data.get("known_relevant")) is True and
                valid_original_provenance(original_provenance(data)))


def valid_sidecar_query(data):
    if not isinstance(data, dict):
        return False
    role = norm_key(data.get("record_role", data.get("context", "")))
    return bool(role in {"query", "query_run", "search_query", "search_run"} and
                valid_original_provenance(original_provenance(data)))


def sidecar_source_pair(original):
    """Return the exact relative-path/hash evidence pair asserted by a sidecar."""
    source_file = clean_scalar(original_prov_value(original, {"source_file", "original_source_file"}))
    source_hash = clean_scalar(original_prov_value(original, {"sha256", "source_sha256", "source_file_sha256"})).lower()
    normalized = posixpath.normpath(source_file.replace("\\", "/")) if source_file else ""
    return normalized, source_hash


def sidecar_pair_matches(original, source_hashes):
    path, digest = sidecar_source_pair(original)
    return bool(path and digest and source_hashes.get(path) == digest)


def make_record(data, source, locator, canonical_sidecar_valid=False):
    doi = normalize_doi(direct_value(data, DOI_KEYS))
    pmid = normalize_number_id(direct_value(data, PMID_KEYS))
    pmcid = normalize_number_id(direct_value(data, PMCID_KEYS), "pmc")
    arxiv = normalize_arxiv(direct_value(data, ARXIV_KEYS))
    title = clean_scalar(direct_value(data, TITLE_KEYS))
    authors = direct_value(data, AUTHOR_KEYS)
    year = normalize_year(direct_value(data, YEAR_KEYS))
    abstract_value = direct_value(data, ABSTRACT_KEYS)
    abstract = clean_scalar(abstract_value) if isinstance(abstract_value, (str, int, float)) else ""
    raw_relevance = direct_value(data, RELEVANCE_KEYS)
    raw_screening_decision = direct_value(data, SCREENING_DECISION_KEYS)
    raw_screening_rationale = direct_value(data, SCREENING_RATIONALE_KEYS)
    raw_evidence_locator = direct_value(data, EVIDENCE_LOCATOR_KEYS)
    raw_id = clean_scalar(direct_value(data, {"reference_id", "work_id", "record_id", "id", "key"}))
    retracted = as_bool(direct_value(data, {"retracted", "is_retracted", "retraction_status"})) is True
    unavailable = as_bool(direct_value(data, {"fulltext_unavailable", "full_text_unavailable", "no_fulltext"})) is True
    available_value = as_bool(direct_value(data, {"fulltext_available", "full_text_available", "has_fulltext"}))
    if available_value is False:
        unavailable = True
    excluded = any(as_bool(direct_value(data, keys)) is True for keys in ({"excluded"}, {"exclude"}))
    excluded = excluded or any(as_bool(direct_value(data, keys)) is False for keys in ({"eligible"}, {"include"}, {"relevant"}, {"known_relevant"}))
    version = clean_scalar(direct_value(data, {"version", "publication_stage", "work_version", "record_version"}))
    original = original_provenance(data)
    prov = provenance(source, locator, raw_id)
    if original:
        prov["original_provenance"] = original
        prov["sidecar_adapted"] = canonical_sidecar_valid
    if canonical_sidecar_valid:
        prov["canonical_sidecar_validated"] = True
    return {
        "raw_id": raw_id, "doi": doi, "pmid": pmid, "pmcid": pmcid, "arxiv": arxiv,
        "title": title, "title_norm": norm_text(title), "first_author_norm": first_author(authors),
        "authors_display": authors if isinstance(authors, (str, list)) else clean_scalar(authors),
        "year": year, "version": version, "abstract": abstract, "retracted": retracted,
        "raw_relevance": raw_relevance, "raw_screening_decision": raw_screening_decision,
        "raw_screening_rationale": raw_screening_rationale, "raw_evidence_locator": raw_evidence_locator,
        "fulltext_unavailable": unavailable, "excluded": excluded,
        "exclusion_reason": clean_scalar(direct_value(data, {"exclusion_reason", "exclude_reason"})),
        "inclusion_reason": clean_scalar(direct_value(data, {"inclusion_reason", "known_relevance_reason", "rationale"})),
        "original_provenance": original,
        "provenance": prov,
    }


def collect_reference_records(obj, source, path, output, blocked=False):
    """Collect an explicit reference container without crossing query descendants."""
    if blocked:
        return
    if isinstance(obj, list):
        for index, value in enumerate(obj):
            collect_reference_records(value, source, "%s[%d]" % (path, index), output, blocked)
    elif isinstance(obj, dict):
        if looks_like_record(obj):
            output.append(make_record(obj, source, path))
        else:
            for key, value in obj.items():
                child_blocked = blocked or norm_key(key) in QUERY_ANCESTOR_KEYS
                collect_reference_records(value, source, json_path_key(path, key), output, child_blocked)


def scan_references(data, source, locator, sidecar_audit=None, source_hashes=None):
    """Scan with ancestor roles: query descendants can never implicitly enter the denominator."""
    output = []
    sidecar_audit = sidecar_audit if sidecar_audit is not None else []
    source_hashes = source_hashes if source_hashes is not None else {}
    root_sidecar = isinstance(data, dict) and data.get("canonical_sidecar") is True

    def walk(obj, path, blocked=False, sidecar=False):
        if isinstance(obj, list):
            for index, value in enumerate(obj):
                walk(value, "%s[%d]" % (path, index), blocked, sidecar)
            return
        if not isinstance(obj, dict):
            return
        adapted = sidecar or data.get("canonical_sidecar") is True and path == locator
        if looks_like_record(obj) and adapted:
            if valid_sidecar_reference(obj) and sidecar_pair_matches(original_provenance(obj), source_hashes):
                output.append(make_record(obj, source, path, canonical_sidecar_valid=True))
            elif not blocked:
                if valid_sidecar_reference(obj):
                    sidecar_audit.append("sidecar 参考 source_file+sha256 未共同匹配同一真实输入文件，未进入分母：%s:%s" % (source, path))
                else:
                    sidecar_audit.append("sidecar 参考缺显式 known_reference 角色/known_relevant=true 或原始 source_file、sha256、页码/JSON locator、原文摘录，未进入分母：%s:%s" % (source, path))
            return
        if not sidecar and not blocked and looks_like_record(obj):
            role = norm_key(obj.get("context", obj.get("record_role", "")))
            if role in REFERENCE_KEYS or as_bool(obj.get("known_relevant")) is True:
                output.append(make_record(obj, source, path))
                return
        for key, value in obj.items():
            nk = norm_key(key)
            child = json_path_key(path, key)
            if nk == "output_contract":
                continue
            child_sidecar = sidecar or nk in {"canonical_sidecar", "reference_sidecar", "audit_sidecar"}
            child_blocked = blocked or (nk in QUERY_ANCESTOR_KEYS and not (sidecar and nk == "records"))
            if nk in REFERENCE_KEYS and not blocked and not sidecar:
                collect_reference_records(value, source, child, output)
            else:
                walk(value, child, child_blocked, child_sidecar)

    walk(data, locator, False, root_sidecar)
    return output


def phase_value(value, default="baseline"):
    text = clean_scalar(value).lower()
    if any(word in text for word in ("supplement", "repair", "local", "import", "followup", "after", "补检")):
        return "supplemental"
    if any(word in text for word in ("baseline", "initial", "before", "原始")):
        return "baseline"
    return default


def query_meta_from_dict(data, inherited, source, path, sidecar=False, sidecar_audit=None, source_hashes=None):
    meta = dict(inherited) if inherited is not None else {}
    anchors = QUERY_ID_KEYS | QUERY_TEXT_KEYS | PHASE_KEYS | ITERATION_KEYS
    present = {norm_key(k) for k in data}
    active = inherited is not None or bool(present & anchors)
    if not active:
        return None
    if sidecar and present & anchors:
        valid_query = valid_sidecar_query(data)
        valid_pair = valid_query and sidecar_pair_matches(original_provenance(data), source_hashes or {})
        if not valid_query or not valid_pair:
            if sidecar_audit is not None:
                reason = "source_file+sha256 未共同匹配同一真实输入文件" if valid_query else "缺显式 query 角色或原始定位"
                sidecar_audit.append("sidecar 查询%s，未作为可执行查询：%s:%s" % (reason, source, path))
            return None
    if "_fallback_path" not in meta:
        meta["_fallback_path"] = "%s:%s" % (source, path)
    for target, aliases in (("query_id", QUERY_ID_KEYS), ("query_text", QUERY_TEXT_KEYS),
                            ("phase_raw", PHASE_KEYS), ("iteration", ITERATION_KEYS),
                            ("source", SOURCE_KEYS), ("searched_fields", FIELDS_KEYS),
                            ("time_window", WINDOW_KEYS), ("response_status", RESPONSE_STATUS_KEYS),
                            ("error", ERROR_KEYS), ("target_reference_ids", TARGET_KEYS)):
        value = direct_value(data, aliases)
        if value not in (None, "", [], {}):
            meta[target] = value
    original = original_provenance(data)
    if original:
        meta["original_provenance"] = original
    if sidecar and valid_sidecar_query(data) and sidecar_pair_matches(original, source_hashes or {}):
        meta["canonical_sidecar_validated"] = True
    return meta


PENDING_RESPONSE_STATUSES = {"pending", "queued", "queue", "running", "not_run", "not_started", "in_progress"}


def response_status_kind(value):
    text = clean_scalar(value).strip().lower()
    if not text or text in {"null", "none", "not_reported", "definition_only"}:
        return "none"
    if norm_key(text) in PENDING_RESPONSE_STATUSES:
        return "pending"
    code = re.fullmatch(r"(?:http[\s_-]*)?(\d{3})", text)
    if code:
        number = int(code.group(1))
        if 400 <= number <= 599:
            return "error"
        if 200 <= number <= 399:
            return "success"
        return "final"
    if re.search(r"error|timeout|timed.?out|fail|exception|\b429\b|\b5\d\d\b|\b400\b|\b401\b|\b403\b|\b404\b", text):
        return "error"
    if re.search(r"success|succeed|complete|ok|done", text):
        return "success"
    return "final"


def error_present(query):
    error = query.get("error")
    if error not in (None, "", [], {}, False):
        return True
    statuses = list(query.get("response_status_history", []))
    if query.get("response_status") not in (None, "", [], {}):
        statuses.append(query.get("response_status"))
    return any(response_status_kind(status) == "error" for status in statuses)


def canonical_query(meta, source, path):
    fallback = meta.get("_fallback_path", "%s:%s" % (source, path))
    query_id = clean_scalar(meta.get("query_id")) or "query:" + fallback
    phase = phase_value(meta.get("phase_raw"), meta.get("_default_phase", "baseline"))
    iteration = clean_scalar(meta.get("iteration"))
    fields = meta.get("searched_fields", "")
    window = meta.get("time_window", "")
    targets = meta.get("target_reference_ids", [])
    if isinstance(targets, str):
        targets = [targets]
    elif not isinstance(targets, list):
        targets = clean_scalar(targets)
    query_source = clean_scalar(meta.get("source"))
    query = {
        "run_uid": stable_run_uid(query_source, phase, iteration, query_id, fallback),
        "query_id": query_id, "phase": phase, "iteration": iteration,
        "query_text": clean_scalar(meta.get("query_text")),
        "source": query_source,
        "searched_fields": fields if isinstance(fields, (str, list, dict)) else clean_scalar(fields),
        "time_window": window if isinstance(window, (str, list, dict)) else clean_scalar(window),
        "response_status": meta.get("response_status", ""),
        "response_status_history": [meta["response_status"]] if meta.get("response_status") not in (None, "", [], {}) else [],
        "error": meta.get("error"),
        "target_reference_ids": targets,
        "definition_locator": fallback,
        "definition_variants": [],
        "provided_fields": sorted(k for k in meta if not k.startswith("_") and k != "original_provenance"),
        "join_ambiguous": False,
        "ambiguity_issue": None,
        "run_uid_rule": "sha256(source + phase + iteration + query_id), first 24 hex digits; definition locator only for missing IDs; repeated runs require distinct iterations",
        "has_response": response_status_kind(meta.get("response_status")) in {"success", "error", "final"} or error_present(meta),
        "returned_hit_count": 0,
        "empty_result": False,
        "no_returned_hits": False,
        "response_observation": "definition_only",
        "strict_reference_ids": [], "repeat_reference_ids": [], "candidate_only_reference_ids": [],
    }
    if meta.get("original_provenance"):
        query["original_provenance"] = meta["original_provenance"]
    if meta.get("canonical_sidecar_validated"):
        query["canonical_sidecar_validated"] = True
    return query


def selected_response_status(query):
    history = query.get("response_status_history", [])
    for status in history:
        if response_status_kind(status) == "error":
            return status
    for status in reversed(history):
        if response_status_kind(status) in {"success", "final"}:
            return status
    for status in reversed(history):
        if response_status_kind(status) == "pending":
            return status
    return clean_scalar(query.get("response_status"))


def merge_query_state(target, incoming):
    """Merge fragments conservatively: any error wins and counts stay global."""
    for status in incoming.get("response_status_history", []):
        if status not in target.setdefault("response_status_history", []):
            target["response_status_history"].append(status)
    for field, value in incoming.items():
        if field in {"has_response", "returned_hit_count", "no_returned_hits", "empty_result",
                     "response_observation", "response_status", "response_status_history"}:
            continue
        if field in {"definition_variants", "provided_fields"}:
            existing = target.setdefault(field, [])
            for item in value if isinstance(value, list) else [value]:
                if item not in existing:
                    existing.append(item)
        elif field == "join_ambiguous":
            target[field] = bool(target.get(field)) or bool(value)
        elif target.get(field) in (None, "", [], {}) and value not in (None, "", [], {}):
            target[field] = value
    target["has_response"] = bool(target.get("has_response")) or bool(incoming.get("has_response"))
    target["response_status"] = selected_response_status(target)
    return target


def query_text_conflict(left, right):
    """Different explicit query strings are never compatible definition/response fragments."""
    return bool(left.get("query_text") and right.get("query_text") and
                left["query_text"] != right["query_text"])


def isolate_query_text_conflict(query, other):
    """Keep a conflicting fragment on its own ambiguous run, retaining its hits separately."""
    base_uid = query["run_uid"]
    query["run_uid"] = "RUN-" + hashlib.sha256(
        (base_uid + "\0query-text-conflict\0" + query.get("definition_locator", "") + "\0" +
         query.get("query_text", "")).encode("utf-8")).hexdigest()[:24]
    query["join_ambiguous"] = True
    issue = ("query_id=%s 的 query_text 冲突，未静默合并：%s @ %s != %s @ %s" %
             (query.get("query_id", ""), query.get("query_text", ""), query.get("definition_locator", ""),
              other.get("query_text", ""), other.get("definition_locator", "")))
    query["ambiguity_issue"] = issue
    query["run_uid_rule"] += "; conflicting explicit query_text isolated by definition locator and text hash"
    return issue


def scan_queries(data, source, locator, sidecar_audit=None, source_hashes=None):
    hits = []
    queries = {}
    sidecar_audit = sidecar_audit if sidecar_audit is not None else []
    source_hashes = source_hashes if source_hashes is not None else {}
    root_sidecar = isinstance(data, dict) and data.get("canonical_sidecar") is True

    def add_query(meta, path):
        query = canonical_query(meta, source, path)
        signature = {"query_id": query["query_id"], "source": query["source"], "phase": query["phase"],
                     "iteration": query["iteration"], "query_text": query["query_text"]}
        if query["query_text"] and signature not in query["definition_variants"]:
            query["definition_variants"].append(signature)
        key = query["run_uid"]
        if key not in queries:
            queries[key] = query
        elif query_text_conflict(queries[key], query):
            other = queries[key]
            isolate_query_text_conflict(query, other)
            conflict_key = query["run_uid"]
            if conflict_key in queries:
                # Multiple hits/fragments of the same isolated response still share one run.
                existing = queries[conflict_key]
                if existing.get("definition_locator") != query.get("definition_locator") or query_text_conflict(existing, query):
                    suffix = 2
                    original_conflict_key = conflict_key
                    while conflict_key in queries:
                        conflict_key = original_conflict_key[:-1] + format(suffix, "x")
                        suffix += 1
                    query["run_uid"] = conflict_key
                    queries[conflict_key] = query
                else:
                    merge_query_state(existing, query)
                    existing["join_ambiguous"] = True
                    existing["ambiguity_issue"] = query.get("ambiguity_issue")
                    query = existing
            else:
                queries[conflict_key] = query
        else:
            merge_query_state(queries[key], query)
            query = queries[key]
        return query

    def response_allowed(meta):
        return response_status_kind(meta.get("response_status")) != "pending"

    def emit_hits(obj, path, meta):
        if isinstance(obj, list):
            for index, value in enumerate(obj):
                emit_hits(value, "%s[%d]" % (path, index), meta)
        elif isinstance(obj, dict):
            if looks_like_record(obj):
                query = add_query(meta, path)
                if response_allowed(meta):
                    query["has_response"] = True
                record = make_record(obj, source, path)
                record["query"] = query
                record["uid"] = source + ":" + path
                hits.append(record)
            else:
                for key, value in obj.items():
                    emit_hits(value, json_path_key(path, key), meta)

    if isinstance(data, dict) and "__csv_row" in data:
        keys = {norm_key(k) for k in data}
        if keys & (QUERY_ID_KEYS | QUERY_TEXT_KEYS | PHASE_KEYS | ITERATION_KEYS):
            meta = query_meta_from_dict(data, {}, source, locator, source_hashes=source_hashes)
            query = add_query(meta, locator)
            if looks_like_record(data) and response_allowed(meta):
                query["has_response"] = True
                record = make_record(data, source, locator)
                record["query"] = query
                record["uid"] = source + ":" + locator
                hits.append(record)
        return hits, list(queries.values())

    def walk(obj, path, inherited=None, sidecar=False):
        if isinstance(obj, list):
            for index, value in enumerate(obj):
                walk(value, "%s[%d]" % (path, index), inherited, sidecar)
            return
        if not isinstance(obj, dict):
            return
        meta = query_meta_from_dict(obj, inherited, source, path, sidecar, sidecar_audit, source_hashes)
        if meta is not None and ({norm_key(k) for k in obj} & (QUERY_ID_KEYS | QUERY_TEXT_KEYS | PHASE_KEYS | ITERATION_KEYS)):
            add_query(meta, path)
        for key, value in obj.items():
            nk = norm_key(key)
            child = json_path_key(path, key)
            if nk == "output_contract":
                continue
            child_sidecar = sidecar or nk in {"canonical_sidecar", "query_sidecar", "audit_sidecar"}
            if nk in QUERY_CONTAINER_KEYS:
                child_meta = dict(meta) if meta is not None else {}
                if nk in {"local_imports", "local_import_states", "supplemental_iterations", "supplemental_queries", "supplemental_search"}:
                    child_meta["_default_phase"] = "supplemental"
                walk(value, child, child_meta, child_sidecar)
            elif nk in HIT_KEYS and meta is not None:
                query = add_query(meta, path)
                if response_allowed(meta):
                    query["has_response"] = True
                emit_hits(value, child, meta)
            elif nk in RESPONSE_STATUS_KEYS | ERROR_KEYS and meta is not None:
                query = add_query(meta, path)
                if nk in ERROR_KEYS:
                    if value not in (None, "", [], {}, False):
                        query["has_response"] = True
                elif response_status_kind(value) in {"success", "error", "final"}:
                    query["has_response"] = True
            else:
                walk(value, child, meta, child_sidecar)

    walk(data, locator, None, root_sidecar)
    return hits, list(queries.values())


def finalize_query_states(queries, hits):
    """Derive response flags from globally rebound hits, never per-fragment state."""
    counts = {query["run_uid"]: 0 for query in queries}
    for hit in hits:
        run_uid = hit["query"]["run_uid"]
        if run_uid in counts:
            counts[run_uid] += 1
    for query in queries:
        count = counts.get(query["run_uid"], 0)
        query["returned_hit_count"] = count
        query["response_status"] = selected_response_status(query)
        if query.get("join_ambiguous"):
            query["has_response"] = False
            query["response_observation"] = "ambiguous_definition"
            query["no_returned_hits"] = False
            query["empty_result"] = False
        elif error_present(query):
            query["has_response"] = True
            query["response_observation"] = "error_or_timeout"
            query["no_returned_hits"] = count == 0
            query["empty_result"] = False
        elif response_status_kind(query.get("response_status")) == "pending" and not query.get("has_response"):
            query["response_observation"] = "pending"
            query["no_returned_hits"] = False
            query["empty_result"] = False
        elif query.get("has_response"):
            query["no_returned_hits"] = count == 0
            query["empty_result"] = count == 0
            query["response_observation"] = "empty" if count == 0 else "hits_returned"
        else:
            query["response_observation"] = "definition_only"
            query["no_returned_hits"] = False
            query["empty_result"] = False
        if not clean_scalar(query.get("response_status")):
            query["response_status"] = "not_reported" if query.get("has_response") else "definition_only"


def merge_query_documents(found_queries, hits):
    """Join responses only to one compatible definition; explicit text conflicts never merge."""
    query_map = {}
    merged_to = {}
    issues = []

    for query in found_queries:
        key = query["run_uid"]
        if key not in query_map:
            query_map[key] = query
            continue
        target = query_map[key]
        if query_text_conflict(target, query):
            issues.append(isolate_query_text_conflict(query, target))
            conflict_key = query["run_uid"]
            suffix = 2
            base_conflict_key = conflict_key
            while conflict_key in query_map:
                digest = hashlib.sha256((base_conflict_key + "\0" + str(suffix)).encode("utf-8")).hexdigest()[:24]
                conflict_key = "RUN-" + digest
                suffix += 1
            query["run_uid"] = conflict_key
            query_map[conflict_key] = query
        else:
            merge_query_state(target, query)
            merged_to[id(query)] = target

    def identity_compatible(definition, response):
        if definition is response or not definition.get("definition_variants"):
            return False
        if definition["query_id"] != response["query_id"]:
            return False
        provided = set(response.get("provided_fields", []))
        if "source" in provided and definition["source"] != response["source"]:
            return False
        if "iteration" in provided and definition["iteration"] != response["iteration"]:
            return False
        if "phase_raw" in provided and definition["phase"] != response["phase"]:
            return False
        return True

    for key in list(query_map):
        response = query_map.get(key)
        if response is None or not response.get("has_response") or response.get("join_ambiguous"):
            continue
        identity_candidates = [definition for definition in query_map.values()
                               if identity_compatible(definition, response)]
        candidates = []
        conflicting = []
        for definition in identity_candidates:
            variants = definition.get("definition_variants", [])
            if response.get("query_text") and not any(
                    variant.get("query_text") == response["query_text"] for variant in variants):
                conflicting.append(definition)
            else:
                candidates.append(definition)
        if len(candidates) == 1 and len(candidates[0].get("definition_variants", [])) == 1:
            target = candidates[0]
            merge_query_state(target, response)
            merged_to[id(response)] = target
            del query_map[key]
        elif candidates:
            response["join_ambiguous"] = True
            locators = sorted({variant.get("query_text", "") + " @ " + definition["definition_locator"]
                               for definition in candidates for variant in definition.get("definition_variants", [])})
            issue = "query_id=%s 的简略响应有多个可能定义，未猜测合并：%s" % (response["query_id"], "; ".join(locators))
            response["ambiguity_issue"] = issue
            issues.append(issue)
        elif response.get("query_text") and conflicting:
            response["join_ambiguous"] = True
            locators = sorted({variant.get("query_text", "") + " @ " + definition["definition_locator"]
                               for definition in conflicting for variant in definition.get("definition_variants", [])})
            issue = "query_id=%s 的响应 query_text=%s 与定义冲突，未合并或串账：%s" % (
                response["query_id"], response["query_text"], "; ".join(locators))
            response["ambiguity_issue"] = issue
            issues.append(issue)

    for query in query_map.values():
        if query.get("ambiguity_issue"):
            issues.append(query["ambiguity_issue"])
    for hit in hits:
        final = hit["query"]
        visited = set()
        while id(final) in merged_to and id(final) not in visited:
            visited.add(id(final))
            final = merged_to[id(final)]
        hit["query"] = final
    queries = list(query_map.values())
    finalize_query_states(queries, hits)
    return queries, list(dict.fromkeys(issues))


def strong_ids(record):
    return {key: record[key] for key in ("doi", "pmid", "pmcid", "arxiv") if record.get(key)}


def shared_ids(a, b):
    ids_a, ids_b = strong_ids(a), strong_ids(b)
    return {key: ids_a[key] for key in ids_a.keys() & ids_b.keys() if ids_a[key] == ids_b[key]}


def contradictory_ids(a, b):
    ids_a, ids_b = strong_ids(a), strong_ids(b)
    return sorted(key for key in ids_a.keys() & ids_b.keys() if ids_a[key] != ids_b[key])


def record_title_norms(record):
    values = record.get("title_norms") or [record.get("title_norm", "")]
    return {x for x in values if x}


def record_versions(record):
    values = record.get("versions") or [record.get("version", "")]
    return {norm_text(x) for x in values if norm_text(x)}


def identity_conflict(a, b):
    reasons = []
    titles_a, titles_b = record_title_norms(a), record_title_norms(b)
    if titles_a and titles_b and any(x != y for x in titles_a for y in titles_b):
        reasons.append("same_identifier_but_title_conflict")
    contradictions = contradictory_ids(a, b)
    if contradictions:
        reasons.append("identifier_conflict:" + ",".join(contradictions))
    versions_a, versions_b = record_versions(a), record_versions(b)
    if versions_a and versions_b and any(x != y for x in versions_a for y in versions_b):
        reasons.append("version_conflict_no_automatic_preprint_vor_merge")
    return reasons


def metadata_equivalent(a, b):
    return bool(a["title_norm"] and a["first_author_norm"] and a["year"] and
                a["title_norm"] == b["title_norm"] and
                a["first_author_norm"] == b["first_author_norm"] and a["year"] == b["year"])


def identity_variant_count(records):
    """Count compatible metadata variants, not raw observations, within a cluster."""
    variants = []
    for record in records:
        if any(not identity_conflict(record, representative) for representative in variants):
            continue
        variants.append(record)
    return max(1, len(variants)) if records else 0


def denominator_upper_bound(ledger):
    eligible = [reference for reference in ledger if reference["eligible"]]
    return len(eligible) + sum(max(0, reference.get("identity_variant_count", 1) - 1)
                               for reference in eligible if reference["identity_status"] == "unresolved")


def build_identity_groups(records):
    groups = []
    decisions = []

    for record in records:
        exact = [g for g in groups if any(shared_ids(record, old) for old in g["records"])]
        if exact:
            target = exact[0]
            target["records"].append(record)
            for extra in exact[1:]:
                target["records"].extend(extra["records"])
                groups.remove(extra)
            decisions.append({"type": "shared_identifier_cluster", "rule": "shared_strong_identifier",
                              "cluster_record": record["provenance"],
                              "all_provenance": [r["provenance"] for r in target["records"]],
                              "resolution": "compatibility_is_assessed_after_clustering"})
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
            group = {"records": [record], "external_conflicts": sorted({r for _, reasons in same_title_conflict for r in reasons})}
            groups.append(group)
            for other, reasons in same_title_conflict:
                other.setdefault("external_conflicts", []).extend(reasons)
                decisions.append({"type": "identity_conflict", "reasons": sorted(set(reasons)),
                                  "new_record": record["provenance"],
                                  "against_records": [r["provenance"] for r in other["records"]],
                                  "action": "kept_separate_and_marked_unresolved"})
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
            groups.append({"records": [record], "external_conflicts": []})

    ledger = []
    for index, group in enumerate(groups, 1):
        records_in_group = group["records"]
        first = records_in_group[0]
        pair_conflicts = []
        for left_index, left in enumerate(records_in_group):
            for right in records_in_group[left_index + 1:]:
                if shared_ids(left, right):
                    reasons = identity_conflict(left, right)
                    if reasons:
                        pair_conflicts.extend(reasons)
                        decisions.append({"type": "identity_conflict", "reasons": sorted(set(reasons)),
                                          "records": [left["provenance"], right["provenance"]],
                                          "action": "retained_in_one_unresolved_identity_cluster"})
                elif metadata_equivalent(left, right) and not identity_conflict(left, right):
                    decisions.append({"type": "duplicate_merge", "rule": "exact_title_first_author_year",
                                      "merged_record": right["provenance"],
                                      "all_provenance": [left["provenance"], right["provenance"]]})
        unresolved_reasons = sorted(set(pair_conflicts + group.get("external_conflicts", [])))
        if not any(r["title_norm"] or strong_ids(r) for r in records_in_group):
            unresolved_reasons.append("insufficient_identity_metadata")
        all_excluded = all(r["excluded"] for r in records_in_group)
        mixed_exclusion = any(r["excluded"] for r in records_in_group) and not all_excluded
        exclusion_reason = next((r["exclusion_reason"] for r in records_in_group if r["exclusion_reason"]), "")
        if all_excluded and not exclusion_reason:
            exclusion_reason = "explicit_case_or_record_exclusion"
        title_variants = []
        seen_titles = set()
        for record in records_in_group:
            if record["title"] and record["title"] not in seen_titles:
                seen_titles.add(record["title"])
                title_variants.append({"title": record["title"], "title_norm": record["title_norm"],
                                       "provenance": record["provenance"]})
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
            "title_norms": sorted({r["title_norm"] for r in records_in_group if r["title_norm"]}),
            "title_variants": title_variants,
            "versions": sorted({r["version"] for r in records_in_group if r["version"]}),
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
            "original_provenance": [r["original_provenance"] for r in records_in_group if r["original_provenance"]],
            "raw_record_count": len(records_in_group),
            "identity_variant_count": identity_variant_count(records_in_group),
        }
        ledger.append(entry)
        if mixed_exclusion:
            decisions.append({"type": "eligibility_conflict", "reference_id": entry["reference_id"],
                              "action": "retained_in_denominator_pending_case_review",
                              "provenance": entry["provenance"]})
        if unresolved_reasons:
            decisions.append({"type": "unresolved_identity", "reference_id": entry["reference_id"],
                              "reasons": unresolved_reasons, "provenance": entry["provenance"],
                              "title_variants": title_variants,
                              "counting_rule": "one eligible cluster in lower-bound denominator; strict_hits_forced_to_zero; variants included in denominator_upper_bound"})
    return ledger, decisions


def id_priority(key):
    return {"doi": 4, "pmid": 3, "pmcid": 2, "arxiv": 1}.get(key, 0)


def match_record(reference, hit):
    shared = shared_ids(reference, hit)
    contradictions = contradictory_ids(reference, hit)
    unresolved = reference["identity_status"] == "unresolved"
    conflict_reasons = identity_conflict(reference, hit)
    if shared:
        key = sorted(shared, key=id_priority, reverse=True)[0]
        if unresolved or contradictions or conflict_reasons:
            return {"strength": "candidate", "rule": "exact_identifier_title_version_or_identity_conflict",
                    "score": 1.0,
                    "evidence": "Shared %s=%s but title/version/identity conflict forbids strict matching: %s" %
                                (key, shared[key], ",".join(sorted(set(conflict_reasons + (["reference_unresolved"] if unresolved else []))))),
                    "conflict_decision": {"type": "query_reference_identity_conflict", "reasons": sorted(set(conflict_reasons)),
                                          "shared_identifiers": shared, "contradictory_identifiers": contradictions,
                                          "action": "candidate_only_not_strict"}}
        return {"strength": "strict", "rule": key + "_exact", "score": 1.0,
                "evidence": "Normalized %s exact match with compatible title/version metadata: %s" % (key, shared[key])}
    same_title = bool(record_title_norms(reference) & record_title_norms(hit))
    same_author = reference["first_author_norm"] and reference["first_author_norm"] == hit["first_author_norm"]
    same_year = reference["year"] and reference["year"] == hit["year"]
    if same_title and (contradictions or conflict_reasons):
        return {"strength": "candidate", "rule": "same_title_identifier_or_version_conflict", "score": 1.0,
                "evidence": "Same normalized title but identifier/version conflict: " + ",".join(conflict_reasons),
                "conflict_decision": {"type": "query_reference_identity_conflict", "reasons": sorted(set(conflict_reasons)),
                                      "shared_identifiers": shared, "contradictory_identifiers": contradictions,
                                      "action": "candidate_only_not_strict"}}
    if same_title and same_author and same_year and not unresolved:
        return {"strength": "strict", "rule": "title_first_author_year_exact", "score": 1.0,
                "evidence": "Exact normalized title + first author + publication year; no identifier/version conflict."}
    ratio_value = 0.0
    if reference["title_norm"] and hit["title_norm"]:
        ratio_value = difflib.SequenceMatcher(None, reference["title_norm"], hit["title_norm"]).ratio()
    if ratio_value >= 0.88 and (same_author or same_year):
        return {"strength": "candidate", "rule": "near_title_candidate_not_strict", "score": ratio_value,
                "evidence": "Title similarity %.6f with author/year support; automatic strict hit forbidden." % ratio_value}
    if same_title and (same_author or same_year or not hit["first_author_norm"] or not hit["year"] or unresolved):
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


def json_value_type(value):
    if value is None:
        return "null"
    if isinstance(value, bool):
        return "boolean"
    if isinstance(value, (int, float)):
        return "number"
    if isinstance(value, str):
        return "string"
    if isinstance(value, list):
        return "array"
    if isinstance(value, dict):
        return "object"
    return type(value).__name__


def contract_schema_map(contract):
    """Return only explicitly declared JSON-Schema-style field schemas."""
    if not isinstance(contract, dict):
        return {}
    schemas = {}
    properties = contract.get("properties")
    if isinstance(properties, dict):
        for name, schema in properties.items():
            if isinstance(schema, dict) and set(schema) & {"type", "properties", "required", "items"}:
                schemas[name] = schema
    if not set(contract) & {"required_fields", "required", "fields", "properties", "list", "items"}:
        for name, schema in contract.items():
            if isinstance(schema, dict) and set(schema) & {"type", "properties", "required", "items"}:
                schemas[name] = schema
    return schemas


def value_matches_declared_type(value, declared):
    if isinstance(declared, list):
        return any(value_matches_declared_type(value, item) for item in declared)
    checks = {
        "object": lambda: isinstance(value, dict),
        "array": lambda: isinstance(value, list),
        "string": lambda: isinstance(value, str),
        "number": lambda: isinstance(value, (int, float)) and not isinstance(value, bool),
        "integer": lambda: isinstance(value, int) and not isinstance(value, bool),
        "boolean": lambda: isinstance(value, bool),
        "null": lambda: value is None,
    }
    return checks.get(declared, lambda: False)()


def validate_contract_schema(path, value, schema):
    """Validate the documented properties/required/type subset without guessing."""
    errors = []
    if not isinstance(schema, dict):
        return errors
    declared = schema.get("type")
    declared_types = declared if isinstance(declared, list) else ([declared] if declared else [])
    known_types = {"object", "array", "string", "number", "integer", "boolean", "null"}
    for item in declared_types:
        if item not in known_types:
            errors.append("%s: unsupported declared type %s" % (path, item))
    if declared_types and not value_matches_declared_type(value, declared):
        errors.append("%s: expected %s, got %s" % (path, declared, json_value_type(value)))
    if value is None and "null" in declared_types:
        return errors
    required = schema.get("required", []) if isinstance(schema.get("required", []), list) else []
    properties = schema.get("properties", {}) if isinstance(schema.get("properties", {}), dict) else {}
    expects_object = "object" in declared_types or bool(properties) or bool(required)
    if expects_object and not isinstance(value, dict):
        for name in required:
            if isinstance(name, str):
                errors.append("%s.%s: required nested field is unavailable" % (path, name))
        return errors
    if isinstance(value, dict):
        for name in required:
            if not isinstance(name, str):
                continue
            if name not in value:
                errors.append("%s.%s: required nested field is missing" % (path, name))
                continue
            if value[name] is None:
                child_schema = properties.get(name, {})
                child_declared = child_schema.get("type") if isinstance(child_schema, dict) else None
                child_types = child_declared if isinstance(child_declared, list) else ([child_declared] if child_declared else [])
                if child_types and "null" not in child_types:
                    errors.append("%s.%s: required nested field is null but its declared type does not allow null" % (path, name))
        for name, child_schema in properties.items():
            if name in value and isinstance(child_schema, dict):
                errors.extend(validate_contract_schema("%s.%s" % (path, name), value[name], child_schema))
    if isinstance(value, list) and isinstance(schema.get("items"), dict):
        for index, item in enumerate(value):
            errors.extend(validate_contract_schema("%s[%d]" % (path, index), item, schema["items"]))
    return errors


def set_projected_field(result, field, value):
    if "." not in field:
        result[field] = value
        return
    parts = field.split(".")
    target = result
    for part in parts[:-1]:
        if not isinstance(target.get(part), dict):
            target[part] = {}
        target = target[part]
    target[parts[-1]] = value


def map_contract_field(name, canonical):
    if isinstance(name, str) and "." in name:
        value = canonical
        for part in name.split("."):
            if not isinstance(value, dict) or part not in value:
                return False, None, "unmapped_null"
            value = value[part]
        return True, value, "canonical:" + name
    key = norm_key(name)
    direct = {
        "case_id": "case_id", "status": "status", "run_status": "status",
        "sources": "sources", "source": "sources",
        "uncertainty": "uncertainty", "uncertainties": "uncertainty",
        "status_notes": "uncertainty", "limitations": "uncertainty", "limitation": "uncertainty",
        "change_log": "change_log", "coverage": "coverage", "coverage_metrics": "coverage",
        "strict_coverage": "coverage", "missed_references": "missed_references",
        "miss_list": "missed_references", "omissions": "missed_references",
        "residual_references": "missed_references", "residual_gaps": "missed_references",
        "unmatched_references": "missed_references", "unresolved_identities": "unresolved_identities",
        "identity_decisions": "identity_decisions", "repair_register": "repair_register",
        "repairs": "repairs", "hit_matrix": "hit_matrix", "reference_ledger": "reference_ledger",
        "known_reference_set": "reference_ledger", "denominator_manifest": "denominator_manifest",
        "coverage_report": "coverage_report", "queries": "queries", "search_history": "queries",
        "candidates": "candidates", "search_results": "candidates", "candidate_papers": "candidates",
        "evidence_records": "candidates", "screening_results": "candidate_screening",
        "candidate_screening": "candidate_screening", "candidate_screening_summary": "candidate_screening_summary",
        "screening_status": "screening_status", "review_register": "review_register", "review_summary": "review_summary",
        "review_status": "review_status", "repair_plan": "repair_plan", "user_conclusion": "user_conclusion",
        "supplemental_search": "supplemental_queries", "summary": "summary", "conclusion": "summary",
        "notice": "notice", "output_contract": "output_contract",
        "contract_mapping_report": "contract_mapping_report",
    }
    if key in direct:
        source = direct[key]
        return True, canonical.get(source), "canonical:" + source
    nested = {
        "coverage_before": ("coverage", "before", "strict", "coverage"),
        "baseline_coverage": ("coverage", "before", "strict", "coverage"),
        "initial_coverage": ("coverage", "before", "strict", "coverage"),
        "strict_coverage_before": ("coverage", "before", "strict", "coverage"),
        "coverage_after": ("coverage", "after", "strict", "coverage"),
        "final_coverage": ("coverage", "after", "strict", "coverage"),
        "strict_coverage_after": ("coverage", "after", "strict", "coverage"),
        "verified_hits": ("coverage", "after", "strict", "numerator"),
        "verified_hits_after": ("coverage", "after", "strict", "numerator"),
        "strict_hits": ("coverage", "after", "strict", "numerator"),
        "verified_hits_before": ("coverage", "before", "strict", "numerator"),
        "baseline_verified_hits": ("coverage", "before", "strict", "numerator"),
        "denominator": ("coverage", "denominator"),
        "eligible_unique_works": ("coverage", "denominator"),
        "eligible_reference_count": ("coverage", "denominator"),
        "residual_count": ("coverage", "after", "residual_count"),
        "missed_count": ("coverage", "after", "residual_count"),
        "repair_count": ("coverage", "delta_verified_hits"),
        "delta_count": ("coverage", "delta_verified_hits"),
    }
    if key in nested:
        path = nested[key]
        value = canonical
        for part in path:
            value = value[part]
        return True, value, "canonical:" + ".".join(path)
    return False, None, "unmapped_null"


def json_dump(path, data):
    with path.open("w", encoding="utf-8", newline="\n") as handle:
        json.dump(data, handle, ensure_ascii=False, indent=2, sort_keys=True)
        handle.write("\n")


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


def parse_year_window(value):
    """Return only unambiguous year boundaries; never invent a window."""
    if value in (None, "", [], {}):
        return None
    start = end = None
    if isinstance(value, dict):
        normalized = {norm_key(k): v for k, v in value.items()}
        for key in ("start", "from", "min", "start_year", "year_from", "earliest", "after"):
            if key in normalized:
                start = normalize_year(normalized[key])
                break
        for key in ("end", "to", "max", "end_year", "year_to", "latest", "before"):
            if key in normalized:
                end = normalize_year(normalized[key])
                break
    elif isinstance(value, list) and len(value) == 2:
        start, end = normalize_year(value[0]), normalize_year(value[1])
    else:
        text = clean_scalar(value)
        years = re.findall(r"(?<!\d)(?:1[0-9]{3}|20[0-9]{2}|21[0-9]{2})(?!\d)", text)
        if len(years) >= 2:
            start, end = years[0], years[1]
        elif len(years) == 1:
            if re.search(r"<=|≤|before|until|through|以前|截至", text, re.I):
                end = years[0]
            elif re.search(r">=|≥|after|from|since|以后|起", text, re.I):
                start = years[0]
            elif re.fullmatch(r"\s*\d{4}\s*", text):
                start = end = years[0]
    if not start and not end:
        return None
    if start and end and int(start) > int(end):
        return None
    return {"start_year": start, "end_year": end, "raw": value}


def year_outside_window(reference, query):
    window = parse_year_window(query.get("time_window"))
    if not window or not reference.get("year"):
        return None
    year = int(reference["year"])
    outside = ((window["start_year"] and year < int(window["start_year"])) or
               (window["end_year"] and year > int(window["end_year"])))
    return window if outside else None


def explicit_search_fields(value):
    if value in (None, "", [], {}):
        return None
    if isinstance(value, dict):
        normalized = {norm_key(k): v for k, v in value.items()}
        for key in ("include", "includes", "searched", "fields"):
            if key in normalized:
                return explicit_search_fields(normalized[key])
        included = [key for key, item in normalized.items() if as_bool(item) is True]
        return set(included) if included else set()
    if isinstance(value, list):
        return {norm_key(x) for x in value if clean_scalar(x)}
    return {norm_key(x) for x in re.split(r"[,;|\s]+", clean_scalar(value)) if x}


def query_identifier_target(reference, query):
    text = clean_scalar(query.get("query_text")).lower()
    if reference.get("doi"):
        for match in re.findall(r"10\.\d{4,9}/[^\s\"'<>]+", text):
            if normalize_doi(match) == reference["doi"]:
                return "doi"
    if reference.get("pmid"):
        for match in re.findall(r"(?:pmid|ext_id)\s*:?[ ]*(\d+)", text):
            if match == reference["pmid"]:
                return "pmid"
    return ""


def identifier_field_excluded(reference, query):
    target = query_identifier_target(reference, query)
    fields = explicit_search_fields(query.get("searched_fields"))
    if not target or fields is None:
        return None
    aliases = {"doi": {"doi", "doi_url", "article_doi"},
               "pmid": {"pmid", "pubmed_id", "ext_id", "pubmed_identifier"}}
    if fields & aliases[target]:
        return None
    return {"target_identifier": target, "target_value": reference[target],
            "explicit_searched_fields": sorted(fields)}


def raw_reference_tokens(reference):
    tokens = {reference["reference_id"]}
    tokens.update(value for value in strong_ids(reference).values() if value)
    for prov in reference.get("provenance", []):
        if prov.get("raw_record_id"):
            tokens.add(str(prov["raw_record_id"]))
    return tokens


def directed_toward(reference, query):
    if query.get("phase") != "supplemental":
        return False
    targets = query.get("target_reference_ids", [])
    if isinstance(targets, str):
        targets = [targets]
    if isinstance(targets, list) and raw_reference_tokens(reference) & {clean_scalar(x) for x in targets}:
        return True
    if query_identifier_target(reference, query):
        return True
    title = norm_text(reference.get("title"))
    return bool(title and title in norm_text(query.get("query_text")))


def attribute_residual_run(reference, query, observations):
    error = error_present(query)
    conflict_observations = [match for _, match in observations if match.get("conflict_decision")]
    outside = year_outside_window(reference, query)
    field_exclusion = identifier_field_excluded(reference, query)
    contributing = []
    if error:
        contributing.append("source_error")
    if conflict_observations:
        contributing.append("identity_conflict")
    if outside:
        contributing.append("time_window_excluded")
    if field_exclusion:
        contributing.append("identifier_field_excluded")
    if contributing:
        cause = contributing[0]
    elif query.get("has_response"):
        cause = "unattributed_local_nonmatch"
    else:
        cause = "unknown"
    if cause in {"source_error", "identity_conflict"}:
        evidence_mode = "observed"
    elif cause in {"time_window_excluded", "identifier_field_excluded"}:
        evidence_mode = "inferred_from_observed_fields"
    elif cause == "unattributed_local_nonmatch":
        evidence_mode = "observed_local_nonmatch_without_causal_inference"
    else:
        evidence_mode = "unknown"
    strengths = sorted({match["strength"] for _, match in observations})
    return {
        "run_uid": query["run_uid"], "query_id": query["query_id"], "phase": query["phase"],
        "query_text": query["query_text"], "source": query["source"],
        "searched_fields": query["searched_fields"], "time_window": query["time_window"],
        "response_status": query["response_status"], "error": query.get("error"),
        "response_observation": query["response_observation"], "empty_result": query["empty_result"],
        "candidate_locators": [hit["provenance"] for hit, _ in observations],
        "candidate_match_rules": [match["rule"] for _, match in observations],
        "evidence_strength": "candidate" if "candidate" in strengths else ("strict" if "strict" in strengths else "none"),
        "cause": cause, "contributing_causes": contributing, "evidence_mode": evidence_mode,
        "observed_facts": {"reference_year": reference.get("year") or None,
                           "parsed_time_window": outside,
                           "identifier_field_exclusion": field_exclusion,
                           "response_error_or_timeout": error,
                           "candidate_conflict_observed": bool(conflict_observations)},
        "inference_boundary": "time_window/identifier_field 仅由显式查询定义与参考元数据推断；source_error/identity_conflict 来自实际响应或候选。无命中不能推出数据库未收录。",
    }


def build_validation_report(ledger, queries, matrix_rows, repair, hits):
    """Recompute cross-artifact invariants; any failure must make the run partial."""
    checks = []

    def add(name, passed, details):
        checks.append({"name": name, "passed": bool(passed), "details": details})

    reference_ids = {reference["reference_id"] for reference in ledger if reference["eligible"]}
    run_uids = {query["run_uid"] for query in queries}
    matrix_errors = []
    for index, row in enumerate(matrix_rows):
        if row["reference_id"] not in reference_ids:
            matrix_errors.append("row %d unknown/ineligible reference_id=%s" % (index, row["reference_id"]))
        if row["run_uid"] not in run_uids:
            matrix_errors.append("row %d unknown run_uid=%s" % (index, row["run_uid"]))
    expected_pairs = {(reference_id, run_uid) for reference_id in reference_ids for run_uid in run_uids}
    observed_pairs = {(row["reference_id"], row["run_uid"]) for row in matrix_rows}
    if observed_pairs != expected_pairs:
        matrix_errors.append("matrix reference_id/run_uid pairs differ from the full eligible ledger × query grid")
    add("matrix_foreign_keys", not matrix_errors, matrix_errors)

    before = set(repair.get("before", {}).get("verified_reference_ids", []))
    after = set(repair.get("after", {}).get("verified_reference_ids", []))
    new_ids = set(repair.get("new_strict_reference_ids", []))
    delta_errors = []
    if after - before != new_ids:
        delta_errors.append("after-before != new_strict_reference_ids")
    if repair.get("delta_verified_hits") != len(new_ids):
        delta_errors.append("delta_verified_hits != len(new_strict_reference_ids)")
    if len(repair.get("repairs", [])) != len(new_ids):
        delta_errors.append("repairs count != len(new_strict_reference_ids)")
    add("after_before_new_ids", not delta_errors, delta_errors)

    owner_errors = []
    per_run = repair.get("per_run", [])
    for reference_id in sorted(new_ids):
        owners = [row["run_uid"] for row in per_run if row.get("delta", 0) >= 1 and reference_id in row.get("new_strict_reference_ids", [])]
        primary = [item for item in repair.get("repairs", []) if item.get("reference_id") == reference_id]
        if len(owners) != 1 or len(primary) != 1 or primary[0].get("run_uid") != owners[0]:
            owner_errors.append("%s owners=%s primary=%s" % (reference_id, owners, [x.get("run_uid") for x in primary]))
    add("repair_delta_owner", not owner_errors, owner_errors)

    residual = repair.get("residual", [])
    residual_ids = {item["reference_id"] for item in residual}
    expected_residual = reference_ids - after
    closure_by_id = {item["reference_id"]: item for item in repair.get("omission_closure", [])}
    closure_errors = []
    if residual_ids != expected_residual:
        closure_errors.append("residual IDs differ from eligible after misses")
    for item in residual:
        closure = closure_by_id.get(item["reference_id"])
        if closure is None:
            closure_errors.append(item["reference_id"] + " has no omission_closure row")
            continue
        for field in ("repair_run_uids", "repair_outcome", "closure_state", "blocker"):
            if item.get(field) != closure.get(field):
                closure_errors.append("%s residual/closure mismatch: %s" % (item["reference_id"], field))
    expected_closure = reference_ids - before
    if set(closure_by_id) != expected_closure:
        closure_errors.append("omission_closure IDs differ from eligible baseline misses")
    add("residual_closure_consistency", not closure_errors, closure_errors)

    hit_counts = {query["run_uid"]: 0 for query in queries}
    for hit in hits:
        run_uid = hit["query"]["run_uid"]
        if run_uid in hit_counts:
            hit_counts[run_uid] += 1
    query_errors = []
    for query in queries:
        run_uid = query["run_uid"]
        count = hit_counts.get(run_uid, 0)
        if query.get("returned_hit_count") != count:
            query_errors.append("%s returned_hit_count=%s global_hits=%d" % (run_uid, query.get("returned_hit_count"), count))
        if query.get("empty_result") and (count != 0 or query.get("strict_reference_ids")):
            query_errors.append("%s empty=true conflicts with hits/strict IDs" % run_uid)
        if query.get("has_response") and not error_present(query) and not query.get("join_ambiguous"):
            expected_empty = count == 0
            if query.get("empty_result") != expected_empty:
                query_errors.append("%s empty_result conflicts with global hits" % run_uid)
        if not query.get("has_response") and query.get("empty_result"):
            query_errors.append("%s has_response=false but empty_result=true" % run_uid)
    add("query_returned_empty_hits", not query_errors, query_errors)
    passed = all(check["passed"] for check in checks)
    return {"schema_version": "reference-audit-validation-v3.0", "status": "passed" if passed else "failed",
            "passed": passed, "checks": checks,
            "rule": "All checks are recomputed from the final ledger, query/hit bindings, matrix and repair register; any failure forces partial."}


def stable_json_hash(value):
    return hashlib.sha256(json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode("utf-8")).hexdigest()


def unique_stable(values):
    output = []
    for value in values:
        if value not in output:
            output.append(value)
    return output


def nonempty_rationale(value):
    """Human-review rationales are text, never coerced booleans or numbers."""
    return isinstance(value, str) and bool(value.strip())


def nonempty_evidence(value):
    """Accept a nonempty string or a real locator object, not scalar/container lookalikes."""
    if isinstance(value, str):
        return bool(value.strip())
    if not isinstance(value, dict) or not value:
        return False
    locator_keys = {"artifact", "source_file", "path", "locator", "json_locator", "page",
                    "page_number", "pages", "line", "row", "raw_record_id", "reference_id",
                    "run_uid", "candidate_uid", "review_uid", "query_definition_locator",
                    "query_text", "hit_provenance", "candidate_provenance", "provenance", "excerpt"}
    numeric_locators = {"page", "page_number", "line", "row"}
    for key, item in value.items():
        normalized = norm_key(key)
        if normalized not in locator_keys or item in (None, "", [], {}) or isinstance(item, bool):
            continue
        if isinstance(item, (int, float)) and normalized not in numeric_locators:
            continue
        return True
    return False


def load_review_overrides(work_dir):
    """Read Agent judgments only from work; never add them to original input sources."""
    path = work_dir / "review_overrides.json"
    empty = {"candidate_decisions": [], "review_decisions": []}
    if not path.exists():
        return empty, {"present": False, "role": "agent_review_input_not_original_input"}, []
    try:
        with path.open("r", encoding="utf-8-sig") as handle:
            data = json.load(handle)
        if not isinstance(data, dict):
            raise ValueError("root must be an object")
        candidate_decisions = data.get("candidate_decisions", [])
        review_decisions = data.get("review_decisions", [])
        if not isinstance(candidate_decisions, list) or not isinstance(review_decisions, list):
            raise ValueError("candidate_decisions and review_decisions must be arrays")
        normalized = {"candidate_decisions": candidate_decisions, "review_decisions": review_decisions}
        meta = {"present": True, "path": str(path), "sha256": sha256_file(path),
                "role": "agent_review_input_not_original_input",
                "candidate_decision_records": len(candidate_decisions),
                "review_decision_records": len(review_decisions)}
        return normalized, meta, []
    except (OSError, UnicodeError, json.JSONDecodeError, ValueError) as exc:
        return empty, {"present": True, "path": str(path), "role": "agent_review_input_not_original_input",
                       "parse_status": "error"}, ["review_overrides.json 未应用（解析/结构错误）：%s" % exc]


def normalize_relevance_value(value):
    if isinstance(value, bool):
        return "relevant" if value else "irrelevant"
    text = norm_key(value)
    aliases = {"known_relevant": "known_relevant", "relevant": "relevant", "include_relevant": "relevant",
               "irrelevant": "irrelevant", "not_relevant": "irrelevant", "exclude_irrelevant": "irrelevant",
               "not_assessed": "not_assessed", "unassessed": "not_assessed", "pending": "not_assessed"}
    return aliases.get(text, "")


def normalize_screening_decision(value):
    text = norm_key(value)
    return {"include": "include", "included": "include", "exclude": "exclude", "excluded": "exclude",
            "pending": "pending", "not_assessed": "pending"}.get(text, "")


def valid_candidate_decision(relevance_status, screening_decision, rationale, evidence_locator):
    valid_pairs = {("known_relevant", "include"), ("relevant", "include"),
                   ("irrelevant", "exclude"), ("not_assessed", "pending")}
    return ((relevance_status, screening_decision) in valid_pairs and
            nonempty_rationale(rationale) and nonempty_evidence(evidence_locator))


def candidate_uid_for_group(group):
    identity = {key: sorted({record[key] for record in group if record.get(key)})
                for key in ("doi", "pmid", "pmcid", "arxiv")}
    fingerprint = {"identifiers": identity,
                   "title_norms": sorted({record["title_norm"] for record in group if record.get("title_norm")}),
                   "versions": sorted({norm_text(record["version"]) for record in group if record.get("version")}),
                   "first_authors": sorted({record["first_author_norm"] for record in group if record.get("first_author_norm")}),
                   "years": sorted({record["year"] for record in group if record.get("year")})}
    return "CAND-" + stable_json_hash(fingerprint)[:24]


def build_candidate_screening(hits, cells, ledger, candidate_decisions):
    """Deduplicate observations without turning retrieval or identity match into relevance."""
    groups, _ = build_identity_groups(hits)
    reference_by_id = {reference["reference_id"]: reference for reference in ledger}
    observations_by_hit = {}
    for (reference_id, run_uid), observations in cells.items():
        for hit, match in observations:
            observations_by_hit.setdefault(hit["uid"], []).append((reference_id, run_uid, match))
    overrides_by_uid = {}
    issues = []
    candidate_uid_counts = {}
    for decision in candidate_decisions:
        if isinstance(decision, dict):
            candidate_uid = clean_scalar(decision.get("candidate_uid"))
            if candidate_uid:
                candidate_uid_counts[candidate_uid] = candidate_uid_counts.get(candidate_uid, 0) + 1
    duplicate_candidate_uids = {uid for uid, count in candidate_uid_counts.items() if count > 1}
    for index, decision in enumerate(candidate_decisions):
        locator = "review_overrides.json#candidate_decisions[%d]" % index
        if not isinstance(decision, dict):
            issues.append(locator + " 未应用：必须为 object。")
            continue
        candidate_uid = clean_scalar(decision.get("candidate_uid"))
        if not candidate_uid:
            issues.append(locator + " 未应用：缺 candidate_uid。")
            continue
        if candidate_uid in duplicate_candidate_uids:
            issues.append(locator + " 未应用：candidate_uid 重复；该 UID 的全部 override 均作废，候选保持 pending。")
            continue
        relevance = normalize_relevance_value(decision.get("relevance_status"))
        screening = normalize_screening_decision(decision.get("screening_decision"))
        rationale = decision.get("rationale")
        evidence = decision.get("evidence_locator")
        if not valid_candidate_decision(relevance, screening, rationale, evidence):
            issues.append(locator + " 未应用：relevance/decision 非法或不一致，或 rationale/evidence_locator 不是非空字符串/有效定位对象。")
            continue
        overrides_by_uid[candidate_uid] = {"relevance_status": relevance, "screening_decision": screening,
                                           "rationale": rationale.strip(), "evidence_locator": evidence,
                                           "decision_source": locator}

    candidates = []
    for group in groups:
        records = [record for record in hits if record["provenance"] in group["provenance"]]
        candidate_uid = candidate_uid_for_group(records)
        matched = {}
        for record in records:
            for reference_id, run_uid, match in observations_by_hit.get(record["uid"], []):
                item = matched.setdefault(reference_id, {"reference_id": reference_id, "strengths": set(),
                                                         "rules": set(), "run_uids": set(), "evidence": []})
                item["strengths"].add(match["strength"])
                item["rules"].add(match["rule"])
                item["run_uids"].add(run_uid)
                item["evidence"].append({"run_uid": run_uid, "match_strength": match["strength"],
                                         "match_rule": match["rule"], "evidence": match["evidence"],
                                         "provenance": record["provenance"]})
        reference_matches = []
        for reference_id, item in matched.items():
            strength = "strict" if "strict" in item["strengths"] else "candidate"
            reference_matches.append({"reference_id": reference_id, "match_strength": strength,
                                      "match_rules": sorted(item["rules"]), "run_uids": sorted(item["run_uids"]),
                                      "evidence": sorted(item["evidence"], key=lambda x: stable_json_hash(x))})
        reference_matches.sort(key=lambda x: x["reference_id"])
        strict_ids = [item["reference_id"] for item in reference_matches if item["match_strength"] == "strict"]
        candidate_ids = [item["reference_id"] for item in reference_matches if item["match_strength"] == "candidate"]
        match_status = "strict" if strict_ids else ("candidate" if candidate_ids else "no_match")
        provenance_items = unique_stable([record["provenance"] for record in records])
        candidate = {
            "candidate_uid": candidate_uid,
            "doi": next((r["doi"] for r in records if r["doi"]), ""),
            "pmid": next((r["pmid"] for r in records if r["pmid"]), ""),
            "pmcid": next((r["pmcid"] for r in records if r["pmcid"]), ""),
            "arxiv": next((r["arxiv"] for r in records if r["arxiv"]), ""),
            "title": next((r["title"] for r in records if r["title"]), ""),
            "authors": next((r["authors_display"] for r in records if r["authors_display"]), ""),
            "year": next((r["year"] for r in records if r["year"]), ""),
            "abstract": next((r["abstract"] for r in records if r.get("abstract")), None),
            "abstract_provenance": [r["provenance"] for r in records if r.get("abstract")],
            "title_variants": group["title_variants"], "versions": group["versions"],
            "sources": sorted({r["provenance"]["source_file"] for r in records}),
            "query_sources": sorted({r["query"]["source"] for r in records if r["query"].get("source")}),
            "run_uids": sorted({r["query"]["run_uid"] for r in records}),
            "provenance": provenance_items,
            "reference_ids": [item["reference_id"] for item in reference_matches],
            "strict_reference_ids": strict_ids, "candidate_reference_ids": candidate_ids,
            "match_status": match_status, "reference_matches": reference_matches,
            "identity_status": group["identity_status"],
            "identity_conflict": bool(group["unresolved_reasons"]),
            "identity_conflict_reasons": group["unresolved_reasons"],
            "identity_variant_count": group["identity_variant_count"],
            "relevance_status": "not_assessed", "screening_decision": "pending",
            "relevance_basis": "not_assessed_query_hit_is_not_relevance_evidence",
            "rationale": "未进行主题相关性复核；query hit/no match 均不自动决定相关性。",
            "evidence_locator": provenance_items, "audit_priority": "normal", "review_status": "pending",
            "decision_source": "default_not_assessed",
        }
        # Legacy display keys remain, while run_uids/provenance carry the complete aggregate.
        candidate["run_uid"] = candidate["run_uids"][0] if candidate["run_uids"] else ""
        candidate["query_id"] = next((r["query"]["query_id"] for r in records if r["query"]["run_uid"] == candidate["run_uid"]), "")
        candidate["phase"] = next((r["query"]["phase"] for r in records if r["query"]["run_uid"] == candidate["run_uid"]), "")
        if strict_ids:
            reasons = [reference_by_id[ref_id]["inclusion_reason"] for ref_id in strict_ids if ref_id in reference_by_id]
            reference_prov = [prov for ref_id in strict_ids if ref_id in reference_by_id
                              for prov in reference_by_id[ref_id].get("provenance", [])]
            candidate.update({"relevance_status": "known_relevant", "screening_decision": "include",
                              "relevance_basis": "frozen_reference_inclusion_reason",
                              "rationale": " | ".join(unique_stable(reasons)),
                              "evidence_locator": unique_stable(provenance_items + reference_prov),
                              "audit_priority": "low", "review_status": "not_required_known_reference",
                              "decision_source": "frozen_known_reference_strict_match"})
        elif group["unresolved_reasons"] or match_status == "candidate":
            candidate["audit_priority"] = "high"
        if not strict_ids:
            raw_decisions = []
            for record in records:
                raw_relevance = record.get("raw_relevance")
                raw_screening = record.get("raw_screening_decision")
                rationale = record.get("raw_screening_rationale")
                if raw_relevance in (None, "") and raw_screening in (None, ""):
                    continue
                relevance = normalize_relevance_value(raw_relevance) if raw_relevance not in (None, "") else ""
                screening = normalize_screening_decision(raw_screening) if raw_screening not in (None, "") else ""
                if relevance and not screening:
                    screening = {"known_relevant": "include", "relevant": "include", "irrelevant": "exclude",
                                 "not_assessed": "pending"}.get(relevance, "")
                if screening and not relevance:
                    relevance = {"include": "relevant", "exclude": "irrelevant", "pending": "not_assessed"}.get(screening, "")
                evidence = record.get("raw_evidence_locator") if nonempty_evidence(record.get("raw_evidence_locator")) else record["provenance"]
                if valid_candidate_decision(relevance, screening, rationale, evidence):
                    raw_decisions.append({"relevance_status": relevance, "screening_decision": screening,
                                          "rationale": rationale.strip(), "evidence_locator": evidence,
                                          "decision_source": "input_record:%s:%s" % (record["provenance"]["source_file"], record["provenance"]["locator"])})
                else:
                    issues.append("候选原始显式筛选判断未应用（值不完整/非法）：%s:%s" %
                                  (record["provenance"]["source_file"], record["provenance"]["locator"]))
            distinct_raw = unique_stable(raw_decisions)
            if len(distinct_raw) == 1:
                candidate.update(distinct_raw[0])
                candidate["relevance_basis"] = "explicit_input_record_screening_decision"
                candidate["review_status"] = "pending" if candidate["screening_decision"] == "pending" else "reviewed"
            elif len(distinct_raw) > 1:
                issues.append(candidate_uid + " 的原始筛选判断彼此冲突；保持 not_assessed/pending。")
        override = overrides_by_uid.get(candidate_uid)
        if override and not strict_ids:
            candidate.update(override)
            candidate["relevance_basis"] = "agent_review_override"
            candidate["review_status"] = "pending" if override["screening_decision"] == "pending" else "reviewed"
        elif override and strict_ids:
            issues.append(candidate_uid + " 的 candidate override 未应用：冻结参考 strict 命中保留 known_relevant/include。")
        candidates.append(candidate)
    known_uids = {candidate["candidate_uid"] for candidate in candidates}
    for candidate_uid in sorted(set(overrides_by_uid) - known_uids):
        issues.append("candidate override 未应用：未知 candidate_uid=" + candidate_uid)
    candidates.sort(key=lambda item: item["candidate_uid"])
    decision_counts = {}
    relevance_counts = {}
    review_counts = {}
    for candidate in candidates:
        for field, counts in (("screening_decision", decision_counts), ("relevance_status", relevance_counts),
                              ("review_status", review_counts)):
            value = candidate[field]
            counts[value] = counts.get(value, 0) + 1
    pending = sum(candidate["screening_decision"] == "pending" for candidate in candidates)
    screening_status = "not_applicable" if not candidates else ("complete" if pending == 0 else "pending")
    summary = {"total": len(candidates), "total_candidates": len(candidates), "decision_counts": decision_counts,
               "status_counts": relevance_counts, "relevance_status_counts": relevance_counts,
               "review_status_counts": review_counts, "pending": pending, "pending_count": pending}
    artifact = {"notice": "", "screening_status": screening_status, "candidate_screening_summary": summary,
                "candidates": candidates, "screening_results": candidates,
                "rule": "Strict frozen-reference matches may be known_relevant/include. Every other hit defaults to not_assessed/pending unless an explicit sourced input decision or valid Agent override exists; query hit/no-match never decides relevance."}
    return candidates, summary, screening_status, artifact, issues


def review_sample_uid(stratum, target):
    return "REV-" + stable_json_hash({"stratum": stratum, "target": target})[:24]


def build_review_register(sources, matrix_rows, repair, review_decisions):
    seed = stable_json_hash([{"path": source["path"], "sha256": source["sha256"]} for source in sources])
    pools = {name: [] for name in ("strict", "candidate", "no_match", "identity_conflict",
                                   "time_field_source_error", "repair_delta")}

    def matrix_sample(row, stratum, decision):
        target = {"reference_id": row["reference_id"], "run_uid": row["run_uid"]}
        return {"review_uid": review_sample_uid(stratum, target), "stratum": stratum, "script_decision": decision,
                "reference_id": row["reference_id"], "run_uid": row["run_uid"],
                "evidence_locator": {"artifact": "hit_matrix.csv", "reference_id": row["reference_id"],
                                     "run_uid": row["run_uid"], "query_definition_locator": row.get("definition_locator", ""),
                                     "query_text": row.get("query_text", ""), "hit_provenance": row.get("hit_locations", [])},
                "_sort_target": target}

    directed_no_match_pairs = {(reference_id, run["run_uid"]) for run in repair.get("per_run", [])
                               for reference_id in run.get("directed_reference_ids", [])}
    for row in matrix_rows:
        if row["match_strength"] == "strict":
            pools["strict"].append(matrix_sample(row, "strict", "strict"))
        elif row["match_strength"] == "candidate":
            pools["candidate"].append(matrix_sample(row, "candidate", "candidate"))
        elif row.get("phase") == "baseline" or (row["reference_id"], row["run_uid"]) in directed_no_match_pairs:
            pools["no_match"].append(matrix_sample(row, "no_match", "no_match"))
        if row["match_strength"] == "candidate" and ("conflict" in row.get("match_rule", "") or row.get("identity_status") == "unresolved"):
            pools["identity_conflict"].append(matrix_sample(row, "identity_conflict", "identity_conflict"))
    for residual_index, residual in enumerate(repair.get("residual", [])):
        for attribution_index, attribution in enumerate(residual.get("per_query_attribution", [])):
            cause = attribution["cause"]
            if cause not in {"time_window_excluded", "identifier_field_excluded", "source_error"}:
                continue
            target = {"reference_id": residual["reference_id"], "run_uid": attribution["run_uid"], "cause": cause}
            pools["time_field_source_error"].append({
                "review_uid": review_sample_uid("time_field_source_error", target), "stratum": "time_field_source_error",
                "script_decision": cause, "reference_id": residual["reference_id"], "run_uid": attribution["run_uid"],
                "evidence_locator": {"artifact": "repair_register.json",
                                     "locator": "residual[%d].per_query_attribution[%d]" % (residual_index, attribution_index),
                                     "candidate_provenance": attribution.get("candidate_locators", [])},
                "_sort_target": target})
    for index, item in enumerate(repair.get("repairs", [])):
        target = {"reference_id": item["reference_id"], "run_uid": item["run_uid"]}
        pools["repair_delta"].append({"review_uid": review_sample_uid("repair_delta", target), "stratum": "repair_delta",
                                      "script_decision": "repair_delta", "reference_id": item["reference_id"],
                                      "run_uid": item["run_uid"],
                                      "evidence_locator": {"artifact": "repair_register.json", "locator": "repairs[%d]" % index,
                                                           "provenance": item.get("provenance")}, "_sort_target": target})
    samples = []
    for stratum in ("strict", "candidate", "no_match", "identity_conflict", "time_field_source_error", "repair_delta"):
        ranked = sorted(pools[stratum], key=lambda item: stable_json_hash({"seed": seed, "review_uid": item["review_uid"]}))
        for item in ranked[:2]:
            item.pop("_sort_target", None)
            item["selection_rule"] = "sha256(input source path+hash seed + review_uid) stable ordering; at most 2 per stratum; global cap 12"
            item.update({"reviewer_label": None, "agreement": None, "rationale": None,
                         "reviewer_evidence_locator": None, "review_status": "pending", "decision_source": None})
            samples.append(item)
    samples = samples[:12]
    by_uid = {sample["review_uid"]: sample for sample in samples}
    issues = []
    review_uid_counts = {}
    for decision in review_decisions:
        if isinstance(decision, dict):
            review_uid = clean_scalar(decision.get("review_uid"))
            if review_uid:
                review_uid_counts[review_uid] = review_uid_counts.get(review_uid, 0) + 1
    duplicate_review_uids = {uid for uid, count in review_uid_counts.items() if count > 1}
    valid_labels = {"strict", "candidate", "no_match", "identity_conflict", "time_window_excluded",
                    "identifier_field_excluded", "source_error", "repair_delta"}
    for index, decision in enumerate(review_decisions):
        locator = "review_overrides.json#review_decisions[%d]" % index
        if not isinstance(decision, dict):
            issues.append(locator + " 未应用：必须为 object。")
            continue
        review_uid = clean_scalar(decision.get("review_uid"))
        if not review_uid:
            issues.append(locator + " 未应用：未知/缺失 review_uid。")
            continue
        if review_uid in duplicate_review_uids:
            issues.append(locator + " 未应用：review_uid 重复；该 UID 的全部 override 均作废，抽样保持 pending。")
            continue
        if review_uid not in by_uid:
            issues.append(locator + " 未应用：未知/缺失 review_uid。")
            continue
        label = clean_scalar(decision.get("reviewer_label"))
        rationale = decision.get("rationale")
        evidence = decision.get("evidence_locator")
        if label not in valid_labels or not nonempty_rationale(rationale) or not nonempty_evidence(evidence):
            issues.append(locator + " 未应用：reviewer_label 非法，或 rationale/evidence_locator 不是非空字符串/有效定位对象。")
            continue
        sample = by_uid[review_uid]
        sample.update({"reviewer_label": label, "agreement": label == sample["script_decision"],
                       "rationale": rationale.strip(), "reviewer_evidence_locator": evidence,
                       "review_status": "reviewed", "decision_source": locator})
    reviewed = sum(sample["review_status"] == "reviewed" for sample in samples)
    agree = sum(sample["agreement"] is True for sample in samples)
    disagree = sum(sample["agreement"] is False for sample in samples)
    summary = {"selected": len(samples), "reviewed": reviewed, "agree": agree, "disagree": disagree,
               "observed_agreement": ratio(agree, reviewed), "inter_reviewer_agreement": None,
               "review_status": "not_applicable" if not samples else ("complete" if reviewed == len(samples) else "pending"),
               "agreement_definition": "reviewer_label versus script_decision; not inter-reviewer agreement"}
    register = {"notice": "", "selection_rule": {"seed_sha256": seed,
                "ordering": "stable SHA-256 ordering within six strata", "max_per_stratum": 2, "max_total": 12,
                "strata": ["strict", "candidate", "no_match", "identity_conflict", "time_field_source_error", "repair_delta"],
                "no_match_pool": "baseline cells only, plus supplemental cells directed_toward that reference; unrelated supplemental cells excluded",
                "sampling_not_exhaustive": True},
                "samples": samples, "review_summary": summary}
    return register, summary, issues


def build_repair_plan(repair, ledger, queries, work_dir):
    reference_by_id = {reference["reference_id"]: reference for reference in ledger}
    plans = []
    for index, closure in enumerate(repair.get("omission_closure", []), 1):
        reference = reference_by_id[closure["reference_id"]]
        if reference.get("doi"):
            query_text = 'doi:"%s"' % reference["doi"]
            query_type = "normalized_doi_exact"
        elif reference.get("pmid"):
            query_text = 'pmid:"%s"' % reference["pmid"]
            query_type = "normalized_pmid_exact"
        elif reference.get("title"):
            query_text = 'title:"%s"' % reference["title"].replace('"', "'")
            query_type = "full_exact_title"
        else:
            query_text = ""
            query_type = "identity_metadata_required"
        plan_uid = "PLAN-" + stable_json_hash({"reference_id": reference["reference_id"], "query": query_text})[:24]
        directed = [query for query in queries if query["run_uid"] in closure.get("repair_run_uids", [])]
        actual = [query for query in directed if query.get("has_response")]
        response_path = work_dir / "audit_input" / "materials" / "repair_responses" / (plan_uid + ".json")
        raw_ids = sorted({prov["raw_record_id"] for prov in reference.get("provenance", []) if prov.get("raw_record_id")})
        plans.append({"plan_uid": plan_uid, "reference_id": reference["reference_id"], "title": reference["title"],
                      "query_type": query_type, "query": query_text or None,
                      "target_reference_ids": [reference["reference_id"]] + raw_ids,
                      "phase": "supplemental", "suggested_phase": "supplemental", "suggested_iteration": str(index),
                      "response_work_path": str(response_path), "work_path": str(response_path),
                      "executed": bool(actual), "status": "executed" if actual else "planned",
                      "outcome": closure["repair_outcome"] if actual else "planned",
                      "run_uids": closure.get("repair_run_uids", []),
                      "closure": {"repair_outcome": closure["repair_outcome"], "closure_state": closure["closure_state"],
                                  "blocker": closure.get("blocker")},
                      "handoff_rule": "Copy original inputs to work_dir/audit_input, save only an actual local-interface response at response_work_path as canonical query JSON, then rerun with --input work_dir/audit_input; this plan is never an executed response."})
    return {"notice": "", "plans": plans, "plan_count": len(plans),
            "rule": "One stable plan per baseline miss; planned means no actual response. Directed run_uids and closure are linked when present."}


def build_user_conclusion(core_status, coverage, repair, screening_summary, screening_status, review_summary, ledger,
                          repair_plan=None):
    reference_by_id = {reference["reference_id"]: reference for reference in ledger}
    new_titles = ["%s %s" % (ref_id, reference_by_id.get(ref_id, {}).get("title", ""))
                  for ref_id in repair.get("new_strict_reference_ids", [])]
    residual_text = "无 residual" if not repair.get("residual") else "；".join(
        "%s=%s/%s" % (item["reference_id"], item["repair_outcome"], item["closure_state"])
        for item in repair.get("residual", []))
    open_residuals = [item for item in repair.get("residual", []) if item["closure_state"] == "open" or item.get("blocker")]
    unresolved = [item for item in repair.get("residual", []) if item.get("identity_status") == "unresolved"]
    if unresolved:
        next_step = "下一步：先人工解决 residual 的身份冲突，再重跑；不得用候选或补检计划替代身份裁决。"
    elif open_residuals:
        open_ids = {item["reference_id"] for item in open_residuals}
        plans = [plan for plan in (repair_plan or {}).get("plans", []) if plan.get("reference_id") in open_ids]
        planned = [plan for plan in plans if not plan.get("executed")]
        failed = [plan for plan in plans if plan.get("executed") and plan.get("closure", {}).get("blocker")]
        other_executed = [plan for plan in plans if plan.get("executed") and plan not in failed]
        steps = []
        if planned:
            steps.append("对 executed=false 的计划 %s 仅通过实际本地接口补检，把真实响应保存到 response_work_path 后重跑" %
                         "、".join(plan["plan_uid"] for plan in planned))
        if failed:
            steps.append("对已执行但失败的现有计划 %s 按 blocker 重试或更换实际本地接口，沿用原 plan_uid 关联真实响应后重跑；executed 仍为 true，不得改写成未执行或伪造成功" %
                         "、".join(plan["plan_uid"] for plan in failed))
        if other_executed:
            steps.append("对现有计划 %s 按 closure/blocker 补充真实本地证据并沿用 plan_uid 重跑；不得伪造成功" %
                         "、".join(plan["plan_uid"] for plan in other_executed))
        next_step = "下一步：" + "；".join(steps) + "。" if steps else "下一步：处理 residual blocker 后重跑，不得把建议算作已执行。"
    elif screening_status == "pending":
        next_step = "下一步：仅复核 candidate_screening.json 中 pending 候选，将含 rationale/evidence_locator 的判断写入 work_dir/review_overrides.json 后重跑。"
    elif review_summary.get("review_status") == "pending":
        next_step = "下一步：仅复核 review_register.json 中 pending 抽样，将 reviewer_label/rationale/evidence_locator 写入 review_overrides.json 后重跑。"
    elif core_status == "complete":
        next_step = "下一步：无需泛化补检；保留冻结分母和本次 empty/candidate/nonmatching 实际闭环证据。"
    else:
        next_step = "下一步：处理 result.json.uncertainty 中的核心 blocker 后重跑；screening/review 不替代核心覆盖证据。"
    return ("冻结分母=%d；strict before=%d/%d，after=%d/%d；实际新增命中文献=%s；残余=%d（%s）。"
            "candidate screening=%s，pending=%d；reviewer-vs-script agreement=%s（reviewed=%d/%d，非 inter-reviewer）。%s") % (
                coverage["denominator"], coverage["before"]["strict"]["numerator"], coverage["denominator"],
                coverage["after"]["strict"]["numerator"], coverage["denominator"], "、".join(new_titles) or "无",
                coverage["after"]["residual_count"], residual_text, screening_status, screening_summary.get("pending", 0),
                "null" if review_summary.get("observed_agreement") is None else "%.6f" % review_summary["observed_agreement"],
                review_summary.get("reviewed", 0), review_summary.get("selected", 0), next_step)


def fmt(value):
    return "null" if value is None else ("%.6f" % value)


def md(value):
    return clean_scalar(value).replace("|", "\\|").replace("\n", " ") if not isinstance(value, (dict, list)) else json.dumps(value, ensure_ascii=False).replace("|", "\\|")


def render_report(result, ledger, queries, matrix_rows, repair, identity):
    coverage = result["coverage"]
    notice = result.get("notice")
    lines = []
    if notice:
        lines.extend(["# %s" % notice, "", "> 本报告仅演示可复跑计算，不代表任何正式案例、真实数据库覆盖或全文核阅。", ""])
    lines.extend(["# Reference-set integrity v3 / 检索覆盖率与遗漏审计", "",
                  "- case_id: `%s`" % result["case_id"], "- coverage status: **%s**" % result["status"],
                  "- screening_status: **%s**（独立于核心覆盖状态）" % result.get("screening_status", "not_applicable"),
                  "- review_status: **%s**（reviewer-vs-script；独立于核心覆盖状态）" % result.get("review_summary", {}).get("review_status", "not_applicable"),
                  "- user_conclusion: %s" % result.get("user_conclusion", "早期 partial，尚未生成结论。"),
                  "- identity rules: `%s`" % RULE_VERSION,
                  "- 严格口径：verified unique works / frozen eligible unique works；未决身份留在分母但严格命中固定为 0。",
                  "- 敏感性下界使用 denominator_upper_bound；同簇冲突变体可能扩大真实分母，兼容重复不扩大。",
                  "- raw_naive 仅是对照：原始候选观察数（含重复与近似候选）/ 同一冻结分母，可能大于 1，不能作为正式覆盖率。", ""])
    before, after = coverage["before"], coverage["after"]
    lines.extend(["## 可复算结果", "", "| 指标 | 分子 | 分母 | 覆盖率 |", "|---|---:|---:|---:|",
                  "| strict before | %d | %d | %s |" % (before["strict"]["numerator"], coverage["denominator"], fmt(before["strict"]["coverage"])),
                  "| strict after | %d | %d | %s |" % (after["strict"]["numerator"], coverage["denominator"], fmt(after["strict"]["coverage"])),
                  "| raw_naive before（非正式） | %d | %d | %s |" % (before["raw_naive"]["numerator"], coverage["denominator"], fmt(before["raw_naive"]["coverage"])),
                  "| raw_naive after（非正式） | %d | %d | %s |" % (after["raw_naive"]["numerator"], coverage["denominator"], fmt(after["raw_naive"]["coverage"])),
                  "| after coverage lower bound（上分母敏感性） | %d | %d | %s |" % (after["strict"]["numerator"], coverage["denominator_upper_bound"], fmt(coverage["coverage_lower_bound"])), "",
                  "补检净增严格命中：**%d**；补检后残余：**%d**。`after-before` 等于唯一新增 strict ID 集。" % (coverage["delta_verified_hits"], after["residual_count"]), "",
                  "候选主题筛选与核心覆盖分离：total=%d，pending=%d；抽检 selected=%d，reviewed=%d，agree=%d，disagree=%d，observed_agreement=%s，inter_reviewer_agreement=null。" % (
                      result.get("candidate_screening_summary", {}).get("total", 0), result.get("candidate_screening_summary", {}).get("pending", 0),
                      result.get("review_summary", {}).get("selected", 0), result.get("review_summary", {}).get("reviewed", 0),
                      result.get("review_summary", {}).get("agree", 0), result.get("review_summary", {}).get("disagree", 0),
                      fmt(result.get("review_summary", {}).get("observed_agreement"))), ""])
    lines.extend(["## 查询与逐条证据", "", "run_uid 由 source + phase + iteration + query_id 生成；定义与分离响应合并，同名 query_id 跨 phase 不串账。空结果不证明数据库未收录。", "",
                  "| run_uid | query_id | phase | source | response | empty | strict IDs | repeat IDs | candidate-only IDs | query |", "|---|---|---|---|---|---|---|---|---|---|"])
    for query in queries:
        values = [query.get("run_uid"), query.get("query_id"), query.get("phase"), query.get("source"),
                  query.get("response_status"), query.get("empty_result"), ",".join(query.get("strict_reference_ids", [])),
                  ",".join(query.get("repeat_reference_ids", [])), ",".join(query.get("candidate_only_reference_ids", [])),
                  query.get("query_text")]
        lines.append("| " + " | ".join(md(x) for x in values) + " |")
    lines.extend(["", "## 冻结参考逐条状态", "", "| reference | DOI/PMID | identity | usable flags | before | after | 结论 |", "|---|---|---|---|---:|---:|---|"])
    before_ids = set(repair["before"]["verified_reference_ids"])
    after_ids = set(repair["after"]["verified_reference_ids"])
    for ref in ledger:
        if not ref["eligible"]:
            conclusion = "显式排除：" + ref["exclusion_reason"]
        elif ref["reference_id"] not in after_ids:
            residual = next((item for item in repair.get("residual", []) if item["reference_id"] == ref["reference_id"]), None)
            if residual and residual["closure_state"] != "open" and not residual.get("blocker"):
                conclusion = "残余但已有实际闭环：%s/%s；不泛化建议补检" % (residual["repair_outcome"], residual["closure_state"])
            else:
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
    lines.extend(["", "## 补检登记与逐遗漏闭环", "", "| reference | outcome | closure | blocker | directed repair_run_uids |", "|---|---|---|---|---|"])
    for item in repair.get("omission_closure", []):
        lines.append("| %s | %s | %s | %s | %s |" % (item["reference_id"], item["repair_outcome"],
                     item["closure_state"], md(item.get("blocker")), md(", ".join(item.get("repair_run_uids", [])))))
    if repair["repairs"]:
        lines.append("")
        for item in repair["repairs"]:
            lines.append("- `%s`：`%s` / `%s` / `%s`；delta=1；证据：%s" %
                         (item["reference_id"], item["run_uid"], item["query_id"], item["match_rule"], md(item["evidence"])))
    else:
        lines.extend(["", "- 无经验证的新覆盖增量。重复确认、空补检和近似候选均在 per_run 以 delta=0 留账。"])
    if result["missed_references"]:
        lines.extend(["", "## 逐残余原因与证据入口", "",
                      "以下 cause 是逐 run 归因；observed 与 inferred 边界见各项 evidence_mode/inference_boundary。完整字段见 `repair_register.json.residual` 与 `result.json.missed_references`。", ""])
        for index, residual in enumerate(result["missed_references"]):
            lines.extend(["### %s %s" % (residual["reference_id"], residual["title"]), "",
                          "- repair_outcome: `%s`；closure_state: `%s`；blocker: `%s`" %
                          (residual["repair_outcome"], residual["closure_state"], residual.get("blocker")),
                          "- 证据入口：`repair_register.json#residual[%d].per_query_attribution`" % index, "",
                          "| run_uid | query_id | cause | evidence_mode | strength | response | candidate locators |", "|---|---|---|---|---|---|---|"])
            directed_uids = set(residual.get("repair_run_uids", []))
            expanded = [item for item in residual["per_query_attribution"] if
                        item["run_uid"] in directed_uids or item.get("candidate_locators") or
                        item["cause"] in {"source_error", "time_window_excluded", "identifier_field_excluded", "identity_conflict"}]
            if not expanded:
                lines.append("| - | - | 无 directed/候选/错误/time-field 展开项 | - | - | - | 完整底稿见上述 JSON 入口 |")
            for attribution in expanded:
                locators = ["%s:%s" % (p["source_file"], p["locator"]) for p in attribution["candidate_locators"]]
                lines.append("| %s | %s | %s | %s | %s | %s | %s |" %
                             (attribution["run_uid"], attribution["query_id"], attribution["cause"],
                              attribution["evidence_mode"], attribution["evidence_strength"],
                              md(attribution["response_status"]), md("; ".join(locators))))
            lines.append("- 其余未展开 run 不重复铺陈；完整逐 run 底稿仍保留在上述 JSON 入口。")
            lines.append("")
    lines.extend(["## 身份与可用性", "",
                  "identity_decisions.json 记录 %d 条决策；共享强标识的冲突变体保留为一个 unresolved cluster 和全部 title_variants/provenance；同标题不同 DOI 仍分开。撤稿和全文不可用仅作 usability 标志，除非案例显式排除。" % len(identity["decisions"]), ""])
    if result["uncertainty"]:
        lines.extend(["", "## 不确定性 / 限制", ""] + ["- " + item for item in result["uncertainty"]])
    lines.extend(["", "## 复核入口", "",
                  "1. 用 denominator_manifest.json 中输入 SHA-256、原始 provenance 和计数重冻结分母；检查上分母敏感性。",
                  "2. 在 hit_matrix.csv 按 reference_id/run_uid 复核 match_rule；不得用 query_id 合并不同 run。",
                  "3. 检查 strict after = strict before + delta_verified_hits，且 after-before 等于唯一新增 strict ID 集。",
                  "4. 逐 residual 检查 per_query_attribution 与 directed supplemental 闭环，不能把建议当已执行。",
                  "5. 检查 result.json.validation_report 的外键、delta 所有者、residual/closure 和 query/hit 一致性；任何失败均为 partial。",
                  "6. 检查 result.json.contract_mapping_report 的 type_valid/nested_errors；Agent 必须按真实语义处理失败字段并记录 change_log。", ""])
    return "\n".join(lines)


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
    change_log = ["启动：只扫描本地输入；未联网、未直接解析 PDF、未生成远程覆盖结论。"]
    case = {}
    case_id = "unknown_case"
    sources = []
    notice = ""
    requested_fields = []
    output_contract = None
    contract_schemas = {}
    validation_report = {"schema_version": "reference-audit-validation-v3.0", "status": "not_run", "passed": False, "checks": []}
    ledger = []
    identity = {"rule_version": RULE_VERSION, "decisions": []}
    queries = []
    repair = {"before": {"verified_reference_ids": []}, "after": {"verified_reference_ids": []},
              "repairs": [], "non_delta_supplemental_evidence": [], "per_run": [],
              "omission_closure": [], "residual": []}
    matrix_rows = []
    candidates = []
    candidate_screening_summary = {"total": 0, "total_candidates": 0, "decision_counts": {}, "status_counts": {},
                                   "relevance_status_counts": {}, "review_status_counts": {}, "pending": 0, "pending_count": 0}
    screening_status = "not_applicable"
    candidate_screening_artifact = {"screening_status": screening_status,
                                    "candidate_screening_summary": candidate_screening_summary, "candidates": [], "screening_results": []}
    review_summary = {"selected": 0, "reviewed": 0, "agree": 0, "disagree": 0, "observed_agreement": None,
                      "inter_reviewer_agreement": None, "review_status": "not_applicable"}
    review_register = {"samples": [], "review_summary": review_summary}
    repair_plan = {"plans": [], "plan_count": 0}
    user_conclusion = "早期 partial：尚未完成身份冻结、候选筛选和抽检登记。"
    overrides = {"candidate_decisions": [], "review_decisions": []}
    overrides_meta = {"present": False, "role": "agent_review_input_not_original_input"}
    status = "partial"
    coverage = {"denominator": 0, "denominator_upper_bound": 0, "coverage_lower_bound": None,
                "delta_verified_hits": 0,
                "before": {"strict": metric_block(0, 0), "raw_naive": metric_block(0, 0), "residual_count": 0},
                "after": {"strict": metric_block(0, 0), "raw_naive": metric_block(0, 0), "residual_count": 0}}

    def build_result():
        summary = "strict before=%s; strict after=%s; denominator=%d; residual=%d; delta=%d; status=%s" % (
            fmt(coverage["before"]["strict"]["coverage"]), fmt(coverage["after"]["strict"]["coverage"]),
            coverage["denominator"], coverage["after"]["residual_count"], coverage["delta_verified_hits"], status)
        result = {
            "case_id": case_id, "status": status, "notice": notice,
            "coverage": coverage, "missed_references": repair.get("residual", []),
            "unresolved_identities": [{"reference_id": r["reference_id"], "reasons": r["unresolved_reasons"],
                                       "title_variants": r.get("title_variants", []),
                                       "provenance": r["provenance"]} for r in ledger if r["eligible"] and r["identity_status"] == "unresolved"],
            "sources": sources, "uncertainty": list(dict.fromkeys(uncertainty)), "change_log": change_log,
            "queries": queries, "candidates": candidates, "candidate_screening": candidates,
            "screening_results": candidates, "candidate_screening_summary": candidate_screening_summary,
            "screening_status": screening_status, "review_register": review_register, "review_summary": review_summary,
            "review_status": review_summary.get("review_status", "not_applicable"),
            "repair_plan": repair_plan, "user_conclusion": user_conclusion,
            "supplemental_queries": [q for q in queries if q.get("phase") == "supplemental"],
            "summary": summary, "identity_decisions": identity, "repair_register": repair,
            "output_contract": output_contract, "validation_report": validation_report,
            "artifacts": {name: str(output_dir / filename) for name, filename in (
                ("coverage_report", "coverage_report.md"), ("reference_ledger", "reference_ledger.json"),
                ("denominator_manifest", "denominator_manifest.json"), ("identity_decisions", "identity_decisions.json"),
                ("hit_matrix", "hit_matrix.csv"), ("repair_register", "repair_register.json"),
                ("candidate_screening", "candidate_screening.json"), ("review_register", "review_register.json"),
                ("repair_plan", "repair_plan.json"), ("review_summary", "review_register.json#review_summary"))},
            "contract_fields_emitted": requested_fields,
        }
        canonical = dict(result)
        canonical.update({"reference_ledger": str(output_dir / "reference_ledger.json"),
                          "denominator_manifest": str(output_dir / "denominator_manifest.json"),
                          "identity_decisions": identity, "hit_matrix": str(output_dir / "hit_matrix.csv"),
                          "repair_register": repair, "coverage_report": str(output_dir / "coverage_report.md"),
                          "repairs": repair.get("repairs", []), "contract_mapping_report": []})
        mapped_values = {field: map_contract_field(field, canonical) for field in requested_fields}
        unknown = [field for field in requested_fields if not mapped_values[field][0]]
        nested_errors = {field: validate_contract_schema(field, mapped_values[field][1], contract_schemas[field])
                         if mapped_values[field][0] and field in contract_schemas else [] for field in requested_fields}
        type_failures = [field for field in requested_fields if nested_errors[field]]
        if unknown or type_failures:
            result["status"] = "partial"
            canonical["status"] = "partial"
            result["summary"] = summary[:-len(status)] + "partial" if summary.endswith(status) else summary + "; final status=partial"
            canonical["summary"] = result["summary"]
        if unknown:
            result["unknown_output_contract_fields"] = unknown
            result["uncertainty"] = list(dict.fromkeys(result["uncertainty"] + [
                "output_contract 字段无法可靠映射，已保留为 null：" + ", ".join(unknown)]))
        if type_failures:
            result["uncertainty"] = list(dict.fromkeys(result["uncertainty"] + [
                "output_contract 嵌套 mapping/type 验证失败，相关字段保留 null：" + ", ".join(type_failures)]))
        canonical["uncertainty"] = result["uncertainty"]
        if unknown or type_failures:
            mapped_values = {field: map_contract_field(field, canonical) for field in requested_fields}
            nested_errors = {field: validate_contract_schema(field, mapped_values[field][1], contract_schemas[field])
                             if mapped_values[field][0] and field in contract_schemas else [] for field in requested_fields}
        mapping_report = []
        for field in requested_fields:
            recognized, value, value_source = mapped_values[field]
            type_valid = recognized and not nested_errors[field]
            if nested_errors[field]:
                value = None
            should_project = (field not in result or "." in field or nested_errors[field] or
                              ((unknown or type_failures) and norm_key(field) in {"status", "run_status", "summary", "conclusion", "uncertainty", "uncertainties", "status_notes", "limitations", "limitation"}))
            if should_project:
                set_projected_field(result, field, value if recognized else None)
            mapping_report.append({"field": field, "recognized": recognized, "type_valid": type_valid,
                                   "nested_errors": nested_errors[field], "value_source": value_source,
                                   "value_type": json_value_type(value if recognized else None)})
        canonical["contract_mapping_report"] = mapping_report
        result["contract_mapping_report"] = mapping_report
        if result["status"] != status:
            result["user_conclusion"] = build_user_conclusion(result["status"], coverage, repair,
                                                               candidate_screening_summary, screening_status, review_summary, ledger, repair_plan)
        return result

    def save_state(early=False):
        result = build_result()
        json_dump(output_dir / "result.json", result)
        for reference in ledger:
            if notice:
                reference["notice"] = notice
        json_dump(output_dir / "reference_ledger.json", ledger)
        json_dump(output_dir / "identity_decisions.json", identity)
        json_dump(output_dir / "repair_register.json", repair)
        candidate_screening_artifact["notice"] = notice
        candidate_screening_artifact["screening_status"] = screening_status
        candidate_screening_artifact["candidate_screening_summary"] = candidate_screening_summary
        candidate_screening_artifact["candidates"] = candidates
        candidate_screening_artifact["screening_results"] = candidates
        review_register["notice"] = notice
        review_register["review_summary"] = review_summary
        repair_plan["notice"] = notice
        json_dump(output_dir / "candidate_screening.json", candidate_screening_artifact)
        json_dump(output_dir / "review_register.json", review_register)
        json_dump(output_dir / "repair_plan.json", repair_plan)
        counts = {"raw_records": sum(r["raw_record_count"] for r in ledger), "unique_works": len(ledger),
                  "excluded_unique_works": sum(not r["eligible"] for r in ledger),
                  "eligible_unique_works": sum(r["eligible"] for r in ledger)}
        counts["countable"] = counts["eligible_unique_works"]
        counts["unresolved"] = sum(r["eligible"] and r["identity_status"] == "unresolved" for r in ledger)
        upper = denominator_upper_bound(ledger)
        counts["denominator_upper_bound"] = upper
        sensitivity = {
            "denominator_lower_bound": counts["eligible_unique_works"],
            "denominator_upper_bound": upper,
            "upper_bound_rule": "eligible clusters + extra compatible metadata identity variants in eligible unresolved shared-ID clusters; compatible duplicates and raw_record_count do not inflate the upper bound; separate same-title/DOI conflicts are already separate clusters",
            "before_coverage_at_denominator_lower_bound": coverage["before"]["strict"]["coverage"],
            "after_coverage_at_denominator_lower_bound": coverage["after"]["strict"]["coverage"],
            "before_coverage_lower_bound": ratio(coverage["before"]["strict"]["numerator"], upper),
            "after_coverage_lower_bound": ratio(coverage["after"]["strict"]["numerator"], upper),
            "interpretation": "Sensitivity bounds are not proof that variants are distinct works; unresolved identity requires review.",
        }
        manifest = {"case_id": case_id, "notice": notice, "schema_version": SCHEMA_VERSION,
                    "identity_rule_version": RULE_VERSION, "generator": GENERATOR,
                    "denominator_rule": "Only explicit known-relevant contexts or validated canonical sidecars; query/response/hits/candidates/screening descendants never implicitly create references. Eligible unresolved identities remain in denominator.",
                    "strict_hit_rule": "Normalized strong-ID exact OR exact normalized title+first-author+year; resolved identities and compatible title/version metadata only.",
                    "input_sources": sources, "counts": counts,
                    "denominator_upper_bound": upper, "coverage_lower_bound": sensitivity["after_coverage_lower_bound"],
                    "coverage_sensitivity": sensitivity,
                    "frozen_ledger": "reference_ledger.json",
                    "ledger_sha256": sha256_file(output_dir / "reference_ledger.json"), "early_partial": early}
        json_dump(output_dir / "denominator_manifest.json", manifest)
        fields = ["notice", "reference_id", "run_uid", "query_id", "phase", "iteration", "query_text", "query_source",
                  "searched_fields", "time_window", "response_status", "error", "empty_result",
                  "verified_hit", "match_strength", "match_rule", "hit_count", "hit_locations", "evidence", "identity_status"]
        write_matrix(output_dir / "hit_matrix.csv", matrix_rows, fields)
        report = render_report(result, ledger, queries, matrix_rows, repair, identity)
        (output_dir / "coverage_report.md").write_text(report, encoding="utf-8")
        return result

    try:
        sources, documents, load_uncertainty = load_inputs(input_dir)
        uncertainty.extend(load_uncertainty)
        overrides, overrides_meta, override_load_issues = load_review_overrides(work_dir)
        uncertainty.extend(override_load_issues)
        case_doc = next((d for d in documents if d["source"] == "case.json" and isinstance(d["data"], dict)), None)
        if case_doc:
            case = case_doc["data"]
            case_id = clean_scalar(case.get("case_id")) or clean_scalar(case.get("id")) or "unknown_case"
            notice = clean_scalar(case.get("notice"))
            output_contract = case.get("output_contract")
        json_dump(work_dir / "source_manifest.json", {"generator": GENERATOR, "schema_version": SCHEMA_VERSION,
                                                       "input_root": str(input_dir), "sources": sources,
                                                       "uncertainty": load_uncertainty, "notice": notice,
                                                       "review_overrides": overrides_meta,
                                                       "network_access": "not_used"})
        if case_doc:
            if "output_contract" in case:
                requested_fields, contract_errors = contract_fields(output_contract)
                contract_schemas = contract_schema_map(output_contract)
                uncertainty.extend(contract_errors)
            change_log.append("读取实际 case.json；保留原始 output_contract，逐字段生成 contract_mapping_report，不使用合同示例值填充事实。")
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
        found_queries = []
        sidecar_issues = []
        source_hashes = {source["path"]: source["sha256"] for source in sources}
        for document in documents:
            references.extend(scan_references(document["data"], document["source"], document["locator"], sidecar_issues, source_hashes))
            found_hits, document_queries = scan_queries(document["data"], document["source"], document["locator"], sidecar_issues, source_hashes)
            hits.extend(found_hits)
            found_queries.extend(document_queries)
        queries, join_issues = merge_query_documents(found_queries, hits)
        uncertainty.extend(join_issues)
        queries = sorted(queries, key=lambda q: (q["phase"], q["iteration"], q["query_id"], q["definition_locator"], q["run_uid"]))
        ledger, decisions = build_identity_groups(references)
        decisions.extend(apply_case_exclusions(ledger, case))
        identity = {"rule_version": RULE_VERSION, "notice": notice, "decisions": decisions}
        change_log.append("冻结分母：%d 条原始参考记录 -> %d 个身份簇；查询后代未用于补充分母。" % (len(references), len(ledger)))
        change_log.append("身份治理：%d 条决策；共享 ID 冲突保留一个未决簇，同标题不同 DOI 分开，版本不自动合并。" % len(decisions))

        eligible = [r for r in ledger if r["eligible"]]
        denominator = len(eligible)
        cells = {(r["reference_id"], q["run_uid"]): [] for r in eligible for q in queries}
        raw_before_uids, raw_after_uids = set(), set()
        conflict_hit_evidence = []
        for hit in hits:
            run_uid = hit["query"]["run_uid"]
            if (not hit["query"].get("has_response") or error_present(hit["query"]) or
                    hit["query"].get("join_ambiguous")):
                continue
            for ref in eligible:
                match = match_record(ref, hit)
                if match:
                    if (ref["reference_id"], run_uid) in cells:
                        cells[(ref["reference_id"], run_uid)].append((hit, match))
                    if match.get("conflict_decision"):
                        conflict_hit_evidence.append({"reference_id": ref["reference_id"], "run_uid": run_uid,
                                                      "query_id": hit["query"]["query_id"], "hit": hit["provenance"],
                                                      "evidence": match["evidence"], **match["conflict_decision"]})
                    if ref["eligible"]:
                        raw_after_uids.add(hit["uid"])
                        if hit["query"]["phase"] == "baseline":
                            raw_before_uids.add(hit["uid"])

        before_ids, after_ids = set(), set()
        previously_verified = set()
        for query in queries:
            strict_ids = set()
            candidate_only_ids = set()
            repeat_ids = set()
            for ref in eligible:
                observations = cells[(ref["reference_id"], query["run_uid"])]
                strict = [x for x in observations if x[1]["strength"] == "strict"]
                candidates_only = [x for x in observations if x[1]["strength"] == "candidate"]
                if strict:
                    strict_ids.add(ref["reference_id"])
                    after_ids.add(ref["reference_id"])
                    if query["phase"] == "baseline":
                        before_ids.add(ref["reference_id"])
                    if ref["reference_id"] in previously_verified or len(strict) > 1:
                        repeat_ids.add(ref["reference_id"])
                elif candidates_only:
                    candidate_only_ids.add(ref["reference_id"])
                chosen = sorted(strict or candidates_only, key=lambda x: (-x[1].get("score", 0), x[0]["uid"]))
                best = chosen[0][1] if chosen else None
                evidence = [x[1]["evidence"] + " @ " + x[0]["provenance"]["source_file"] + ":" + x[0]["provenance"]["locator"] for x in chosen]
                matrix_rows.append({"notice": notice, "reference_id": ref["reference_id"],
                                    "run_uid": query["run_uid"], "query_id": query["query_id"],
                                    "definition_locator": query["definition_locator"],
                                    "phase": query["phase"], "iteration": query["iteration"], "query_text": query["query_text"],
                                    "query_source": query["source"], "searched_fields": query["searched_fields"],
                                    "time_window": query["time_window"], "response_status": query["response_status"],
                                    "error": query.get("error"), "empty_result": str(query["empty_result"]).lower(),
                                    "verified_hit": str(bool(strict)).lower(),
                                    "match_strength": best["strength"] if best else "none",
                                    "match_rule": best["rule"] if best else "no_local_match", "hit_count": len(observations),
                                    "hit_locations": [x["provenance"] for x, _ in observations], "evidence": evidence,
                                    "identity_status": ref["identity_status"]})
            query["strict_reference_ids"] = sorted(strict_ids)
            query["candidate_only_reference_ids"] = sorted(candidate_only_ids)
            query["repeat_reference_ids"] = sorted(repeat_ids)
            query["strict_hit_observation_count"] = sum(1 for ref_id in strict_ids for hit, match in cells[(ref_id, query["run_uid"])] if match["strength"] == "strict")
            query["repeat_definition"] = "Strict reference already verified by an earlier run, or repeated strict observations within this run."
            previously_verified.update(strict_ids)

        if conflict_hit_evidence:
            identity["decisions"].extend(conflict_hit_evidence)
            uncertainty.append("查询候选与参考记录存在共享标识标题/版本或同标题标识冲突；相关命中仅为 candidate，状态保持 partial。")
        candidates, candidate_screening_summary, screening_status, candidate_screening_artifact, screening_issues = \
            build_candidate_screening(hits, cells, ledger, overrides.get("candidate_decisions", []))
        uncertainty.extend(screening_issues)
        change_log.append("候选筛选：%d 条原始 hit -> %d 个稳定 candidate_uid；pending=%d，query hit/no match 不自动裁决主题相关性。" %
                          (len(hits), len(candidates), candidate_screening_summary["pending"]))

        new_ids = after_ids - before_ids
        repairs = []
        non_delta = []
        per_run = []
        allocated_new = set()
        for query in [q for q in queries if q["phase"] == "supplemental"]:
            run_strict = set(query["strict_reference_ids"])
            run_new = run_strict - before_ids - allocated_new
            allocated_new.update(run_new)
            directed_ids = [ref["reference_id"] for ref in eligible if directed_toward(ref, query)]
            per_run.append({"run_uid": query["run_uid"], "query_id": query["query_id"], "source": query["source"],
                            "query_text": query["query_text"], "response_status": query["response_status"],
                            "error": query.get("error"), "empty_result": query["empty_result"],
                            "returned_hit_count": query["returned_hit_count"],
                            "directed_reference_ids": sorted(directed_ids),
                            "strict_reference_ids": sorted(run_strict), "new_strict_reference_ids": sorted(run_new),
                            "repeat_reference_ids": query["repeat_reference_ids"],
                            "candidate_only_reference_ids": query["candidate_only_reference_ids"],
                            "delta": len(run_new),
                            "accounting_rule": "new_strict_reference_ids excludes baseline and all earlier supplemental runs"})
            for ref_id in sorted(run_strict & before_ids):
                non_delta.append({"reference_id": ref_id, "run_uid": query["run_uid"], "query_id": query["query_id"],
                                  "delta": 0, "reason": "repeat_confirmation_of_baseline"})
            for ref_id in sorted(run_strict - before_ids - set(run_new)):
                non_delta.append({"reference_id": ref_id, "run_uid": query["run_uid"], "query_id": query["query_id"],
                                  "delta": 0, "reason": "repeat_confirmation_of_new_delta"})
            for ref_id in sorted(query["candidate_only_reference_ids"]):
                observations = cells[(ref_id, query["run_uid"])]
                for hit, match in observations:
                    if match["strength"] == "candidate":
                        non_delta.append({"reference_id": ref_id, "run_uid": query["run_uid"], "query_id": query["query_id"],
                                          "match_rule": match["rule"], "evidence": match["evidence"],
                                          "provenance": hit["provenance"], "delta": 0, "reason": "candidate_not_verified"})
        delta_owners = {ref_id: row["run_uid"] for row in per_run if row["delta"] >= 1
                        for ref_id in row["new_strict_reference_ids"]}
        for ref_id in sorted(new_ids):
            strict_evidence = []
            for query in queries:
                if query["phase"] != "supplemental":
                    continue
                for hit, match in cells[(ref_id, query["run_uid"])]:
                    if match["strength"] == "strict":
                        strict_evidence.append({"reference_id": ref_id, "run_uid": query["run_uid"], "query_id": query["query_id"],
                                                "match_rule": match["rule"], "evidence": match["evidence"],
                                                "provenance": hit["provenance"]})
            primary = sorted((x for x in strict_evidence if x["run_uid"] == delta_owners[ref_id]),
                             key=lambda x: x["provenance"]["locator"])[0]
            primary.update({"before_verified": False, "after_verified": True, "delta": 1,
                            "confirming_hits": [x for x in strict_evidence if x is not primary]})
            repairs.append(primary)
        assert {item["reference_id"] for item in repairs} == new_ids

        omission_closure = []
        for ref in eligible:
            if ref["reference_id"] in before_ids:
                continue
            directed = [q for q in queries if directed_toward(ref, q)]
            directed_ids = [q["run_uid"] for q in directed]
            actual = [q for q in directed if q["has_response"]]
            good = [q for q in actual if not error_present(q)]
            errors = [q for q in actual if error_present(q)]
            candidate_runs = [q for q in good if cells[(ref["reference_id"], q["run_uid"])]]
            empty_runs = [q for q in good if q["returned_hit_count"] == 0]
            nonmatching_runs = [q for q in good if q["returned_hit_count"] > 0 and
                                not cells[(ref["reference_id"], q["run_uid"])]]
            if ref["reference_id"] in after_ids:
                outcome, closure, blocker = "repaired", "closed", None
            elif not directed:
                outcome, closure, blocker = "untargeted", "open", "directed_supplemental_missing"
            elif not actual:
                outcome, closure, blocker = "targeted_no_response", "open", "directed_response_missing"
            elif not good:
                outcome, closure, blocker = "targeted_source_error", "open", "source_error_or_timeout"
            elif candidate_runs:
                outcome, closure, blocker = "targeted_candidate_only", "closed_candidate_only", None
            elif empty_runs:
                outcome, closure, blocker = "targeted_empty", "closed_empty", None
            elif nonmatching_runs:
                outcome, closure, blocker = "targeted_nonmatching_response", "closed_nonmatching", None
            else:
                outcome, closure, blocker = "targeted_response_inconsistent", "open", "query_hit_state_inconsistent"
            if errors and good and closure.startswith("closed"):
                blocker = "additional_directed_run_source_error"
            omission_closure.append({"reference_id": ref["reference_id"], "title": ref["title"],
                                     "repair_run_uids": directed_ids,
                                     "successful_repair_run_uids": [q["run_uid"] for q in good
                                         if any(m["strength"] == "strict" for _, m in cells[(ref["reference_id"], q["run_uid"])])],
                                     "repair_outcome": outcome, "closure_state": closure, "blocker": blocker,
                                     "directed_response_evidence": [{"run_uid": q["run_uid"], "response_status": q["response_status"],
                                                                      "error": q.get("error"), "empty_result": q["empty_result"],
                                                                      "candidate_only": ref["reference_id"] in q["candidate_only_reference_ids"]}
                                                                     for q in directed]})
        closure_by_id = {item["reference_id"]: item for item in omission_closure}
        residual = []
        for ref in eligible:
            if ref["reference_id"] in after_ids:
                continue
            closure = closure_by_id.get(ref["reference_id"], {"repair_run_uids": [], "repair_outcome": "untargeted",
                                                               "closure_state": "open", "blocker": "directed_supplemental_missing"})
            attributions = [attribute_residual_run(ref, q, cells[(ref["reference_id"], q["run_uid"])]) for q in queries]
            cause_summary = {}
            for item in attributions:
                cause_summary[item["cause"]] = cause_summary.get(item["cause"], 0) + 1
            residual_item = {"reference_id": ref["reference_id"], "title": ref["title"], "doi": ref["doi"],
                             "pmid": ref["pmid"], "identity_status": ref["identity_status"],
                             "reason": "identity_unresolved" if ref["identity_status"] == "unresolved" else closure["repair_outcome"],
                             "repair_run_uids": closure["repair_run_uids"], "repair_outcome": closure["repair_outcome"],
                             "closure_state": closure["closure_state"], "blocker": closure.get("blocker"),
                             "per_query_attribution": attributions, "cause_summary": cause_summary,
                             "attribution_limit": "Local non-match is not evidence of source non-indexing or irrelevance; time/field causes are explicit inferences, not observed database behavior.",
                             "provenance": ref["provenance"], "recommended_local_repair": residual_recommendation(ref)}
            residual_item["evidence_entry"] = "repair_register.json#residual[%d].per_query_attribution" % len(residual)
            residual.append(residual_item)
        repair = {"notice": notice, "delta_rule": "after-before equals the unique set of newly strict reference IDs; repeated confirmations and empty/candidate-only runs have delta=0 in per_run.",
                  "before": {"strict_verified_hits": len(before_ids), "verified_reference_ids": sorted(before_ids)},
                  "after": {"strict_verified_hits": len(after_ids), "verified_reference_ids": sorted(after_ids)},
                  "new_strict_reference_ids": sorted(new_ids), "delta_verified_hits": len(repairs),
                  "repairs": repairs, "non_delta_supplemental_evidence": non_delta, "per_run": per_run,
                  "omission_closure": omission_closure, "residual": residual,
                  "supplemental_executed_from_local_materials": any(q["phase"] == "supplemental" and q["has_response"] for q in queries),
                  "live_remote_search_executed": False}
        repair_plan = build_repair_plan(repair, ledger, queries, work_dir)
        review_register, review_summary, review_issues = build_review_register(
            sources, matrix_rows, repair, overrides.get("review_decisions", []))
        uncertainty.extend(review_issues)
        change_log.append("闭环抽检：selected=%d，reviewed=%d；agreement 仅表示 reviewer-vs-script，pending 不改变核心覆盖状态。" %
                          (review_summary["selected"], review_summary["reviewed"]))
        upper = denominator_upper_bound(ledger)
        coverage = {"denominator": denominator, "denominator_upper_bound": upper,
                    "coverage_lower_bound": ratio(len(after_ids), upper), "delta_verified_hits": len(repairs),
                    "before": {"strict": metric_block(len(before_ids), denominator),
                               "raw_naive": metric_block(len(raw_before_uids), denominator),
                               "strict_minus_raw_naive": ratio(len(before_ids) - len(raw_before_uids), denominator),
                               "residual_count": denominator - len(before_ids)},
                    "after": {"strict": metric_block(len(after_ids), denominator),
                              "raw_naive": metric_block(len(raw_after_uids), denominator),
                              "strict_minus_raw_naive": ratio(len(after_ids) - len(raw_after_uids), denominator),
                              "residual_count": denominator - len(after_ids)},
                    "sensitivity": {"denominator_lower_bound": denominator, "denominator_upper_bound": upper,
                                    "before_coverage_lower_bound": ratio(len(before_ids), upper),
                                    "after_coverage_lower_bound": ratio(len(after_ids), upper),
                                    "rule": "Only extra compatible metadata identity variants in unresolved shared-ID clusters inflate the upper bound; compatible duplicate observations do not; bounds are not identity adjudication."}}
        validation_report = build_validation_report(ledger, queries, matrix_rows, repair, hits)
        if not validation_report["passed"]:
            uncertainty.append("统一 validation_report 存在失败检查，结果强制 partial。")
        change_log.append("覆盖计算：before=%d/%d，after=%d/%d；after-before=%s。" %
                          (len(before_ids), denominator, len(after_ids), denominator, ",".join(sorted(new_ids))))
        change_log.append("本地补检净增：%d；残余：%d；per_run 记录重复/空补检 delta=0，未联网或虚构响应。" % (len(repairs), len(residual)))
        if not references:
            uncertainty.append("显式已知相关参考记录为空；Agent 仍须实际检查 PDF/私有结构，不能以扫描器 no refs 停止。")
        if denominator == 0:
            uncertainty.append("eligible unique works 为 0；覆盖率保留 null 而不是 0 或 1。")
        if not queries:
            uncertainty.append("没有可识别查询/迭代/本地导入状态；Agent 仍须检查私有结构并映射真实查询，结果 partial。")
        unresolved_count = sum(r["identity_status"] == "unresolved" for r in eligible)
        if unresolved_count:
            uncertainty.append("%d 个 eligible 身份未决；保留在分母且不计严格命中，并纳入上分母敏感性。" % unresolved_count)
        if any(r["eligibility_conflict"] for r in ledger):
            uncertainty.append("重复来源间纳排标志不一致；暂留分母并需案例级人工裁决。")
        open_residuals = [r for r in residual if r["closure_state"] == "open" or r["blocker"]]
        if open_residuals:
            uncertainty.append("%d 条 residual 未完成定向补检证据闭环或仍有 blocker；不得把建议算作已执行。" % len(open_residuals))
        if any(r["identity_status"] == "unresolved" for r in residual):
            uncertainty.append("residual 中含 unresolved identity，即使定向响应为空/仅候选也必须 partial。")
        if any(r["usability_flags"]["retracted"] or r["usability_flags"]["fulltext_unavailable"] for r in eligible):
            uncertainty.append("撤稿/全文不可用仅按 usability 标志披露；未据此自动判不相关或删除分母。")
        uncertainty.extend(sidecar_issues)
        validated_sidecar_pairs = set()
        for ref in ledger:
            for provenance_item in ref.get("provenance", []):
                if provenance_item.get("canonical_sidecar_validated"):
                    original = provenance_item.get("original_provenance", {})
                    if sidecar_pair_matches(original, source_hashes):
                        validated_sidecar_pairs.add(sidecar_source_pair(original))
        for query in queries:
            if query.get("canonical_sidecar_validated"):
                original = query.get("original_provenance", {})
                if sidecar_pair_matches(original, source_hashes):
                    validated_sidecar_pairs.add(sidecar_source_pair(original))
        uncovered_pdfs = [s["path"] for s in sources if s["format"] == "pdf" and
                          (s["path"], s["sha256"]) not in validated_sidecar_pairs]
        if uncovered_pdfs:
            uncertainty.append("PDF 无角色、定位和 source_file+sha256 均验证通过的 canonical sidecar，结果 partial：" + ", ".join(uncovered_pdfs))
        if uncertainty and any("解析失败" in x or "行解析失败" in x for x in uncertainty):
            change_log.append("检测到输入解析异常；异常已披露且未被掩盖。")
        change_log.append("合同投影复核：必须检查 contract_mapping_report；未识别字段由 Agent 按真实语义补齐并记录 change_log，不猜值。")
        status = "complete"
        response_errors = [q for q in queries if error_present(q)]
        nonresponse_queries = [q for q in queries if not q.get("has_response")]
        if nonresponse_queries:
            uncertainty.append("%d 个 query run 无实际最终响应（definition-only/pending/ambiguous），结果 partial。" % len(nonresponse_queries))
        if (not references or denominator == 0 or not queries or unresolved_count or conflict_hit_evidence or
                any(r["eligibility_conflict"] for r in ledger) or open_residuals or response_errors or nonresponse_queries or
                join_issues or not validation_report["passed"] or sidecar_issues or uncovered_pdfs or
                any("解析失败" in x or "行解析失败" in x or "未找到可解析" in x or "无法识别" in x for x in uncertainty)):
            status = "partial"
        user_conclusion = build_user_conclusion(status, coverage, repair, candidate_screening_summary,
                                                screening_status, review_summary, ledger, repair_plan)
        result = save_state()
        if result["status"] == "partial":
            status = "partial"
            user_conclusion = build_user_conclusion(status, coverage, repair, candidate_screening_summary,
                                                    screening_status, review_summary, ledger, repair_plan)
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
