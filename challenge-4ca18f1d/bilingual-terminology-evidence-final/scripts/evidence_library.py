#!/usr/bin/env python3
"""Offline evidence gate for bilingual scientific terminology libraries.

Subcommands:
  init     Create an early partial result and a curation template.
  check    Validate curation; return 1 if any collected term would be demoted.
  finalize Demote unsupported terms, emit the complete output contract.
Only Python's standard library is used. No network request is made.
"""
import argparse
import copy
import datetime as dt
import hashlib
import json
import os
from pathlib import Path
import re
import sys
import unicodedata

FILES = ("terms", "pending", "sources", "evidence", "changes", "run-log")
TERM_FIELDS = ("term_id", "zh", "en", "subfield", "definition", "usage_boundary", "aliases", "evidence_ids", "status")
EVIDENCE_FIELDS = ("evidence_id", "source_id", "quote", "locator", "reading_scope")
RELATION_FIELDS = ("relation_id", "source_term_id", "target_term_id", "relation_type", "rationale", "evidence_ids")
RELATION_TYPES = {"broader", "narrower", "synonym", "related", "type_of", "method_for", "depends_on", "used_to_calculate", "characterizes", "contrasts_with", "excludes"}
READ_OK = {"read", "verified", "partially_read"}
READ_BAD = {"missing", "unread", "access_failed", "concept_mismatch"}
REQUEST_ACTIONS = {
    "correct_and_split": {"corrected_mapping_and_new", "split_concept"},
    "merge": {"merged"},
    "source_maintenance": {"source_deduplicated"},
    "update": {"update", "semantic_evidence_update", "verified_no_change"},
    "add": {"new"},
    "correct_mapping": {"corrected_zh_en_mapping"},
    "review_new_candidate": {"new_pending"},
    "semantic_reaudit": {"semantic_evidence_update", "verified_no_change"},
    "promote": {"promoted_from_pending"},
}


def load_json(path):
    with open(path, "r", encoding="utf-8") as handle:
        return json.load(handle)


def atomic_json(path, value):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    temp = path.with_name(path.name + ".tmp")
    with open(temp, "w", encoding="utf-8", newline="\n") as handle:
        json.dump(value, handle, ensure_ascii=False, indent=2)
        handle.write("\n")
    os.replace(temp, path)


def atomic_text(path, text):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    temp = path.with_name(path.name + ".tmp")
    with open(temp, "w", encoding="utf-8", newline="\n") as handle:
        handle.write(text)
    os.replace(temp, path)


def case_file(input_dir):
    for name in ("input.json", "case.json"):
        candidate = Path(input_dir) / name
        if candidate.is_file():
            return candidate
    matches = sorted(Path(input_dir).glob("*.json"))
    if not matches:
        raise ValueError("no input.json or case.json found")
    return matches[0]


def contract_fields(case):
    contract = case.get("output_contract", {})
    if isinstance(contract, dict):
        return list(contract), contract
    if isinstance(contract, list):
        return [str(x) for x in contract], {}
    return [], {}


def blank_for(value):
    if isinstance(value, list):
        return []
    if isinstance(value, dict):
        return {}
    if isinstance(value, bool):
        return False
    if isinstance(value, (int, float)):
        return None
    return None


def initial_result(case, status="partial"):
    result = {"case_id": case.get("case_id", case.get("id", "unknown")), "status": status}
    fields, template = contract_fields(case)
    for key in fields:
        result[key] = copy.deepcopy(template[key]) if key in template else None
        if key not in ("case_id", "status"):
            result[key] = blank_for(template.get(key))
    return result


def source_records(input_dir):
    path = Path(input_dir) / "sources.json"
    if not path.is_file():
        matches = sorted(Path(input_dir).rglob("sources.json"))
        path = matches[0] if matches else None
    if path is None:
        return []
    data = load_json(path)
    return data.get("sources", []) if isinstance(data, dict) else data


def curation_template(case):
    return {
        "schema_version": "term-evidence-curation/1.0",
        "case_id": case.get("case_id", case.get("id", "unknown")),
        "terms": [],
        "pending": [],
        "evidence": [],
        "relations": [],
        "changes": [],
        "contract": {},
        "incomplete": False,
        "partial_notes": "",
        "execution": {"network": "offline", "semantic_review": "agent", "external_search_performed": False}
    }


def norm_text(text):
    text = unicodedata.normalize("NFKC", str(text))
    text = re.sub(r"\\([_#*\[\]])", r"\1", text)
    return re.sub(r"\s+", " ", text).strip()


def norm_term(text):
    return norm_text(text).casefold().replace("–", "-").replace("—", "-")


def norm_doi(value):
    doi = norm_text(value).casefold()
    doi = re.sub(r"^https?://(dx\.)?doi\.org/", "", doi)
    return doi.rstrip(" .")


def source_path(source, input_dir):
    for key in ("card", "source_card", "path"):
        value = source.get(key)
        if isinstance(value, str) and value:
            path = Path(value)
            return path if path.is_absolute() else Path(input_dir) / path
    return None


def source_text(source, input_dir):
    for key in ("text", "excerpt"):
        if isinstance(source.get(key), str):
            return source[key], True
    path = source_path(source, input_dir)
    if path is not None:
        if path.is_file():
            try:
                return path.read_text(encoding="utf-8"), True
            except (OSError, UnicodeError):
                return "", False
        return "", False
    return "", False


def evidence_term_ids(item):
    values = item.get("term_ids", [item.get("term_id")])
    return [x for x in values if isinstance(x, str) and x]


def as_list(value):
    if value is None:
        return []
    return value if isinstance(value, list) else [value]


def request_records(case, input_dir):
    requests = case.get("change_requests", [])
    request_path = case.get("change_requests_path")
    if request_path:
        resolved = Path(input_dir) / request_path
        request_data = load_json(resolved)
        requests = request_data.get("requests", []) if isinstance(request_data, dict) else request_data
    elif (Path(input_dir) / "change-requests.json").is_file():
        request_data = load_json(Path(input_dir) / "change-requests.json")
        requests = request_data.get("requests", []) if isinstance(request_data, dict) else request_data
    return [r for r in requests if isinstance(r, dict) and r.get("request_id")]


def baseline_record(case, input_dir):
    path = case.get("old_table_path")
    if not path:
        return None
    data = load_json(Path(input_dir) / path)
    return data if isinstance(data, dict) else {"terms": data}


def subset_matches(selected, baseline):
    """Every declared before field must equal the frozen baseline value."""
    if not isinstance(selected, dict) or not isinstance(baseline, dict):
        return False
    for key, value in selected.items():
        if key not in baseline or baseline[key] != value:
            return False
    return True


def validate(case, sources, curation, input_dir):
    errors = []
    warnings = []
    source_map = {}
    for source in sources:
        sid = source.get("source_id")
        if not sid:
            errors.append({"code": "source_missing_id", "source": source})
            continue
        if sid in source_map:
            errors.append({"code": "duplicate_source_id", "source_id": sid})
        source_map[sid] = source

    for source in sources:
        expected = source.get("sha256")
        path = source_path(source, input_dir)
        if expected and path is not None and path.is_file():
            actual = hashlib.sha256(path.read_bytes()).hexdigest()
            if actual != expected:
                errors.append({"code": "source_sha256_mismatch", "source_id": source.get("source_id"), "expected": expected, "actual": actual})

    doi_groups = {}
    for source in sources:
        doi = norm_doi(source.get("doi", ""))
        if doi:
            doi_groups.setdefault(doi, []).append(source)
    for doi, group in doi_groups.items():
        if len(group) > 1:
            canonical = [s.get("source_id") for s in group if not s.get("canonical_source_id")]
            if len(canonical) != 1:
                errors.append({"code": "ambiguous_source_canonical", "doi": doi, "candidates": canonical})
            for source in group:
                if source.get("canonical_source_id") and source["canonical_source_id"] not in canonical:
                    errors.append({"code": "bad_source_canonical", "source_id": source.get("source_id")})

    evidence_map = {}
    for item in curation.get("evidence", []):
        eid = item.get("evidence_id")
        if not eid:
            errors.append({"code": "evidence_missing_id"})
            continue
        if eid in evidence_map:
            errors.append({"code": "duplicate_evidence_id", "evidence_id": eid})
        evidence_map[eid] = item
        missing = [key for key in EVIDENCE_FIELDS if key not in item or item[key] in (None, "", [])]
        if missing:
            errors.append({"code": "evidence_missing_fields", "evidence_id": eid, "fields": missing})
            continue
        if not evidence_term_ids(item):
            errors.append({"code": "evidence_missing_term_link", "evidence_id": eid})
            continue
        source = source_map.get(item["source_id"])
        if source is None:
            errors.append({"code": "unknown_source", "evidence_id": eid, "source_id": item["source_id"]})
            continue
        if source.get("canonical_source_id"):
            errors.append({"code": "evidence_points_to_duplicate_source", "evidence_id": eid})
        if any(e.get("code") == "source_sha256_mismatch" and e.get("source_id") == item["source_id"] for e in errors):
            errors.append({"code": "source_hash_failed", "evidence_id": eid, "source_id": item["source_id"]})
        text, available = source_text(source, input_dir)
        reading = source.get("reading_status", "read" if available else "unread")
        if reading in READ_BAD or not available:
            errors.append({"code": "source_not_readable", "evidence_id": eid, "reading_status": reading})
        elif norm_text(item["quote"]) not in norm_text(text):
            errors.append({"code": "quote_not_at_source", "evidence_id": eid, "source_id": item["source_id"]})
        span = item.get("quote_span")
        if not isinstance(span, dict) or not all(isinstance(span.get(k), int) and not isinstance(span.get(k), bool) for k in ("start_line", "end_line")):
            errors.append({"code": "quote_span_missing_or_invalid", "evidence_id": eid})
        else:
            lines = text.splitlines()
            start, end = span["start_line"], span["end_line"]
            if start < 1 or end < start or end > len(lines):
                errors.append({"code": "quote_span_out_of_range", "evidence_id": eid, "start_line": start, "end_line": end, "source_lines": len(lines)})
            elif norm_text(item["quote"]) not in norm_text("\n".join(lines[start - 1:end])):
                errors.append({"code": "quote_not_at_declared_span", "evidence_id": eid, "source_id": item["source_id"], "quote_span": span})

    term_ids = set()
    surface_seen = {}
    demotions = {}
    for term in curation.get("terms", []):
        tid = term.get("term_id")
        term_errors = []
        if not tid:
            errors.append({"code": "term_missing_id"})
            continue
        if tid in term_ids:
            term_errors.append({"code": "duplicate_term_id"})
        term_ids.add(tid)
        missing = [key for key in TERM_FIELDS if key not in term or term[key] in (None, "", []) and key != "aliases"]
        if missing:
            term_errors.append({"code": "term_missing_fields", "fields": missing})
        if term.get("status") != "collected":
            term_errors.append({"code": "invalid_collected_status"})
        for eid in term.get("evidence_ids", []):
            item = evidence_map.get(eid)
            if item is None:
                term_errors.append({"code": "unknown_evidence", "evidence_id": eid})
            elif tid not in evidence_term_ids(item):
                term_errors.append({"code": "evidence_term_mismatch", "evidence_id": eid})
            causes = [e.get("code") for e in errors if e.get("evidence_id") == eid]
            if causes:
                term_errors.append({"code": "evidence_failed_gate", "evidence_id": eid, "causes": sorted(set(causes))})
        if not term.get("evidence_ids"):
            term_errors.append({"code": "no_evidence"})
        for surface in [term.get("zh", ""), term.get("en", "")] + list(term.get("aliases", [])):
            key = norm_term(surface)
            if key and key in surface_seen and surface_seen[key] != tid:
                term_errors.append({"code": "unmerged_surface_form", "conflicts_with": surface_seen[key], "form": surface})
            elif key:
                surface_seen[key] = tid
        if term_errors:
            demotions[tid] = term_errors
            errors.extend(dict(error, term_id=tid) for error in term_errors)

    for item in curation.get("evidence", []):
        for tid in evidence_term_ids(item):
            if tid not in term_ids and not any(p.get("related_term_id") == tid for p in curation.get("pending", [])):
                warnings.append({"code": "evidence_for_pending_or_unknown_term", "evidence_id": item.get("evidence_id"), "term_id": tid})

    requests = request_records(case, input_dir)
    expected_requests = [r.get("request_id") for r in requests]
    covered_requests = [c.get("request_id") for c in curation.get("changes", []) if c.get("request_id")]
    missing_requests = sorted(set(expected_requests) - set(covered_requests))
    extra_requests = sorted(set(covered_requests) - set(expected_requests))
    if missing_requests:
        errors.append({"code": "uncovered_change_requests", "request_ids": missing_requests})
    if extra_requests:
        errors.append({"code": "unrequested_change_records", "request_ids": extra_requests})
    coverage = {"expected": len(expected_requests), "covered": len(set(expected_requests) & set(covered_requests)), "missing": missing_requests, "extra": extra_requests}
    relation_report = validate_relations(curation, evidence_map, errors)
    maintenance_report = validate_maintenance(case, input_dir, curation, term_ids, errors)
    coverage["target_missing"] = maintenance_report["target_missing"]
    coverage["baseline_missing"] = maintenance_report["baseline_missing"]
    coverage["closed"] = not (missing_requests or extra_requests or maintenance_report["target_missing"] or maintenance_report["baseline_missing"])
    return {"errors": errors, "warnings": warnings, "demotions": demotions, "change_request_coverage": coverage, "relations": relation_report, "maintenance_closure": maintenance_report}


def validate_relations(curation, evidence_map, errors):
    relations = curation.get("relations", [])
    term_ids = {t.get("term_id") for t in curation.get("terms", []) if t.get("term_id")}
    seen = set()
    hierarchy = {}
    for item in relations:
        rid = item.get("relation_id")
        if not rid or rid in seen:
            errors.append({"code": "relation_missing_or_duplicate_id", "relation_id": rid})
        seen.add(rid)
        missing = [key for key in RELATION_FIELDS if key not in item or item[key] in (None, "", []) and key != "evidence_ids"]
        if missing:
            errors.append({"code": "relation_missing_fields", "relation_id": rid, "fields": missing})
            continue
        source, target, kind = item["source_term_id"], item["target_term_id"], item["relation_type"]
        if source not in term_ids or target not in term_ids:
            errors.append({"code": "unknown_relation_target", "relation_id": rid, "source_term_id": source, "target_term_id": target})
        if source == target:
            errors.append({"code": "self_relation", "relation_id": rid})
        if kind not in RELATION_TYPES:
            errors.append({"code": "unknown_relation_type", "relation_id": rid, "relation_type": kind})
        if kind == "synonym" and source in term_ids and target in term_ids:
            errors.append({"code": "synonym_terms_not_merged", "relation_id": rid, "source_term_id": source, "target_term_id": target, "required_action": "merge into one stable term_id and retain both forms as aliases"})
        if not item.get("evidence_ids"):
            errors.append({"code": "relation_without_evidence", "relation_id": rid})
        for eid in item.get("evidence_ids", []):
            ev = evidence_map.get(eid)
            if ev is None:
                errors.append({"code": "unknown_relation_evidence", "relation_id": rid, "evidence_id": eid})
            elif any(e.get("code") for e in errors if e.get("evidence_id") == eid):
                errors.append({"code": "relation_evidence_failed_gate", "relation_id": rid, "evidence_id": eid})
        if kind == "broader":
            hierarchy.setdefault(source, set()).add(target)
        elif kind == "narrower":
            hierarchy.setdefault(target, set()).add(source)
        elif kind == "type_of":
            hierarchy.setdefault(target, set()).add(source)
    visiting, visited = set(), set()
    def visit(node):
        if node in visiting:
            return True
        if node in visited:
            return False
        visiting.add(node)
        if any(visit(nxt) for nxt in hierarchy.get(node, ())):
            return True
        visiting.remove(node)
        visited.add(node)
        return False
    cyclic = sorted({node for node in hierarchy if visit(node)})
    if cyclic:
        errors.append({"code": "relation_cycle", "term_ids": cyclic})
    return {"count": len(relations), "hierarchy_cycle": bool(cyclic)}


def validate_maintenance(case, input_dir, curation, final_term_ids, errors):
    baseline = baseline_record(case, input_dir)
    if baseline is None:
        return {"applicable": False, "target_missing": {}, "baseline_missing": []}
    source_map = {s.get("source_id"): s for s in curation.get("sources", []) if s.get("source_id")}
    legacy = baseline.get("old_evidence", [])
    legacy_failed = []
    for item in legacy:
        eid = item.get("evidence_id")
        source = source_map.get(item.get("source_id"))
        text, available = source_text(source, input_dir) if source else ("", False)
        span = item.get("quote_span", {})
        lines = text.splitlines()
        start, end = span.get("start_line"), span.get("end_line")
        span_ok = isinstance(start, int) and isinstance(end, int) and 1 <= start <= end <= len(lines)
        ok = bool(source and available and item.get("quote") and item.get("locator") and norm_text(item["quote"]) in norm_text(text) and span_ok and norm_text(item["quote"]) in norm_text("\n".join(lines[start - 1:end])))
        if not ok:
            legacy_failed.append(eid)
            errors.append({"code": "legacy_evidence_verification_failed", "evidence_id": eid, "source_id": item.get("source_id")})
    old_terms = {t.get("term_id"): t for t in baseline.get("terms", []) if t.get("term_id")}
    old_sources = {s.get("source_id"): s for s in baseline.get("sources", []) if s.get("source_id")}
    final_terms = {t.get("term_id"): t for t in curation.get("terms", []) if t.get("term_id")}
    final_pending = {p.get("related_term_id") for p in curation.get("pending", []) if p.get("related_term_id")}
    old_pending = {p.get("related_term_id"): p for p in baseline.get("pending", []) if p.get("related_term_id")}
    changes = curation.get("changes", [])
    request_targets = {}
    baseline_subjects = set()
    for request in request_records(case, input_dir):
        rid = request["request_id"]
        related = [c for c in changes if c.get("request_id") == rid]
        affected = {sid for c in related for sid in as_list(c.get("subject_ids", []))}
        targets = set(as_list(request.get("target_id", [])))
        missing_targets = sorted(targets - affected)
        if missing_targets:
            request_targets[rid] = missing_targets
            errors.append({"code": "change_request_target_uncovered", "request_id": rid, "target_ids": missing_targets})
        allowed = REQUEST_ACTIONS.get(request.get("action"))
        if allowed and not any(c.get("action") in allowed for c in related):
            errors.append({"code": "change_request_action_unclosed", "request_id": rid, "expected": sorted(allowed), "actual": sorted({c.get("action", "") for c in related})})
    for change in changes:
        cid = change.get("change_id")
        action = change.get("action")
        subjects = set(as_list(change.get("subject_ids", [])))
        baseline_subjects.update(subjects & (set(old_terms) | set(old_sources)))
        if change.get("request_id") and not subjects:
            errors.append({"code": "change_missing_subject_ids", "change_id": cid, "request_id": change.get("request_id")})
        before, after = change.get("before"), change.get("after")
        if action in {"merged", "source_deduplicated"}:
            if action == "merged":
                lineage = change.get("lineage") or {}
                merged = set(as_list(lineage.get("merged_from", [])))
                target = change.get("term_id")
                if not merged or lineage.get("target") != target:
                    errors.append({"code": "merge_lineage_invalid", "change_id": cid})
                if target not in final_terms:
                    errors.append({"code": "merge_target_not_collected", "change_id": cid, "term_id": target})
                for old_id in merged:
                    if old_id not in old_terms:
                        errors.append({"code": "merge_unknown_baseline_id", "change_id": cid, "term_id": old_id})
                    if old_id in final_term_ids:
                        errors.append({"code": "merged_id_still_collected", "change_id": cid, "term_id": old_id})
                    if old_id in old_terms and target in final_terms:
                        target_surfaces = {norm_term(x) for x in [final_terms[target].get("zh"), final_terms[target].get("en")] + list(final_terms[target].get("aliases", []))}
                        old_surfaces = {norm_term(x) for x in [old_terms[old_id].get("zh"), old_terms[old_id].get("en")] + list(old_terms[old_id].get("aliases", []))}
                        lost = sorted(old_surfaces - target_surfaces)
                        if lost:
                            errors.append({"code": "merged_surface_not_preserved", "change_id": cid, "term_id": old_id, "lost_forms": lost})
                declared = set(as_list((before or {}).get("term_ids", []))) if isinstance(before, dict) else set()
                if not merged.issubset(declared):
                    errors.append({"code": "merge_before_incomplete", "change_id": cid})
            else:
                entries = set(as_list((before or {}).get("entries", []))) if isinstance(before, dict) else set()
                canonical = (after or {}).get("canonical_source_id") if isinstance(after, dict) else None
                if not entries or canonical not in old_sources or not entries.issubset(old_sources):
                    errors.append({"code": "source_maintenance_before_invalid", "change_id": cid})
                actual = {s.get("source_id"): s.get("canonical_source_id") for s in curation.get("sources", []) if s.get("source_id") in entries}
                if set(actual) != entries or not all(sid == canonical or target == canonical for sid, target in actual.items()):
                    errors.append({"code": "source_canonical_not_closed", "change_id": cid})
            continue
        if action in {"new", "new_pending"}:
            if before is not None:
                errors.append({"code": "new_change_before_not_null", "change_id": cid})
            tid = change.get("term_id")
            if tid not in final_term_ids and tid not in final_pending:
                errors.append({"code": "new_change_target_missing", "change_id": cid, "term_id": tid})
            if action == "new_pending" and tid not in final_pending:
                errors.append({"code": "new_pending_target_not_pending", "change_id": cid, "term_id": tid})
            continue
        if action == "promoted_from_pending":
            tid = change.get("term_id")
            old = old_pending.get(tid)
            if old is None:
                errors.append({"code": "promotion_baseline_pending_missing", "change_id": cid, "term_id": tid})
            elif isinstance(before, dict) and not subset_matches(before, old):
                errors.append({"code": "change_before_not_at_baseline", "change_id": cid, "term_id": tid})
            if tid not in final_term_ids:
                errors.append({"code": "promotion_target_not_collected", "change_id": cid, "term_id": tid})
            continue
        old_id = before.get("term_id", change.get("term_id")) if isinstance(before, dict) else change.get("term_id")
        old = old_terms.get(old_id)
        if old is None:
            errors.append({"code": "change_baseline_term_missing", "change_id": cid, "term_id": old_id})
        elif isinstance(before, dict) and not subset_matches(before, old):
            errors.append({"code": "change_before_not_at_baseline", "change_id": cid, "term_id": old_id})
        target = final_terms.get(change.get("term_id"))
        if target and isinstance(after, dict):
            overlap = {k: v for k, v in after.items() if k in target}
            if not subset_matches(overlap, target):
                errors.append({"code": "change_after_not_at_output", "change_id": cid, "term_id": change.get("term_id")})
    baseline_missing = sorted(set(old_terms) - final_term_ids - final_pending - baseline_subjects)
    if baseline_missing:
        errors.append({"code": "baseline_term_unaccounted", "term_ids": baseline_missing})
    return {"applicable": True, "target_missing": request_targets, "baseline_missing": baseline_missing, "legacy_evidence": {"expected": len(legacy), "verified": len(legacy) - len(legacy_failed), "failed": legacy_failed}}


def demote_unsupported(curation, demotions):
    terms = []
    pending = copy.deepcopy(curation.get("pending", []))
    changes = copy.deepcopy(curation.get("changes", []))
    for term in curation.get("terms", []):
        tid = term.get("term_id")
        if tid not in demotions:
            terms.append(copy.deepcopy(term))
            continue
        reasons = demotions[tid]
        pending.append({
            "candidate_id": "PENDING-" + str(tid),
            "related_term_id": tid,
            "zh": term.get("zh", ""),
            "en": term.get("en", ""),
            "subfield": term.get("subfield", ""),
            "reason": "Evidence gate demotion: " + "; ".join(sorted({x["code"] for x in reasons})),
            "reason_details": reasons,
            "missing_evidence": ["A readable source whose verbatim quote and locator support the concept, definition and boundary."],
            "status": "pending"
        })
        changes.append({
            "change_id": "AUTO-DEMOTE-" + str(tid),
            "term_id": tid,
            "action": "demote_to_pending",
            "before": {"status": "collected"},
            "after": {"status": "pending"},
            "reason": reasons,
            "evidence_ids": term.get("evidence_ids", [])
        })
    return terms, pending, changes


def apply_contract(result, case, curation):
    fields, template = contract_fields(case)
    supplied = curation.get("contract", {})
    for key in fields:
        if key in supplied:
            result[key] = supplied[key]
        elif key not in result:
            result[key] = blank_for(template.get(key))
    return result


def finalize(input_dir, work, output):
    input_dir, work, output = Path(input_dir), Path(work), Path(output)
    case_path = case_file(input_dir)
    case = load_json(case_path)
    curation_path = work / "curation.json"
    if not curation_path.is_file():
        raise ValueError("missing /app/work/curation.json; run init and perform semantic curation")
    curation = load_json(curation_path)
    sources = source_records(input_dir) + curation.get("sources", [])
    report = validate(case, sources, curation, input_dir)
    terms, pending, changes = demote_unsupported(curation, report["demotions"])
    failed_eids = {e.get("evidence_id") for e in report["errors"] if e.get("evidence_id")}
    evidence_out = []
    for item in curation.get("evidence", []):
        enriched = copy.deepcopy(item)
        enriched["verification_status"] = "failed_evidence_gate" if item.get("evidence_id") in failed_eids else "passed_quote_at_declared_span"
        evidence_out.append(enriched)
    baseline = baseline_record(case, input_dir) or {}
    legacy_failed = set(report.get("maintenance_closure", {}).get("legacy_evidence", {}).get("failed", []))
    baseline_evidence = []
    for item in baseline.get("old_evidence", []):
        enriched = copy.deepcopy(item)
        enriched["verification_status"] = "failed_legacy_evidence_gate" if item.get("evidence_id") in legacy_failed else "passed_quote_at_declared_span"
        baseline_evidence.append(enriched)
    case_id = case.get("case_id", case.get("id", "unknown"))
    incomplete = bool(curation.get("incomplete", False))
    status = "partial" if incomplete or report["errors"] else "complete"
    output.mkdir(parents=True, exist_ok=True)
    payloads = {
        "terms": {"schema_version": "terms/1.1", "case_id": case_id, "terms": terms, "relations": copy.deepcopy(curation.get("relations", []))},
        "pending": {"schema_version": "pending/1.0", "case_id": case_id, "pending": pending},
        "sources": {"schema_version": "sources/1.0", "case_id": case_id, "sources": sources},
        "evidence": {"schema_version": "evidence/1.1", "case_id": case_id, "evidence": evidence_out, "baseline_evidence": baseline_evidence},
        "changes": {"schema_version": "changes/1.0", "case_id": case_id, "changes": changes},
    }
    for name, value in payloads.items():
        atomic_json(output / (name + ".json"), value)
    validation = {
        "case_id": case_id,
        "status": status,
        "collected_input": len(curation.get("terms", [])),
        "collected_output": len(terms),
        "pending_output": len(pending),
        "demoted": sorted(report["demotions"]),
        "initial_errors": report["errors"],
        "warnings": report["warnings"],
        "change_request_coverage": report["change_request_coverage"],
        "relations": report.get("relations", {"count": len(curation.get("relations", [])), "hierarchy_cycle": False}),
        "maintenance_closure": report.get("maintenance_closure", {"applicable": False}),
        "remaining_collected_errors": 0,
        "quote_rule": "Unicode NFKC and whitespace-normalized verbatim substring in both the declared source card and the declared 1-based quote_span",
        "structural_pass_not_semantic_certification": True
    }
    atomic_json(output / "validation.json", validation)
    execution = curation.get("execution", {})
    run_log = {
        "case_id": case_id,
        "status": status,
        "started_from": str(case_path.name),
        "network": "offline",
        "tools": ["Python 3 standard library", "scripts/evidence_library.py"],
        "execution": execution,
        "events": [
            {"stage": "intake", "result": "case and output_contract read; early partial result written"},
            {"stage": "semantic_curation", "result": "agent-authored curation.json preserved as raw output"},
            {"stage": "evidence_gate", "result": "quote, declared line span, source identity, concept relations and references checked"},
            {"stage": "maintenance_closure", "result": "baseline before-values, stable IDs, merge lineage and request targets checked"},
            {"stage": "finalize", "result": "atomic JSON and summary writes completed"}
        ],
        "unfinished": curation.get("partial_notes", ""),
        "official_c01_c03_run": execution.get("official_c01_c03_run", False),
        "official_dataset_limitation": execution.get("official_dataset_limitation", "")
    }
    atomic_json(output / "run-log.json", run_log)
    summary = (
        "# 术语库运行摘要\n\n"
        f"- 案例：`{case_id}`；状态：**{status}**。\n"
        f"- 正式收录 {len(terms)} 条；待补证 {len(pending)} 条；来源记录 {len(sources)} 条；证据记录 {len(evidence_out)} 条。\n"
        f"- 概念关系 {len(curation.get('relations', []))} 条。\n"
        f"- 引文按声明的来源卡行范围逐条复核；失败 {len(failed_eids)} 条，详情见 validation.json。\n"
        f"- 证据门禁自动降级 {len(report['demotions'])} 条；降级详情见 `pending.json` 与 `changes.json`。\n"
        "- 本次仅使用声明的离线材料；`collected` 是整理者收录状态，不代表独立评审通过。\n"
        "- `validation.json` 证明结构和引文子串检查，不替代概念层面的学术复核。\n"
    )
    coverage = report["change_request_coverage"]
    if coverage["expected"]:
        summary += f"- 变更请求覆盖 {coverage['covered']}/{coverage['expected']}；缺失：{coverage['missing']}。\n"
        summary += f"- 维护闭环：**{'closed' if coverage['closed'] else 'open'}**；目标缺失：{coverage['target_missing']}；旧条目未交代：{coverage['baseline_missing']}。\n"
    legacy = report.get("maintenance_closure", {}).get("legacy_evidence", {})
    if legacy.get("expected"):
        summary += f"- 冻结旧证据核验 {legacy['verified']}/{legacy['expected']} 条；旧证据原样保留在 evidence.json 的 baseline_evidence。\n"
    if curation.get("partial_notes"):
        summary += "- 未完成：" + str(curation["partial_notes"]) + "\n"
    atomic_text(output / "summary.md", summary)
    result = initial_result(case, status)
    result.update({
        "case_id": case_id,
        "status": status,
        "artifacts": {name: name + ".json" for name in FILES},
        "summary": "summary.md",
        "validation": "validation.json",
        "counts": {"terms": len(terms), "pending": len(pending), "sources": len(sources), "evidence": len(evidence_out), "baseline_evidence": len(baseline_evidence), "relations": len(curation.get("relations", []))},
        "uncertainties": curation.get("contract", {}).get("uncertainties", []),
        "partial_notes": curation.get("partial_notes", "")
    })
    apply_contract(result, case, curation)
    atomic_json(output / "result.json", result)
    return validation


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("command", choices=("init", "check", "finalize"))
    parser.add_argument("--input", required=True)
    parser.add_argument("--work", required=True)
    parser.add_argument("--output", required=True)
    args = parser.parse_args()
    try:
        case = load_json(case_file(args.input))
        Path(args.work).mkdir(parents=True, exist_ok=True)
        Path(args.output).mkdir(parents=True, exist_ok=True)
        if args.command == "init":
            atomic_json(Path(args.output) / "result.json", initial_result(case))
            target = Path(args.work) / "curation.json"
            if not target.exists():
                atomic_json(target, curation_template(case))
            print(json.dumps({"status": "partial", "case_id": case.get("case_id", case.get("id", "unknown")), "curation": str(target)}, ensure_ascii=False))
            return 0
        curation = load_json(Path(args.work) / "curation.json")
        if args.command == "check":
            report = validate(case, source_records(args.input) + curation.get("sources", []), curation, args.input)
            atomic_json(Path(args.work) / "check.json", report)
            print(json.dumps({"errors": len(report["errors"]), "warnings": len(report["warnings"])}, ensure_ascii=False))
            return 1 if report["errors"] else 0
        validation = finalize(args.input, args.work, args.output)
        print(json.dumps({"status": validation["status"], "terms": validation["collected_output"], "pending": validation["pending_output"], "demoted": len(validation["demoted"])}, ensure_ascii=False))
        return 0
    except (OSError, ValueError, json.JSONDecodeError) as exc:
        print("error: " + str(exc), file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
