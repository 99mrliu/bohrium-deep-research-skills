#!/usr/bin/env python3
"""Audit prospective protocols, paired screening decisions, and change control."""
import argparse
import csv
import hashlib
import json
import sys
from collections import Counter
from pathlib import Path


def read_json(path):
    with Path(path).open(encoding="utf-8") as handle:
        return json.load(handle)


def write_json(path, data):
    target = Path(path)
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def read_jsonl(path):
    with Path(path).open(encoding="utf-8") as handle:
        return [json.loads(line) for line in handle if line.strip()]


def write_jsonl(path, items):
    Path(path).write_text("".join(json.dumps(x, ensure_ascii=False, sort_keys=True) + "\n" for x in items), encoding="utf-8")


def protocol_digest(protocol):
    payload = json.dumps(protocol, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode("utf-8")
    return hashlib.sha256(payload).hexdigest()


def case_id(case):
    return case.get("case_id") or case.get("id") or "unknown_case"


def required_fields(contract):
    if isinstance(contract, list):
        return [x if isinstance(x, str) else x.get("name") for x in contract if isinstance(x, (str, dict))]
    if not isinstance(contract, dict):
        return []
    for key in ("fields", "required"):
        if isinstance(contract.get(key), list):
            return [x if isinstance(x, str) else x.get("name") for x in contract[key] if isinstance(x, (str, dict))]
    if isinstance(contract.get("properties"), dict):
        return list(contract["properties"])
    if not {"type", "description", "additionalProperties", "$schema"}.intersection(contract):
        return list(contract)
    return []


def initial_value(field):
    if field == "status":
        return "partial"
    if any(x in field for x in ("sources", "uncertainty", "records", "matrix", "claims", "conclusions", "gaps", "conflicts", "appraisal", "screening", "queries", "changes", "agreement")):
        return []
    if any(x in field for x in ("reason", "summary", "conclusion")):
        return "Review not yet executed."
    return {}


def scaffold(args):
    case = read_json(args.case)
    fields = required_fields(case.get("output_contract"))
    names = list(dict.fromkeys(["case_id", "status", "status_reason", "review", "screening_log", "agreement", "quality_appraisal", "evidence_matrix", "sources", "uncertainty", "change_records"] + fields))
    result = {field: initial_value(field) for field in names}
    result.update({"case_id": case_id(case), "status": "partial", "status_reason": "Initialized before protocol and screening audit.", "uncertainty": ["No screening decision has been audited."], "change_records": []})
    result["run_context"] = {"output_contract_fields": fields, "case_sha256": protocol_digest(case), "task_sha256": hashlib.sha256(Path(args.task).read_bytes()).hexdigest()}
    write_json(args.out, result)
    print(f"scaffold: case_id={result['case_id']}; fields={len(fields)}; status=partial")


def validate_protocol(protocol):
    errors = []
    for key in ("protocol_id", "version", "question", "searches", "eligibility", "reviewers", "adjudicator", "quality_dimensions"):
        if key not in protocol:
            errors.append(f"P_REQUIRED: missing {key}")
    reviewers = protocol.get("reviewers") or []
    if len(reviewers) != 2 or len(set(reviewers)) != 2:
        errors.append("P_REVIEWERS: exactly two distinct reviewers are required")
    if protocol.get("adjudicator") in reviewers:
        errors.append("P_ADJUDICATOR: adjudicator must be distinct from paired reviewers")
    if protocol.get("screening_state_at_lock") != "not_started":
        errors.append("P_PROSPECTIVE: screening_state_at_lock must be not_started")
    criteria = (protocol.get("eligibility") or {}).get("criteria") or []
    codes = [x.get("code") for x in criteria]
    if len(codes) != len(set(codes)):
        errors.append("P_CRITERIA: duplicate criterion code")
    for criterion in criteria:
        if not criterion.get("definition") or criterion.get("stage") not in {"TA", "FT", "BOTH"}:
            errors.append(f"P_CRITERION:{criterion.get('code')}: definition and TA/FT/BOTH stage required")
    priority = (protocol.get("eligibility") or {}).get("priority") or []
    if set(priority) != set(codes):
        errors.append("P_PRIORITY: priority must contain every eligibility code exactly once")
    if not protocol.get("searches"):
        errors.append("P_SEARCH: at least one database/query record or explicit not_executed source is required")
    for search in protocol.get("searches") or []:
        label = search.get("query_id") or search.get("database")
        for key in ("database", "expression", "fields", "execution_status", "intent"):
            if not search.get(key):
                errors.append(f"P_SEARCH:{label}: missing {key}")
        status = search.get("execution_status")
        if status not in {"executed", "not_executed", "failed"}:
            errors.append(f"P_SEARCH:{label}: invalid execution_status")
        if status == "executed":
            if not search.get("date") or not isinstance(search.get("hits"), int) or search.get("hits") < 0:
                errors.append(f"P_SEARCH:{label}: executed query needs date and nonnegative hits")
        if status in {"not_executed", "failed"} and search.get("hits") is not None:
            errors.append(f"P_SEARCH:{label}: non-executed query cannot report hits")
        expression = search.get("expression") or ""
        if len((protocol.get("question") or {}).get("concepts", [])) > 1 and not any(op in expression.upper() for op in (" AND ", " OR ")):
            errors.append(f"P_SEARCH:{label}: multi-concept question needs explicit Boolean structure")
    if not protocol.get("quality_dimensions"):
        errors.append("P_QUALITY: quality dimensions cannot be empty")
    return errors


def lock(args):
    protocol = read_json(args.protocol)
    errors = validate_protocol(protocol)
    if errors:
        for error in errors:
            print(error, file=sys.stderr)
        return 3
    result = {"protocol_id": protocol["protocol_id"], "version": protocol["version"], "protocol_sha256": protocol_digest(protocol), "screening_state_at_lock": protocol["screening_state_at_lock"]}
    write_json(args.out, result)
    print(f"lock: {result['protocol_id']} {result['version']} sha256={result['protocol_sha256']}")
    return 0


def agreement(decisions):
    labels = {"include": 1, "exclude": 0, "unclear": 0}
    if not decisions:
        return {"pairs": 0, "observed_agreement": None, "cohens_kappa": None, "note": "No paired decisions."}
    observed = sum(labels[a] == labels[b] for a, b in decisions) / len(decisions)
    ca = Counter(labels[a] for a, _ in decisions)
    cb = Counter(labels[b] for _, b in decisions)
    expected = sum((ca[label] / len(decisions)) * (cb[label] / len(decisions)) for label in (0, 1))
    kappa = None if expected == 1 else (observed - expected) / (1 - expected)
    return {"pairs": len(decisions), "observed_agreement": round(observed, 6), "cohens_kappa": None if kappa is None else round(kappa, 6), "note": "Include is positive; exclude/unclear are negative. Kappa is descriptive, not a validity score."}


def audit(args):
    protocol = read_json(args.protocol)
    lock_data = read_json(args.lock)
    errors = validate_protocol(protocol)
    warnings = []
    if protocol_digest(protocol) != lock_data.get("protocol_sha256") or protocol.get("version") != lock_data.get("version"):
        errors.append("S_PROTOCOL_CHANGED: frozen protocol hash/version differs; create a change record and re-lock before further screening")
    reviewers = protocol.get("reviewers") or []
    valid_criteria = {x.get("code"): x for x in (protocol.get("eligibility") or {}).get("criteria") or []}
    decisions = read_jsonl(args.decisions)
    adjudications = read_jsonl(args.adjudications)
    groups = {}
    for index, item in enumerate(decisions, 1):
        key = (item.get("record_id"), item.get("stage"))
        if not key[0] or key[1] not in {"TA", "FT"}:
            errors.append(f"S_ROW:{index}: invalid record_id/stage")
            continue
        pair = groups.setdefault(key, {})
        if item.get("reviewer") in pair:
            errors.append(f"S_DUPLICATE_DECISION:{key}:{item.get('reviewer')}")
        else:
            pair[item.get("reviewer")] = item
        if item.get("protocol_version") != protocol.get("version"):
            errors.append(f"S_VERSION:{key}:{item.get('reviewer')}: decision uses {item.get('protocol_version')}, expected {protocol.get('version')}")
        if item.get("decision") not in {"include", "exclude", "unclear"} or not item.get("rationale"):
            errors.append(f"S_DECISION:{key}:{item.get('reviewer')}: decision and rationale required")
        if item.get("decision") in {"exclude", "unclear"}:
            criterion = valid_criteria.get(item.get("criterion"))
            if not criterion or criterion.get("stage") not in {key[1], "BOTH"}:
                errors.append(f"S_CRITERION:{key}:{item.get('reviewer')}: invalid stage criterion {item.get('criterion')}")
        if key[1] == "FT" and item.get("decision") == "exclude" and not item.get("evidence_locator"):
            errors.append(f"S_FT_LOCATOR:{key}:{item.get('reviewer')}: full-text exclusion needs evidence_locator")
    for key, pair in groups.items():
        if set(pair) != set(reviewers) or len(pair) != 2:
            errors.append(f"S_PAIR:{key}: expected one decision from each of {reviewers}")
    adj_map = {}
    for item in adjudications:
        key = (item.get("record_id"), item.get("stage"))
        if key in adj_map:
            errors.append(f"S_ADJ_DUPLICATE:{key}")
        adj_map[key] = item
        if item.get("resolver") != protocol.get("adjudicator") or item.get("protocol_version") != protocol.get("version") or not item.get("rationale"):
            errors.append(f"S_ADJ_AUTH:{key}: resolver, protocol_version, and rationale required")
        if item.get("final_decision") not in {"include", "exclude"}:
            errors.append(f"S_ADJ_DECISION:{key}")
        if item.get("final_decision") == "exclude" and item.get("criterion") not in valid_criteria:
            errors.append(f"S_ADJ_CRITERION:{key}")
    final = {}
    disagreement_rows = []
    agreement_rows = {"TA": [], "FT": []}
    for key in sorted(groups):
        pair = groups[key]
        if set(pair) != set(reviewers):
            continue
        left, right = (pair[x] for x in reviewers)
        agreement_rows[key[1]].append((left["decision"], right["decision"]))
        same = left["decision"] == right["decision"]
        same = same and (left["decision"] == "include" or left.get("criterion") == right.get("criterion"))
        if same and left["decision"] in {"include", "exclude"}:
            final[key] = {"record_id": key[0], "stage": key[1], "final_decision": left["decision"], "criterion": left.get("criterion"), "resolution": "reviewer_agreement", "rationale": left["rationale"]}
            if key in adj_map:
                warnings.append(f"S_ADJ_UNEXPECTED:{key}: agreement did not require adjudication")
        else:
            labels = sorted(f"{reviewers[i]}={d['decision']}:{d.get('criterion')}" for i, d in enumerate((left, right)))
            disagreement_rows.append({"record_id": key[0], "stage": key[1], "reviewer_decisions": "; ".join(labels), "adjudicated": key in adj_map})
            adj = adj_map.get(key)
            if not adj:
                errors.append(f"S_UNRESOLVED:{key}: disagreement needs adjudication")
            else:
                final[key] = {"record_id": key[0], "stage": key[1], "final_decision": adj["final_decision"], "criterion": adj.get("criterion"), "resolution": "adjudication", "rationale": adj["rationale"]}
    ta_records = {key[0] for key in groups if key[1] == "TA"}
    ft_records = {key[0] for key in groups if key[1] == "FT"}
    ta_pass = {key[0] for key, value in final.items() if key[1] == "TA" and value["final_decision"] == "include"}
    for record in sorted(ft_records - ta_pass):
        errors.append(f"S_STAGE_FLOW:{record}: FT decision without final TA include")
    for record in sorted(ta_pass - ft_records):
        errors.append(f"S_STAGE_FLOW:{record}: final TA include lacks paired FT decisions")
    for record in sorted(ft_records - ta_records):
        errors.append(f"S_STAGE_FLOW:{record}: FT record absent from TA")
    included = sorted(key[0] for key, value in final.items() if key[1] == "FT" and value["final_decision"] == "include")
    appraisals = (read_json(args.appraisals)).get("appraisals", [])
    appraisal_map = {x.get("record_id"): x for x in appraisals}
    for record in included:
        appraisal = appraisal_map.get(record)
        if not appraisal:
            errors.append(f"S_QUALITY_MISSING:{record}")
            continue
        dimensions = {x.get("name"): x for x in appraisal.get("dimensions", [])}
        for name in protocol.get("quality_dimensions") or []:
            item = dimensions.get(name)
            if not item or not item.get("judgment") or not item.get("basis") or not item.get("locator"):
                errors.append(f"S_QUALITY:{record}:{name}: judgment, basis, and locator required")
        if not appraisal.get("overall") or not appraisal.get("effect_on_synthesis"):
            errors.append(f"S_QUALITY_OVERALL:{record}: overall and effect_on_synthesis required")
    for record in sorted(set(appraisal_map) - set(included)):
        warnings.append(f"S_QUALITY_UNEXPECTED:{record}: appraisal exists for a non-included record")
    out = Path(args.out_dir)
    out.mkdir(parents=True, exist_ok=True)
    consensus = [final[key] for key in sorted(final)]
    write_jsonl(out / "consensus.jsonl", consensus)
    with (out / "disagreements.csv").open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=["record_id", "stage", "reviewer_decisions", "adjudicated"])
        writer.writeheader(); writer.writerows(disagreement_rows)
    stats = {stage: agreement(pairs) for stage, pairs in agreement_rows.items()}
    counts = {"count_scope": "post-deduplication records supplied to paired screening", "screened": len(ta_records), "excluded_title_abstract": sum(value["final_decision"] == "exclude" for key, value in final.items() if key[1] == "TA"), "fulltext_assessed": len(ft_records), "excluded_fulltext": sum(value["final_decision"] == "exclude" for key, value in final.items() if key[1] == "FT"), "included": len(included)}
    summary = {"records_screened": len(ta_records), "title_disagreements": sum(x["stage"] == "TA" for x in disagreement_rows), "fulltext_disagreements": sum(x["stage"] == "FT" for x in disagreement_rows), "included": len(included), "appraisals": len(appraisals), "errors": len(errors)}
    write_json(out / "agreement.json", stats)
    write_json(out / "flow_counts.json", counts)
    write_json(out / "screening_audit.json", {"status": "pass" if not errors else "fail", "summary": summary, "included_record_ids": included, "errors": errors, "warnings": warnings})
    print(json.dumps(summary, ensure_ascii=False))
    for message in errors + warnings:
        print(message, file=sys.stderr)
    return 3 if errors else 0


def change_audit(args):
    changes = read_json(args.changes).get("changes", [])
    decisions = read_jsonl(args.decisions)
    errors = []
    for change in changes:
        old, new = change.get("from_version"), change.get("to_version")
        stages = set(change.get("affected_stages") or [])
        if not old or not new or old == new or not stages or not change.get("rationale"):
            errors.append("C_REQUIRED: from_version, distinct to_version, affected_stages, and rationale required")
            continue
        impacted = {(x.get("record_id"), x.get("stage")) for x in decisions if x.get("protocol_version") == old and x.get("stage") in stages}
        assessments = {(x.get("record_id"), x.get("stage")): x for x in change.get("impact_assessments", [])}
        for key in sorted(impacted - set(assessments)):
            errors.append(f"C_MISSING_IMPACT:{old}->{new}:{key}")
        for key in sorted(set(assessments) - impacted):
            errors.append(f"C_UNEXPECTED_IMPACT:{old}->{new}:{key}")
        for key in sorted(impacted & set(assessments)):
            assessment = assessments[key]
            if not assessment.get("rationale"):
                errors.append(f"C_IMPACT_REASON:{key}")
            if assessment.get("action") == "rescreen":
                pair = {x.get("reviewer") for x in decisions if (x.get("record_id"), x.get("stage")) == key and x.get("protocol_version") == new}
                if len(pair) != 2:
                    errors.append(f"C_RESCREEN:{key}: two new-version decisions required")
            elif assessment.get("action") != "not_affected":
                errors.append(f"C_ACTION:{key}: use rescreen or not_affected")
    write_json(args.out, {"status": "pass" if not errors else "fail", "changes": len(changes), "errors": errors})
    for error in errors:
        print(error, file=sys.stderr)
    return 3 if errors else 0


def check_result(args):
    case = read_json(args.case)
    result = read_json(args.result)
    errors = []
    if result.get("case_id") != case_id(case):
        errors.append("R_CASE_ID")
    for field in required_fields(case.get("output_contract")):
        if field not in result:
            errors.append(f"R_CONTRACT:{field}")
    if result.get("status") not in {"complete", "partial", "failed"}:
        errors.append("R_STATUS")
    if result.get("status") in {"partial", "failed"} and (not result.get("status_reason") or not result.get("uncertainty")):
        errors.append("R_PARTIAL_REASON")
    audit_data = read_json(args.audit)
    if result.get("status") == "complete" and audit_data.get("status") != "pass":
        errors.append("R_AUDIT_NOT_PASSED")
    if result.get("audit_summary") != audit_data.get("summary"):
        errors.append("R_STALE_AUDIT_SUMMARY")
    for error in errors:
        print(error, file=sys.stderr)
    if errors:
        return 3
    print(f"result: valid; case_id={result['case_id']}; status={result['status']}")
    return 0


def build_parser():
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)
    p = sub.add_parser("scaffold"); p.add_argument("--case", required=True); p.add_argument("--task", required=True); p.add_argument("--out", required=True); p.set_defaults(func=scaffold)
    p = sub.add_parser("lock"); p.add_argument("--protocol", required=True); p.add_argument("--out", required=True); p.set_defaults(func=lock)
    p = sub.add_parser("audit"); p.add_argument("--protocol", required=True); p.add_argument("--lock", required=True); p.add_argument("--decisions", required=True); p.add_argument("--adjudications", required=True); p.add_argument("--appraisals", required=True); p.add_argument("--out-dir", required=True); p.set_defaults(func=audit)
    p = sub.add_parser("change-audit"); p.add_argument("--changes", required=True); p.add_argument("--decisions", required=True); p.add_argument("--out", required=True); p.set_defaults(func=change_audit)
    p = sub.add_parser("check-result"); p.add_argument("--case", required=True); p.add_argument("--result", required=True); p.add_argument("--audit", required=True); p.set_defaults(func=check_result)
    return parser


def main():
    args = build_parser().parse_args()
    try:
        return args.func(args) or 0
    except (OSError, ValueError, KeyError, json.JSONDecodeError) as exc:
        print(f"INPUT_ERROR: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
