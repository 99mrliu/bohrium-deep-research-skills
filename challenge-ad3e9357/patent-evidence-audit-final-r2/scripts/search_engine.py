#!/usr/bin/env python3
"""Deterministic, source-located retrieval over authorized local text records.

This program never invents a source or silently promotes a keyword hit to an
inclusion decision. It records exact query execution, stable de-duplication,
evidence locators, forward/back links, coverage and omission diagnostics.
Only Python's standard library is required.
"""
import argparse
import copy
import hashlib
import json
import os
import re
import sys
import unicodedata
from pathlib import Path

sys.dont_write_bytecode = True
VERSION = "1.1.0"
TEXT_SUFFIXES = {".txt", ".md", ".json", ".jsonl", ".csv", ".tsv", ".xml", ".html"}
ROLES = {"official_register", "official_facsimile", "publisher", "index", "aggregator", "user_material", "other"}
ACCESS = {"green", "yellow", "red"}


def read_json(path):
    with Path(path).open("r", encoding="utf-8") as handle:
        return json.load(handle)


def write_json(path, value):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name(path.name + ".tmp")
    with temporary.open("w", encoding="utf-8", newline="\n") as handle:
        json.dump(value, handle, ensure_ascii=False, indent=2, allow_nan=False)
        handle.write("\n")
    os.replace(temporary, path)


def sha256(path):
    digest = hashlib.sha256()
    with Path(path).open("rb") as handle:
        for block in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def fold(value):
    value = unicodedata.normalize("NFKC", str(value or "")).casefold()
    return re.sub(r"\s+", " ", value).strip()


def title_key(value):
    return re.sub(r"[^a-z0-9\u4e00-\u9fff]+", "", fold(value))


def number_key(value):
    return re.sub(r"[\s/]", "", fold(value))


def unique(values):
    answer, seen = [], set()
    for value in values:
        marker = json.dumps(value, ensure_ascii=False, sort_keys=True) if isinstance(value, (dict, list)) else value
        if marker not in seen:
            seen.add(marker)
            answer.append(value)
    return answer


def list_text(value):
    return [str(item) for item in value] if isinstance(value, list) else []


def query_label(query):
    if query.get("database_query"):
        return str(query["database_query"])
    parts = []
    for index, block in enumerate(query.get("blocks", []), 1):
        alternatives = block if isinstance(block, list) else [block]
        parts.append("(" + " OR ".join('"%s"' % str(item) for item in alternatives) + ")")
    if query.get("terms"):
        parts.append(" AND ".join('"%s"' % str(item) for item in query["terms"]))
    if query.get("identifiers"):
        parts.append("IDENTIFIERS=" + json.dumps(query["identifiers"], ensure_ascii=False, sort_keys=True))
    if query.get("exclude_terms"):
        parts.append("NOT (" + " OR ".join('"%s"' % str(item) for item in query["exclude_terms"]) + ")")
    prefix = " AND ".join(parts) if parts else "ALL_RECORDS"
    return "%s IN %s" % (prefix, ",".join(query.get("fields", ["all"])))


def load_records(spec, input_root, work):
    """Load explicit ranged records, or one record per authorized text file."""
    manifest = spec.get("records")
    if isinstance(manifest, str):
        manifest_path = Path(manifest)
        if not manifest_path.is_absolute():
            manifest_path = input_root / manifest_path
        manifest = read_json(manifest_path)
    if isinstance(manifest, dict):
        manifest = manifest.get("records", [])
    rows = manifest if isinstance(manifest, list) else []
    records = []
    if rows:
        for index, item in enumerate(rows, 1):
            if not isinstance(item, dict):
                raise ValueError("records[%d] must be an object" % index)
            relative = str(item.get("path") or "")
            path = resolve_source(relative, input_root, work)
            text = path.read_text(encoding="utf-8")
            start, end = item.get("char_start", 0), item.get("char_end", len(text))
            if not isinstance(start, int) or not isinstance(end, int) or not 0 <= start <= end <= len(text):
                raise ValueError("invalid character range for record %s" % item.get("document_id", index))
            records.append({
                "document_id": str(item.get("document_id") or "R%03d" % index),
                "document_kind": str(item.get("document_kind") or "unknown"),
                "title": str(item.get("title") or item.get("document_id") or "R%03d" % index),
                "identifiers": copy.deepcopy(item.get("identifiers") or []),
                "metadata": copy.deepcopy(item.get("metadata") or {}),
                "screening": copy.deepcopy(item.get("screening") or {}),
                "relevance": copy.deepcopy(item.get("relevance") or {}),
                "missing_metadata": list_text(item.get("missing_metadata")),
                "source": {"source_path": relative, "char_start": start, "char_end": end,
                           "sha256": sha256(path), "bytes": path.stat().st_size,
                           "source_role": item.get("source_role", "user_material"),
                           "source_version": item.get("source_version"),
                           "access_class": item.get("access_class", "green"),
                           "license_note": item.get("license_note", "")},
                "_text": text[start:end], "_path": path,
            })
        return records
    candidates = []
    for base, allowed in ((input_root, True), (work / "extracted", True)):
        if not base.is_dir():
            continue
        for path in sorted(base.rglob("*"), key=lambda p: p.as_posix()):
            if not path.is_file() or path.suffix.lower() not in TEXT_SUFFIXES:
                continue
            relative = path.relative_to(input_root).as_posix() if allowed and path.is_relative_to(input_root) else path.relative_to(work).as_posix()
            if any(part in {"work", "output", ".git", "__pycache__"} for part in Path(relative).parts):
                continue
            candidates.append((relative, path))
    for index, (relative, path) in enumerate(candidates, 1):
        text = path.read_text(encoding="utf-8")
        records.append({
            "document_id": "FILE:" + relative, "document_kind": "unknown", "title": path.name,
            "identifiers": [], "metadata": {}, "screening": {}, "relevance": {}, "missing_metadata": [],
            "source": {"source_path": relative, "char_start": 0, "char_end": len(text),
                       "sha256": sha256(path), "bytes": path.stat().st_size,
                       "source_role": "user_material", "source_version": None,
                       "access_class": "green", "license_note": "Authorized input text; verify source terms."},
            "_text": text, "_path": path,
        })
    return records


def resolve_source(relative, input_root, work):
    path = Path(relative)
    options = [path] if path.is_absolute() else [input_root / path, work / path]
    for option in options:
        resolved = option.resolve()
        if resolved.is_file() and (resolved.is_relative_to(input_root) or resolved.is_relative_to(work)):
            return resolved
    raise FileNotFoundError("source not found inside authorized roots: %s" % relative)


def identifier_variants(identifiers):
    from patent_number import normalize
    answer = []
    for item in identifiers:
        if isinstance(item, str):
            item = {"raw": item, "role": "unknown"}
        if not isinstance(item, dict) or not item.get("raw"):
            continue
        normalized = normalize(str(item["raw"]), item.get("role", "unknown"))
        answer.append({"raw": str(item["raw"]), "normalized": normalized["normalized"],
                       "role": normalized["role"], "kind_code": normalized.get("kind_code"),
                       "existence_verified": False, "warnings": normalized.get("warnings", [])})
    return answer


def searchable_text(record, fields):
    chunks = [record["title"]]
    metadata = record.get("metadata", {})
    for field in fields:
        if field == "all":
            chunks.extend([record["_text"], json.dumps(metadata, ensure_ascii=False)])
        elif field in {"title", "text", "abstract", "claim", "claims", "references", "citations"}:
            chunks.append(record["_text"] if field in {"text", "abstract", "claim", "claims", "references", "citations"} else record["title"])
        elif field.startswith("metadata."):
            value = metadata
            for token in field.split(".")[1:]:
                value = value.get(token, "") if isinstance(value, dict) else ""
            chunks.append(json.dumps(value, ensure_ascii=False) if not isinstance(value, str) else value)
        else:
            raise ValueError("unsupported search field: %s" % field)
    chunks.extend(json.dumps(item, ensure_ascii=False) for item in record.get("identifiers", []))
    return "\n".join(chunks)


def find_matches(query, record):
    fields = query.get("fields") or ["all"]
    haystack = searchable_text(record, fields)
    haystack_fold = fold(haystack)
    blocks = query.get("blocks") or []
    if query.get("terms"):
        blocks = blocks + [[term] for term in query["terms"]]
    if query.get("identifiers"):
        # Identifier searches use normalized equality, not JSON formatting.
        wanted = {number_key(item.get("normalized") or item.get("raw")) for item in query["identifiers"] if isinstance(item, dict)}
        observed = {number_key(item.get("normalized")) for item in identifier_variants(record.get("identifiers", []))}
        if not wanted.intersection(observed):
            return []
    block_hits = []
    for block in blocks:
        alternatives = block if isinstance(block, list) else [block]
        matched = next((str(term) for term in alternatives if fold(term) in haystack_fold), None)
        if matched is None:
            return []
        block_hits.append(matched)
    if not blocks:
        block_hits = ["all_records"]
    if query.get("exclude_terms") and any(fold(term) in haystack_fold for term in query["exclude_terms"]):
        return []
    return block_hits


def first_locator(record, query):
    text = record["_text"]
    folded_parts = []
    starts, ends = [], []
    offset = 0
    for char in text:
        piece = fold(char)
        if piece.isspace():
            piece = " "
        if piece == " " and folded_parts and folded_parts[-1] == " ":
            starts.append(offset)
            ends.append(offset)
            continue
        folded_parts.append(piece)
        starts.append(offset)
        offset += len(piece)
        ends.append(offset)
    folded = "".join(folded_parts)
    terms = []
    for block in query.get("blocks", []):
        terms.extend(block if isinstance(block, list) else [block])
    terms.extend(query.get("terms", []))
    for term in terms:
        needle = fold(term)
        position = folded.find(needle)
        if position >= 0:
            original_start = next((i for i, end in enumerate(ends) if end > position), len(text))
            original_end = next((i + 1 for i, start in enumerate(starts) if start >= position + len(needle)), len(text))
            start = record["source"]["char_start"] + original_start
            end = record["source"]["char_start"] + original_end
            quote = text[start - record["source"]["char_start"]:end - record["source"]["char_start"]]
            return {"char_start": start, "char_end": end}, quote, str(term)
    start = record["source"]["char_start"]
    end = min(start + 120, record["source"]["char_end"])
    return {"char_start": start, "char_end": end}, text[:end - start], "record"


def canonical_key(record):
    identifiers = identifier_variants(record.get("identifiers", []))
    for role in ("publication", "grant"):
        values = sorted({item["normalized"] for item in identifiers if item["role"] == role})
        if values:
            return "patent:" + number_key(values[0]), "normalized_" + role
    doi = record.get("metadata", {}).get("doi")
    if doi:
        return "doi:" + fold(doi), "normalized_doi"
    if record.get("document_kind") != "patent" and record.get("title"):
        return "title:%s:%s" % (record.get("document_kind"), title_key(record["title"])), "exact_normalized_title"
    return "record:%s:%s" % (record["source"]["source_path"], record["source"]["char_start"]), "source_range"


def build_candidates(records, queries):
    groups = {}
    order = []
    for record in records:
        key, basis = canonical_key(record)
        if key not in groups:
            groups[key] = {"key": key, "basis": basis, "records": []}
            order.append(key)
        groups[key]["records"].append(record)
    candidates, dedup = [], []
    for key in order:
        group = groups[key]
        members = group["records"]
        primary = members[0]
        identifiers = unique([item for record in members for item in identifier_variants(record.get("identifiers", []))])
        candidate = {
            "candidate_id": "C%03d" % (len(candidates) + 1),
            "document_id": primary["document_id"], "document_kind": primary["document_kind"],
            "title": primary["title"], "identifiers": identifiers,
            "metadata": copy.deepcopy(primary.get("metadata", {})),
            "relevance": {"matched_concepts": [], "rationale": "", "ranking_factors": []},
            "screening": copy.deepcopy(primary.get("screening") or {"decision": "uncertain", "reason": "检索命中尚需按案例相关性标准复核。"}),
            "matched_query_ids": [], "evidence_ids": [], "provenance": [],
            "duplicate_of": None, "duplicate_group": key,
            "missing_metadata": unique([item for record in members for item in record.get("missing_metadata", [])]),
        }
        for record in members:
            candidate["provenance"].append({key: copy.deepcopy(value) for key, value in record["source"].items()})
            if record.get("relevance"):
                candidate["relevance"].update(copy.deepcopy(record["relevance"]))
            if record.get("screening"):
                candidate["screening"] = copy.deepcopy(record["screening"])
        candidates.append(candidate)
        if len(members) > 1:
            conflicts = [{"field": field, "values": unique([record.get(field) for record in members])}
                         for field in ("title", "document_kind") if len({json.dumps(record.get(field), sort_keys=True) for record in members}) > 1]
            metadata_keys = sorted({str(key) for record in members for key in record.get("metadata", {})})
            for field in metadata_keys:
                values = unique([record.get("metadata", {}).get(field) for record in members])
                if len({json.dumps(value, sort_keys=True, ensure_ascii=False) for value in values}) > 1:
                    conflicts.append({"field": "metadata." + field, "values": values})
            dedup.append({"group_id": key, "basis": group["basis"], "kept_candidate_id": candidate["candidate_id"],
                          "source_document_ids": [record["document_id"] for record in members],
                          "source_paths": unique([record["source"]["source_path"] for record in members]),
                          "decision": "merged", "reason": "稳定标识或精确规范标题一致；未按相似标题或共同关键词合并。",
                          "conflicts": conflicts})
    return candidates, dedup


def execute(spec, input_root, work):
    input_root, work = Path(input_root).resolve(), Path(work).resolve()
    if spec.get("access_class", "green") not in ACCESS:
        raise ValueError("spec access_class must be green/yellow/red")
    if spec.get("access_class") == "red":
        raise ValueError("red sources cannot be searched or retained by this local engine")
    records = load_records(spec, input_root, work)
    red_records = [record["document_id"] for record in records if record["source"].get("access_class") == "red"]
    if red_records:
        raise ValueError("red source records cannot be searched or retained: %s" % ", ".join(red_records))
    candidates, dedup = build_candidates(records, spec.get("queries", []))
    by_record = {}
    for record in records:
        key, _ = canonical_key(record)
        by_record.setdefault(key, []).append(record)
    queries, evidence, omissions = [], [], []
    query_ids = set()
    for index, raw in enumerate(spec.get("queries", []), 1):
        if not isinstance(raw, dict):
            raise ValueError("queries[%d] must be an object" % index)
        query = copy.deepcopy(raw)
        query["query_id"] = str(query.get("query_id") or "Q%03d" % index)
        if query["query_id"] in query_ids:
            raise ValueError("duplicate query_id: %s" % query["query_id"])
        query_ids.add(query["query_id"])
        query.setdefault("track", "topic")
        query.setdefault("coverage_ids", [])
        query["database"] = str(query.get("database") or spec.get("database") or "AUTHORIZED-LOCAL-CORPUS")
        query["exact_query"] = query_label(query)
        query["query_date"] = str(query.get("query_date") or spec.get("query_date") or "")
        query["filters"] = query.get("filters", {})
        query["outcome"] = "hits"
        query["hit_count"] = 0
        query["candidate_ids"] = []
        query["evidence_ids"] = []
        query["coverage_limit"] = str(query.get("coverage_limit") or "仅覆盖实际提供或获准抽取的本地文本，不代表全球数据库穷尽。")
        query["access_class"] = spec.get("access_class", "green")
        query["source_version"] = query.get("source_version") or spec.get("source_version")
        for record in records:
            kinds = query.get("filters", {}).get("document_kind")
            if kinds and record["document_kind"] not in kinds:
                continue
            matched = find_matches(query, record)
            if not matched:
                continue
            key, _ = canonical_key(record)
            candidate = next(item for item in candidates if item["duplicate_group"] == key)
            locator, quote, term = first_locator(record, query)
            eid = "E-%s-%s-%02d" % (query["query_id"], candidate["candidate_id"], len(query["evidence_ids"]) + 1)
            source = record["source"]
            item = {"evidence_id": eid, "source_path": source["source_path"], "sha256": source["sha256"],
                    "field": "retrieval_hit:" + query.get("track", "topic"), "quote": quote,
                    "locator": dict(locator, page=record.get("page")), "source_role": source["source_role"],
                    "retrieved_at": query["query_date"], "source_version": source["source_version"] or query.get("source_version"),
                    "access_class": source["access_class"], "license_note": source["license_note"],
                    "extraction": {"method": "provided_text", "text_path": None}, "raw_response_path": None,
                    "source_base": "work" if source["source_path"].startswith("extracted/") else "input",
                    "query_id": query["query_id"], "candidate_id": candidate["candidate_id"], "matched_term": term}
            if source["access_class"] == "red":
                item["quote"] = ""
                item["raw_response_path"] = None
            evidence.append(item)
            query["evidence_ids"].append(eid)
            candidate["evidence_ids"].append(eid)
            candidate["matched_query_ids"].append(query["query_id"])
            candidate["relevance"]["matched_concepts"] = unique(candidate["relevance"]["matched_concepts"] + matched)
            if query["query_id"] not in candidate["matched_query_ids"]:
                candidate["matched_query_ids"].append(query["query_id"])
            if candidate["candidate_id"] not in query["candidate_ids"]:
                query["candidate_ids"].append(candidate["candidate_id"])
            query["hit_count"] += 1
        if not query["hit_count"]:
            query["outcome"] = "empty"
        queries.append(query)
        if query["outcome"] == "empty":
            omissions.append({"omission_id": "O-EMPTY-" + query["query_id"], "coverage_ids": query["coverage_ids"],
                              "area": "recall", "description": "%s 零命中；仅表示本地语料、字段和检索式未命中。" % query["query_id"],
                              "impact": "不能推断相关文献不存在；应检查同义词、分类号、引证和未覆盖来源。",
                              "status": "accepted_empty" if query.get("coverage_limit") else "open",
                              "resolution": query.get("coverage_limit", ""), "followup_query_ids": []})
    for candidate in candidates:
        candidate["matched_query_ids"] = unique(candidate["matched_query_ids"])
        candidate["relevance"]["matched_concepts"] = unique(candidate["relevance"]["matched_concepts"])
        candidate["relevance"]["rationale"] = candidate["relevance"].get("rationale") or (
            "命中查询 %s；命中词：%s。该记录不自动构成相关性结论。" %
            (", ".join(candidate["matched_query_ids"]), ", ".join(candidate["relevance"]["matched_concepts"])))
        candidate["ranking_factors"] = candidate["relevance"].get("ranking_factors") or [
            {"factor": "query_coverage", "value": len(candidate["matched_query_ids"])},
            {"factor": "independent_sources", "value": len(candidate["provenance"])}]
        candidate["rank"] = None
    requirements = spec.get("coverage_requirements") or []
    if isinstance(requirements, list):
        requirements = [({"coverage_id": "COV%03d" % (i + 1), "requirement": value, "required": True} if isinstance(value, str) else value)
                        for i, value in enumerate(requirements)]
    else:
        raise ValueError("coverage_requirements must be an array")
    matrix = build_coverage(requirements, queries, candidates, evidence, omissions)
    return {"engine_version": VERSION, "case_id": spec.get("case_id"), "synthetic_example": bool(spec.get("synthetic_example", False)),
            "query_date": spec.get("query_date"), "queries": queries, "candidates": candidates,
            "evidence": evidence, "dedup_report": dedup, "coverage_requirements": requirements,
            "coverage_matrix": matrix, "omissions": omissions,
            "summary": {"record_count": len(records), "query_count": len(queries), "candidate_count": len(candidates),
                        "evidence_count": len(evidence), "merged_source_records": sum(len(item["source_document_ids"]) - 1 for item in dedup),
                        "empty_query_ids": [q["query_id"] for q in queries if q["outcome"] == "empty"]}}


def build_coverage(requirements, queries, candidates, evidence, omissions):
    rows = []
    qmap = {q["query_id"]: q for q in queries}
    cmap = {c["candidate_id"]: c for c in candidates}
    for requirement in requirements:
        cid = str(requirement.get("coverage_id") or "")
        qids = [q["query_id"] for q in queries if cid in q.get("coverage_ids", [])]
        successful = [qid for qid in qids if qmap[qid]["outcome"] in {"hits", "empty"}]
        cids = unique([candidate_id for qid in qids for candidate_id in qmap[qid]["candidate_ids"]])
        eids = unique([eid for qid in qids for eid in qmap[qid]["evidence_ids"]])
        gaps = []
        if not successful:
            gaps.append("没有成功执行的关联查询")
        pending = [candidate_id for candidate_id in cids if cmap[candidate_id]["screening"].get("decision") == "uncertain"]
        if pending:
            gaps.append("存在待筛选候选")
        if successful and not cids:
            gaps.append("已执行但零命中；需确认同义词、分类号、引证或来源覆盖")
        open_items = [o for o in omissions if cid in o.get("coverage_ids", []) and o.get("status") == "open"]
        if open_items:
            gaps.append("存在开放遗漏")
        rows.append({"coverage_id": cid, "requirement": requirement.get("requirement", ""),
                     "required": requirement.get("required", True) is not False, "query_ids": qids,
                     "successful_query_ids": successful, "candidate_ids": cids, "evidence_ids": eids,
                     "included_candidate_ids": [x for x in cids if cmap[x]["screening"].get("decision") == "include"],
                     "excluded_candidate_ids": [x for x in cids if cmap[x]["screening"].get("decision") == "exclude"],
                     "pending_candidate_ids": pending, "omission_ids": [o.get("omission_id") for o in omissions if cid in o.get("coverage_ids", [])],
                     "status": "covered" if successful and not gaps else "partial" if successful or cids else "uncovered",
                     "gaps": gaps, "next_action": "补充查询、筛选或证据" if gaps else "保留现有检索与筛选依据"})
    mapped = {row["coverage_id"] for row in rows}
    for query in queries:
        for cid in query.get("coverage_ids", []):
            if cid not in mapped:
                rows.append({"coverage_id": cid, "requirement": "", "required": True, "query_ids": [query["query_id"]],
                             "successful_query_ids": [query["query_id"]], "candidate_ids": query["candidate_ids"],
                             "evidence_ids": query["evidence_ids"], "status": "partial", "gaps": ["查询引用了未声明覆盖要求"], "next_action": "补充覆盖定义"})
    return rows


def remap_search_ids(search, kept_candidates, kept_evidence):
    """Keep generated IDs stable unless they collide with retained manual records."""
    used_candidates = {item.get("candidate_id") for item in kept_candidates if item.get("candidate_id")}
    candidate_map = {}
    for candidate in search.get("candidates", []):
        old = candidate["candidate_id"]
        new = old
        suffix = 1
        while new in used_candidates:
            new = "%s-R%02d" % (old, suffix)
            suffix += 1
        candidate_map[old] = new
        used_candidates.add(new)
        candidate["candidate_id"] = new

    used_evidence = {item.get("evidence_id") for item in kept_evidence if item.get("evidence_id")}
    evidence_map = {}
    for item in search.get("evidence", []):
        old = item["evidence_id"]
        new = old
        suffix = 1
        while new in used_evidence:
            new = "%s-R%02d" % (old, suffix)
            suffix += 1
        evidence_map[old] = new
        used_evidence.add(new)
        item["evidence_id"] = new
        if item.get("candidate_id") in candidate_map:
            item["candidate_id"] = candidate_map[item["candidate_id"]]

    for query in search.get("queries", []):
        query["candidate_ids"] = [candidate_map.get(cid, cid) for cid in query.get("candidate_ids", [])]
        query["evidence_ids"] = [evidence_map.get(eid, eid) for eid in query.get("evidence_ids", [])]
    for candidate in search.get("candidates", []):
        candidate["evidence_ids"] = [evidence_map.get(eid, eid) for eid in candidate.get("evidence_ids", [])]
    for duplicate in search.get("dedup_report", []):
        if duplicate.get("kept_candidate_id") in candidate_map:
            duplicate["kept_candidate_id"] = candidate_map[duplicate["kept_candidate_id"]]
    return candidate_map, evidence_map


def merge_record(search, record_path):
    record = read_json(record_path)
    if record.get("case_id") != search.get("case_id") and search.get("case_id"):
        raise ValueError("case_id mismatch")
    local_ids = {q["query_id"] for q in search["queries"]}
    previous_candidates = record.get("candidates", [])
    kept_queries = [q for q in record.get("queries", []) if q.get("query_id") not in local_ids]
    linked_candidates = {cid for q in record.get("queries", []) if q.get("query_id") in local_ids for cid in q.get("candidate_ids", [])}
    external_candidate_ids = {cid for q in kept_queries for cid in q.get("candidate_ids", [])}
    kept_candidates = [c for c in previous_candidates
                       if (c.get("candidate_id") not in linked_candidates or c.get("candidate_id") in external_candidate_ids)
                       and not set(c.get("matched_query_ids", [])).intersection(local_ids)]
    generated_evidence_ids = {e["evidence_id"] for e in search["evidence"]}
    kept_query_ids = {q.get("query_id") for q in kept_queries}
    external_evidence_ids = {eid for q in kept_queries for eid in q.get("evidence_ids", [])}
    kept_evidence = [e for e in record.get("evidence", [])
                     if e.get("query_id") not in local_ids
                     and (e.get("evidence_id") not in generated_evidence_ids
                          or e.get("query_id") in kept_query_ids or e.get("evidence_id") in external_evidence_ids)]
    remap_search_ids(search, kept_candidates, kept_evidence)
    merged_candidates = copy.deepcopy(search["candidates"])
    for candidate in merged_candidates:
        prior = next((item for item in previous_candidates if item.get("document_id") == candidate.get("document_id") or
                      (item.get("duplicate_group") and item.get("duplicate_group") == candidate.get("duplicate_group"))), None)
        if prior:
            for field in ("screening", "rank"):
                if field in prior:
                    candidate[field] = copy.deepcopy(prior[field])
            if prior.get("relevance"):
                matched_concepts = unique(candidate["relevance"].get("matched_concepts", []) +
                                          prior["relevance"].get("matched_concepts", []))
                candidate["relevance"].update(copy.deepcopy(prior["relevance"]))
                candidate["relevance"]["matched_concepts"] = matched_concepts
    record["queries"] = kept_queries + copy.deepcopy(search["queries"])
    record["candidates"] = kept_candidates + merged_candidates
    record["evidence"] = kept_evidence + copy.deepcopy(search["evidence"])
    new_group_ids = {item.get("group_id") for item in search["dedup_report"]}
    retained_dedup = [item for item in record.get("dedup_report", []) if item.get("group_id") not in new_group_ids]
    record["dedup_report"] = retained_dedup + copy.deepcopy(search["dedup_report"])
    requirements = copy.deepcopy(record.get("coverage_requirements", []))
    positions = {item.get("coverage_id"): index for index, item in enumerate(requirements) if isinstance(item, dict)}
    for requirement in search["coverage_requirements"]:
        coverage_id = requirement.get("coverage_id")
        if coverage_id in positions:
            requirements[positions[coverage_id]] = copy.deepcopy(requirement)
        else:
            positions[coverage_id] = len(requirements)
            requirements.append(copy.deepcopy(requirement))
    record["coverage_requirements"] = requirements
    manual = [o for o in record.get("omissions", []) if o.get("omission_id") not in {x.get("omission_id") for x in search["omissions"]}]
    record["omissions"] = manual + copy.deepcopy(search["omissions"])
    record["coverage_matrix"] = build_coverage(record["coverage_requirements"], record["queries"], record["candidates"], record["evidence"], record["omissions"])
    record.setdefault("change_records", []).append({"change": "local_retrieval_merged", "reason": "确定性执行查询并回链候选、证据、去重与覆盖遗漏", "engine_version": VERSION})
    write_json(record_path, record)
    return record


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("command", choices=["run", "merge"])
    parser.add_argument("--spec", required=True, help="JSON query specification")
    parser.add_argument("--input-root", required=True)
    parser.add_argument("--work", required=True)
    parser.add_argument("--output", help="run: search_results.json path")
    parser.add_argument("--record", help="merge: audit_record.json to update")
    args = parser.parse_args(argv)
    try:
        spec = read_json(args.spec)
        search = execute(spec, Path(args.input_root).resolve(), Path(args.work).resolve())
        if args.command == "run":
            if not args.output:
                parser.error("run requires --output")
            write_json(args.output, search)
            print(json.dumps({"status": "completed", "summary": search["summary"], "output": args.output}, ensure_ascii=False))
            return 0
        if not args.record:
            parser.error("merge requires --record")
        record = merge_record(search, args.record)
        print(json.dumps({"status": "merged", "queries": len(record.get("queries", [])), "candidates": len(record.get("candidates", []))}, ensure_ascii=False))
        return 0
    except (OSError, ValueError, TypeError, KeyError, json.JSONDecodeError) as exc:
        print("ERROR: %s: %s" % (type(exc).__name__, exc), file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
