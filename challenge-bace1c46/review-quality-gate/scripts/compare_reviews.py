#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Align two independent review records and expose disagreement, not consensus by default."""
import argparse
import json
import os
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
        answer = []
        for item in contract:
            if isinstance(item, str):
                answer.append(item)
            elif isinstance(item, dict):
                name = item.get("name") or item.get("field") or item.get("key")
                answer.extend([str(name)] if name else [str(key) for key in item])
        return list(dict.fromkeys(answer))
    return [contract] if isinstance(contract, str) else []


def ref_key(ref):
    if isinstance(ref, dict):
        return json.dumps(ref, ensure_ascii=False, sort_keys=True)
    return str(ref)


def normalize_review(data, fallback_id):
    """Return reviewer metadata, row map, document metadata and structural errors."""
    errors = []
    if not isinstance(data, dict):
        return {"reviewer_id": fallback_id, "reviewer_type": "unknown", "independence": "unknown"}, {}, {}, ["review is not an object"]
    reviewer = {
        "reviewer_id": str(data.get("reviewer_id") or fallback_id),
        "reviewer_type": str(data.get("reviewer_type") or "unspecified"),
        "independence": str(data.get("independence") or "not documented"),
    }
    docs = data.get("reviews", data.get("appraisals"))
    if docs is None:
        docs = [{"document_id": data.get("document_id", "doc01"),
                 "source": data.get("source"), "items": data.get("items", [])}]
    if isinstance(docs, dict):
        docs = [docs]
    if not isinstance(docs, list):
        return reviewer, {}, {}, ["reviews/appraisals is not a list"]
    rows = {}
    doc_meta = {}
    for doc_index, doc in enumerate(docs):
        if not isinstance(doc, dict):
            errors.append("non-object review document ignored")
            continue
        doc_id = str(doc.get("document_id") or doc.get("source_id") or "doc%02d" % (doc_index + 1))
        doc_meta[doc_id] = {"document_id": doc_id, "source": doc.get("source"),
                            "identified_design": doc.get("identified_design")}
        items = doc.get("items", doc.get("checkpoints", []))
        if isinstance(items, dict):
            items = [items]
        if not isinstance(items, list):
            errors.append("%s items is not a list" % doc_id)
            continue
        for item_index, item in enumerate(items):
            if not isinstance(item, dict):
                errors.append("%s contains non-object item" % doc_id)
                continue
            item_id = str(item.get("item_id") or "%s.item%03d" % (doc_id, item_index + 1))
            key = doc_id + "\0" + item_id
            if key in rows:
                errors.append("duplicate item key: %s/%s" % (doc_id, item_id))
                continue
            refs = item.get("evidence_refs", item.get("evidence", []))
            if isinstance(refs, dict):
                refs = [refs]
            if not isinstance(refs, list):
                refs = []
            label = str(item.get("label", item.get("judgment", "insufficient_evidence")))
            if label not in LABELS:
                errors.append("%s/%s unsupported label %s" % (doc_id, item_id, label))
            rows[key] = {"document_id": doc_id, "item_id": item_id,
                         "dimension": str(item.get("dimension") or "uncategorized"),
                         "checkpoint": str(item.get("checkpoint") or item_id),
                         "label": label, "rationale": str(item.get("rationale") or ""),
                         "evidence_refs": refs, "absence_scope": item.get("absence_scope")}
    return reviewer, rows, doc_meta, errors


def agreement_metrics(rows_a, rows_b):
    paired = [key for key in rows_a.keys() & rows_b.keys()
              if rows_a[key].get("label") and rows_b[key].get("label")]
    labels = sorted({rows_a[key]["label"] for key in paired} | {rows_b[key]["label"] for key in paired})
    agree = sum(rows_a[key]["label"] == rows_b[key]["label"] for key in paired)
    observed = agree / len(paired) if paired else None
    expected = None
    kappa = None
    if paired:
        expected = 0.0
        for label in labels:
            pa = sum(rows_a[key]["label"] == label for key in paired) / len(paired)
            pb = sum(rows_b[key]["label"] == label for key in paired) / len(paired)
            expected += pa * pb
        if expected < 1.0:
            kappa = (observed - expected) / (1.0 - expected)
    distribution = {label: {"a": sum(rows_a[key]["label"] == label for key in paired),
                             "b": sum(rows_b[key]["label"] == label for key in paired)}
                    for label in labels}
    return {"paired_items": len(paired), "agreeing_items": agree,
            "observed_agreement": observed, "expected_agreement": expected,
            "cohen_kappa": kappa, "label_distribution": distribution,
            "interpretation": "agreement measures repeatability, not correctness; null kappa is not zero agreement"}


def make_markdown(comparison, path):
    lines = ["# Review comparison", "",
             "一致性只反映两次评价的可重复性，不证明内容正确。", "",
             "- case_id: `%s`" % comparison["case_id"],
             "- paired items: %s" % comparison["agreement"]["paired_items"],
             "- observed agreement: %s" % comparison["agreement"]["observed_agreement"],
             "- Cohen kappa: %s" % comparison["agreement"]["cohen_kappa"], "",
             "| 文档 | 检查点 | 状态 | A | B | 证据重叠 |",
             "|---|---|---|---|---|---|"]
    for row in comparison["rows"]:
        lines.append("| %s | %s | %s | %s | %s | %s |" % (
            row["document_id"], row["item_id"], row["status"], row["a_label"] or "-",
            row["b_label"] or "-", row["evidence_overlap"]))
    lines += ["", "## Structural issues", ""]
    lines.extend("- %s" % issue for issue in comparison["errors"])
    with open(path, "w", encoding="utf-8") as handle:
        handle.write("\n".join(lines) + "\n")


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--case", required=True)
    parser.add_argument("--review-a", required=True)
    parser.add_argument("--review-b", required=True)
    parser.add_argument("--workdir", required=True)
    parser.add_argument("--output-dir", required=True)
    args = parser.parse_args(argv)
    workdir = os.path.abspath(args.workdir)
    output_dir = os.path.abspath(args.output_dir)
    os.makedirs(workdir, exist_ok=True)
    os.makedirs(output_dir, exist_ok=True)
    case = load_json(args.case)
    review_a = load_json(args.review_a)
    review_b = load_json(args.review_b)
    fields = get_fields(case) if case is not None else []
    if case is None or review_a is None or review_b is None:
        reason = "case or one/both review JSON files are missing or unreadable"
        result = {"case_id": get_case_id(case), "status": "failed",
                  "output_contract": {field: None for field in fields},
                  "main_results": {"final_appraisal": [], "agreement": {}, "disagreements": [],
                                   "adjudications": [], "quality_gates": {}, "candidates": [],
                                   "search_trace": {}, "omissions": [], "coverage": {},
                                   "overall_risk": "insufficient_evidence"},
                  "evidence": {"records": []}, "uncertainties": [reason],
                  "change_records": [{"step": "compare_reviews", "action": "failed closed"}]}
        write_json(os.path.join(output_dir, "result.json"), result)
        sys.stderr.write("ERROR: %s\n" % reason)
        return 1
    reviewer_a, rows_a, docs_a, errors_a = normalize_review(review_a, "reviewer-a")
    reviewer_b, rows_b, docs_b, errors_b = normalize_review(review_b, "reviewer-b")
    errors = errors_a + errors_b
    rows = []
    for key in sorted(rows_a.keys() | rows_b.keys()):
        a = rows_a.get(key)
        b = rows_b.get(key)
        if a and b:
            status = "agree" if a["label"] == b["label"] else "disagree"
        elif a:
            status = "missing_b"
        else:
            status = "missing_a"
        refs_a = {ref_key(ref) for ref in (a or b)["evidence_refs"]} if a else set()
        refs_b = {ref_key(ref) for ref in (b or a)["evidence_refs"]} if b else set()
        overlap = len(refs_a & refs_b) if a and b else 0
        base = a or b
        rows.append({"document_id": base["document_id"], "item_id": base["item_id"],
                     "dimension": base["dimension"], "checkpoint": base["checkpoint"],
                     "status": status, "a_label": a["label"] if a else None,
                     "b_label": b["label"] if b else None, "a": a, "b": b,
                     "evidence_overlap": overlap})
    metrics = agreement_metrics(rows_a, rows_b)
    disagreements = [row for row in rows if row["status"] != "agree"]
    all_docs = dict(docs_a)
    for key, value in docs_b.items():
        all_docs.setdefault(key, value)
    coverage = {}
    for doc_id in sorted(all_docs):
        dimensions_a = {row["dimension"] for row in rows_a.values() if row["document_id"] == doc_id}
        dimensions_b = {row["dimension"] for row in rows_b.values() if row["document_id"] == doc_id}
        missing_a = [x for x in CORE if x not in dimensions_a]
        missing_b = [x for x in CORE if x not in dimensions_b]
        coverage[doc_id] = {"missing_core_dimensions": sorted(set(missing_a + missing_b)),
                            "missing_core_dimensions_a": missing_a,
                            "missing_core_dimensions_b": missing_b,
                            "compared_items": sum(row["document_id"] == doc_id for row in rows)}
    if reviewer_a["reviewer_id"] == reviewer_b["reviewer_id"]:
        errors.append("reviewer IDs are identical; independence gate cannot pass")
    if not rows:
        errors.append("no comparable review items")
    comparison = {"schema_version": "review-quality-gate-comparison/v1",
                  "case_id": get_case_id(case), "reviewer_a": reviewer_a, "reviewer_b": reviewer_b,
                  "review_a_path": os.path.abspath(args.review_a),
                  "review_b_path": os.path.abspath(args.review_b),
                  "documents": all_docs, "rows": rows, "agreement": metrics,
                  "disagreements": disagreements, "coverage": coverage, "errors": errors,
                  "review_a_uncertainties": review_a.get("uncertainties", []),
                  "review_b_uncertainties": review_b.get("uncertainties", [])}
    comparison_path = os.path.join(workdir, "comparison.json")
    write_json(comparison_path, comparison)
    make_markdown(comparison, os.path.join(workdir, "comparison.md"))
    skeleton = {"case_id": get_case_id(case), "status": "in_progress" if rows else "partial",
                "output_contract": {field: None for field in fields},
                "main_results": {"final_appraisal": [], "agreement": metrics,
                                 "disagreements": disagreements, "adjudications": [],
                                 "quality_gates": {}, "candidates": [], "search_trace": {},
                                 "omissions": [], "coverage": coverage,
                                 "overall_risk": "insufficient_evidence"},
                "evidence": {"comparison": comparison_path, "records": rows},
                "uncertainties": errors + ["裁决尚未执行"],
                "change_records": [{"step": "compare_reviews", "action": "aligned independent labels",
                                    "row_count": len(rows), "disagreement_count": len(disagreements)}]}
    write_json(os.path.join(output_dir, "result.json"), skeleton)
    print("comparison written: %s (%d rows, %d disagreements)" % (comparison_path, len(rows), len(disagreements)))
    print("skeleton result written: %s" % os.path.join(output_dir, "result.json"))
    return 0


if __name__ == "__main__":
    sys.exit(main())
