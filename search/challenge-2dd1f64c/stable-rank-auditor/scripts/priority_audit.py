#!/usr/bin/env python3
"""Transparent top-k screening, version-family selection and stability auditing.

Python 3 standard library only. Run once without ratings for a partial safety net;
then supply ratings.json to compute every record's auditable priority.
"""
import argparse
import copy
import json
import math
import re
import sys
from pathlib import Path

DIMENSIONS = ("question", "population", "method", "outcome", "reporting")
DEFAULT_WEIGHTS = {"question": 0.35, "population": 0.20, "method": 0.20,
                   "outcome": 0.15, "reporting": 0.10}


def json_read(path):
    try:
        return json.loads(Path(path).read_text(encoding="utf-8"))
    except Exception as exc:
        print("ERROR: cannot read UTF-8 JSON %s: %s" % (path, exc), file=sys.stderr)
        raise SystemExit(2)


def json_write(data, path):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def visit(node, path="$"):
    yield node, path
    if isinstance(node, dict):
        for key, value in node.items():
            yield from visit(value, "%s.%s" % (path, key))
    elif isinstance(node, list):
        for index, value in enumerate(node):
            yield from visit(value, "%s[%d]" % (path, index))


def locate_records(case):
    choices = []
    for node, path in visit(case):
        if isinstance(node, list) and node and all(isinstance(x, dict) and x.get("title") for x in node):
            hint = any(term in path.lower() for term in ("candidate", "paper", "record", "bibliograph"))
            choices.append((hint, len(node), path, node))
    if not choices:
        return [], None
    choices.sort(key=lambda choice: (choice[0], choice[1]), reverse=True)
    return choices[0][3], choices[0][2]


def original_id(record, index):
    for key in ("record_id", "paper_id", "id", "doi", "DOI"):
        value = record.get(key)
        if value is not None and str(value).strip():
            return str(value).strip()
    return "candidate-%03d" % (index + 1)


def record_table(records):
    rows, seen = [], {}
    for index, record in enumerate(records):
        original = original_id(record, index)
        seen[original] = seen.get(original, 0) + 1
        uid = original if seen[original] == 1 else "%s#duplicate-id-%d" % (original, seen[original])
        rows.append({"record_id": uid, "source_record_id": original,
                     "input_index": index, "record": record})
    return rows


def get_case_id(case, case_path):
    if isinstance(case, dict):
        for key in ("case_id", "caseId"):
            if case.get(key):
                return str(case[key])
    return Path(case_path).stem


def get_contract(case):
    contract = None
    for node, _ in visit(case):
        if isinstance(node, dict) and "output_contract" in node:
            contract = node["output_contract"]
            break
    fields = []
    if isinstance(contract, dict):
        source = contract.get("properties") if isinstance(contract.get("properties"), dict) else contract
        fields.extend(str(key) for key in source if key not in {"description", "type", "required", "fields"})
        for key in ("required", "fields"):
            if isinstance(contract.get(key), list):
                for item in contract[key]:
                    if isinstance(item, str):
                        fields.append(item)
                    elif isinstance(item, dict) and item.get("name"):
                        fields.append(str(item["name"]))
    elif isinstance(contract, list):
        fields.extend(item if isinstance(item, str) else str(item.get("name")) for item in contract
                      if isinstance(item, str) or isinstance(item, dict) and item.get("name"))
    elif isinstance(contract, str):
        fields.append(contract)
    return list(dict.fromkeys(["case_id"] + fields))


def make_template(case_id, rows):
    return {
        "case_id": case_id,
        "k": min(3, len(rows)),
        "k_source": "example default; replace with user/task cutoff when specified",
        "weights": DEFAULT_WEIGHTS,
        "families": [],
        "ratings": [{
            "record_id": row["record_id"], "relevance": "unclear",
            "evidence_role": "unassigned", "exclusion_reason": None,
            "dimensions": {name: 0 for name in DIMENSIONS},
            "evidence": None, "rationale": "not rated"
        } for row in rows]
    }


def clean_doi(record):
    value = record.get("doi") or record.get("DOI")
    if not isinstance(value, str):
        return None
    value = value.strip().lower()
    value = re.sub(r"^https?://(dx\.)?doi\.org/", "", value)
    value = re.sub(r"^doi:\s*", "", value)
    return value or None


def metadata_completeness(record):
    fields = ("title", "abstract", "authors", "year", "doi", "DOI", "venue", "journal")
    present = sum(bool(record.get(field)) for field in fields)
    return round(present / len(fields), 6)


def publication_stage(record):
    text = " ".join(str(record.get(key, "")) for key in
                    ("publication_status", "version", "type", "venue", "journal")).lower()
    if "preprint" in text or "under review" in text:
        return 1
    if "accept" in text:
        return 2
    if "publish" in text or "journal" in text or record.get("journal"):
        return 3
    return 0


def construct_families(rows, specifications):
    by_id = {row["record_id"]: row for row in rows}
    family_for, groups, issues = {}, [], []
    for number, specification in enumerate(specifications, 1):
        if not isinstance(specification, dict):
            issues.append("family %d is not an object" % number)
            continue
        members = [str(member) for member in specification.get("record_ids", [])]
        if len(members) < 2 or any(member not in by_id for member in members):
            issues.append("family %d has fewer than two known members" % number)
            continue
        if any(member in family_for for member in members):
            issues.append("family %d overlaps another explicit family" % number)
            continue
        family_id = str(specification.get("family_id") or "explicit-family-%02d" % number)
        for member in members:
            family_for[member] = family_id
        groups.append({"family_id": family_id, "record_ids": members,
                       "canonical_record_id": specification.get("canonical_record_id"),
                       "relation": specification.get("relation") or "agent_adjudicated_versions",
                       "selection_basis": "explicit version-family judgment plus stage/metadata preference"})

    doi_groups = {}
    for row in rows:
        doi = clean_doi(row["record"])
        if doi and row["record_id"] not in family_for:
            doi_groups.setdefault(doi, []).append(row["record_id"])
    for number, (doi, members) in enumerate(sorted(doi_groups.items()), 1):
        if len(members) < 2:
            continue
        family_id = "doi-family-%02d" % number
        for member in members:
            family_for[member] = family_id
        groups.append({"family_id": family_id, "record_ids": members,
                       "canonical_record_id": None, "relation": "same_normalized_doi",
                       "doi": doi, "selection_basis": "publication stage, metadata completeness, source order"})

    for family in groups:
        members = family["record_ids"]
        proposed = family.get("canonical_record_id")
        if proposed not in members:
            proposed = sorted(members, key=lambda rid: (-publication_stage(by_id[rid]["record"]),
                                                         -metadata_completeness(by_id[rid]["record"]),
                                                         by_id[rid]["input_index"], rid))[0]
            family["canonical_record_id"] = proposed
        family["version_status"] = {rid: ("canonical" if rid == proposed else "duplicate_version") for rid in members}
    return groups, family_for, issues


def normalized_weights(raw):
    weights = {}
    for name in DIMENSIONS:
        try:
            value = float((raw or {}).get(name, DEFAULT_WEIGHTS[name]))
        except (TypeError, ValueError):
            value = DEFAULT_WEIGHTS[name]
        weights[name] = max(0.0, value)
    if math.isclose(sum(weights.values()), 0.0):
        raise SystemExit("weights must contain a positive value")
    total = sum(weights.values())
    return {name: round(weights[name] / total, 10) for name in DIMENSIONS}


def dimension_values(raw):
    values = {}
    for name in DIMENSIONS:
        value = (raw or {}).get(name, 0)
        if isinstance(value, bool) or not isinstance(value, (int, float)) or not 0 <= value <= 3:
            value = 0
        values[name] = float(value)
    return values


def quote_ok(evidence, record):
    if not isinstance(evidence, dict):
        return False
    return (evidence.get("field") in ("title", "abstract") and
            isinstance(evidence.get("quote"), str) and bool(evidence["quote"]) and
            isinstance(record.get(evidence["field"]), str) and evidence["quote"] in record[evidence["field"]])


def priority_score(dimensions, weights, role):
    relevance_utility = sum(weights[name] * dimensions[name] for name in weights) / sum(weights.values()) / 3 * 100
    role_adjustment = {"core_evidence": 0.0, "method_reference": -5.0,
                       "background": -10.0, "unassigned": 0.0}.get(role, 0.0)
    return round(relevance_utility + role_adjustment, 6)


def order_category(item):
    if item["version_status"] == "duplicate_version":
        return 4
    if item["label"] == "keep" and item["relevance"] == "direct":
        return 0
    if item["label"] == "keep":
        return 1
    if item["label"] == "pending":
        return 2
    return 3


def sort_items(items):
    return sorted(items, key=lambda item: (order_category(item), -item["priority_score"],
                                           -item["dimensions"]["reporting"],
                                           -item["metadata_completeness"], item["record_id"]))


def process(case_id, rows, ratings_doc):
    documents = ratings_doc.get("ratings", []) if ratings_doc else []
    if not isinstance(documents, list):
        raise SystemExit("ratings must be a list")
    known = {row["record_id"] for row in rows}
    supplied, rejected = {}, []
    for index, rating in enumerate(documents):
        if not isinstance(rating, dict) or rating.get("record_id") not in known:
            rejected.append({"rating_index": index, "reason": "unknown record_id or non-object rating"})
            continue
        rid = rating["record_id"]
        if rid in supplied:
            rejected.append({"record_id": rid, "reason": "duplicate rating; first retained"})
        else:
            supplied[rid] = rating
    families, membership, family_issues = construct_families(rows, (ratings_doc or {}).get("families", []))
    canonical_for = {}
    duplicate_for = {}
    for family in families:
        for rid in family["record_ids"]:
            canonical_for[rid] = family["canonical_record_id"]
            duplicate_for[rid] = family["family_id"]

    weights = normalized_weights((ratings_doc or {}).get("weights"))
    items, changes = [], []
    for row in rows:
        rid, record = row["record_id"], row["record"]
        rating = supplied.get(rid)
        rated = rating is not None
        rating = rating or {"relevance": "unclear", "evidence_role": "unassigned", "rationale": "not rated"}
        relevance = rating.get("relevance") if rating.get("relevance") in {"direct", "indirect", "none", "unclear"} else "unclear"
        role = rating.get("evidence_role") if rating.get("evidence_role") in {"core_evidence", "method_reference", "background", "unassigned"} else "unassigned"
        exclusion = rating.get("exclusion_reason") if isinstance(rating.get("exclusion_reason"), str) and rating.get("exclusion_reason").strip() else None
        family_id = membership.get(rid)
        canonical = canonical_for.get(rid, rid)
        version_status = "duplicate_version" if canonical != rid else ("canonical" if family_id else "singleton")
        if version_status == "duplicate_version":
            label = "exclude"
            exclusion = exclusion or "Duplicate version; canonical representative is %s." % canonical
        elif exclusion or relevance == "none":
            label = "exclude"
        elif relevance in {"direct", "indirect"}:
            label = "keep"
        else:
            label = "pending"
        if not rated:
            changes.append({"record_id": rid, "change": "unrated placeholder", "reason": "no semantic rating supplied"})
        evidence = rating.get("evidence")
        evidence = copy.deepcopy(evidence) if quote_ok(evidence, record) else None
        if rated and evidence is None:
            changes.append({"record_id": rid, "change": "evidence marked unresolved",
                            "reason": "rated record lacks a valid exact title/abstract quote"})
        items.append({
            "record_id": rid, "source_record_id": row["source_record_id"],
            "input_index": row["input_index"], "title": record.get("title"),
            "metadata": copy.deepcopy(record), "label": label, "relevance": relevance,
            "evidence_role": role, "exclusion_reason": exclusion,
            "dimensions": dimension_values(rating.get("dimensions")),
            "priority_score": 0.0, "evidence": evidence,
            "evidence_status": "verified_source_quote" if evidence else "not_supplied_or_invalid",
            "rationale": rating.get("rationale") if isinstance(rating.get("rationale"), str) else None,
            "family_id": family_id, "canonical_record_id": canonical,
            "version_status": version_status, "metadata_completeness": metadata_completeness(record),
            "rating_status": "rated" if rated else "not_rated"
        })
    for item in items:
        item["priority_score"] = priority_score(item["dimensions"], weights, item["evidence_role"])
    return items, families, weights, rejected, changes, family_issues


def apply_ranks(items):
    ordered = sort_items(items)
    for rank, item in enumerate(ordered, 1):
        item["rank"] = rank
    tie_groups = []
    index = 0
    while index < len(ordered):
        key = (order_category(ordered[index]), ordered[index]["priority_score"])
        group = [ordered[index]]
        index += 1
        while index < len(ordered) and (order_category(ordered[index]), ordered[index]["priority_score"]) == key:
            group.append(ordered[index])
            index += 1
        if len(group) > 1:
            group_id = "tie-%02d" % (len(tie_groups) + 1)
            for item in group:
                item["tie_group"] = group_id
            tie_groups.append({"tie_group": group_id, "category": key[0], "priority_score": key[1],
                               "record_ids": [item["record_id"] for item in group],
                               "tie_break": ["reporting desc", "metadata_completeness desc", "record_id asc"]})
        else:
            group[0]["tie_group"] = None
    return ordered, tie_groups


def top_cut(ordered, k):
    eligible = [item for item in ordered if item["label"] == "keep" and item["version_status"] != "duplicate_version"]
    return eligible[:k]


def sensitivity_audit(items, weights, k):
    scenarios = []
    for omitted in DIMENSIONS:
        scenario_weights = {name: value for name, value in weights.items() if name != omitted}
        simulated = []
        for original in items:
            item = copy.deepcopy(original)
            item["priority_score"] = priority_score(item["dimensions"], scenario_weights, item["evidence_role"])
            simulated.append(item)
        ordered, _ = apply_ranks(simulated)
        top = top_cut(ordered, k)
        scenarios.append({"scenario": "omit_" + omitted, "omitted_dimension": omitted,
                          "remaining_weights_renormalized": True,
                          "top_k": [item["record_id"] for item in top],
                          "ordered_keep": [item["record_id"] for item in ordered if item["label"] == "keep" and item["version_status"] != "duplicate_version"]})
    baseline = [item["record_id"] for item in top_cut(sort_items(items), k)]
    for scenario in scenarios:
        scenario["baseline_top_k"] = baseline
        scenario["added"] = [rid for rid in scenario["top_k"] if rid not in baseline]
        scenario["dropped"] = [rid for rid in baseline if rid not in scenario["top_k"]]
        scenario["changed"] = scenario["top_k"] != baseline
    stable = sum(not scenario["changed"] for scenario in scenarios)
    return {"method": "five deterministic leave-one-dimension-out scenarios; labels and version representatives fixed",
            "baseline_top_k": baseline, "scenarios": scenarios,
            "unchanged_scenarios": stable, "scenario_count": len(scenarios),
            "top_k_stability_ratio": round(stable / len(scenarios), 6),
            "interpretation": "Sensitivity diagnostic for this rating vector, not accuracy, statistical confidence, or a benchmark score."}


def make_review_queue(ordered, k, sensitivity):
    selected = {item["record_id"] for item in top_cut(ordered, k)}
    affected = set()
    for scenario in sensitivity["scenarios"]:
        affected.update(scenario["added"] + scenario["dropped"])
    by_id = {item["record_id"]: item for item in ordered}
    queue = []
    for item in ordered:
        reasons = []
        if item["label"] == "pending":
            reasons.append("unclear relevance or insufficient bibliographic information")
        if item["rating_status"] == "not_rated":
            reasons.append("not rated")
        if item["evidence_status"] != "verified_source_quote":
            reasons.append("source quote absent or invalid")
        if item["record_id"] in affected:
            reasons.append("top-k membership or order changes under a one-dimension omission")
        if item["label"] == "keep" and item["record_id"] not in selected and item["version_status"] != "duplicate_version":
            chosen = top_cut(ordered, k)
            if chosen and abs(item["priority_score"] - chosen[-1]["priority_score"]) <= 5:
                reasons.append("within 5 points of the explicit top-k cutoff")
        if reasons:
            queue.append({"record_id": item["record_id"], "priority_score": item["priority_score"],
                          "reasons": list(dict.fromkeys(reasons))})
    queue.sort(key=lambda entry: (0 if by_id[entry["record_id"]]["label"] == "pending" else 1,
                                  by_id[entry["record_id"]]["rank"]))
    return queue


def contract_value(field, result):
    if field in result:
        return result[field], True
    key = field.lower().replace("-", "_")
    aliases = {"decisions": "screened_records", "screening_results": "screened_records",
               "candidates": "screened_records", "topk": "top_k", "top_k_records": "top_k",
               "ranked_results": "ranking", "ties": "tie_groups",
               "stability": "sensitivity_report", "sensitivity": "sensitivity_report",
               "review": "review_queue", "versions": "version_families",
               "deduplication": "version_families", "sources": "source_register",
               "uncertainties": "uncertainty", "changes": "change_records",
               "notes": "omission_notes", "omissions": "omission_notes"}
    if key in aliases:
        return result[aliases[key]], True
    for token, target in (("rank", "ranking"), ("screen", "screened_records"),
                          ("status", "status"), ("summary", "summary"),
                          ("uncertain", "uncertainty"), ("sensitiv", "sensitivity_report")):
        if token in key:
            return result[target], True
    return None, False


def assemble(case, case_path, items, families, weights, ratings_doc, rejected, changes, family_issues, pool_path):
    ordered, ties = apply_ranks(items)
    raw_k = (ratings_doc or {}).get("k", 3)
    try:
        k = int(raw_k)
    except (TypeError, ValueError):
        k = 3
    eligible_count = sum(item["label"] == "keep" and item["version_status"] != "duplicate_version" for item in ordered)
    k = max(0, min(k, eligible_count))
    sensitivity = sensitivity_audit(ordered, weights, k)
    top = top_cut(ordered, k)
    case_id = get_case_id(case, case_path)
    ranking = [{"rank": item["rank"], "record_id": item["record_id"], "label": item["label"],
                "relevance": item["relevance"], "priority_score": item["priority_score"],
                "tie_group": item["tie_group"], "version_status": item["version_status"]} for item in ordered]
    source_register = [{"record_id": item["record_id"], "source_record_id": item["source_record_id"],
                        "candidate_path": pool_path, "input_index": item["input_index"]} for item in ordered]
    unrated = [item["record_id"] for item in ordered if item["rating_status"] == "not_rated"]
    incomplete = []
    if pool_path is None:
        incomplete.append({"part": "candidate_pool", "reason": "no title-bearing candidate list could be located in the supplied case"})
    if unrated:
        incomplete.append({"part": "semantic ratings", "record_ids": unrated})
    unresolved_evidence = [item["record_id"] for item in ordered
                           if item["rating_status"] == "rated" and item["evidence_status"] != "verified_source_quote"]
    if unresolved_evidence:
        incomplete.append({"part": "source evidence", "record_ids": unresolved_evidence,
                           "reason": "rated record lacks a valid exact title/abstract quote"})
    if rejected or family_issues:
        incomplete.append({"part": "rating/family validation", "rejected": rejected, "family_issues": family_issues})
    limits = ["Scores are relevance-priority heuristics, not measures of study quality or effect size.",
              "Stability covers only the five declared one-dimension omissions and does not quantify semantic rating error.",
              "The supplied finite candidate snapshot limits recall; no outside search was performed."]
    result = {
        "case_id": case_id, "screened_records": ordered, "ranking": ranking,
        "top_k": [{"rank_within_top_k": index, "record_id": item["record_id"],
                   "priority_score": item["priority_score"], "rationale": item["rationale"]}
                  for index, item in enumerate(top, 1)],
        "k_policy": {"requested_k": raw_k, "effective_k": k, "eligible_canonical_records": eligible_count,
                     "source": (ratings_doc or {}).get("k_source", "script default=3; no task-specific cutoff was supplied"),
                     "unfilled_slots": max(0, (raw_k if isinstance(raw_k, int) else k) - k)},
        "weights": weights, "version_families": families, "tie_groups": ties,
        "sensitivity_report": sensitivity, "review_queue": make_review_queue(ordered, k, sensitivity),
        "source_register": source_register,
        "summary": {"total_input_records": len(ordered), "unique_representatives": len(ordered) - sum(len(f["record_ids"]) - 1 for f in families),
                    "keep": sum(item["label"] == "keep" for item in ordered),
                    "pending": sum(item["label"] == "pending" for item in ordered),
                    "exclude": sum(item["label"] == "exclude" for item in ordered),
                    "top_k": [item["record_id"] for item in top]},
        "status": {"state": "partial" if incomplete else "complete",
                   "completed": ["full-record assembly", "version-family selection", "transparent scoring", "tie audit", "sensitivity audit"],
                   "incomplete": incomplete, "limits": limits},
        "uncertainty": limits,
        "change_records": changes + [{"change": "version representative selected", "family": family} for family in families],
        "rejected_ratings": rejected, "family_issues": family_issues,
        "omission_notes": "No live database search, global recall, full-text quality assessment, or human adjudication is claimed. Duplicate versions remain visible as excluded exports rather than disappearing."
    }
    for field in get_contract(case):
        value, found = contract_value(field, result)
        if found:
            result[field] = value
        elif isinstance(case, dict) and field in case and field != "output_contract":
            result[field] = copy.deepcopy(case[field])
        else:
            result[field] = None
            result["status"]["incomplete"].append({"part": "output_contract." + field, "reason": "unsupported field retained as null"})
    if result["status"]["incomplete"]:
        result["status"]["state"] = "partial"
    return result


def markdown_report(result):
    lines = ["# Synthetic/actual run priority audit", "",
             "Case `%s`; effective k = %d. Scores rank relevance for this question, not study quality." %
             (result["case_id"], result["k_policy"]["effective_k"]), "",
             "| Rank | Record | Label | Relevance | Score | Family/version | Tie | Rationale |",
             "|---:|---|---|---|---:|---|---|---|"]
    for item in result["screened_records"]:
        rationale = (item.get("rationale") or "").replace("|", "\\|").replace("\n", " ")
        lines.append("| %d | %s | %s | %s | %.3f | %s/%s | %s | %s |" %
                     (item["rank"], item["record_id"], item["label"], item["relevance"],
                      item["priority_score"], item.get("family_id") or "singleton",
                      item["version_status"], item.get("tie_group") or "-", rationale))
    lines.extend(["", "## Sensitivity scenarios", "",
                  "This is a deterministic rating-sensitivity diagnostic, not an empirical performance comparison.", ""])
    for scenario in result["sensitivity_report"]["scenarios"]:
        lines.append("- `%s`: top-k = %s; added = %s; dropped = %s." %
                     (scenario["scenario"], scenario["top_k"], scenario["added"], scenario["dropped"]))
    lines.extend(["", "## Review queue", ""])
    for entry in result["review_queue"]:
        lines.append("- **%s**: %s" % (entry["record_id"], "; ".join(entry["reasons"])))
    return "\n".join(lines) + "\n"


def audit_result(case, case_path, result):
    problems = []
    records, _ = locate_records(case)
    expected = {row["record_id"] for row in record_table(records)}
    screened = result.get("screened_records", [])
    ids = [item.get("record_id") for item in screened]
    if result.get("case_id") != get_case_id(case, case_path):
        problems.append("case_id mismatch")
    if len(ids) != len(set(ids)) or set(ids) != expected:
        problems.append("candidate coverage/identity failure")
    if [item.get("rank") for item in result.get("ranking", [])] != list(range(1, len(ids) + 1)):
        problems.append("non-contiguous ranking")
    for item in screened:
        if item.get("evidence") is not None and not quote_ok(item["evidence"], item.get("metadata", {})):
            problems.append("invalid quote for " + str(item.get("record_id")))
        weights = result.get("weights", {})
        expected_score = priority_score(item.get("dimensions", {}), weights, item.get("evidence_role"))
        if not math.isclose(expected_score, item.get("priority_score", -1), abs_tol=1e-6):
            problems.append("score does not recompute for " + str(item.get("record_id")))
    for field in get_contract(case):
        if field not in result:
            problems.append("missing contract field " + field)
    return problems


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--case", required=True)
    parser.add_argument("--ratings")
    parser.add_argument("--work", required=True)
    parser.add_argument("--output", required=True)
    parser.add_argument("--validate", action="store_true")
    args = parser.parse_args()
    case = json_read(args.case)
    if args.validate:
        problems = audit_result(case, args.case, json_read(Path(args.output) / "result.json"))
        if problems:
            print("AUDIT FAIL")
            for problem in problems:
                print("-", problem)
            return 1
        print("AUDIT PASS: identities, coverage, quotes, scores, ranks and contract fields verified")
        return 0
    records, pool_path = locate_records(case)
    rows = record_table(records)
    case_id = get_case_id(case, args.case)
    json_write(make_template(case_id, rows), Path(args.work) / "ratings.template.json")
    ratings_doc = json_read(args.ratings) if args.ratings else None
    items, families, weights, rejected, changes, issues = process(case_id, rows, ratings_doc)
    result = assemble(case, args.case, items, families, weights, ratings_doc, rejected, changes, issues, pool_path)
    output = Path(args.output)
    json_write(result, output / "result.json")
    (output / "priority_audit.md").write_text(markdown_report(result), encoding="utf-8")
    problems = audit_result(case, args.case, result)
    if problems:
        print("AUDIT FAIL")
        for problem in problems:
            print("-", problem)
        return 1
    print("WROTE %d ranked records; k=%d; state=%s; top-k stability=%.3f" %
          (len(items), result["k_policy"]["effective_k"], result["status"]["state"],
           result["sensitivity_report"]["top_k_stability_ratio"]))
    return 0


if __name__ == "__main__":
    sys.exit(main())
