#!/usr/bin/env python3
"""Criterion-gated abstract screening; Python standard library only.

Without --assessments, writes an honest all-pending partial result and a template.
With --assessments, recomputes labels from facet gates and exact source quotes.
"""
import argparse
import copy
import json
import math
import sys
from pathlib import Path

FACETS = ("population", "intervention", "method", "outcome", "timeframe")
STATES = {"match", "mismatch", "unknown", "not_applicable"}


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
    return (isinstance(field, str) and field in {"title", "abstract"}
            and isinstance(quote, str) and bool(quote.strip())
            and isinstance(record.get(field), str) and quote in record[field])


def evidence_object(evidence, record):
    if not exact_quote(evidence, record):
        return None
    return {"field": evidence["field"], "quote": evidence["quote"],
            "locator": "exact substring of this record's %s" % evidence["field"]}


def load_assessments(path):
    if not path:
        return None
    raw = read_json(path)
    if isinstance(raw, dict):
        return raw
    raise SystemExit("assessments must be a JSON object")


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

    raw_criteria = (assessments or {}).get("criterion_set")
    criteria = raw_criteria if isinstance(raw_criteria, dict) else blank_assessments(case_id, entries)["criterion_set"]
    invalid_criteria = assessments is not None and not isinstance(raw_criteria, dict)
    raw_required = criteria.get("required_facets", [])
    criteria_issues = []
    if invalid_criteria:
        criteria_issues.append("criterion_set must be an object")
    if not isinstance(raw_required, list):
        criteria_issues.append("required_facets must be a list")
        raw_required = []
    required = []
    for name in raw_required:
        if not isinstance(name, str) or name not in FACETS:
            criteria_issues.append("unsupported required facet: %r" % (name,))
        elif name not in required:
            required.append(name)
    criteria = dict(criteria)
    criteria["required_facets"] = required
    if not required:
        criteria_issues.append("no supported required facet defined")
    output, review = [], []
    known = {uid for uid, _, _, _ in entries}
    for rid in sorted(supplied.keys() - known):
        rejected.append({"record_id": rid, "reason": "record_id absent from candidate pool"})

    for uid, original, index, record in entries:
        decision = supplied.get(uid)
        if decision is None:
            item = {"record_id": uid, "label": "pending", "relevance": "unclear", "confidence": 0.0,
                    "rationale": "No assessment was supplied; this is an honest placeholder, not a relevance judgment.",
                    "facets": {}, "exclusion": {"status": "unclear"}, "decision_basis": "not_assessed",
                    "required_facets_matched": 0, "required_facets_total": len(required)}
            output.append((uid, original, index, record, item))
            review.append({"record_id": uid, "reason": "not_assessed"})
            continue

        relevance = decision.get("relevance") if decision.get("relevance") in {"direct", "indirect", "none", "unclear"} else "unclear"
        facets = decision.get("facets") if isinstance(decision.get("facets"), dict) else {}
        normalized_facets, defects, mismatches, unknowns = {}, [], [], []
        matched_required = 0
        for name in FACETS:
            raw = facets.get(name)
            raw = raw if isinstance(raw, dict) else {}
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

        if criteria_issues:
            label, basis = "pending", "no_required_facets_defined"
            review.append({"record_id": uid, "reason": basis})
        elif defects:
            label, basis = "pending", "evidence_defect"
            changes.append({"record_id": uid, "change": "terminal label suppressed",
                            "reason": "; ".join(defects)})
            review.append({"record_id": uid, "reason": "evidence_defect", "details": defects})
        elif mismatches or ex_state == "triggered":
            label, basis = "exclude", "required_mismatch" if mismatches else "exclusion_rule"
        elif relevance == "unclear" or unknowns or ex_state == "unclear":
            label, basis = "pending", "insufficient_bibliographic_evidence"
            review.append({"record_id": uid, "reason": basis, "unknown_facets": unknowns,
                           "exclusion_status": ex_state})
        elif relevance == "none":
            if matched_required:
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
                "decision_basis": basis,
                "required_facets_matched": matched_required,
                "required_facets_total": len(required)}
        output.append((uid, original, index, record, item))

    category = {"keep": 0, "pending": 1, "exclude": 2}
    relevance_order = {"direct": 0, "indirect": 1, "unclear": 2, "none": 3}
    output.sort(key=lambda row: (category[row[4]["label"]], relevance_order[row[4]["relevance"]],
                                 -row[4]["required_facets_matched"], -row[4]["confidence"], row[0]))
    return criteria, output, rejected, changes, review, criteria_issues


def requested_k(case, assessments):
    """Use only an explicit non-negative integer cutoff; never invent one."""
    for value, path in walk(case):
        if isinstance(value, dict):
            for key, child in value.items():
                if key in {"requested_top_k", "top_k", "k"} and isinstance(child, int) and not isinstance(child, bool):
                    return child, "case:" + path + "." + key
    raw = (assessments or {}).get("k")
    if isinstance(raw, int) and not isinstance(raw, bool):
        return raw, "assessments.k"
    return 0, "not specified; no cutoff invented"


def alias_value(name, result):
    key = name.lower().replace("-", "_")
    exact = {
        "decisions": "decision_ledger", "screening_results": "screened_records",
        "candidates": "screened_records", "criteria": "criterion_set",
        "evidence": "decision_ledger", "evidence_records": "decision_ledger",
        "sources": "source_register", "source_records": "source_register",
        "queries": "query_record", "search_queries": "query_record",
        "review": "review_queue", "pending_records": "review_queue",
        "topk": "top_k", "top_k_records": "top_k",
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


def build_result(case, case_path, assessments, output, criteria, rejected, changes, review, pool_path, criteria_issues):
    case_id = case_identifier(case, case_path)
    screened, ranking, ledger, sources = [], [], [], []
    for rank, (uid, original, index, record, item) in enumerate(output, 1):
        citation = {"candidate_path": pool_path, "input_index": index,
                    "source_record_id": original, "record_id": uid}
        public = dict(item)
        public.update({"rank": rank, "title": record.get("title"),
                       "metadata": copy.deepcopy(record), "source": citation})
        screened.append(public)
        ranking.append({"rank": rank, "record_id": uid, "label": item["label"],
                        "relevance": item["relevance"], "decision_basis": item["decision_basis"]})
        ledger.append({"record_id": uid, "label": item["label"], "rationale": item["rationale"],
                       "facets": item["facets"], "exclusion": item["exclusion"]})
        sources.append(citation)
    counts = {label: sum(row[4]["label"] == label for row in output) for label in ("keep", "pending", "exclude")}
    raw_k, k_source = requested_k(case, assessments)
    effective_k = max(0, min(raw_k, counts["keep"]))
    if raw_k < 0:
        changes.append({"change": "negative requested k clamped to zero", "requested_k": raw_k})
    top = [row for row in output if row[4]["label"] == "keep"][:effective_k]
    rank_by_id = {row[0]: rank for rank, row in enumerate(output, 1)}
    top_k = []
    for top_rank, (uid, original, index, record, item) in enumerate(top, 1):
        top_k.append({"rank_within_top_k": top_rank, "record_id": uid,
                      "overall_rank": rank_by_id[uid], "label": item["label"],
                      "relevance": item["relevance"], "decision_basis": item["decision_basis"],
                      "rationale": item["rationale"], "confidence": item["confidence"],
                      "supporting_facets": [
                          {"facet": name, "note": item["facets"][name]["note"],
                           "evidence": item["facets"][name]["evidence"]}
                          for name in criteria.get("required_facets", [])
                          if name in item["facets"] and item["facets"][name]["status"] == "match"]})
    missing = [row[0] for row in output if row[4]["decision_basis"] == "not_assessed"]
    defects = [row[0] for row in output if row[4]["decision_basis"] == "evidence_defect"]
    limits = ["Title/abstract screening cannot establish facts reported only in full text.",
              "The candidate list is a finite supplied snapshot; no outside recall is claimed."]
    incomplete = []
    if pool_path is None:
        incomplete.append({"part": "candidate_pool", "reason": "no title-bearing candidate list could be located in the supplied case"})
    if missing:
        incomplete.append({"part": "assessments", "record_ids": missing, "reason": "not assessed"})
    if defects:
        incomplete.append({"part": "evidence", "record_ids": defects, "reason": "invalid or missing exact quote"})
    if criteria_issues:
        incomplete.append({"part": "criterion_set", "issues": criteria_issues,
                           "reason": "invalid criterion set; terminal decisions suppressed"})
    queries = []
    for value, path in walk(case):
        if isinstance(value, dict):
            for key, child in value.items():
                if "quer" in key.lower() and isinstance(child, (str, list)):
                    queries.append({"input_path": path + "." + key, "value": child})
    result = {
        "case_id": case_id, "criterion_set": criteria, "screened_records": screened,
        "decision_ledger": ledger, "ranking": ranking, "review_queue": review,
        "top_k": top_k,
        "k_policy": {"requested_k": raw_k, "effective_k": effective_k,
                     "eligible_keep_records": counts["keep"], "source": k_source,
                     "unfilled_slots": max(0, raw_k - effective_k),
                     "tie_break": "required_facets_matched desc, confidence desc, record_id asc",
                     "note": "Only keep records are eligible; pending never fills a top-k slot."},
        "ranking_policy": {"order": ["keep/direct", "keep/indirect", "pending", "exclude"],
                           "within_group": ["required_facets_matched desc", "confidence desc", "record_id asc"],
                           "note": "Screening priority only, not study quality or effect size."},
        "source_register": sources, "query_record": queries,
        "summary": {"total_records": len(output), **counts,
                    "text": "Computed %d criterion-gated decisions: %d keep, %d pending, %d exclude." %
                            (len(output), counts["keep"], counts["pending"], counts["exclude"])},
        "status": {"state": "complete", "completed": ["candidate coverage", "criterion gates", "deterministic ordering"],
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
    for name in contract_names(case):
        if name not in result:
            problems.append("missing output_contract field: " + name)
    ranks = [item.get("rank") for item in result.get("ranking", [])]
    if ranks != list(range(1, len(expected) + 1)):
        problems.append("ranking must contain contiguous ranks for every record")
    ordered = sorted(screened, key=lambda item: (
        {"keep": 0, "pending": 1, "exclude": 2}[item["label"]],
        {"direct": 0, "indirect": 1, "unclear": 2, "none": 3}[item["relevance"]],
        -item["required_facets_matched"], -item["confidence"], item["record_id"]))
    if [item.get("record_id") for item in ordered] != [item.get("record_id") for item in screened]:
        problems.append("screened_records order does not follow the published deterministic key")
    policy = result.get("k_policy", {})
    if policy.get("effective_k") != max(0, min(policy.get("requested_k", 0),
                                               sum(item["label"] == "keep" for item in screened))):
        problems.append("effective k does not equal requested k capped by eligible keep records")
    expected_top = [item["record_id"] for item in screened if item["label"] == "keep"][:policy.get("effective_k", 0)]
    if [item.get("record_id") for item in result.get("top_k", [])] != expected_top:
        problems.append("top_k does not match effective k and keep records")
    return problems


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
    criteria, gated, rejected, changes, review, criteria_issues = apply_gates(case_id, entries, assessments)
    result = build_result(case, args.case, assessments, gated, criteria, rejected, changes, review, pool_path, criteria_issues)
    save_json(result, output / "result.json")
    save_json({"criterion_set": criteria, "decision_ledger": result["decision_ledger"]}, output / "criterion_ledger.json")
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
