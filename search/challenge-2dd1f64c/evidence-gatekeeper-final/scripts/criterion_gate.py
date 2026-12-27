#!/usr/bin/env python3
"""Criterion-gated abstract screening; Python standard library only.

Without --assessments, writes an honest all-pending partial result and a template.
With --assessments, recomputes labels from facet gates and exact source quotes.
"""
import argparse
import copy
import hashlib
import json
import math
import re
import sys
from pathlib import Path

FACETS = ("population", "intervention", "method", "outcome", "timeframe")
STATES = {"match", "mismatch", "unknown", "not_applicable"}
LABEL_ORDER = {"keep": 0, "pending": 1, "exclude": 2}
RELEVANCE_ORDER = {"direct": 0, "indirect": 1, "unclear": 2, "none": 3}


def read_json(path):
    try:
        return json.loads(Path(path).read_text(encoding="utf-8"))
    except Exception as exc:
        print("ERROR: cannot read UTF-8 JSON %s: %s" % (path, exc), file=sys.stderr)
        raise SystemExit(2)


def save_json(value, path):
    target = Path(path)
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(json.dumps(value, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def walk(value, path="$"):
    yield value, path
    if isinstance(value, dict):
        for key, child in value.items():
            yield from walk(child, path + "." + str(key))
    elif isinstance(value, list):
        for index, child in enumerate(value):
            yield from walk(child, path + "[%d]" % index)


def candidate_pool(case):
    pools = []
    for value, path in walk(case):
        if not isinstance(value, list) or not value:
            continue
        if all(isinstance(item, dict) and isinstance(item.get("title"), str) for item in value):
            preferred = any(word in path.lower() for word in ("candidate", "record", "paper", "reference"))
            pools.append((1 if preferred else 0, len(value), path, value))
    if not pools:
        return [], None
    pools.sort(key=lambda item: (item[0], item[1]), reverse=True)
    return pools[0][3], pools[0][2]


def source_id(record, index):
    for key in ("record_id", "paper_id", "id", "doi", "DOI"):
        value = record.get(key)
        if isinstance(value, (str, int)) and str(value).strip():
            return str(value).strip()
    return "input-%04d" % (index + 1)


def indexed_records(records):
    result, counts = [], {}
    for index, record in enumerate(records):
        original = source_id(record, index)
        counts[original] = counts.get(original, 0) + 1
        uid = original if counts[original] == 1 else "%s~%d" % (original, counts[original])
        result.append((uid, original, index, record))
    return result


def case_identifier(case, path):
    if isinstance(case, dict):
        for key in ("case_id", "caseId"):
            if isinstance(case.get(key), str) and case[key].strip():
                return case[key].strip()
    return Path(path).stem


def contract_names(case):
    raw = None
    for value, _ in walk(case):
        if isinstance(value, dict) and "output_contract" in value:
            raw = value["output_contract"]
            break
    names = []
    if isinstance(raw, dict):
        schema = raw.get("properties") if isinstance(raw.get("properties"), dict) else raw
        for key, spec in schema.items():
            if key not in {"required", "fields", "type", "description"}:
                names.append(str(key))
        if isinstance(raw.get("fields"), list):
            raw = raw["fields"]
        elif isinstance(raw.get("required"), list):
            names.extend(str(item) for item in raw["required"] if isinstance(item, str))
    if isinstance(raw, list):
        for item in raw:
            if isinstance(item, str):
                names.append(item)
            elif isinstance(item, dict) and item.get("name"):
                names.append(str(item["name"]))
    elif isinstance(raw, str):
        names.append(raw)
    return list(dict.fromkeys(["case_id"] + names))


def blank_assessments(case_id, entries):
    return {
        "case_id": case_id,
        "criterion_set": {
            "research_question_interpretation": None,
            "required_facets": ["population", "method", "outcome"],
            "facet_definitions": {name: "Replace with the question-specific requirement, or mark not required." for name in FACETS},
            "exclusion_rules": ["Replace with explicit exclusions from the research question/task."],
            "scope_note": "Only user-stated restrictions are mandatory; do not invent year, language, or design limits."
        },
        "ranking_policy": {
            "k": 0,
            "k_source": "No cutoff supplied; use requested_top_k/top_k/k from the actual case when present.",
            "note": "Priority is a deterministic relevance-screening aid, not study quality or effect size."
        },
        "families": [],
        "decisions": [
            {
                "record_id": uid,
                "relevance": "unclear",
                "confidence": 0.0,
                "facets": {
                    name: {"status": "unknown", "evidence": None, "note": "not assessed"}
                    for name in FACETS
                },
                "exclusion": {"status": "unclear", "rule": None, "evidence": None},
                "rationale": "not assessed"
            }
            for uid, _, _, _ in entries
        ]
    }


def exact_quote(evidence, record):
    if not isinstance(evidence, dict):
        return False
    field, quote = evidence.get("field"), evidence.get("quote")
    return (field in {"title", "abstract"} and isinstance(quote, str) and bool(quote.strip())
            and isinstance(record.get(field), str) and quote in record[field])


def evidence_object(evidence, record):
    if not exact_quote(evidence, record):
        return None
    field, quote = evidence["field"], evidence["quote"]
    start = record[field].index(quote)
    return {"field": field, "quote": quote, "start": start, "end": start + len(quote),
            "locator": "exact substring of this record's %s" % field}


def normalized_text(value):
    return re.sub(r"\s+", " ", str(value or "").strip().casefold())


def normalized_doi(record):
    value = record.get("doi") or record.get("DOI")
    if not isinstance(value, str):
        return None
    value = re.sub(r"^https?://(dx\.)?doi\.org/", "", value.strip().casefold())
    value = re.sub(r"^doi:\s*", "", value)
    return value or None


def metadata_completeness(record):
    fields = ("title", "abstract", "authors", "year", "doi", "DOI", "venue", "journal")
    return sum(bool(record.get(field)) for field in fields) / len(fields)


def publication_stage(record):
    text = " ".join(str(record.get(key, "")) for key in
                    ("publication_status", "version", "type", "venue", "journal")).lower()
    if "preprint" in text or "under review" in text:
        return -1
    if "accept" in text:
        return 2
    if "publish" in text or "journal" in text or record.get("journal"):
        return 3
    return 0


def construct_families(entries, specifications):
    """Keep exports visible; only explicit or exact DOI+title matches are grouped."""
    by_id = {uid: (original, index, record, item) for uid, original, index, record, item in entries}
    membership, groups, issues = {}, [], []
    raw_specs = specifications if isinstance(specifications, list) else []
    if specifications is not None and not isinstance(specifications, list):
        issues.append("families must be a list")
    for number, spec in enumerate(raw_specs, 1):
        if not isinstance(spec, dict):
            issues.append("family %d is not an object" % number)
            continue
        members = spec.get("record_ids")
        if (not isinstance(members, list) or len(members) < 2
                or any(not isinstance(member, str) or member not in by_id for member in members)
                or len(set(members)) != len(members)):
            issues.append("family %d needs at least two distinct known record_ids" % number)
            continue
        if any(member in membership for member in members):
            issues.append("family %d overlaps another family" % number)
            continue
        basis = spec.get("basis")
        if not isinstance(basis, str) or not basis.strip():
            issues.append("family %d lacks a non-empty adjudication basis" % number)
            continue
        family_id = str(spec.get("family_id") or "explicit-family-%02d" % number)
        canonical = spec.get("canonical_record_id")
        if canonical not in members:
            issues.append("family %d canonical_record_id is not a member; deterministic fallback used" % number)
            canonical = None
        groups.append({"family_id": family_id, "record_ids": members,
                       "canonical_record_id": canonical,
                       "relation": spec.get("relation") or "same_work_agent_adjudicated",
                       "basis": basis.strip(), "selection_basis": "explicit canonical, else relevance then publication stage/metadata/record_id"})
        for member in members:
            membership[member] = family_id

    exact_groups = {}
    for uid, _, _, record, _ in entries:
        if by_id[uid][3].get("decision_basis") == "not_assessed":
            continue
        doi, title = normalized_doi(record), normalized_text(record.get("title"))
        if uid not in membership and doi and title:
            exact_groups.setdefault((doi, title), []).append(uid)
    for number, ((doi, title), members) in enumerate(sorted(exact_groups.items()), 1):
        if len(members) < 2:
            continue
        family_id = "doi-title-family-%02d" % number
        groups.append({"family_id": family_id, "record_ids": members,
                       "canonical_record_id": None, "relation": "same_normalized_doi_and_title",
                       "basis": "Mechanical exact normalized DOI and title match; no abstract similarity inference.",
                       "doi": doi, "selection_basis": "relevance then publication stage/metadata/record_id"})
        for member in members:
            membership[member] = family_id

    for family in groups:
        members = family["record_ids"]
        canonical = family.get("canonical_record_id")
        if canonical not in members:
            canonical = sorted(members, key=lambda rid: (
                LABEL_ORDER[by_id[rid][3]["label"]], RELEVANCE_ORDER[by_id[rid][3]["relevance"]],
                -by_id[rid][3]["required_facets_matched"], -publication_stage(by_id[rid][2]),
                -metadata_completeness(by_id[rid][2]), rid))[0]
        family["canonical_record_id"] = canonical
        family["version_status"] = {rid: ("canonical" if rid == canonical else "duplicate_version") for rid in members}
    return groups, membership, issues


def priority_score(item, criteria, omitted=None):
    required = [name for name in criteria.get("required_facets", []) if name in FACETS and name != omitted]
    if not required:
        return 0.0
    # match=2, unknown=1, mismatch/not_applicable=0; equal weights avoid hidden preferences.
    support = sum({"match": 2, "unknown": 1}.get(item["facets"].get(name, {}).get("status"), 0)
                  for name in required)
    return round(100.0 * support / (2 * len(required)), 6)


def order_category(item):
    if item.get("version_status") == "duplicate_version":
        return 4
    if item["label"] == "keep" and item["relevance"] == "direct":
        return 0
    return {"keep": 1, "pending": 2, "exclude": 3}[item["label"]]


def sort_output(output):
    return sorted(output, key=lambda row: (
        order_category(row[4]), -row[4]["priority_score"],
        -row[4]["required_facets_matched"], -row[4]["confidence"],
        -row[4].get("evidence_coverage", 0.0), row[0]))


def top_records(output, k):
    return [row for row in output if row[4]["label"] == "keep"
            and row[4].get("version_status") != "duplicate_version"][:k]


def requested_k(case, assessments):
    for value, path in walk(case):
        if isinstance(value, dict):
            for key, child in value.items():
                if key in {"requested_top_k", "top_k", "k"} and isinstance(child, int) and not isinstance(child, bool):
                    return child, "case:" + path + "." + key
    raw = (assessments or {}).get("k")
    if isinstance(raw, int) and not isinstance(raw, bool):
        return raw, "assessments.k"
    return 0, "not specified; no cutoff invented"


def sensitivity_audit(output, criteria, k):
    required = [name for name in criteria.get("required_facets", []) if name in FACETS]
    baseline = [row[0] for row in top_records(sort_output(output), k)]
    scenarios = []
    for omitted in required:
        simulated = []
        for row in output:
            item = copy.deepcopy(row[4])
            item["priority_score"] = priority_score(item, criteria, omitted)
            simulated.append((row[0], row[1], row[2], row[3], item))
        top = [row[0] for row in top_records(sort_output(simulated), k)]
        scenarios.append({"scenario": "omit_" + omitted, "omitted_dimension": omitted,
                          "remaining_facets_renormalized": True,
                          "top_k": top, "baseline_top_k": baseline,
                          "added": [rid for rid in top if rid not in baseline],
                          "dropped": [rid for rid in baseline if rid not in top],
                          "changed": top != baseline})
    unchanged = sum(not scenario["changed"] for scenario in scenarios)
    return {"method": "deterministic leave-one-required-facet-out ranking scenarios; labels and families fixed",
            "baseline_top_k": baseline, "scenarios": scenarios,
            "unchanged_scenarios": unchanged, "scenario_count": len(scenarios),
            "top_k_stability_ratio": round(unchanged / len(scenarios), 6) if scenarios and k else None,
            "interpretation": "Rating/priority sensitivity only; not accuracy, calibrated probability, or a benchmark score. Null when no non-empty cutoff was requested."}


def load_assessments(path):
    if not path:
        return None
    raw = read_json(path)
    if isinstance(raw, dict):
        return raw
    raise SystemExit("assessments must be a JSON object")


def normalize_conflicts(raw, record):
    conflicts, defects = [], []
    if raw is None:
        return conflicts, defects
    if not isinstance(raw, list):
        return [], ["conflicts must be a list"]
    for index, conflict in enumerate(raw):
        if not isinstance(conflict, dict):
            defects.append("conflict %d is not an object" % index)
            continue
        item = {"issue": conflict.get("issue") if isinstance(conflict.get("issue"), str) else None,
                "supporting_evidence": evidence_object(conflict.get("supporting_evidence"), record),
                "opposing_evidence": evidence_object(conflict.get("opposing_evidence"), record),
                "resolution": conflict.get("resolution") if isinstance(conflict.get("resolution"), str) else None,
                "unresolved": conflict.get("unresolved") is True}
        if not item["issue"] or not item["supporting_evidence"] or not item["opposing_evidence"]:
            defects.append("conflict %d requires issue and two exact source quotes" % index)
        conflicts.append(item)
    return conflicts, defects


def apply_gates(case_id, entries, assessments):
    decisions = assessments.get("decisions") if assessments else []
    if not isinstance(decisions, list):
        raise SystemExit("assessments.decisions must be a list")
    supplied, rejected, changes = {}, [], []
    for position, decision in enumerate(decisions):
        if not isinstance(decision, dict):
            rejected.append({"decision_index": position, "reason": "not an object"})
            continue
        rid = str(decision.get("record_id", ""))
        if rid in supplied:
            rejected.append({"record_id": rid, "reason": "duplicate assessment; first retained"})
            continue
        supplied[rid] = decision

    criteria = (assessments or {}).get("criterion_set") or blank_assessments(case_id, entries)["criterion_set"]
    required = criteria.get("required_facets", [])
    required = [name for name in required if name in FACETS]
    output, review = [], []
    known = {uid for uid, _, _, _ in entries}
    for rid in supplied.keys() - known:
        rejected.append({"record_id": rid, "reason": "record_id absent from candidate pool"})

    for uid, original, index, record in entries:
        decision = supplied.get(uid)
        if decision is None:
            item = {"record_id": uid, "label": "pending", "relevance": "unclear", "confidence": 0.0,
                    "rationale": "No assessment was supplied; this is an honest placeholder, not a relevance judgment.",
                    "facets": {}, "conflicts": [], "exclusion": {"status": "unclear"}, "decision_basis": "not_assessed",
                    "evidence_coverage": 0.0, "priority_score": 0.0, "version_status": "singleton",
                    "canonical_record_id": uid, "family_id": None, "tie_group": None,
                    "required_facets_matched": 0, "required_facets_total": len(required)}
            output.append((uid, original, index, record, item))
            review.append({"record_id": uid, "reason": "not_assessed"})
            continue

        relevance = decision.get("relevance") if decision.get("relevance") in {"direct", "indirect", "none", "unclear"} else "unclear"
        facets = decision.get("facets") if isinstance(decision.get("facets"), dict) else {}
        normalized_facets, defects, mismatches, unknowns = {}, [], [], []
        matched_required = 0
        for name in FACETS:
            raw = facets.get(name) or {}
            state = raw.get("status") if raw.get("status") in STATES else "unknown"
            evidence = evidence_object(raw.get("evidence"), record)
            item = {"status": state, "evidence": evidence,
                    "note": raw.get("note") if isinstance(raw.get("note"), str) else None}
            normalized_facets[name] = item
            if state in {"match", "mismatch"} and evidence is None:
                defects.append("%s:%s lacks an exact source quote" % (name, state))
            if name in required and state == "match":
                matched_required += 1
            if name in required and state == "mismatch":
                mismatches.append(name)
            if name in required and state == "unknown":
                unknowns.append(name)

        exclusion = decision.get("exclusion") if isinstance(decision.get("exclusion"), dict) else {}
        ex_state = exclusion.get("status") if exclusion.get("status") in {"clear", "triggered", "unclear"} else "unclear"
        ex_evidence = evidence_object(exclusion.get("evidence"), record)
        if ex_state == "triggered" and ex_evidence is None:
            defects.append("triggered exclusion lacks an exact source quote")
        if (relevance == "none" and not mismatches and ex_state != "triggered"
                and not any(facet["evidence"] for facet in normalized_facets.values())):
            defects.append("no-relevance claim lacks an exact source quote")
        exclusion_out = {"status": ex_state, "rule": exclusion.get("rule"), "evidence": ex_evidence}
        conflicts, conflict_defects = normalize_conflicts(decision.get("conflicts"), record)
        defects.extend(conflict_defects)
        unresolved = any(conflict["unresolved"] for conflict in conflicts)
        contradictory_none = relevance == "none" and matched_required > 0 and not mismatches

        if defects:
            label, basis = "pending", "evidence_defect"
            changes.append({"record_id": uid, "change": "terminal label suppressed",
                            "reason": "; ".join(defects)})
            review.append({"record_id": uid, "reason": "evidence_defect", "details": defects})
        elif unresolved:
            label, basis = "pending", "unresolved_conflict"
            review.append({"record_id": uid, "reason": basis,
                           "details": [conflict["issue"] for conflict in conflicts if conflict["unresolved"]]})
        elif not required:
            label, basis = "pending", "no_required_facets_defined"
            review.append({"record_id": uid, "reason": basis})
        elif mismatches or ex_state == "triggered":
            label, basis = "exclude", "required_mismatch" if mismatches else "exclusion_rule"
        elif relevance == "unclear" or unknowns or ex_state == "unclear":
            label, basis = "pending", "insufficient_bibliographic_evidence"
            review.append({"record_id": uid, "reason": basis, "unknown_facets": unknowns,
                           "exclusion_status": ex_state})
        elif relevance == "none":
            if contradictory_none:
                label, basis = "pending", "contradictory_relevance_claim"
                review.append({"record_id": uid, "reason": basis,
                               "details": ["none conflicts with matched required facets"]})
            else:
                label, basis = "exclude", "no_relevant_facets"
        elif relevance == "direct" and matched_required == len(required):
            label, basis = "keep", "all_required_facets_match"
        elif relevance == "indirect" and matched_required > 0:
            label, basis = "keep", "scoped_indirect_relevance"
        else:
            label, basis = "pending", "relevance_claim_not_supported_by_required_facets"
            review.append({"record_id": uid, "reason": basis})

        try:
            raw_confidence = decision.get("confidence", 0.0)
            confidence = 0.0 if isinstance(raw_confidence, bool) else float(raw_confidence)
            if not math.isfinite(confidence):
                confidence = 0.0
            confidence = max(0.0, min(1.0, confidence))
        except (TypeError, ValueError):
            confidence = 0.0
        item = {"record_id": uid, "label": label, "relevance": relevance,
                "confidence": round(confidence, 4),
                "rationale": decision.get("rationale") if isinstance(decision.get("rationale"), str) else None,
                "facets": normalized_facets, "exclusion": exclusion_out,
                "conflicts": conflicts,
                "decision_basis": basis,
                "required_facets_matched": matched_required,
                "required_facets_total": len(required),
                "evidence_coverage": round(sum(bool(normalized_facets[name]["evidence"]) for name in required) / len(required), 6) if required else 0.0,
                "priority_score": 0.0, "version_status": "singleton",
                "canonical_record_id": uid, "family_id": None, "tie_group": None}
        output.append((uid, original, index, record, item))

    return criteria, output, rejected, changes, review


def alias_value(name, result):
    key = name.lower().replace("-", "_")
    exact = {
        "decisions": "decision_ledger", "screening_results": "screened_records",
        "candidates": "screened_records", "criteria": "criterion_set",
        "evidence": "decision_ledger", "evidence_records": "decision_ledger",
        "sources": "source_register", "source_records": "source_register",
        "queries": "query_record", "search_queries": "query_record",
        "review": "review_queue", "pending_records": "review_queue",
        "topk": "top_k", "top_k_records": "top_k", "ranked_results": "ranking",
        "ties": "tie_groups", "versions": "version_families",
        "deduplication": "version_families", "sensitivity": "sensitivity_report",
        "stability": "sensitivity_report",
        "omissions": "omission_notes", "omission_notes": "omission_notes",
        "notes": "omission_notes", "changes": "change_records"
    }
    if name in result:
        return result[name], True
    if key in exact and exact[key] in result:
        return result[exact[key]], True
    for token, target in (("rank", "ranking"), ("screen", "screened_records"),
                          ("criter", "criterion_set"), ("uncertain", "uncertainty"),
                          ("status", "status"), ("summary", "summary")):
        if token in key:
            return result[target], True
    return None, False


def build_result(case, case_path, assessments, output, criteria, rejected, changes, review, pool_path):
    case_id = case_identifier(case, case_path)
    families, membership, family_issues = construct_families(output, (assessments or {}).get("families"))
    for row in output:
        item = row[4]
        item["priority_score"] = priority_score(item, criteria)
        item["screening_label"] = item["label"]
        item["screening_decision_basis"] = item["decision_basis"]
        family_id = membership.get(row[0])
        if family_id:
            family = next(family for family in families if family["family_id"] == family_id)
            canonical = family["canonical_record_id"]
            item["family_id"] = family_id
            item["canonical_record_id"] = canonical
            item["version_status"] = "canonical" if canonical == row[0] else "duplicate_version"
            if canonical != row[0]:
                item["label"] = "exclude"
                item["decision_basis"] = "duplicate_version"
                item["rationale"] = ((item.get("rationale") or "") +
                    " Duplicate export retained for audit; canonical representative is %s." % canonical).strip()
                changes.append({"record_id": row[0], "change": "duplicate export excluded from independent top-k",
                                "canonical_record_id": canonical, "family_id": family_id})
        item["ranking_explanation"] = {
            "category": order_category(item),
            "category_meaning": {0: "keep/direct", 1: "keep/indirect", 2: "pending",
                                 3: "exclude", 4: "duplicate_version"}[order_category(item)],
            "priority_formula": "100 * sum(match=2, unknown=1, mismatch/not_applicable=0) / (2 * required_facet_count)",
            "priority_score": item["priority_score"],
            "tie_break": ["priority_score desc", "required_facets_matched desc", "confidence desc",
                          "required_evidence_coverage desc", "record_id asc"],
            "not_a_quality_score": True}
    output = sort_output(output)
    for rank, row in enumerate(output, 1):
        row[4]["rank"] = rank
    ties, index = [], 0
    while index < len(output):
        key = (order_category(output[index][4]), output[index][4]["priority_score"])
        group = [output[index]]
        index += 1
        while index < len(output) and (order_category(output[index][4]), output[index][4]["priority_score"]) == key:
            group.append(output[index])
            index += 1
        if len(group) > 1:
            tie_id = "tie-%02d" % (len(ties) + 1)
            for row in group:
                row[4]["tie_group"] = tie_id
            ties.append({"tie_group": tie_id, "category": key[0], "priority_score": key[1],
                         "record_ids": [row[0] for row in group],
                         "tie_break": ["required_facets_matched desc", "confidence desc",
                                       "required_evidence_coverage desc", "record_id asc"]})

    raw_k, k_source = requested_k(case, assessments)
    eligible = sum(row[4]["label"] == "keep" and row[4]["version_status"] != "duplicate_version" for row in output)
    effective_k = max(0, min(raw_k, eligible))
    if raw_k < 0:
        changes.append({"change": "negative requested k clamped to zero", "requested_k": raw_k})
    sensitivity = sensitivity_audit(output, criteria, effective_k)
    top = top_records(output, effective_k)
    selected = {row[0] for row in top}
    affected = set()
    for scenario in sensitivity["scenarios"]:
        affected.update(scenario["added"] + scenario["dropped"])
    by_id = {row[0]: row for row in output}
    review = copy.deepcopy(review)
    known_review = {entry.get("record_id") for entry in review}
    for row in output:
        uid, item = row[0], row[4]
        reasons = []
        if uid in affected:
            reasons.append("top-k membership changes under a one-required-facet omission")
        if item["label"] == "keep" and uid not in selected and item["version_status"] != "duplicate_version" and top:
            if abs(item["priority_score"] - top[-1][4]["priority_score"]) <= 5:
                reasons.append("within 5 priority points of the explicit top-k cutoff")
        if reasons:
            if uid in known_review:
                next(entry for entry in review if entry.get("record_id") == uid).setdefault("reasons", []).extend(reasons)
            else:
                review.append({"record_id": uid, "reasons": reasons})
    review.sort(key=lambda entry: (0 if by_id[entry["record_id"]][4]["label"] == "pending" else 1,
                                   by_id[entry["record_id"]][4]["rank"]))
    for entry in review:
        entry["priority_score"] = by_id[entry["record_id"]][4]["priority_score"]
        if isinstance(entry.get("reasons"), list):
            entry["reasons"] = list(dict.fromkeys(entry["reasons"]))

    screened, ranking, ledger, sources = [], [], [], []
    for rank, (uid, original, index, record, item) in enumerate(output, 1):
        item["rank"] = rank
        citation = {"candidate_path": pool_path, "input_index": index,
                    "source_record_id": original, "record_id": uid}
        public = dict(item)
        public.update({"rank": rank, "title": record.get("title"),
                       "metadata": copy.deepcopy(record), "source": citation})
        screened.append(public)
        ranking.append({"rank": rank, "record_id": uid, "label": item["label"],
                        "relevance": item["relevance"], "decision_basis": item["decision_basis"],
                        "priority_score": item["priority_score"], "tie_group": item["tie_group"],
                        "version_status": item["version_status"]})
        ledger.append({"record_id": uid, "label": item["label"], "rationale": item["rationale"],
                       "screening_label": item["screening_label"], "facets": item["facets"],
                       "exclusion": item["exclusion"], "conflicts": item["conflicts"],
                       "decision_basis": item["decision_basis"], "source": citation})
        sources.append(citation)
    counts = {label: sum(row[4]["label"] == label for row in output) for label in ("keep", "pending", "exclude")}
    missing = [row[0] for row in output if row[4]["screening_decision_basis"] == "not_assessed"]
    defects = [row[0] for row in output if row[4]["screening_decision_basis"] == "evidence_defect"]
    unresolved = [row[0] for row in output if row[4]["screening_decision_basis"] == "unresolved_conflict"]
    limits = ["Title/abstract screening cannot establish facts reported only in full text.",
               "The candidate list is a finite supplied snapshot; no outside recall is claimed.",
               "Priority scores rank screening attention only; they are not study quality, effect size, or calibrated relevance probabilities.",
               "Confidence is an Agent-supplied semantic judgment, not an empirically calibrated probability.",
               "Sensitivity fixes labels/families and varies only facet weights; it cannot detect semantic rating errors."]
    incomplete = []
    if pool_path is None:
        incomplete.append({"part": "candidate_pool", "reason": "no title-bearing candidate list could be located in the supplied case"})
    if missing:
        incomplete.append({"part": "assessments", "record_ids": missing, "reason": "not assessed"})
    if defects:
        incomplete.append({"part": "evidence", "record_ids": defects, "reason": "invalid or missing exact quote"})
    if unresolved:
        incomplete.append({"part": "conflict_adjudication", "record_ids": unresolved, "reason": "unresolved source conflict"})
    if not [name for name in criteria.get("required_facets", []) if name in FACETS]:
        incomplete.append({"part": "criterion_set.required_facets", "reason": "no supported required facet defined"})
    if family_issues:
        incomplete.append({"part": "version_families", "issues": family_issues})
    if rejected:
        incomplete.append({"part": "assessment_validation", "rejected": rejected})
    queries = []
    for value, path in walk(case):
        if isinstance(value, dict):
            for key, child in value.items():
                if "quer" in key.lower() and isinstance(child, (str, list)):
                    queries.append({"input_path": path + "." + key, "value": child})
    result = {
        "case_id": case_id, "criterion_set": criteria, "screened_records": screened,
        "decision_ledger": ledger, "ranking": ranking, "review_queue": review,
        "source_register": sources, "query_record": queries,
        "top_k": [{"rank_within_top_k": rank, "record_id": row[0],
                   "priority_score": row[4]["priority_score"], "rationale": row[4]["rationale"]}
                  for rank, row in enumerate(top, 1)],
        "k_policy": {"requested_k": raw_k, "effective_k": effective_k,
                     "eligible_canonical_records": eligible, "source": k_source,
                     "unfilled_slots": max(0, raw_k - effective_k)},
        "version_families": families, "tie_groups": ties,
        "sensitivity_report": sensitivity,
        "input_fingerprint": hashlib.sha256(json.dumps(case, ensure_ascii=False, sort_keys=True,
                                                       separators=(",", ":")).encode("utf-8")).hexdigest(),
        "summary": {"total_input_records": len(output),
                     "unique_representatives": len(output) - sum(len(family["record_ids"]) - 1 for family in families),
                     **counts, "top_k": [row[0] for row in top],
                     "text": "Computed %d criterion-gated decisions: %d keep, %d pending, %d exclude." %
                            (len(output), counts["keep"], counts["pending"], counts["exclude"])},
        "status": {"state": "complete", "completed": ["candidate coverage", "criterion gates", "exact evidence backlinks",
                    "version-family audit", "explainable deterministic ordering", "top-k and tie audit", "sensitivity audit"],
                   "incomplete": incomplete, "limits": limits},
        "uncertainty": limits,
        "change_records": changes + ([{"change": "rejected_assessments", "items": rejected}] if rejected else []),
        "omission_notes": "Only the supplied finite snapshot was screened. Pending preserves records whose bibliographic evidence is insufficient; it does not mean irrelevant. No live search, global recall, full-text review, or human adjudication is claimed.",
        "rejected_assessments": rejected
    }
    for name in contract_names(case):
        value, found = alias_value(name, result)
        if found:
            result[name] = value
        elif isinstance(case, dict) and name in case and name != "output_contract":
            result[name] = copy.deepcopy(case[name])
        else:
            result[name] = None
            result["status"]["incomplete"].append({"part": "output_contract." + name,
                                                   "reason": "no supported value; explicit null retained"})
    if result["status"]["incomplete"]:
        result["status"]["state"] = "partial"
    return result


def validate_result(case, case_path, result):
    problems = []
    records, _ = candidate_pool(case)
    entries = indexed_records(records)
    expected = [uid for uid, _, _, _ in entries]
    screened = result.get("screened_records") if isinstance(result, dict) else []
    seen = [item.get("record_id") for item in screened if isinstance(item, dict)]
    if result.get("case_id") != case_identifier(case, case_path):
        problems.append("case_id mismatch")
    if len(seen) != len(set(seen)) or set(seen) != set(expected) or len(seen) != len(expected):
        problems.append("screened_records does not cover every candidate exactly once")
    by_id = {uid: record for uid, _, _, record in entries}
    for item in screened:
        rid = item.get("record_id")
        if item.get("label") not in {"keep", "pending", "exclude"}:
            problems.append("%s: invalid label" % rid)
        for facet in (item.get("facets") or {}).values():
            evidence = facet.get("evidence")
            if evidence is not None and not exact_quote(evidence, by_id.get(rid, {})):
                problems.append("%s: evidence is not an exact record substring" % rid)
            elif evidence is not None:
                text = by_id[rid][evidence["field"]]
                if evidence.get("start") != text.index(evidence["quote"]) or evidence.get("end") != evidence["start"] + len(evidence["quote"]):
                    problems.append("%s: evidence character offsets do not match quote" % rid)
        expected_score = priority_score(item, result.get("criterion_set", {}))
        if not math.isclose(expected_score, item.get("priority_score", -1), abs_tol=1e-6):
            problems.append("%s: priority score does not recompute" % rid)
        if item.get("version_status") == "duplicate_version" and item.get("canonical_record_id") == rid:
            problems.append("%s: duplicate version cannot be its own canonical record" % rid)
        if item.get("decision_basis") == "unresolved_conflict" and item.get("label") != "pending":
            problems.append("%s: unresolved conflict must remain pending" % rid)
    for name in contract_names(case):
        if name not in result:
            problems.append("missing output_contract field: " + name)
    ranks = [item.get("rank") for item in result.get("ranking", [])]
    if ranks != list(range(1, len(expected) + 1)):
        problems.append("ranking must contain contiguous ranks for every record")
    ordered = sorted(screened, key=lambda item: (order_category(item), -item["priority_score"],
                     -item["required_facets_matched"], -item["confidence"],
                     -item.get("evidence_coverage", 0.0), item["record_id"]))
    if [item.get("record_id") for item in ordered] != [item.get("record_id") for item in screened]:
        problems.append("screened_records order does not follow the published deterministic key")
    k = result.get("k_policy", {}).get("effective_k")
    expected_top = [item["record_id"] for item in screened if item["label"] == "keep"
                    and item.get("version_status") != "duplicate_version"][:k]
    if [item.get("record_id") for item in result.get("top_k", [])] != expected_top:
        problems.append("top_k does not match effective k and canonical keep records")
    return problems


def markdown_report(result):
    lines = ["# Screening and priority audit", "",
             "Case `%s`; requested k=%s; effective k=%s. Priority is a relevance-screening aid, not study quality." %
             (result["case_id"], result["k_policy"]["requested_k"], result["k_policy"]["effective_k"]), "",
             "| Rank | Record | Label | Relevance | Priority | Version | Tie | Basis |",
             "|---:|---|---|---|---:|---|---|---|"]
    for item in result["screened_records"]:
        lines.append("| %d | %s | %s | %s | %.3f | %s | %s | %s |" %
                     (item["rank"], item["record_id"], item["label"], item["relevance"],
                      item["priority_score"], item["version_status"], item.get("tie_group") or "-",
                      item["decision_basis"]))
    lines.extend(["", "## Evidence and uncertainty", "",
                  "Every match/mismatch quote carries field and character offsets in `result.json`. ",
                  "Pending means insufficient or conflicting evidence, not irrelevance. No full-text or outside-recall claim is made.", "",
                  "## Sensitivity scenarios", ""])
    for scenario in result["sensitivity_report"]["scenarios"]:
        lines.append("- `%s`: top-k=%s; added=%s; dropped=%s." %
                     (scenario["scenario"], scenario["top_k"], scenario["added"], scenario["dropped"]))
    if not result["sensitivity_report"]["scenarios"]:
        lines.append("- No required facets were available for sensitivity analysis.")
    lines.extend(["", "## Review queue", ""])
    for entry in result["review_queue"]:
        lines.append("- **%s**: %s" % (entry["record_id"], "; ".join(entry.get("reasons", [entry.get("reason", "review")]))))
    return "\n".join(lines) + "\n"


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--case", required=True)
    parser.add_argument("--assessments")
    parser.add_argument("--work", required=True)
    parser.add_argument("--output", required=True)
    parser.add_argument("--validate", action="store_true")
    args = parser.parse_args()
    case = read_json(args.case)
    work, output = Path(args.work), Path(args.output)
    if args.validate:
        result = read_json(output / "result.json")
        problems = validate_result(case, args.case, result)
        if problems:
            print("VALIDATION FAIL")
            for problem in problems:
                print("-", problem)
            return 1
        print("VALIDATION PASS: complete candidate coverage, quotes and contract fields")
        return 0
    records, pool_path = candidate_pool(case)
    entries = indexed_records(records)
    case_id = case_identifier(case, args.case)
    template_path = work / "assessments.template.json"
    save_json(blank_assessments(case_id, entries), template_path)
    assessments = load_assessments(args.assessments)
    if assessments is not None and assessments.get("case_id") not in (None, case_id):
        print("ERROR: assessments.case_id does not match case_id %s" % case_id, file=sys.stderr)
        return 2
    criteria, gated, rejected, changes, review = apply_gates(case_id, entries, assessments)
    result = build_result(case, args.case, assessments, gated, criteria, rejected, changes, review, pool_path)
    save_json(result, output / "result.json")
    save_json({"criterion_set": criteria, "decision_ledger": result["decision_ledger"]}, output / "criterion_ledger.json")
    (output / "screening_report.md").write_text(markdown_report(result), encoding="utf-8")
    problems = validate_result(case, args.case, result)
    if problems:
        print("VALIDATION FAIL")
        for problem in problems:
            print("-", problem)
        return 1
    print("WROTE %s: %d records, state=%s" % (output / "result.json", len(entries), result["status"]["state"]))
    return 0


if __name__ == "__main__":
    sys.exit(main())
