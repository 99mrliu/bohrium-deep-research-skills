#!/usr/bin/env python3
"""Strict, offline omission attribution and organizer-local repair validation.

Python 3 standard library only.  The program never performs network access and
never treats title/author/year similarity as a baseline identity match.
"""
from __future__ import annotations

import argparse
import csv
import datetime as _dt
import difflib
import hashlib
import json
import os
import re
import sys
import urllib.parse
from collections import OrderedDict
from pathlib import Path

NOTICE = "合成示例，非正式案例结果"
STATUS_FOR_EXIT = {0: "complete", 2: "partial", 3: "fatal"}
EXIT_FOR_STATUS = {value: key for key, value in STATUS_FOR_EXIT.items()}
QUERY_EVIDENCE_FIELDS = ["reference_id", "query_id", "source", "field", "window", "query_string", "primary_cause", "evidence_strength", "labels", "evidence", "probe", "reference_locator", "query_locator", "example_notice"]
CAUSE_PRIORITY = [
    "record_identity_anomaly",
    "source_absent",
    "time_window",
    "field_scope",
    "terminology",
    "result_truncation",
    "unknown",
]
REF_KEYS = {
    "knownreferenceset", "knownreferences", "knownrefs", "referenceset", "goldreferences",
    "retainedreferences", "retainedreferencegraph", "referencenodes", "references",
    "includedreferences", "referencelist", "seedreferences",
}
QUERY_KEYS = {
    "queryobservations", "baselinequeries", "searchqueries", "queries",
    "queryworkflow", "queryworkflows", "iterationworkflow",
}
SNAPSHOT_KEYS = {
    "sourcesnapshots", "localsnapshots", "localsourcesnapshots", "snapshots", "sourceindex",
    "sourceindices", "localsourceindex", "localindex", "incrementalimportstates",
    "organizerlocalimportstates",
}
HIT_LIST_KEYS = {
    "hits", "returnedrecords", "results", "records", "returnedhits",
    "observedhits", "retrievedrecords",
}
TEXT_KEYS = ("title", "abstract", "keywords", "keyword", "subject_headings")
ID_KEYS = {
    "doi": "doi", "pmid": "pmid", "pmcid": "pmcid", "arxiv": "arxiv",
    "arxivid": "arxiv", "referenceid": "reference_id", "refid": "reference_id",
}


def nk(value):
    return re.sub(r"[^a-z0-9]", "", str(value).lower())


def norm_text(value):
    return re.sub(r"\s+", " ", str(value or "")).strip()


def norm_fold(value):
    return re.sub(r"[^a-z0-9]+", " ", str(value or "").lower()).strip()


def as_list(value):
    if value is None:
        return []
    if isinstance(value, list):
        return value
    if isinstance(value, tuple):
        return list(value)
    if isinstance(value, str):
        return [x.strip() for x in value.split(",") if x.strip()]
    return [value]


def first(record, names, default=None):
    if not isinstance(record, dict):
        return default
    wanted = {nk(x) for x in names}
    for key, value in record.items():
        if nk(key) in wanted and value is not None:
            return value
    return default


def record_locator(source_file, path, row=None):
    out = {"source_file": str(source_file), "json_path": path or "$"}
    if row is not None:
        out["row_locator"] = "CSV row %s (including header)" % row
        out["row_number"] = row
    return out


def walk(value, path="$"):
    yield value, path, None
    if isinstance(value, dict):
        for key, child in value.items():
            child_path = "%s.%s" % (path, key)
            for item, item_path, parent in walk(child, child_path):
                yield item, item_path, key
    elif isinstance(value, list):
        for index, child in enumerate(value):
            for item, item_path, parent in walk(child, "%s[%d]" % (path, index)):
                yield item, item_path, parent


def load_documents(input_dir):
    """Register every regular input file; parse only supported structured text."""
    documents, errors = [], []
    root = Path(input_dir)
    if not root.exists() or not root.is_dir():
        return documents, [{"kind": "input_missing", "message": "Input directory does not exist: %s" % input_dir}]
    for base, dirs, files in os.walk(str(root)):
        dirs[:] = sorted(d for d in dirs if not d.startswith("."))
        for filename in sorted(files):
            path = Path(base) / filename
            if path.is_symlink():
                continue
            rel = str(path.relative_to(root))
            kind = path.suffix.lower().lstrip(".") or "file"
            doc = {"source_file": rel, "absolute_file": str(path), "kind": kind,
                   "sha256": None, "bytes": None, "rows": None, "parse_status": "not_parsed"}
            documents.append(doc)
            try:
                raw = path.read_bytes()
                doc["sha256"] = hashlib.sha256(raw).hexdigest()
                doc["bytes"] = len(raw)
                if kind not in {"json", "jsonl", "csv"}:
                    # PDFs and task.md/txt are provenance only, never full-text evidence.
                    continue
                text = raw.decode("utf-8-sig")
                if kind == "json":
                    doc["value"] = json.loads(text)
                    doc["parse_status"] = "parsed"
                elif kind == "jsonl":
                    values = []
                    for lineno, line in enumerate(text.splitlines(), 1):
                        if not line.strip():
                            continue
                        try:
                            values.append((lineno, json.loads(line)))
                        except Exception as exc:
                            errors.append({"kind": "parse_error", "source_file": rel, "line": lineno,
                                           "message": str(exc)})
                    doc["value"] = values
                    doc["parse_status"] = "parsed_with_errors" if any(e.get("source_file") == rel for e in errors) else "parsed"
                else:
                    rows = list(csv.DictReader(text.splitlines()))
                    doc["value"] = rows
                    doc["rows"] = len(rows)
                    doc["parse_status"] = "parsed"
            except Exception as exc:
                doc["parse_status"] = "read_or_parse_error"
                doc.pop("value", None)
                errors.append({"kind": "read_or_parse_error", "source_file": rel, "message": str(exc)})
    return documents, errors


def iter_nodes(doc):
    # Registration-only records (PDF, task.md/txt, unreadable files) have no value.
    if "value" not in doc:
        return
    if doc["kind"] == "jsonl":
        for index, pair in enumerate(doc["value"]):
            lineno, value = pair
            yield value, "$[%d]" % index, None, lineno
            for child, path, parent in walk(value, "$[%d]" % index):
                if path != "$[%d]" % index:
                    yield child, path, parent, lineno
    else:
        for child, path, parent in walk(doc["value"]):
            row = None
            if doc["kind"] == "csv":
                match = re.match(r"^\$\[(\d+)\]", path)
                if match:
                    row = int(match.group(1)) + 2
            yield child, path, parent, row


def looks_like_record(value):
    if not isinstance(value, dict):
        return False
    keys = {nk(k) for k in value}
    return bool(keys & {"title", "doi", "pmid", "pmcid", "abstract", "referenceid", "refid", "localrecordid"})


def records_from_container(value):
    if isinstance(value, list):
        return [(x, i) for i, x in enumerate(value)]
    if isinstance(value, dict):
        for key in ("records", "nodes", "items", "references", "entries"):
            actual = next((k for k in value if nk(k) == key), None)
            if actual is not None and isinstance(value[actual], (list, dict)):
                return records_from_container(value[actual])
        if looks_like_record(value):
            return [(value, None)]
        return [(x, k) for k, x in value.items() if isinstance(x, dict)]
    return []


def container_child_path(base, key):
    return "%s[%s]" % (base, json.dumps(str(key), ensure_ascii=False)) if isinstance(key, str) else "%s[%s]" % (base, key)


def extract_material(documents):
    references, queries, snapshots, extra_hits = [], [], [], []
    seen_refs, seen_queries, seen_snaps = set(), set(), set()
    for doc in documents:
        nodes = list(iter_nodes(doc))
        for value, path, parent, row in nodes:
            if parent is None or nk(parent) not in REF_KEYS:
                continue
            if nk(parent) == "references" and any(nk(part) in SNAPSHOT_KEYS for part in re.split(r"[.\[\]]+", path)):
                continue
            # A list/map container was already expanded at its semantic key;
            # walk() also yields each child with that same parent key.
            if looks_like_record(value) and not path.endswith("." + str(parent)):
                continue
            for rec, key in records_from_container(value):
                if not looks_like_record(rec):
                    continue
                p = container_child_path(path, key)
                if (doc["source_file"], p) in seen_refs:
                    continue
                seen_refs.add((doc["source_file"], p))
                references.append({"record": rec, "locator": record_locator(doc["source_file"], p, row)})
        for value, path, parent, row in nodes:
            if not isinstance(value, dict):
                continue
            keys = {nk(k) for k in value}
            query_text = first(value, ("query_string", "search_string", "query", "syntax", "search_expression"))
            explicit = parent is not None and nk(parent) in QUERY_KEYS
            generic = query_text is not None and bool(keys & {nk(x) for x in HIT_LIST_KEYS} | {"queryid", "totalresults", "resultscount"})
            if (explicit or generic) and query_text is not None:
                if (doc["source_file"], path) not in seen_queries:
                    seen_queries.add((doc["source_file"], path))
                    queries.append({"record": value, "locator": record_locator(doc["source_file"], path, row)})
        for value, path, parent, row in nodes:
            if parent is None or nk(parent) not in SNAPSHOT_KEYS:
                continue
            containers = value if isinstance(value, list) else [value]
            for cidx, container in enumerate(containers):
                cpath = "%s[%d]" % (path, cidx) if isinstance(value, list) else path
                if looks_like_record(container) and not any(nk(k) in {"records", "entries", "items"} for k in container):
                    candidates = [(container, None, cpath)]
                    inherited_source = first(container, ("source", "source_name", "database"))
                    snapshot_id = first(container, ("snapshot_id", "snapshotid"), "snapshot")
                elif isinstance(container, dict):
                    inherited_source = first(container, ("source", "source_name", "database"))
                    snapshot_id = first(container, ("snapshot_id", "snapshotid", "import_state_id"), cpath)
                    record_container = None
                    record_key = None
                    for k, v in container.items():
                        if nk(k) in {"records", "entries", "items", "sourceindex", "indexedrecords"} and isinstance(v, (list, dict)):
                            record_container, record_key = v, k
                            break
                    if record_container is not None:
                        base = "%s.%s" % (cpath, record_key)
                        candidates = [(r, container_child_path(base, k), inherited_source)
                                      for r, k in records_from_container(record_container)]
                    else:
                        candidates = []
                        for source_name, records in container.items():
                            if nk(source_name) in {"snapshotid", "importstateid", "source", "sourcename", "database", "complete", "coverage_note"}:
                                continue
                            if isinstance(records, (list, dict)):
                                base = "%s.%s" % (cpath, source_name)
                                for rec, k in records_from_container(records):
                                    candidates.append((rec, container_child_path(base, k), source_name))
                else:
                    continue
                for rec, p, source_override in candidates:
                    if not isinstance(rec, dict):
                        continue
                    if (doc["source_file"], p) in seen_snaps:
                        continue
                    seen_snaps.add((doc["source_file"], p))
                    snapshots.append({
                        "record": rec,
                        "source": norm_text(source_override or inherited_source or first(rec, ("source", "source_name", "database"))),
                        "snapshot_id": norm_text(snapshot_id),
                        "locator": record_locator(doc["source_file"], p, row),
                    })
        for value, path, parent, row in nodes:
            if parent is None or nk(parent) not in {"queryhits", "hitobservations", "returnedobservations"}:
                continue
            for rec, key in records_from_container(value):
                if isinstance(rec, dict):
                    extra_hits.append({"record": rec, "locator": record_locator(doc["source_file"], container_child_path(path, key), row)})
    # Generic CSV/JSONL hit rows: explicit query_id plus record identity, outside a reference container.
    ref_paths = {(x["locator"]["source_file"], x["locator"]["json_path"]) for x in references}
    for doc in documents:
        for value, path, parent, row in iter_nodes(doc):
            if not isinstance(value, dict) or (doc["source_file"], path) in ref_paths:
                continue
            if first(value, ("query_id", "queryid")) is not None and looks_like_record(value):
                if first(value, ("query_string", "query", "search_string")) is None:
                    extra_hits.append({"record": value, "locator": record_locator(doc["source_file"], path, row)})
    # Format-neutral row/entity roles make header-only CSV and JSONL usable
    # without inferring semantics from filenames.
    for doc in documents:
        for value, path, parent, row in iter_nodes(doc):
            if not isinstance(value, dict):
                continue
            role = norm_fold(first(value, ("record_type", "entity_type", "material_role"), ""))
            key = (doc["source_file"], path)
            if role in {"reference", "known reference", "known reference set", "retained reference"} and looks_like_record(value) and key not in seen_refs:
                seen_refs.add(key)
                references.append({"record": value, "locator": record_locator(doc["source_file"], path, row)})
            elif role in {"query", "query observation", "baseline query"} and first(value, ("query_string", "query", "search_string")) is not None and key not in seen_queries:
                seen_queries.add(key)
                queries.append({"record": value, "locator": record_locator(doc["source_file"], path, row)})
            elif role in {"snapshot", "source snapshot", "local snapshot", "source index record"} and looks_like_record(value) and key not in seen_snaps:
                seen_snaps.add(key)
                snapshots.append({"record": value, "source": norm_text(first(value, ("source", "source_name", "database"), "")),
                                  "snapshot_id": norm_text(first(value, ("snapshot_id", "import_state_id"), "row_snapshot")),
                                  "locator": record_locator(doc["source_file"], path, row)})
            elif role in {"query hit", "hit", "returned record"} and first(value, ("query_id", "queryid")) is not None:
                extra_hits.append({"record": value, "locator": record_locator(doc["source_file"], path, row)})
    return references, queries, snapshots, extra_hits


def normalize_doi(value):
    raw = norm_text(value).strip("<> \t\r\n")
    raw = re.sub(r"(?i)^doi\s*:\s*", "", raw)
    raw = re.sub(r"(?i)^https?://(?:dx\.)?doi\.org/", "", raw)
    raw = urllib.parse.unquote(raw).lower().rstrip(".,;")
    return raw if re.match(r"^10\.\d{4,9}/\S+$", raw) else None


def identities(record, include_invalid=False):
    out, invalid = set(), []
    if not isinstance(record, dict):
        return out, invalid
    nested = first(record, ("identifiers", "identifier_map"))
    if isinstance(nested, dict):
        nested_ids, nested_invalid = identities(nested)
        out.update(nested_ids)
        invalid.extend(nested_invalid)
    elif isinstance(nested, list):
        for entry in nested:
            if isinstance(entry, dict):
                kind = first(entry, ("type", "scheme", "kind"))
                value = first(entry, ("value", "identifier", "id"))
                if kind and value:
                    nested_ids, nested_invalid = identities({norm_text(kind): value})
                    out.update(nested_ids)
                    invalid.extend(nested_invalid)
    for key, value in record.items():
        key_n = nk(key)
        if value is None or isinstance(value, (dict, list)):
            continue
        raw = norm_text(value)
        if not raw:
            continue
        if key_n == "doi":
            val = normalize_doi(raw)
            if val:
                out.add("doi:" + val)
            else:
                invalid.append({"field": key, "value": raw, "problem": "invalid DOI syntax"})
        elif key_n == "pmid":
            val = re.sub(r"(?i)^pmid\s*:\s*", "", raw).strip()
            if val.isdigit():
                out.add("pmid:" + val)
            else:
                invalid.append({"field": key, "value": raw, "problem": "PMID is not numeric"})
        elif key_n == "pmcid":
            val = re.sub(r"(?i)^pmcid\s*:\s*", "", raw).upper()
            if re.match(r"^PMC\d+$", val):
                out.add("pmcid:" + val)
            else:
                invalid.append({"field": key, "value": raw, "problem": "invalid PMCID syntax"})
        elif key_n in {"arxiv", "arxivid"}:
            val = re.sub(r"(?i)^arxiv\s*:\s*", "", raw).lower()
            val = re.sub(r"v\d+$", "", val)
            if val:
                out.add("arxiv:" + val)
        elif key_n in {"referenceid", "refid"}:
            out.add("reference_id:" + raw)
    return out, invalid


def ref_id(record, fallback):
    value = first(record, ("reference_id", "ref_id", "id"), fallback)
    return norm_text(value)


def local_id(record, fallback):
    return norm_text(first(record, ("local_record_id", "record_id", "source_record_id", "id"), fallback))


def pub_info(record):
    date = first(record, ("publication_date", "published_date", "pub_date", "date", "published", "publication_year", "year", "pub_year", "issued"))
    if isinstance(date, dict):
        parts = first(date, ("date_parts", "date-parts"))
        if parts and isinstance(parts, list) and parts[0]:
            date = "-".join(str(x) for x in parts[0])
        else:
            date = first(date, ("year", "value"))
    if isinstance(date, (list, tuple)) and date:
        date = "-".join(str(x) for x in date[0] if isinstance(date[0], list)) if isinstance(date[0], list) else "-".join(str(x) for x in date)
    if isinstance(date, (int, float)):
        date = str(int(date))
    raw = norm_text(date)
    match = re.search(r"(?:^|\D)((?:18|19|20|21)\d{2})(?:-(\d{1,2})(?:-(\d{1,2}))?)?", raw)
    if not match:
        return {"raw": raw or None, "year": None, "date": None}
    year = int(match.group(1))
    month = int(match.group(2) or 1)
    day = int(match.group(3) or 1)
    try:
        iso = _dt.date(year, month, day).isoformat()
    except ValueError:
        iso = None
    return {"raw": raw, "year": year, "date": iso, "precision": "year" if not match.group(2) else "date"}


def parse_date_bound(value, end=False):
    raw = norm_text(value).strip('"\'[]() ')
    match = re.search(r"((?:18|19|20|21)\d{2})(?:-(\d{1,2})(?:-(\d{1,2}))?)?", raw)
    if not match:
        return None
    year = int(match.group(1))
    month = int(match.group(2) or (12 if end else 1))
    day = int(match.group(3) or (31 if end else 1))
    try:
        return _dt.date(year, month, day).isoformat()
    except ValueError:
        return None


def parse_window(query_record, query_string):
    start = first(query_record, ("start_date", "date_start", "from_date", "year_start", "start_year"))
    end = first(query_record, ("end_date", "date_end", "to_date", "year_end", "end_year"))
    window_obj = first(query_record, ("time_window", "date_window", "window", "filters"), {})
    if isinstance(window_obj, dict):
        start = start if start is not None else first(window_obj, ("start", "from", "after", "since", "start_date", "year_start"))
        end = end if end is not None else first(window_obj, ("end", "to", "before", "until", "end_date", "year_end"))
    start_iso, end_iso = parse_date_bound(start), parse_date_bound(end, True)
    syntax = []
    patterns = [
        (r"(?i)\b(?:after|since|from|first_published|publication_date|pub_date)\s*:\s*[\"']?((?:18|19|20|21)\d{2}(?:-\d{1,2}(?:-\d{1,2})?)?)", "start"),
        (r"(?i)\b(?:before|until|to)\s*:\s*[\"']?((?:18|19|20|21)\d{2}(?:-\d{1,2}(?:-\d{1,2})?)?)", "end"),
    ]
    for pattern, side in patterns:
        for match in re.finditer(pattern, query_string):
            value = parse_date_bound(match.group(1), side == "end")
            if side == "start" and not start_iso:
                start_iso = value
            if side == "end" and not end_iso:
                end_iso = value
            syntax.append(match.group(0))
    for match in re.finditer(r"(?i)\b(?:year|publication_year|pub_year|date)\s*:\s*[\[\(]?((?:18|19|20|21)\d{2})\s*(?:\.\.|:|\s+TO\s+)[\]\)]?\s*((?:18|19|20|21)\d{2})[\]\)]?", query_string):
        start_iso = start_iso or parse_date_bound(match.group(1))
        end_iso = end_iso or parse_date_bound(match.group(2), True)
        syntax.append(match.group(0))
    exact_year = re.search(r"(?i)\b(?:year|publication_year|pub_year)\s*:\s*((?:18|19|20|21)\d{2})(?!\d|\s*(?:\.\.|:|\s+TO\s+))", query_string)
    if exact_year and not start_iso and not end_iso:
        start_iso = parse_date_bound(exact_year.group(1))
        end_iso = parse_date_bound(exact_year.group(1), True)
        syntax.append(exact_year.group(0))
    return {"start": start_iso, "end": end_iso, "raw_start": start, "raw_end": end,
            "syntax_evidence": syntax, "bounded": bool(start_iso or end_iso), "boundary_semantics": "inclusive; year-only bounds expand to full calendar year"}


def parse_fields(query_record, query_string):
    value = first(query_record, ("fields", "field_scope", "search_fields", "field"))
    fields = []
    for item in as_list(value):
        fields.extend(re.split(r"[,|\s]+", norm_text(item)))
    for match in re.finditer(r"(?i)\b(title|abstract|keywords?|ti|ab|kw)\s*:", query_string):
        fields.append(match.group(1))
    aliases = {"ti": "title", "ab": "abstract", "kw": "keywords", "keyword": "keywords"}
    out = []
    for field in fields:
        f = aliases.get(field.lower(), field.lower())
        if f in {"title", "abstract", "keywords"} and f not in out:
            out.append(f)
    return out


def query_terms(query_record, query_string):
    specs, spans = [], []
    field_pattern = r"(?i)\b(title|abstract|keywords?|ti|ab|kw)\s*:\s*(?:\"([^\"]+)\"|'([^']+)'|([^\s()]+))"
    for match in re.finditer(field_pattern, query_string):
        field = match.group(1).lower()
        field = {"ti": "title", "ab": "abstract", "kw": "keywords", "keyword": "keywords"}.get(field, field)
        term = match.group(2) or match.group(3) or match.group(4)
        specs.append({"term": term, "field": field, "phrase": bool(match.group(2) or match.group(3)), "syntax": match.group(0)})
        spans.append(match.span())
    masked = list(query_string)
    for a, b in spans:
        for i in range(a, b):
            masked[i] = " "
    residue = "".join(masked)
    residue = re.sub(r"(?i)\b(?:after|before|since|until|from|to|year|publication_year|pub_year|date|first_published|publication_date|pub_date)\s*:\s*(?:\"[^\"]*\"|\[[^\]]*\]|[^\s()]+)", " ", residue)
    for match in re.finditer(r'"([^"]+)"|\'([^\']+)\'', residue):
        specs.append({"term": match.group(1) or match.group(2), "field": None, "phrase": True, "syntax": match.group(0)})
    residue = re.sub(r'"[^"]+"|\'[^\']+\'', " ", residue)
    for match in re.finditer(r"\b[\w][\w*?-]*\b", residue, flags=re.UNICODE):
        term = match.group(0)
        if term.upper() in {"AND", "OR", "NOT"} or re.match(r"^(?:18|19|20|21)\d{2}$", term):
            continue
        specs.append({"term": term, "field": None, "phrase": False, "syntax": term})
    unique, seen = [], set()
    for spec in specs:
        key = (norm_fold(spec["term"]), spec["field"])
        if key[0] and key not in seen:
            seen.add(key)
            unique.append(spec)
    return unique


def text_fields(record):
    keywords = first(record, ("keywords", "keyword", "subject_headings"), [])
    if isinstance(keywords, list):
        keywords = " ".join(norm_text(x) for x in keywords)
    return {
        "title": norm_fold(first(record, ("title", "article_title"), "")),
        "abstract": norm_fold(first(record, ("abstract", "summary"), "")),
        "keywords": norm_fold(keywords),
    }


def term_in(term, text):
    needle = norm_fold(term).replace("*", " ").replace("?", " ")
    needle = norm_fold(needle)
    if not needle:
        return False
    return needle in text


def lexical_state(record, terms, default_fields, force_fields=False):
    fields = text_fields(record)
    details = []
    for spec in terms:
        scoped = (default_fields or ["title", "abstract", "keywords"]) if force_fields else ([spec["field"]] if spec.get("field") else (default_fields or ["title", "abstract", "keywords"]))
        outside = [x for x in ("title", "abstract", "keywords") if x not in scoped]
        in_scoped = [f for f in scoped if term_in(spec["term"], fields.get(f, ""))]
        in_outside = [f for f in outside if term_in(spec["term"], fields.get(f, ""))]
        details.append({"term": spec["term"], "syntax": spec["syntax"], "scoped_fields": scoped,
                        "matched_scoped_fields": in_scoped, "matched_outside_fields": in_outside})
    has_or = bool(re.search(r"\bOR\b", " ".join(x["syntax"] for x in terms), re.I))
    # Use original query operator detection at call site when possible; conservative default is AND.
    compatible = bool(details) and (any(x["matched_scoped_fields"] for x in details) if has_or else all(x["matched_scoped_fields"] for x in details))
    any_text = any(x["matched_scoped_fields"] or x["matched_outside_fields"] for x in details)
    return {"compatible": compatible, "any_text": any_text, "terms": details}


def query_lexical_state(record, query):
    state = lexical_state(record, query["terms"], query["fields"])
    if re.search(r"\bOR\b", query["query_string"], re.I) and state["terms"]:
        state["compatible"] = any(x["matched_scoped_fields"] for x in state["terms"])
    return state


def record_year(record):
    return pub_info(record).get("year")


def authors(record):
    value = first(record, ("authors", "author", "creator"), [])
    if isinstance(value, str):
        value = re.split(r";|\band\b", value, flags=re.I)
    names = []
    for item in as_list(value):
        if isinstance(item, dict):
            item = first(item, ("family", "last_name", "name"), "")
        folded = norm_fold(item)
        if folded:
            names.append(folded.split()[-1])
    return set(names)


def fuzzy_identity_candidate(reference, hits):
    rtitle = norm_fold(first(reference, ("title", "article_title"), ""))
    if not rtitle:
        return None
    for hit in hits:
        htitle = norm_fold(first(hit["record"], ("title", "article_title"), ""))
        if not htitle:
            continue
        similarity = difflib.SequenceMatcher(None, rtitle, htitle).ratio()
        ry, hy = record_year(reference), record_year(hit["record"])
        ra, ha = authors(reference), authors(hit["record"])
        if similarity >= 0.92 and ry is not None and ry == hy and ra and ha and ra & ha:
            ids_r, _ = identities(reference)
            ids_h, _ = identities(hit["record"])
            if not ids_r & ids_h:
                return {"similarity": round(similarity, 4), "shared_author_surnames": sorted(ra & ha),
                        "year": ry, "review_only": True, "hit": hit}
    return None


def deduplicate_references(raw_refs):
    count = len(raw_refs)
    parent = list(range(count))

    def find(x):
        while parent[x] != x:
            parent[x] = parent[parent[x]]
            x = parent[x]
        return x

    def union(a, b):
        a, b = find(a), find(b)
        if a != b:
            parent[b] = a

    seen = {}
    ids_by_index = []
    for i, item in enumerate(raw_refs):
        ids, _ = identities(item["record"])
        ids_by_index.append(ids)
        for ident in ids:
            if ident in seen:
                union(i, seen[ident])
            else:
                seen[ident] = i
    groups = OrderedDict()
    for i, item in enumerate(raw_refs):
        groups.setdefault(find(i), []).append(i)
    refs, duplicates = [], []
    for number, indices in enumerate(groups.values(), 1):
        representative = raw_refs[indices[0]]
        rec = representative["record"]
        rid = ref_id(rec, "ref_%04d" % number)
        ids = set().union(*(ids_by_index[i] for i in indices))
        conflicting_dois = sorted(x[4:] for x in ids if x.startswith("doi:"))
        identity_conflicts = ([{"kind": "multiple_dois_for_explicit_reference_identity", "dois": conflicting_dois}]
                              if len(conflicting_dois) > 1 else [])
        constituents = [raw_refs[i]["locator"] for i in indices]
        constituent_titles = [{"title": first(raw_refs[i]["record"], ("title", "article_title")),
                               "normalized_title": norm_fold(first(raw_refs[i]["record"], ("title", "article_title"), "")),
                               "locator": raw_refs[i]["locator"]} for i in indices]
        normalized_titles = sorted({x["normalized_title"] for x in constituent_titles if x["normalized_title"]})
        if len(normalized_titles) > 1:
            identity_conflicts.append({
                "kind": "shared_strong_identifier_with_inconsistent_titles",
                "shared_identities": sorted(ids),
                "normalized_titles": normalized_titles,
                "constituent_titles": constituent_titles,
                "constituent_locators": constituents,
                "resolution": "review_only_no_baseline_or_repair_strict_hit",
            })
        refs.append({"reference_id": rid, "record": rec, "identities": sorted(ids), "identity_conflicts": identity_conflicts,
                     "locator": representative["locator"], "constituent_locators": constituents,
                     "constituent_indices": indices})
        if len(indices) > 1:
            duplicates.append({"reference_id": rid, "merged_count": len(indices), "locators": constituents,
                               "basis": "shared strict identifier", "identity_conflicts": identity_conflicts})
    return refs, duplicates


def query_records(raw_queries, extra_hits):
    queries = []
    hit_containers = {nk(x) for x in HIT_LIST_KEYS} | {"items", "result", "resultlist"}
    for i, item in enumerate(raw_queries, 1):
        rec = item["record"]
        qid = norm_text(first(rec, ("query_id", "queryid", "id"), "q_%04d" % i))
        qs = norm_text(first(rec, ("query_string", "search_string", "query", "syntax", "search_expression"), ""))
        hits = []
        # Crossref message.items, EuropePMC resultList.result, and direct hits
        # are all located structurally, never by filename or provider label.
        for value, relative_path, parent in walk(rec):
            if parent is None or nk(parent) not in hit_containers or not isinstance(value, list):
                continue
            for hidx, hit in enumerate(value):
                if isinstance(hit, str):
                    hit = {"reference_id": hit}
                if isinstance(hit, dict):
                    full_path = item["locator"]["json_path"] + relative_path[1:] + "[%d]" % hidx
                    hits.append({"record": hit, "locator": record_locator(item["locator"]["source_file"], full_path)})
        returned = first(rec, ("returned_count", "returned", "returned_results", "result_count"), None)
        total = first(rec, ("total_results", "total", "result_total", "hit_count"), None)
        if total is None:
            for value, relative_path, parent in walk(rec):
                if isinstance(value, dict):
                    total = first(value, ("total_results", "total-results", "result_total", "hit_count", "hitCount"), None)
                    if total is not None:
                        break
        try:
            returned = int(returned) if returned is not None else len(hits)
        except (TypeError, ValueError):
            returned = len(hits)
        try:
            total = int(total) if total is not None else returned
        except (TypeError, ValueError):
            total = returned
        lexical_supported = not bool(re.search(r"\bNOT\b|[()]", qs, re.I) or (re.search(r"\bAND\b", qs, re.I) and re.search(r"\bOR\b", qs, re.I)))
        queries.append({"query_id": qid, "query_string": qs, "source": norm_text(first(rec, ("source", "source_name", "database"), "")),
                        "record": rec, "locator": item["locator"], "hits": hits,
                        "returned_count": returned, "total_results": total, "lexical_supported": lexical_supported,
                        "window": parse_window(rec, qs), "fields": parse_fields(rec, qs), "terms": query_terms(rec, qs)})
    by_id = {q["query_id"]: q for q in queries}
    for hit in extra_hits:
        qid = norm_text(first(hit["record"], ("query_id", "queryid"), ""))
        if qid in by_id:
            by_id[qid]["hits"].append(hit)
    # Deduplicate repeated observation paths without changing strict identity semantics.
    for q in queries:
        unique, seen = [], set()
        for hit in q["hits"]:
            key = (hit["locator"]["source_file"], hit["locator"]["json_path"])
            if key not in seen:
                seen.add(key)
                unique.append(hit)
        q["hits"] = unique
        if first(q["record"], ("returned_count", "returned", "returned_results", "result_count")) is None:
            q["returned_count"] = len(unique)
    return queries


def prepare_snapshots(raw_snapshots):
    out = []
    for i, item in enumerate(raw_snapshots, 1):
        rec = item["record"]
        ids, invalid = identities(rec)
        lid = local_id(rec, "local_%04d" % i)
        out.append({**item, "local_record_id": lid, "identities": sorted(ids), "invalid_ids": invalid})
    return out


def matching_snapshot_records(reference, snapshots):
    if reference.get("identity_conflicts"):
        return []
    ids = set(reference["identities"])
    out = []
    for snap in snapshots:
        if ids and ids & set(snap["identities"]):
            out.append(snap)
        elif "reference_id:" + reference["reference_id"] in snap["identities"]:
            out.append(snap)
    return out


def source_snapshots(query, snapshots):
    source = query["source"].strip().lower()
    if not source or source in {"all", "any", "multi-source", "multisource"}:
        return snapshots, False
    selected = [s for s in snapshots if s["source"].strip().lower() == source]
    return selected, bool(selected)


def evidence(status, statement, locators=None, data=None):
    return {"status": status, "statement": statement, "locators": locators or [], "data": data or {}}


def time_outside(publication, window):
    if not window["bounded"] or not publication.get("date"):
        return None
    date = publication["date"]
    # A year-only publication date is safely outside only when its whole year is outside.
    if publication.get("precision") == "year":
        year = publication["year"]
        if window["start"] and year < int(window["start"][:4]):
            return True
        if window["end"] and year > int(window["end"][:4]):
            return True
        if window["start"] and window["end"] and int(window["start"][:4]) == int(window["end"][:4]) == year:
            return False
        if (window["start"] and date < window["start"]) or (window["end"] and date > window["end"]):
            return None
        return False
    if window["start"] and date < window["start"]:
        return True
    if window["end"] and date > window["end"]:
        return True
    return False


def planned_probe(label, reference, query):
    ids = reference["identities"]
    if label in {"record_identity_anomaly", "source_absent", "result_truncation", "unknown"} and ids:
        return {"type": "exact_identifier", "identifier": ids[0], "validation_scope": "organizer_local_snapshot"}
    if label == "time_window":
        return {"type": "expanded_time_window", "query_string": query["query_string"], "validation_scope": "organizer_local_snapshot"}
    if label in {"field_scope", "terminology"}:
        return {"type": "expanded_fields", "query_string": query["query_string"], "fields": ["title", "abstract", "keywords"], "validation_scope": "organizer_local_snapshot"}
    title = first(reference["record"], ("title", "article_title"))
    if title:
        return {"type": "exact_title", "title": title, "validation_scope": "organizer_local_snapshot"}
    return {"type": "unavailable", "validation_scope": "organizer_local_snapshot"}


def attribute_omission(reference, queries, snapshots):
    global_causes = {}
    query_attributions = []
    rec = reference["record"]
    _, invalid = identities(rec)
    identity_conflicts = reference.get("identity_conflicts", [])
    local_all = matching_snapshot_records(reference, snapshots)
    title_conflicts = []
    for q in queries:
        causes = []
        exclusions = []
        fuzzy = fuzzy_identity_candidate(rec, q["hits"])
        if invalid or identity_conflicts:
            causes.append({"label": "record_identity_anomaly", "evidence_strength": "observed",
                           "reason": "The reference has an invalid or conflicting canonical identifier; this does not prove why any remote source omitted it.",
                           "evidence": [evidence("observed", "Identifier validation/conflict check", [reference["locator"]],
                                                 {"invalid_identifiers": invalid, "identity_conflicts": identity_conflicts})]})
        if fuzzy:
            h = fuzzy["hit"]
            causes.append({"label": "record_identity_anomaly", "evidence_strength": "inferred",
                           "reason": "A title/author/year-similar hit has no shared strict identifier; manual identity review is required and it was not counted as a hit.",
                           "evidence": [evidence("observed", "Similarity-only candidate retained for review", [reference["locator"], h["locator"]],
                                                 {"similarity": fuzzy["similarity"], "year": fuzzy["year"], "shared_author_surnames": fuzzy["shared_author_surnames"],
                                                  "reference_identities": reference["identities"], "hit_identities": sorted(identities(h["record"])[0])})]})
        scoped_snapshots, has_source_snapshot = source_snapshots(q, snapshots)
        local = matching_snapshot_records(reference, scoped_snapshots)
        local = sorted(local, key=lambda s: sum(len(v) for v in text_fields(s["record"]).values()), reverse=True)
        source_locators = [s["locator"] for s in local]
        if local:
            exclusions.append(evidence("observed", "Local source presence excludes source_absent for this bounded snapshot", source_locators,
                                       {"local_record_ids": [s["local_record_id"] for s in local], "source": q["source"] or None}))
        elif has_source_snapshot and q["source"]:
            sample_locators = [s["locator"] for s in scoped_snapshots[:20]]
            causes.append({"label": "source_absent", "evidence_strength": "inferred",
                           "reason": "The record is absent from the organizer-local snapshot for this source. This is bounded negative evidence, not proof of remote non-indexing.",
                           "evidence": [evidence("observed", "No strict-identity match in the available local source snapshot", sample_locators,
                                                 {"source": q["source"], "snapshot_record_count": len(scoped_snapshots), "bounded_snapshot": True})]})
        else:
            exclusions.append(evidence("unknown", "No usable local snapshot for this query source; source presence is unknown", [q["locator"]],
                                       {"source": q["source"] or None}))
        publication = pub_info(rec)
        outside = time_outside(publication, q["window"])
        if outside is True:
            causes.append({"label": "time_window", "evidence_strength": "observed",
                           "reason": "The record publication date is outside the explicit inclusive query window.",
                           "evidence": [evidence("observed", "Date/window comparison", [reference["locator"], q["locator"]],
                                                 {"publication": publication, "window": q["window"]})]})
        elif outside is None and q["window"]["bounded"]:
            exclusions.append(evidence("unknown", "Date is missing or too imprecise for a safe window comparison", [reference["locator"], q["locator"]],
                                       {"publication": publication, "window": q["window"]}))
        elif q["window"]["bounded"]:
            exclusions.append(evidence("observed", "Publication date is inside the query window", [reference["locator"], q["locator"]],
                                       {"publication": publication, "window": q["window"]}))
        time_eligible = outside is False or not q["window"]["bounded"]
        lex = query_lexical_state(local[0]["record"], q) if local and q["terms"] and q["lexical_supported"] else None
        available_text_fields = [f for f, text in text_fields(local[0]["record"]).items() if text] if local else []
        missing_text_fields = [f for f in ("title", "abstract", "keywords") if f not in available_text_fields]
        if local and q["terms"] and not available_text_fields:
            exclusions.append(evidence("unknown", "The local record has no title, abstract, or keywords text for terminology probes", [local[0]["locator"], q["locator"]]))
        if local and q["terms"] and not q["lexical_supported"]:
            exclusions.append(evidence("unknown", "Complex nested/NOT/mixed Boolean lexical semantics are not safely executable by the built-in parser", [q["locator"]],
                                       {"query_string": q["query_string"]}))
        if lex and time_eligible and q["fields"] and not lex["compatible"]:
            outside_matches = [x for x in lex["terms"] if x["matched_outside_fields"]]
            if outside_matches:
                causes.append({"label": "field_scope", "evidence_strength": "inferred",
                               "reason": "Required query text occurs in record fields outside the explicit query scope; the narrow scope is a supported explanation, not a relevance judgment.",
                               "evidence": [evidence("observed", "Field-by-field term probes", [local[0]["locator"], q["locator"]],
                                                     {"query_fields": q["fields"], "term_probes": lex["terms"]})]})
        if lex and time_eligible and available_text_fields and not lex["any_text"]:
            causes.append({"label": "terminology", "evidence_strength": "inferred",
                           "reason": "No query term or phrase occurs in the supplied locally present title, abstract, or keywords text while source presence and time eligibility are established; missing metadata fields remain a limitation.",
                           "evidence": [evidence("observed", "Title/abstract/keywords mismatch probes", [local[0]["locator"], q["locator"]],
                                                 {"term_probes": lex["terms"], "fields_tested": ["title", "abstract", "keywords"],
                                                  "available_text_fields": available_text_fields, "missing_text_fields": missing_text_fields})]})
        if q["total_results"] > q["returned_count"] and local and time_eligible and q["lexical_supported"]:
            if lex is None:
                lex = query_lexical_state(local[0]["record"], q)
            if lex["compatible"]:
                causes.append({"label": "result_truncation", "evidence_strength": "inferred",
                               "reason": "Observed total exceeds returned count and the locally present record satisfies available time and lexical constraints but is absent from returned hits.",
                               "evidence": [evidence("observed", "Truncation counts and eligible local record", [q["locator"], local[0]["locator"]],
                                                     {"total_results": q["total_results"], "returned_count": q["returned_count"],
                                                      "local_record_id": local[0]["local_record_id"], "lexical_probe": lex})]})
        # Merge repeated labels within this query without hiding multiple evidence types.
        merged = OrderedDict()
        for cause in causes:
            if cause["label"] in merged:
                merged[cause["label"]]["evidence"].extend(cause["evidence"])
                if merged[cause["label"]]["evidence_strength"] != "observed" and cause["evidence_strength"] == "observed":
                    merged[cause["label"]]["evidence_strength"] = "observed"
            else:
                merged[cause["label"]] = cause
        causes = list(merged.values())
        if causes:
            causes.sort(key=lambda c: CAUSE_PRIORITY.index(c["label"]))
            primary = causes[0]["label"]
            strength = causes[0]["evidence_strength"]
        else:
            primary, strength = "unknown", "unknown"
            causes = [{"label": "unknown", "evidence_strength": "unknown",
                       "reason": "No supplied evidence supports a cause. Non-return alone is not evidence of irrelevance or non-indexing.",
                       "evidence": exclusions or [evidence("unknown", "No attributable local evidence", [reference["locator"], q["locator"]])]}]
        for cause in causes:
            if cause["label"] != "unknown":
                probe = planned_probe(cause["label"], reference, q)
                cause["probe"] = probe
                old = global_causes.get(cause["label"])
                if old is None:
                    global_causes[cause["label"]] = {"label": cause["label"], "evidence_strength": cause["evidence_strength"],
                                                     "query_ids": [q["query_id"]], "reason": cause["reason"]}
                else:
                    old["query_ids"].append(q["query_id"])
                    if cause["evidence_strength"] == "observed":
                        old["evidence_strength"] = "observed"
        query_attributions.append({
            "query_id": q["query_id"], "source": q["source"] or None,
            "field": q["fields"] or ["title", "abstract", "keywords"],
            "window": q["window"], "query_string": q["query_string"],
            "primary_cause": primary, "evidence_strength": strength,
            "causes": causes, "exclusion_or_unknown_evidence": exclusions,
            "probe": planned_probe(primary, reference, q),
            "query_locator": q["locator"],
        })
    labels = sorted(global_causes, key=lambda x: CAUSE_PRIORITY.index(x))
    if labels:
        primary = labels[0]
        strength = global_causes[primary]["evidence_strength"]
    else:
        primary, strength = "unknown", "unknown"
    return {
        "reference_id": reference["reference_id"],
        "target_ref": {"reference_id": reference["reference_id"], "title": first(rec, ("title", "article_title")),
                       "identities": reference["identities"], "publication": pub_info(rec)},
        "locator": reference["locator"], "constituent_locators": reference["constituent_locators"],
        "primary_cause": primary, "evidence_strength": strength,
        "labels": labels or ["unknown"], "cause_summary": list(global_causes.values()),
        "query_attributions": query_attributions,
        "identity_review_required": bool(invalid or identity_conflicts) or any(c["label"] == "record_identity_anomaly" and c["evidence_strength"] == "inferred" for c in global_causes.values()),
        "attribution_supported": bool(labels),
    }


def strict_ref_for_snapshot(snap, references):
    ids = set(snap["identities"])
    matches = [r for r in references if not r.get("identity_conflicts") and ids & set(r["identities"])]
    return matches


def repair_probe_definitions(omission, primary_attr):
    ref = omission["target_ref"]
    title = ref.get("title")
    ids = ref.get("identities") or []
    labels = set(omission["labels"])
    base_attr = primary_attr or (omission["query_attributions"][0] if omission["query_attributions"] else {"query_string": "", "field": []})
    definitions = []
    if ids:
        ident = ids[0]
        definitions.append(("exact_identifier", '%s:"%s"' % (ident.split(":", 1)[0].upper(), ident.split(":", 1)[1]),
                            {"fields": ["identifier"], "window": None, "source": "all_local_snapshots", "identifier": ident}))
    if title:
        definitions.append(("exact_title", 'title:"%s"' % title,
                            {"fields": ["title"], "window": None, "source": "all_local_snapshots", "title": title}))
    if "time_window" in labels:
        definitions.append(("expanded_time_window", base_attr["query_string"] + " [window removed for local probe]",
                            {"fields": base_attr["field"], "window": None, "source": "all_local_snapshots"}))
    if labels & {"field_scope", "terminology"}:
        definitions.append(("expanded_fields", base_attr["query_string"] + " [all title/abstract/keywords]",
                            {"fields": ["title", "abstract", "keywords"], "window": None, "source": "all_local_snapshots"}))
    return definitions[:4]


def execute_repairs(omissions, queries, snapshots, references, notice):
    trials, repaired = [], set()
    qmap = {q["query_id"]: q for q in queries}
    falsified = []
    counter = 0
    for omission in omissions:
        ref = next(r for r in references if r["reference_id"] == omission["reference_id"])
        target_local = matching_snapshot_records(ref, snapshots)
        query_attrs = omission["query_attributions"]
        primary_attr = next((a for a in query_attrs if omission["primary_cause"] in [c["label"] for c in a["causes"]]), query_attrs[0] if query_attrs else None)
        for probe_type, probe_query, scope in repair_probe_definitions(omission, primary_attr):
            counter += 1
            candidates, accepted_matches, unresolved = [], [], []
            if probe_type == "exact_identifier":
                candidates = [s for s in snapshots if scope["identifier"] in s["identities"]]
                accepted_matches = [s for s in candidates if ref["reference_id"] in [r["reference_id"] for r in strict_ref_for_snapshot(s, references)]]
            elif probe_type == "exact_title":
                wanted = norm_fold(scope["title"])
                candidates = [s for s in snapshots if norm_fold(first(s["record"], ("title", "article_title"), "")) == wanted]
                for snap in candidates:
                    if ref["reference_id"] in [r["reference_id"] for r in strict_ref_for_snapshot(snap, references)]:
                        accepted_matches.append(snap)
                    else:
                        unresolved.append(snap)
            elif probe_type in {"expanded_fields", "expanded_time_window"} and primary_attr:
                q = qmap.get(primary_attr["query_id"])
                if q:
                    for snap in target_local:
                        fields = [] if probe_type == "expanded_fields" else q["fields"]
                        state = lexical_state(snap["record"], q["terms"], fields, force_fields=(probe_type == "expanded_fields"))
                        if re.search(r"\bOR\b", q["query_string"], re.I) and state["terms"]:
                            state["compatible"] = any(x["matched_scoped_fields"] for x in state["terms"])
                        if state["compatible"]:
                            candidates.append(snap)
                            accepted_matches.append(snap)
            duplicate = ref["reference_id"] in repaired
            accepted = bool(accepted_matches)
            if accepted:
                repaired.add(ref["reference_id"])
                reason = "Valid strict-identity match to a previously omitted reference in organizer-local snapshot."
                if duplicate:
                    reason += " Duplicate probe hit retained for audit but receives no additional coverage credit."
            elif ref.get("identity_conflicts"):
                reason = "Rejected: the canonical reference has unresolved identity conflicts; candidates remain review-only and cannot receive strict-hit credit."
            elif unresolved:
                reason = "Rejected: title similarity located a candidate but strict identity could not be reconciled; manual review required."
            elif not target_local:
                reason = "Rejected/inconclusive: no matching target record exists in supplied local snapshots; no live retrieval was attempted."
            else:
                reason = "Rejected: the directed local probe did not match the target under its declared field/window semantics."
            falsified_flag = bool(not accepted and target_local and not ref.get("identity_conflicts"))
            trial = {
                "trial_id": "repair_%04d" % counter,
                "probe_query": probe_query, "probe_type": probe_type,
                "target_ref": omission["target_ref"], "based_on_query_id": primary_attr["query_id"] if primary_attr else None,
                "attribution_labels": omission["labels"], "scope": scope,
                "matched_local_record_ids": [s["local_record_id"] for s in accepted_matches],
                "candidate_local_record_ids": [s["local_record_id"] for s in candidates],
                "unresolved_candidate_local_record_ids": [s["local_record_id"] for s in unresolved],
                "accepted": accepted, "rejected": not accepted, "accepted_new": accepted and not duplicate,
                "reason": reason, "validation_scope": "organizer_local_snapshot",
                "falsified": falsified_flag, "inconclusive": bool(not accepted and not target_local and not unresolved and not ref.get("identity_conflicts")),
                "evidence": [s["locator"] for s in candidates] or [s["locator"] for s in target_local],
                "live_remote_retrieval": False,
            }
            if notice:
                trial["example_notice"] = notice
            trials.append(trial)
            if falsified_flag:
                falsified.append({"trial_id": trial["trial_id"], "target_ref": omission["reference_id"],
                                  "probe_query": probe_query, "reason": reason})
    return trials, repaired, falsified


def contract_specs(contract):
    specs = []

    def add(name, schema=None, required=False):
        if not name:
            return
        if not any(x["name"] == name for x in specs):
            specs.append({"name": str(name), "schema": schema or {}, "required": bool(required)})

    if isinstance(contract, list):
        for entry in contract:
            if isinstance(entry, str):
                add(entry, required=True)
            elif isinstance(entry, dict):
                add(first(entry, ("name", "key", "id", "field")), entry, True)
    elif isinstance(contract, dict):
        properties = first(contract, ("properties",))
        if isinstance(properties, dict):
            required_names = set(as_list(first(contract, ("required",), [])))
            for name, schema in properties.items():
                add(name, schema, name in required_names)
        fields = first(contract, ("fields",))
        if isinstance(fields, dict):
            for name, schema in fields.items():
                add(name, schema if isinstance(schema, dict) else {}, False)
        elif isinstance(fields, list):
            for entry in fields:
                if isinstance(entry, str):
                    add(entry, required=True)
                elif isinstance(entry, dict):
                    add(first(entry, ("name", "key", "id", "field")), entry, bool(first(entry, ("required",), False)))
        required = first(contract, ("required_fields",))
        if isinstance(required, dict):
            for name, schema in required.items():
                add(name, schema if isinstance(schema, dict) else {}, True)
        elif isinstance(required, list):
            for entry in required:
                if isinstance(entry, str):
                    add(entry, required=True)
                elif isinstance(entry, dict):
                    add(first(entry, ("name", "key", "id", "field")), entry, True)
        if not specs and not any(nk(k) in {"properties", "fields", "requiredfields", "required", "type", "title", "description", "additionalproperties"} for k in contract):
            for name, schema in contract.items():
                add(name, schema if isinstance(schema, dict) else {}, True)
    return specs


def contract_value(name, values):
    key = nk(name)
    direct = {
        "caseid": values["case_id"], "status": values["status"], "exitcode": values["exit_code"], "sources": values["sources"],
        "uncertainty": values["uncertainty"], "changelog": values["change_log"], "changes": values["change_log"],
        "coverage": values["coverage"], "baselinecoverage": values["coverage"], "coveragemetrics": values["coverage"],
        "coveragerate": values["coverage"]["coverage_rate"], "baselinecoveragerate": values["coverage"]["coverage_rate"],
        "omissions": values["omissions"], "missingreferences": values["omissions"], "missedreferences": values["omissions"],
        "omissionattributions": values["omissions"], "attributions": values["omissions"],
        "repairtrials": values["repair_trials"], "repairs": values["repair_trials"], "repairprobes": values["repair_trials"],
        "repairevaluation": values["repair_evaluation"], "repairresults": values["repair_evaluation"],
        "queryevidence": values["query_evidence"], "queryattributions": values["query_evidence"],
        "coveragereport": values["coverage_report"], "report": values["coverage_report"],
        "candidates": values["candidates"], "searchresults": values["candidates"], "retrievedrecords": values["candidates"],
        "knownreferenceset": values["known_reference_set"], "referenceset": values["known_reference_set"],
        "summary": values["summary"], "result": values["summary"], "outputcontract": values["output_contract"],
    }
    return direct.get(key)


def json_dump(path, value):
    Path(path).write_text(json.dumps(value, ensure_ascii=False, indent=2, sort_keys=False) + "\n", encoding="utf-8")


def jsonl_dump(path, rows):
    Path(path).write_text("".join(json.dumps(row, ensure_ascii=False, sort_keys=False) + "\n" for row in rows), encoding="utf-8")


def source_records(documents):
    return [{"source_file": d["source_file"], "path": d["source_file"], "format": d["kind"],
             "sha256": d.get("sha256"), "bytes": d.get("bytes"), "parse_status": d.get("parse_status", "not_parsed")}
            for d in documents]


def identify_case(documents):
    case_id, contract, notice = "unknown_case", {}, ""
    for doc in documents:
        for value, path, parent, row in iter_nodes(doc):
            if not isinstance(value, dict):
                continue
            if case_id == "unknown_case":
                found_case = first(value, ("case_id", "caseid"))
                if found_case is not None:
                    case_id = norm_text(found_case)
            found_contract = first(value, ("output_contract", "outputcontract"))
            if not contract and isinstance(found_contract, (dict, list)):
                contract = found_contract
            if any(nk(k) in {"syntheticexample", "synthetic"} and bool(v) for k, v in value.items()):
                notice = NOTICE
    return case_id, contract, notice


def input_uncertainty(errors, documents):
    uncertainty = [{"kind": err.get("kind", "input_error"), "message": err.get("message", str(err)), "evidence": err}
                   for err in errors]
    for doc in documents:
        if doc["kind"] == "pdf":
            uncertainty.append({"kind": "pdf_full_text_not_read",
                                "message": "未读取 PDF 全文；PDF 仅登记为本地输入来源，不作为远程或全文证据。",
                                "source_file": doc["source_file"], "path": doc["source_file"]})
    return uncertainty


def write_query_evidence(path, rows):
    with Path(path).open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=QUERY_EVIDENCE_FIELDS)
        writer.writeheader()
        writer.writerows(rows)


def write_early_outputs(work, output, case_id, contract, notice, documents, errors):
    """Persist a contract-shaped, explicitly incomplete checkpoint before extraction."""
    sources = source_records(documents)
    uncertainty = [{"kind": "processing_incomplete", "message": "尚未完成：材料提取与计算尚未执行；当前结果仅为早期 partial 占位。"}]
    uncertainty.extend(input_uncertainty(errors, documents))
    change_log = [{"step": 0, "action": "early_checkpoint",
                   "detail": "已登记实际输入并识别 case_id/output_contract；材料提取与计算尚未完成。"}]
    result = {"case_id": case_id, "status": "partial", "exit_code": 2, "sources": sources,
              "uncertainty": uncertainty, "change_log": change_log, "output_contract": contract,
              "coverage": None, "omissions": None, "repair_trials": None, "repair_evaluation": None,
              "query_evidence": None, "candidates": None, "known_reference_set": None, "summary": None,
              "coverage_report": None, "validation_scope": "organizer_local_snapshot", "live_remote_retrieval": False}
    if notice:
        result["example_notice"] = notice
    for spec in contract_specs(contract):
        key = nk(spec["name"])
        mapped = {"caseid": case_id, "status": "partial", "exitcode": 2, "sources": sources,
                  "uncertainty": uncertainty, "changelog": change_log, "changes": change_log,
                  "outputcontract": contract}.get(key)
        result[spec["name"]] = mapped
        if mapped is None:
            uncertainty.append({"kind": "output_contract_field_pending",
                                "message": "Field '%s' is null because 尚未完成；后续完整结果将覆盖此占位。" % spec["name"],
                                "field": spec["name"]})
    report_lines = ["# Retrieval coverage and omission-cause audit", "", "Case: `%s`" % case_id, "",
                    "Status: `partial` (exit_code `2`)", "", "**尚未完成：这是材料提取与计算前的早期占位，后续结果将覆盖。**", ""]
    if notice:
        report_lines.extend(["**%s**" % notice, ""])
    report_lines.extend(["## Uncertainty and limits", ""] + ["- %s" % x["message"] for x in uncertainty] + [""])
    early_eval = {"status": "partial", "exit_code": 2, "validation_scope": "organizer_local_snapshot",
                  "live_remote_retrieval": False, "before": {"covered_count": None, "omitted_count": None, "coverage_rate": None},
                  "after": {"covered_count": None, "omitted_count": None, "coverage_rate": None}, "residual_omissions": [],
                  "trials_executed": 0, "accepted_probe_count": 0, "rejected_probe_count": 0,
                  "unique_repaired_reference_count": 0, "repair_unvalidated": True, "processing_incomplete": True}
    manifest = {"case_id": case_id, "status": "partial", "exit_code": 2, "early_checkpoint": True,
                "input_files": sources, "counts": {"raw_reference_records": None, "canonical_references": None,
                "baseline_queries": None, "local_snapshot_records": None, "candidate_hit_observations": None},
                "errors": errors, "uncertainty": uncertainty, "notice": notice or None}
    jsonl_dump(output / "omission_attributions.jsonl", [])
    jsonl_dump(output / "repair_trials.jsonl", [])
    json_dump(output / "repair_evaluation.json", early_eval)
    write_query_evidence(output / "query_evidence.csv", [])
    (output / "coverage_report.md").write_text("\n".join(report_lines), encoding="utf-8")
    json_dump(work / "input_snapshot_manifest.json", manifest)
    json_dump(output / "result.json", result)


def format_rate(value):
    return "null" if value is None else "%.4f" % value


def report_markdown(case_id, coverage, omissions, repair_eval, uncertainty, notice, status, exit_code):
    lines = ["# Retrieval coverage and omission-cause audit", "", "Case: `%s`" % case_id, "",
             "Status: `%s` (exit_code `%d`)" % (status, exit_code), ""]
    if notice:
        lines.extend(["**%s**" % notice, ""])
    lines += [
        "## Baseline (strict identity only)", "",
        "Denominator is the explicitly supplied known reference set after exact-identifier deduplication; it is never reconstructed from search results.",
        "", "- Canonical references: **%d**" % coverage["reference_count"],
        "- Covered: **%d**" % coverage["covered_count"], "- Omitted: **%d**" % coverage["omitted_count"],
        "- Coverage: **%s**" % format_rate(coverage["coverage_rate"]),
        "- Title/author/year similarity is review-only and cannot create a hit.", "",
        "## Omission causes", "",
        "Each omission carries one attribution record per baseline query. `observed` denotes directly observed facts, `inferred` a bounded explanation, and `unknown` an unsupported attribution.", "",
        "| Reference | Primary cause | Strength | All labels |", "|---|---|---|---|",
    ]
    for item in omissions:
        lines.append("| %s | %s | %s | %s |" % (item["reference_id"], item["primary_cause"], item["evidence_strength"], ", ".join(item["labels"])))
    lines += ["", "## Organizer-local repair validation", "",
              "All probes execute only against supplied local source snapshots. No live remote retrieval or remote coverage claim is made.", "",
              "- Before: %d/%d (%s)" % (repair_eval["before"]["covered_count"], coverage["reference_count"], format_rate(repair_eval["before"]["coverage_rate"])),
              "- After: %d/%d (%s)" % (repair_eval["after"]["covered_count"], coverage["reference_count"], format_rate(repair_eval["after"]["coverage_rate"])),
              "- Residual omissions: %d" % len(repair_eval["residual_omissions"]),
              "- Accepted probes: %d; rejected probes: %d" % (repair_eval["accepted_probe_count"], repair_eval["rejected_probe_count"]),
              "- Unique omitted references repaired: %d" % repair_eval["unique_repaired_reference_count"],
              "- Evidence-supported omissions: %d/%d" % (repair_eval["attribution_coverage"]["supported_omissions"], repair_eval["attribution_coverage"]["total_omissions"]),
              "- Repeated accepted hits do not receive additional coverage credit.", ""]
    if not repair_eval["trials_executed"]:
        lines += ["No repair trial was executable from the supplied materials; repair remains unvalidated.", ""]
    lines += ["## Uncertainty and limits", ""]
    if uncertainty:
        lines += ["- %s" % x["message"] for x in uncertainty]
    else:
        lines += ["- Local snapshots remain bounded evidence and do not establish complete remote database coverage."]
    lines += ["", "Residual reference IDs: %s" % (", ".join(repair_eval["residual_omissions"]) or "none"), ""]
    return "\n".join(lines)


def run(input_dir, work_dir, output_dir):
    work, output = Path(work_dir), Path(output_dir)
    work.mkdir(parents=True, exist_ok=True)
    output.mkdir(parents=True, exist_ok=True)
    documents, errors = load_documents(input_dir)
    case_id, contract, notice = identify_case(documents)
    # This checkpoint deliberately precedes material extraction and every calculation.
    write_early_outputs(work, output, case_id, contract, notice, documents, errors)
    raw_refs, raw_queries, raw_snapshots, extra_hits = extract_material(documents)
    references, duplicates = deduplicate_references(raw_refs)
    queries = query_records(raw_queries, extra_hits)
    snapshots = prepare_snapshots(raw_snapshots)
    uncertainty = input_uncertainty(errors, documents)
    for duplicate in duplicates:
        uncertainty.append({"kind": "reference_deduplicated", "message": "Exact-identifier duplicate merged for %s; denominator uses canonical references." % duplicate["reference_id"], "evidence": duplicate})
    for ref in references:
        for conflict in ref.get("identity_conflicts", []):
            uncertainty.append({"kind": "reference_identity_conflict",
                                "message": "Reference %s has unresolved identity conflicts; it remains review-only and cannot receive baseline or repair strict-hit credit." % ref["reference_id"],
                                "reference_id": ref["reference_id"], "evidence": conflict,
                                "constituent_locators": ref["constituent_locators"]})
    if not references:
        uncertainty.append({"kind": "reference_set_missing", "message": "No explicit known reference set could be extracted; this material absence makes the audit partial, not fatal. Coverage denominator is unavailable and was not inferred from results."})
    if references and not queries:
        uncertainty.append({"kind": "queries_missing", "message": "No baseline query observations were extracted; omissions cannot receive per-query attribution."})
    if references and not snapshots and queries:
        uncertainty.append({"kind": "local_snapshots_missing", "message": "Baseline is computable, but source presence and local repair validation are unknown; no source_absent cause is asserted and no live repair is claimed."})
    uncertainty.append({"kind": "bounded_local_evidence", "message": "Local snapshots support only organizer-local conclusions; they do not establish complete remote database coverage."})

    identity_to_refs, conflict_identity_to_refs = {}, {}
    for ref in references:
        target = conflict_identity_to_refs if ref.get("identity_conflicts") else identity_to_refs
        for ident in ref["identities"]:
            target.setdefault(ident, set()).add(ref["reference_id"])
    covered, candidates = set(), []
    for q in queries:
        for hit in q["hits"]:
            ids, invalid = identities(hit["record"])
            matched_ids = sorted(set().union(*(identity_to_refs.get(i, set()) for i in ids))) if ids else []
            conflicted_ids = sorted(set().union(*(conflict_identity_to_refs.get(i, set()) for i in ids))) if ids else []
            for rid in matched_ids:
                covered.add(rid)
            match_rule = ("shared normalized strict identifier" if matched_ids else
                          "shared identifier but reference identity conflict; review only" if conflicted_ids else
                          "no strict identity match")
            candidates.append({"query_id": q["query_id"], "source": q["source"] or first(hit["record"], ("source", "database")),
                               "record": hit["record"], "matched_reference_ids": matched_ids,
                               "identity_conflict_reference_ids": conflicted_ids, "match_rule": match_rule,
                               "identity_review_only": not bool(matched_ids), "locator": hit["locator"]})
    omissions_raw = [r for r in references if r["reference_id"] not in covered]
    omissions = [attribute_omission(r, queries, snapshots) for r in omissions_raw]
    if notice:
        for item in omissions:
            item["example_notice"] = notice
    ref_count = len(references)
    coverage = {
        "reference_count": ref_count, "covered_count": len(covered), "omitted_count": len(omissions),
        "coverage_rate": (len(covered) / ref_count if ref_count else None),
        "omission_rate": (len(omissions) / ref_count if ref_count else None),
        "denominator_rule": "explicit known reference set; exact-identifier canonical deduplication; never search-result-derived",
        "numerator_rule": "at least one baseline query hit sharing normalized DOI/PMID/PMCID/arXiv/reference_id",
        "identity_policy": "title/author/year similarity is review-only, never an automatic hit",
        "covered_reference_ids": sorted(covered), "omitted_reference_ids": [x["reference_id"] for x in omissions],
    }
    repair_trials, repaired, falsified = execute_repairs(omissions, queries, snapshots, references, notice) if omissions else ([], set(), [])
    after_covered = covered | repaired
    residual = [x["reference_id"] for x in omissions if x["reference_id"] not in repaired]
    supported = sum(1 for x in omissions if x["attribution_supported"])
    repair_eval = {
        "validation_scope": "organizer_local_snapshot", "live_remote_retrieval": False,
        "before": {"covered_count": len(covered), "omitted_count": len(omissions), "coverage_rate": coverage["coverage_rate"]},
        "after": {"covered_count": len(after_covered), "omitted_count": len(residual), "coverage_rate": len(after_covered) / ref_count if ref_count else None},
        "residual_omissions": residual, "trials_executed": len(repair_trials),
        "accepted_probe_count": sum(1 for x in repair_trials if x["accepted"]),
        "rejected_probe_count": sum(1 for x in repair_trials if x["rejected"]),
        "unique_repaired_reference_count": len(repaired), "repaired_reference_ids": sorted(repaired),
        "falsified_probes": falsified,
        "attribution_coverage": {"supported_omissions": supported, "total_omissions": len(omissions), "ratio": supported / len(omissions) if omissions else None,
                                 "definition": "fraction of omissions with at least one non-unknown evidence-supported cause across baseline queries"},
        "duplicate_credit_policy": "coverage after uses a set of unique previously omitted reference IDs; repeated probe matches never increment coverage",
        "repair_unvalidated": bool(omissions and not snapshots),
    }
    if notice:
        repair_eval["example_notice"] = notice
    sources = source_records(documents)
    query_evidence = []
    for omission in omissions:
        for attr in omission["query_attributions"]:
            query_evidence.append({
                "reference_id": omission["reference_id"], "query_id": attr["query_id"], "source": attr["source"],
                "field": "|".join(attr["field"]), "window": json.dumps(attr["window"], ensure_ascii=False, sort_keys=True),
                "query_string": attr["query_string"], "primary_cause": attr["primary_cause"],
                "evidence_strength": attr["evidence_strength"], "labels": "|".join(c["label"] for c in attr["causes"]),
                "evidence": json.dumps(attr["causes"], ensure_ascii=False, sort_keys=True),
                "probe": json.dumps(attr["probe"], ensure_ascii=False, sort_keys=True),
                "reference_locator": json.dumps(omission["locator"], ensure_ascii=False, sort_keys=True),
                "query_locator": json.dumps(attr["query_locator"], ensure_ascii=False, sort_keys=True),
                "example_notice": notice,
            })
    change_log = [
        {"step": 0, "action": "early_checkpoint", "detail": "Wrote partial/2 contract-shaped placeholders after input registration and before material extraction/calculation."},
        {"step": 1, "action": "recursive_input_ingest", "detail": "Registered all regular input files with hashes; parsed JSON/JSONL/CSV and retained source file and JSON path/CSV row locators. PDFs and other files were not treated as full-text evidence."},
        {"step": 2, "action": "baseline_strict_alignment", "detail": "Computed explicit-reference denominator and strict-identifier hits; similarity and identity-conflicted references were not accepted."},
        {"step": 3, "action": "per_query_counterfactual_attribution", "detail": "Applied transparent priority: identity, source presence, time, fields, terminology, truncation, otherwise unknown."},
        {"step": 4, "action": "organizer_local_repair_validation", "detail": "Executed directed probes only in supplied snapshots and computed unique-reference before/after/residual coverage."},
    ]
    exit_code = 0
    if (not references or errors or not queries or (omissions and not snapshots)
            or any(r.get("identity_conflicts") for r in references)):
        exit_code = 2
    status = STATUS_FOR_EXIT[exit_code]
    values = {"case_id": case_id, "status": status, "exit_code": exit_code, "sources": sources,
              "uncertainty": uncertainty, "change_log": change_log, "coverage": coverage,
              "omissions": omissions, "repair_trials": repair_trials, "repair_evaluation": repair_eval,
              "query_evidence": query_evidence, "candidates": candidates,
              "known_reference_set": [{"reference_id": r["reference_id"], "record": r["record"], "identities": r["identities"], "identity_conflicts": r.get("identity_conflicts", []), "locators": r["constituent_locators"]} for r in references],
              "summary": {"baseline": coverage, "after": repair_eval["after"], "residual_omissions": residual, "attribution_coverage": repair_eval["attribution_coverage"]},
              "output_contract": contract, "coverage_report": "pending final status mapping"}
    result = dict(values)
    result["validation_scope"] = "organizer_local_snapshot"
    result["live_remote_retrieval"] = False
    if notice:
        result["example_notice"] = notice
    unmapped = []
    for spec in contract_specs(contract):
        value = contract_value(spec["name"], values)
        if value is None:
            unmapped.append(spec["name"])
        result[spec["name"]] = value
    if unmapped:
        for name in unmapped:
            uncertainty.append({"kind": "output_contract_field_unmapped", "message": "Required output field '%s' could not be mapped safely and remains null." % name, "field": name})
        result["uncertainty"] = uncertainty
        exit_code = 2
        status = "partial"
        values["status"], values["exit_code"] = status, exit_code
        result["status"], result["exit_code"] = status, exit_code
    repair_eval["status"], repair_eval["exit_code"] = status, exit_code
    report = report_markdown(case_id, coverage, omissions, repair_eval, uncertainty, notice, status, exit_code)
    values["coverage_report"] = report
    result["coverage_report"] = report
    # Persist all required artifacts even on partial exits; fatal/3 is reserved for main's uncaught exception handler.
    jsonl_dump(output / "omission_attributions.jsonl", omissions)
    jsonl_dump(output / "repair_trials.jsonl", repair_trials)
    json_dump(output / "repair_evaluation.json", repair_eval)
    write_query_evidence(output / "query_evidence.csv", query_evidence)
    (output / "coverage_report.md").write_text(report, encoding="utf-8")
    manifest = {"case_id": case_id, "status": status, "exit_code": exit_code, "early_checkpoint": False,
                "input_files": sources, "counts": {"raw_reference_records": len(raw_refs), "canonical_references": len(references),
                "baseline_queries": len(queries), "local_snapshot_records": len(snapshots), "candidate_hit_observations": len(candidates)},
                "errors": errors, "uncertainty": uncertainty, "notice": notice or None}
    json_dump(work / "input_snapshot_manifest.json", manifest)
    # Re-map every contract field after late status and report changes.
    for spec in contract_specs(contract):
        result[spec["name"]] = contract_value(spec["name"], values)
    json_dump(output / "result.json", result)
    return exit_code


def main(argv=None):
    parser = argparse.ArgumentParser(description="Offline strict omission attribution and local repair audit")
    parser.add_argument("--input", default="/input", help="Recursive input directory; JSON/JSONL/CSV parsed, all files registered")
    parser.add_argument("--work", default="/app/work", help="Work directory for input manifest")
    parser.add_argument("--output", default="/app/output", help="Final artifact directory")
    args = parser.parse_args(argv)
    try:
        status = run(args.input, args.work, args.output)
        return status
    except Exception as exc:
        # Last-resort fatal artifact, without hiding the exception or inventing content.
        output = Path(args.output)
        work = Path(args.work)
        try:
            output.mkdir(parents=True, exist_ok=True)
            work.mkdir(parents=True, exist_ok=True)
            contract, case_id, sources, notice = {}, "unknown_case", [], ""
            try:
                docs, load_errors = load_documents(args.input)
                sources = source_records(docs)
                case_id, contract, notice = identify_case(docs)
            except Exception:
                pass
            fatal = {"case_id": case_id, "status": "fatal", "exit_code": 3, "sources": sources,
                     "uncertainty": [{"kind": "fatal_runtime_error", "message": str(exc)}],
                     "change_log": [{"step": 0, "action": "fatal", "detail": "Execution stopped by an uncaught runtime exception; no result was fabricated."}],
                     "output_contract": contract, "live_remote_retrieval": False}
            if notice:
                fatal["example_notice"] = notice
            for spec in contract_specs(contract):
                key = nk(spec["name"])
                if key == "caseid":
                    fatal[spec["name"]] = case_id
                elif key == "status":
                    fatal[spec["name"]] = "fatal"
                elif key == "exitcode":
                    fatal[spec["name"]] = 3
                elif key == "sources":
                    fatal[spec["name"]] = sources
                elif key == "uncertainty":
                    fatal[spec["name"]] = fatal["uncertainty"]
                elif key in {"changelog", "changes"}:
                    fatal[spec["name"]] = fatal["change_log"]
                elif key == "outputcontract":
                    fatal[spec["name"]] = contract
                else:
                    fatal[spec["name"]] = None
                    fatal["uncertainty"].append({"kind": "output_contract_field_unavailable_after_fatal", "message": "Field '%s' is null because execution failed." % spec["name"]})
            json_dump(output / "result.json", fatal)
            json_dump(work / "input_snapshot_manifest.json", {"case_id": case_id, "status": "fatal", "exit_code": 3,
                      "input_files": sources, "fatal_error": str(exc), "notice": notice or None})
            (output / "coverage_report.md").write_text("# Fatal audit error\n\nStatus: `fatal` (exit_code `3`)\n\n%s\n" % exc, encoding="utf-8")
            jsonl_dump(output / "omission_attributions.jsonl", [])
            jsonl_dump(output / "repair_trials.jsonl", [])
            json_dump(output / "repair_evaluation.json", {"status": "fatal", "exit_code": 3,
                      "validation_scope": "organizer_local_snapshot", "repair_unvalidated": True, "error": str(exc)})
            write_query_evidence(output / "query_evidence.csv", [])
        finally:
            print("fatal: %s" % exc, file=sys.stderr)
        return 3


if __name__ == "__main__":
    sys.exit(main())
