#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Apply explicit adjudication and quality gates to a two-review comparison."""
import argparse
import json
import os
import re
import sys

CORE = ("research_design", "evidence_sufficiency", "bias_risk", "reporting_completeness")
LABELS = {"low", "some_concerns", "high", "insufficient_evidence", "not_reported", "not_applicable"}
CONTRACT_KEYS = ("output_contract", "contract", "output_fields", "required_fields")


def load_json(path):
    try:
        with open(path, "r", encoding="utf-8") as handle:
            return json.load(handle)
    except Exception:
        return None


def write_json(path, value):
    with open(path, "w", encoding="utf-8") as handle:
        json.dump(value, handle, ensure_ascii=False, indent=2)
        handle.write("\n")


def recursive_find(obj, keys, depth=16):
    if depth < 0:
        return None, None
    if isinstance(obj, dict):
        for key in keys:
            if key in obj:
                return key, obj[key]
        for value in obj.values():
            key, found = recursive_find(value, keys, depth - 1)
            if key is not None:
                return key, found
    elif isinstance(obj, list):
        for value in obj:
            key, found = recursive_find(value, keys, depth - 1)
            if key is not None:
                return key, found
    return None, None


def get_case_id(case):
    if isinstance(case, dict):
        for key in ("case_id", "id", "caseId"):
            if case.get(key) is not None and str(case.get(key)).strip():
                return str(case[key])
        _, value = recursive_find(case, ("case_id", "caseId"))
        if value is not None and not isinstance(value, (dict, list)):
            return str(value)
    return "unknown_case"


def get_fields(case):
    _, contract = recursive_find(case, CONTRACT_KEYS)
    if isinstance(contract, dict) and "fields" in contract:
        contract = contract["fields"]
    if isinstance(contract, dict):
        return list(dict.fromkeys(str(key) for key in contract))
    if isinstance(contract, list):
        fields = []
        for item in contract:
            if isinstance(item, str):
                fields.append(item)
            elif isinstance(item, dict):
                name = item.get("name") or item.get("field") or item.get("key")
                fields.extend([str(name)] if name else [str(key) for key in item])
        return list(dict.fromkeys(fields))
    return [contract] if isinstance(contract, str) else []


def field_key(value):
    return re.sub(r"[^a-z0-9]", "", str(value).casefold())


def aggregate(items):
    labels = [item.get("final_label", item.get("label")) for item in items
              if item.get("final_label", item.get("label")) != "not_applicable"]
    if not labels:
        return "insufficient_evidence"
    if "high" in labels:
        return "high"
    if "some_concerns" in labels:
        return "some_concerns"
    if any(label in {"insufficient_evidence", "not_reported"} for label in labels):
        return "insufficient_evidence"
    return "low" if all(label == "low" for label in labels) else "insufficient_evidence"


def refs_valid(item):
    refs = item.get("evidence_refs") or []
    if isinstance(refs, dict):
        refs = [refs]
    if refs and any((isinstance(ref, dict) and (ref.get("quote") or ref.get("locator")))
                    or isinstance(ref, str) and ref.strip() for ref in refs):
        return True
    label = item.get("final_label", item.get("label"))
    if label == "not_applicable":
        return bool(item.get("rationale"))
    return label in {"insufficient_evidence", "not_reported"} and bool(item.get("absence_scope"))


def value_for_field(field, result):
    key = field_key(field)
    main = result["main_results"]
    if key in {"caseid", "id"}:
        return result["case_id"]
    if key in {"status", "runstatus"}:
        return result["status"]
    if key in {"overallqualitygrade", "overallgrade", "qualitygrade", "grade", "overallrisk", "riskgrade"}:
        return main["overall_risk"]
    if key in {"mainresults", "result", "results"}:
        return main
    if key in {"finalappraisal", "appraisal", "appraisals", "qualityassessment", "qualityassessments",
               "perpaper", "perdocument", "documentassessments", "persourcetrust", "sourcequality"}:
        return main["final_appraisal"]
    if key in {"agreement", "interrateragreement", "consistency", "reliability"}:
        return main["agreement"]
    if key in {"disagreements", "disagreement", "conflicts"}:
        return main["disagreements"]
    if key in {"adjudication", "adjudications", "decisions", "resolution"}:
        return main["adjudications"]
    if key in {"qualitygates", "qualitycontrol", "validation", "qc"}:
        return main["quality_gates"]
    if key in {"keyfindings", "findings", "qualityfindings"}:
        return main["key_findings"]
    if key in {"evidence", "evidencerecords", "evidencetable", "sourcelocations", "citations"}:
        return result["evidence"]["records"]
    if key in {"uncertainties", "limitations", "uncertainty"}:
        return result["uncertainties"]
    if key in {"candidates", "candidatepapers", "candidateliterature", "searchresults", "retrievedpapers"}:
        return main["candidates"]
    if key in {"searchtrace", "searchlog", "queries", "querylog", "searchprocess", "screening"}:
        return main["search_trace"]
    if key in {"omissions", "omissionanalysis", "exclusions", "missedliterature", "gaps"}:
        return main["omissions"]
    if key in {"coverage", "dimensioncoverage", "rubriccoverage"}:
        return main["coverage"]
    if key in {"changerecords", "changes", "audittrail"}:
        return result["change_records"]
    return None


def cell(value):
    return str(value if value is not None else "").replace("|", "\\|").replace("\n", " ")


def report(result, path):
    lines = ["# Review quality-gate report", "",
             "本报告区分一致性、裁决和最终风险；一致性不是正确率。", "",
             "- case_id: `%s`" % result["case_id"], "- status: **%s**" % result["status"],
             "- observed agreement: %s" % result["main_results"]["agreement"].get("observed_agreement"),
             "- Cohen kappa: %s" % result["main_results"]["agreement"].get("cohen_kappa"), "",
             "## Quality gates", "", "```json",
             json.dumps(result["main_results"]["quality_gates"], ensure_ascii=False, indent=2), "```", "",
             "| 文档 | 检查点 | A | B | 最终标签 | 解决状态 | 证据数 |",
             "|---|---|---|---|---|---|---|"]
    for doc in result["main_results"]["final_appraisal"]:
        for item in doc["items"]:
            lines.append("| %s | %s | %s | %s | %s | %s | %s |" % (
                cell(doc["document_id"]), cell(item["item_id"]), cell(item.get("a_label")),
                cell(item.get("b_label")), cell(item["final_label"]), cell(item["resolution"]),
                len(item.get("evidence_refs") or [])))
    lines += ["", "## Uncertainties", ""]
    lines.extend("- %s" % value for value in result["uncertainties"])
    with open(path, "w", encoding="utf-8") as handle:
        handle.write("\n".join(lines) + "\n")


def failed(case, fields, reason, output_dir):
    result = {"case_id": get_case_id(case), "status": "failed",
              "output_contract": {field: None for field in fields},
              "main_results": {"final_appraisal": [], "agreement": {}, "disagreements": [],
                               "adjudications": [], "quality_gates": {}, "candidates": [],
                               "search_trace": {}, "omissions": [], "coverage": {},
                               "overall_risk": "insufficient_evidence"},
              "evidence": {"records": []}, "uncertainties": [reason],
              "change_records": [{"step": "finalize_review", "action": "failed closed"}]}
    write_json(os.path.join(output_dir, "result.json"), result)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--case", required=True)
    parser.add_argument("--comparison", required=True)
    parser.add_argument("--adjudication", required=True)
    parser.add_argument("--output-dir", required=True)
    args = parser.parse_args(argv)
    output_dir = os.path.abspath(args.output_dir)
    os.makedirs(output_dir, exist_ok=True)
    case = load_json(args.case)
    comparison = load_json(args.comparison)
    adjudication = load_json(args.adjudication)
    fields = get_fields(case) if case is not None else []
    if case is None or comparison is None:
        reason = "case or comparison JSON is missing or unreadable"
        failed(case, fields, reason, output_dir)
        sys.stderr.write("ERROR: %s\n" % reason)
        return 1
    errors = list(comparison.get("errors") or [])
    if adjudication is None:
        adjudication = {}
        errors.append("adjudication JSON missing or unreadable; disagreements remain unresolved")
    decisions_raw = adjudication.get("decisions") or []
    if isinstance(decisions_raw, dict):
        decisions_raw = [decisions_raw]
    decisions = {}
    for decision in decisions_raw:
        if not isinstance(decision, dict):
            errors.append("non-object adjudication decision ignored")
            continue
        key = str(decision.get("document_id")) + "\0" + str(decision.get("item_id"))
        decisions[key] = decision
    final_docs = {}
    final_evidence = []
    unresolved = []
    for row in comparison.get("rows") or []:
        doc_id = row["document_id"]
        item_id = row["item_id"]
        key = doc_id + "\0" + item_id
        a = row.get("a") or {}
        b = row.get("b") or {}
        decision = decisions.get(key)
        final = {"item_id": item_id, "dimension": row.get("dimension"),
                 "checkpoint": row.get("checkpoint"), "a_label": row.get("a_label"),
                 "b_label": row.get("b_label"), "reviewer_a_rationale": a.get("rationale"),
                 "reviewer_b_rationale": b.get("rationale"), "decision": decision}
        if row.get("status") == "agree":
            final.update({"final_label": row.get("a_label"), "resolution": "consensus",
                          "rationale": a.get("rationale") or b.get("rationale") or "",
                          "evidence_refs": a.get("evidence_refs") or b.get("evidence_refs") or [],
                          "absence_scope": a.get("absence_scope") or b.get("absence_scope")})
        elif decision is None:
            final.update({"final_label": "insufficient_evidence", "resolution": "unresolved",
                          "rationale": "存在分歧或单侧缺失，尚未提供裁决。",
                          "evidence_refs": [], "absence_scope": None})
            unresolved.append({"document_id": doc_id, "item_id": item_id, "status": row.get("status")})
        else:
            label = str(decision.get("final_label") or "insufficient_evidence")
            final.update({"final_label": label, "resolution": "adjudicated",
                          "rationale": str(decision.get("rationale") or ""),
                          "evidence_refs": decision.get("evidence_refs") or [],
                          "absence_scope": decision.get("absence_scope")})
            if label not in LABELS:
                errors.append("%s/%s adjudication has unsupported final_label" % (doc_id, item_id))
            if not decision.get("rationale"):
                errors.append("%s/%s adjudication has no rationale" % (doc_id, item_id))
        final_docs.setdefault(doc_id, {"document_id": doc_id,
                                       "source": (comparison.get("documents", {}).get(doc_id) or {}).get("source"),
                                       "identified_design": (comparison.get("documents", {}).get(doc_id) or {}).get("identified_design"),
                                       "items": []})["items"].append(final)
        for ref in final.get("evidence_refs") or []:
            final_evidence.append({"document_id": doc_id, "item_id": item_id,
                                   "resolution": final["resolution"], "ref": ref})
        if not refs_valid(final):
            errors.append("%s/%s final judgment lacks evidence or explicit absence scope" % (doc_id, item_id))
    final_appraisal = list(final_docs.values())
    for doc in final_appraisal:
        doc["overall_risk"] = aggregate(doc["items"])
    overall = aggregate([{"final_label": doc["overall_risk"]} for doc in final_appraisal])
    if not final_appraisal:
        overall = "insufficient_evidence"
        errors.append("no final appraisal items")
    coverage = comparison.get("coverage") or {}
    for doc_id, info in coverage.items():
        if info.get("missing_core_dimensions"):
            errors.append("%s misses core dimensions in at least one review: %s" % (doc_id, ", ".join(info["missing_core_dimensions"])))
    reviewer_a = comparison.get("reviewer_a") or {}
    reviewer_b = comparison.get("reviewer_b") or {}
    independence_text = (reviewer_a.get("independence", "") + " " + reviewer_b.get("independence", "")).casefold()
    independent = bool(reviewer_a.get("reviewer_id") and reviewer_b.get("reviewer_id")
                       and reviewer_a.get("reviewer_id") != reviewer_b.get("reviewer_id")
                       and "not documented" not in independence_text
                       and "not independent" not in independence_text)
    search_trace = adjudication.get("search_trace") or {}
    candidates = adjudication.get("candidates") or []
    omissions = adjudication.get("omissions") or []
    search_documented = bool(search_trace and isinstance(search_trace, dict) and
                             isinstance(search_trace.get("queries"), list) and search_trace.get("queries"))
    gates = {
        "independent_reviews": independent,
        "core_coverage": bool(coverage) and all(not info.get("missing_core_dimensions") for info in coverage.values()),
        "evidence_complete": all(refs_valid(item) for doc in final_appraisal for item in doc["items"]),
        "all_disagreements_resolved": not unresolved and not any(row.get("status") != "agree" and not decisions.get(row["document_id"] + "\0" + row["item_id"])
                                                                   for row in comparison.get("rows") or []),
        "search_documented": search_documented,
        "contract_fields_handled": bool(fields),
    }
    uncertainties = [str(value) for value in comparison.get("review_a_uncertainties", [])]
    uncertainties += [str(value) for value in comparison.get("review_b_uncertainties", [])]
    uncertainties += [str(value) for value in adjudication.get("uncertainties", [])]
    uncertainties += ["validation: " + str(value) for value in errors]
    if not fields:
        uncertainties.append("case has no recognizable output_contract fields")
    if not search_documented:
        uncertainties.append("未提供可复核的非空 search_trace.queries；检索覆盖不能由本结果推出")
    if unresolved:
        uncertainties.append("存在未解决分歧：%d 项" % len(unresolved))
    unknown = []
    result = {"case_id": get_case_id(case), "status": "partial", "output_contract": {},
              "main_results": {"final_appraisal": final_appraisal,
                               "agreement": comparison.get("agreement") or {},
                               "disagreements": comparison.get("disagreements") or [],
                               "adjudications": decisions_raw, "quality_gates": gates,
                               "candidates": candidates, "search_trace": search_trace,
                               "omissions": omissions, "coverage": coverage,
                               "overall_risk": overall,
                               "key_findings": [{"document_id": doc["document_id"], "item_id": item["item_id"],
                                                 "final_label": item["final_label"], "rationale": item["rationale"]}
                                                for doc in final_appraisal for item in doc["items"]
                                                if item["final_label"] not in {"low", "not_applicable"}]},
              "evidence": {"review_a": comparison.get("review_a_path"), "review_b": comparison.get("review_b_path"),
                           "comparison": os.path.abspath(args.comparison),
                           "adjudication": os.path.abspath(args.adjudication),
                           "records": final_evidence,
                           "report": os.path.join(output_dir, "review_report.md")},
              "uncertainties": list(dict.fromkeys(uncertainties)),
              "change_records": list(adjudication.get("change_records") or []) + [
                  {"step": "finalize_review", "action": "applied explicit decisions and quality gates",
                   "decision_count": len(decisions), "unresolved_count": len(unresolved)}]}
    for field in fields:
        value = value_for_field(field, result)
        result["output_contract"][field] = value
        if value is None:
            unknown.append(field)
        if field not in result:
            result[field] = value
    if unknown:
        result["uncertainties"].append("以下 output_contract 字段无法安全推断，保留 null: %s" % ", ".join(unknown))
    # A null field is allowed only with a visible limitation; it prevents a clean success.
    result["status"] = "success" if (not errors and not unknown and all(gates.values()) and final_appraisal) else "partial"
    write_json(os.path.join(output_dir, "result.json"), result)
    report(result, os.path.join(output_dir, "review_report.md"))
    print("result.json written: %s (status=%s, unresolved=%d, gates=%d/%d)" %
          (os.path.join(output_dir, "result.json"), result["status"], len(unresolved),
           sum(bool(value) for value in gates.values()), len(gates)))
    print("review_report written: %s" % os.path.join(output_dir, "review_report.md"))
    return 0


if __name__ == "__main__":
    sys.exit(main())
