#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Validate anchored appraisals, recompute risk, and emit the case contract."""
import argparse
import json
import os
import re
import sys
import unicodedata

CORE_DIMENSIONS = ("research_design", "evidence_sufficiency", "bias_risk", "reporting_completeness")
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


def case_id(case):
    if isinstance(case, dict):
        for key in ("case_id", "id", "caseId"):
            if case.get(key) is not None and str(case.get(key)).strip():
                return str(case[key])
        _, value = recursive_find(case, ("case_id", "caseId"))
        if value is not None and not isinstance(value, (dict, list)):
            return str(value)
    return "unknown_case"


def contract_fields(case):
    _, contract = recursive_find(case, CONTRACT_KEYS)
    if isinstance(contract, dict) and "fields" in contract:
        contract = contract["fields"]
    fields = []
    if isinstance(contract, dict):
        fields = [str(key) for key in contract]
    elif isinstance(contract, list):
        for item in contract:
            if isinstance(item, str):
                fields.append(item)
            elif isinstance(item, dict):
                name = item.get("name") or item.get("field") or item.get("key")
                if name:
                    fields.append(str(name))
                else:
                    fields.extend(str(key) for key in item)
    elif isinstance(contract, str):
        fields = [contract]
    return list(dict.fromkeys(fields))


def normalized(value):
    return re.sub(r"\s+", " ", unicodedata.normalize("NFKC", str(value or ""))).strip()


def field_key(value):
    return re.sub(r"[^a-z0-9]", "", str(value).casefold())


def aggregate(items):
    labels = [item.get("judgment") for item in items if item.get("judgment") != "not_applicable"]
    if not labels:
        return "insufficient_evidence"
    if "high" in labels:
        return "high"
    if "some_concerns" in labels:
        return "some_concerns"
    if any(label in {"insufficient_evidence", "not_reported"} for label in labels):
        return "insufficient_evidence"
    return "low" if all(label == "low" for label in labels) else "insufficient_evidence"


def evidence_for_item(item, doc, passage_map, passage_positions, errors, evidence_records, counter):
    item_id = str(item.get("item_id") or "unknown_item")
    doc_id = str(doc.get("document_id") or doc.get("source_id") or "unknown_document")
    raw_evidence = item.get("evidence")
    if raw_evidence is None:
        raw_evidence = item.get("evidence_refs") or []
    if isinstance(raw_evidence, dict):
        raw_evidence = [raw_evidence]
    if not isinstance(raw_evidence, list):
        raw_evidence = []
    valid_count = 0
    for raw in raw_evidence:
        if isinstance(raw, str):
            raw = {"passage_id": raw, "quote": ""}
        if not isinstance(raw, dict):
            errors.append("%s/%s has a non-object evidence entry" % (doc_id, item_id))
            continue
        ids = raw.get("passage_ids")
        if ids is None:
            ids = [raw.get("passage_id")] if raw.get("passage_id") else []
        if isinstance(ids, str):
            ids = [ids]
        ids = [str(value) for value in ids if value]
        quote = str(raw.get("quote") or "")
        records = [passage_map.get(value) for value in ids]
        if not ids or any(record is None for record in records):
            errors.append("%s/%s references an unknown passage: %s" % (doc_id, item_id, ids))
            continue
        source_ids = {record["source_id"] for record in records}
        if len(source_ids) != 1:
            errors.append("%s/%s combines passages from different sources" % (doc_id, item_id))
            continue
        expected_source = doc.get("source_id")
        if expected_source and expected_source not in source_ids:
            errors.append("%s/%s evidence source does not match document source" % (doc_id, item_id))
            continue
        positions = [passage_positions.get(value) for value in ids]
        if any(position is None for position in positions) or positions != list(range(positions[0], positions[0] + len(positions))):
            errors.append("%s/%s has non-contiguous or out-of-order passage_ids: %s" %
                          (doc_id, item_id, ids))
            continue
        joined = " ".join(record["text"] for record in records)
        # A multi-passage quote must follow the order supplied by the reviewer.
        if not quote or normalized(quote) not in normalized(joined):
            errors.append("%s/%s quote is not present in the cited passage(s): %s" %
                          (doc_id, item_id, ids))
            continue
        counter[0] += 1
        evidence_id = "ev%04d" % counter[0]
        locators = [{"passage_id": record["passage_id"], "source_id": record["source_id"],
                     "page": record["page"], "line": record["line"],
                     "section": record["section"]} for record in records]
        evidence_records.append({"evidence_id": evidence_id, "document_id": doc_id,
                                 "item_id": item_id, "passage_ids": ids, "quote": quote,
                                 "locators": locators, "valid": True})
        valid_count += 1
    return valid_count, len(raw_evidence)


def value_for_field(field, result):
    key = field_key(field)
    main = result["main_results"]
    if key in {"caseid", "id"}:
        return result["case_id"]
    if key in {"status", "runstatus"}:
        return result["status"]
    if key in {"overallqualitygrade", "overallgrade", "qualitygrade", "grade", "overallrisk", "riskgrade"}:
        return main["overall_risk"]
    if key in {"mainresults", "result", "results", "qualityassessment", "qualityassessments",
               "appraisal", "appraisals", "perpaper", "perdocument", "documentassessments"}:
        return main["appraisals"] if key not in {"mainresults", "result", "results"} else main
    if key in {"persourcetrust", "sourcequality", "sourceassessments"}:
        return main["appraisals"]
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
    if key in {"validation", "qualitycontrol", "qc"}:
        return main["validation"]
    if key in {"changerecords", "changes", "audittrail"}:
        return result["change_records"]
    return None


def merge_search_candidates(index, supplied, errors):
    ledger = index.get("search_ledger") or {}
    harvested = ledger.get("candidates") or []
    if not harvested:
        return supplied
    remaining = list(supplied)
    merged = []
    for base in harvested:
        match_index = None
        for number, candidate in enumerate(remaining):
            if not isinstance(candidate, dict):
                continue
            same_id = candidate.get("candidate_id") and candidate.get("candidate_id") == base.get("candidate_id")
            base_doi = str(base.get("doi") or "").casefold()
            same_doi = bool(base_doi and base_doi == str(candidate.get("doi") or "").casefold())
            same_title = bool(base.get("title") and base.get("year") and
                              normalized(candidate.get("title")) == normalized(base.get("title")) and
                              str(candidate.get("year") or "") == str(base.get("year") or ""))
            if same_id or same_doi or same_title:
                match_index = number
                break
        combined = dict(base)
        if match_index is not None:
            combined.update(remaining.pop(match_index))
        if combined.get("decision") in (None, "", "unscreened"):
            errors.append("search-ledger candidate %s was not screened" % base.get("candidate_id"))
        merged.append(combined)
    merged.extend(remaining)
    return merged


def markdown_cell(value):
    return str(value if value is not None else "").replace("|", "\\|").replace("\n", " ")


def make_report(result, path):
    main = result["main_results"]
    lines = ["# Evidence-anchored quality report", "",
             "本报告由实际输入和 appraisal.json 生成；等级是可复算的偏倚/报告风险汇总，",
             "不是研究结论正确性的证明。检索记录仅覆盖实际提供的离线材料。", "",
             "- case_id: `%s`" % result["case_id"],
             "- status: **%s**" % result["status"],
             "- overall_risk: **%s**" % main["overall_risk"], "",
             "## Search and screening", ""]
    trace = main.get("search_trace") or {}
    if isinstance(trace, dict):
        if trace.get("scope"):
            lines += ["- scope: %s" % trace["scope"], ""]
        lines += ["### Queries", ""]
        queries = trace.get("queries") or []
        if not queries:
            lines.append("- 未记录查询；检索覆盖无法复核。")
        for query in queries:
            if isinstance(query, dict):
                lines.append("- iteration %s: `%s`；source: %s；hits: %s；notes: %s" % (
                    query.get("iteration", "未标号"), query.get("query", ""),
                    query.get("source", query.get("file", "未记录")), query.get("hit_count", "未记录"),
                    query.get("notes", "")))
            else:
                lines.append("- %s" % query)
        for heading, key in (("Screening rules", "screening"),
                             ("Reference tracking", "reference_tracking"),
                             ("Search iterations", "iterations")):
            lines += ["", "### " + heading, ""]
            entries = trace.get(key) or []
            if not entries:
                lines.append("- 未记录。")
            for entry in entries:
                lines.append("- %s" % json.dumps(entry, ensure_ascii=False, sort_keys=True))
    else:
        lines.append("- search_trace 不是结构化对象，无法展开。")
    lines += ["", "### Candidate decisions", "",
              "| 候选 | 标题 | 年份 | 决定 | 相关性依据 | 来源 | 排除理由 |",
              "|---|---|---|---|---|---|---|"]
    for number, candidate in enumerate(main.get("candidates") or [], 1):
        if not isinstance(candidate, dict):
            continue
        lines.append("| %s | %s | %s | %s | %s | %s | %s |" % (
            markdown_cell(candidate.get("candidate_id") or "cand%03d" % number),
            markdown_cell(candidate.get("title")), markdown_cell(candidate.get("year")),
            markdown_cell(candidate.get("decision")), markdown_cell(candidate.get("relevance")),
            markdown_cell(candidate.get("source")), markdown_cell(candidate.get("exclusion_reason"))))
    lines += ["", "## Quality appraisal", "",
              "| 文档 | 检查点 | 维度 | 判断 | 证据位置 | 证据原文 | 理由 |",
              "|---|---|---|---|---|---|---|"]
    evidence_by_item = {}
    for evidence in result["evidence"]["records"]:
        evidence_by_item.setdefault((evidence["document_id"], evidence["item_id"]), []).append(evidence)
    for doc in main["appraisals"]:
        for item in doc["items"]:
            entries = evidence_by_item.get((doc["document_id"], item["item_id"]), [])
            locations = []
            quotes = []
            for evidence in entries:
                locations.extend("%s p.%s l.%s" % (x["passage_id"], x["page"], x["line"])
                                 for x in evidence["locators"])
                quotes.append(evidence["quote"])
            lines.append("| %s | %s | %s | %s | %s | %s | %s |" % (
                markdown_cell(doc["document_id"]), markdown_cell(item["checkpoint"]),
                markdown_cell(item["dimension"]), markdown_cell(item["judgment"]),
                markdown_cell("; ".join(locations) or item.get("absence_scope") or "无"),
                markdown_cell("<br>".join(quotes) or "无；见 absence_scope"),
                markdown_cell(item["rationale"])))
    lines += ["", "## Omissions", ""]
    omissions = main.get("omissions") or []
    if not omissions:
        lines.append("- 未记录遗漏；这不等于证明检索无遗漏。")
    for omission in omissions:
        if isinstance(omission, dict):
            lines.append("- %s: %s；影响：%s" % (omission.get("kind", "未分类"),
                                                 omission.get("detail", ""), omission.get("impact", "未说明")))
        else:
            lines.append("- %s" % omission)
    lines += ["", "## Coverage and validation", "",
              "```json", json.dumps({"coverage": main["coverage"], "validation": main["validation"]},
                                     ensure_ascii=False, indent=2), "```", "",
              "## Uncertainties", ""]
    lines.extend("- %s" % value for value in result["uncertainties"])
    with open(path, "w", encoding="utf-8") as handle:
        handle.write("\n".join(lines) + "\n")


def failed_result(case, fields, reason, output_dir):
    result = {"case_id": case_id(case), "status": "failed",
              "output_contract": {field: None for field in fields},
              "main_results": {"appraisals": [], "candidates": [], "search_trace": {},
                               "omissions": [], "coverage": {}, "overall_risk": "insufficient_evidence",
                               "validation": {"ok": False, "errors": [reason], "warnings": []}},
              "evidence": {"records": []}, "uncertainties": [reason],
              "change_records": [{"step": "finalize_appraisal", "action": "failed closed"}]}
    write_json(os.path.join(output_dir, "result.json"), result)
    return result


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--case", required=True)
    parser.add_argument("--index", required=True)
    parser.add_argument("--appraisal", required=True)
    parser.add_argument("--workdir", required=True)
    parser.add_argument("--output-dir", required=True)
    args = parser.parse_args(argv)
    output_dir = os.path.abspath(args.output_dir)
    os.makedirs(output_dir, exist_ok=True)
    case = load_json(args.case)
    index = load_json(args.index)
    appraisal = load_json(args.appraisal)
    fields = contract_fields(case) if case is not None else []
    if case is None:
        failed_result({}, fields, "case JSON missing or unreadable", output_dir)
        return 1
    if index is None:
        failed_result(case, fields, "evidence index missing or unreadable", output_dir)
        return 1
    if appraisal is None:
        failed_result(case, fields, "appraisal JSON missing or unreadable", output_dir)
        return 1

    errors = []
    warnings = []
    for indexed_doc in index.get("documents") or []:
        if isinstance(indexed_doc, dict) and indexed_doc.get("status") != "indexed":
            errors.append("source %s was not indexed: %s" %
                          (indexed_doc.get("relpath", "unknown"), indexed_doc.get("note", "unknown reason")))
    passages = index.get("passages") or []
    passage_map = {str(p.get("passage_id")): p for p in passages if isinstance(p, dict) and p.get("passage_id")}
    passage_positions = {str(p.get("passage_id")): number for number, p in enumerate(passages)
                         if isinstance(p, dict) and p.get("passage_id")}
    indexed_sources = {str(doc.get("source_id")): doc for doc in index.get("documents") or []
                       if isinstance(doc, dict) and doc.get("source_id") and doc.get("status") == "indexed"}
    appraised_sources = set()
    docs = appraisal.get("appraisals", appraisal.get("documents", []))
    if isinstance(docs, dict):
        docs = [docs]
    if not isinstance(docs, list):
        docs = []
        errors.append("appraisals/documents is not a list")
    if not docs:
        errors.append("no document appraisals supplied")
    evidence_records = []
    counter = [0]
    normalized_docs = []
    coverage = {}
    for doc in docs:
        if not isinstance(doc, dict):
            errors.append("non-object document appraisal ignored")
            continue
        doc = dict(doc)
        doc_id = str(doc.get("document_id") or doc.get("source_id") or "unknown_document")
        doc["document_id"] = doc_id
        source_id = str(doc.get("source_id") or "")
        if source_id:
            appraised_sources.add(source_id)
            if source_id not in indexed_sources:
                errors.append("%s references unindexed source %s" % (doc_id, source_id))
        else:
            errors.append("%s has no source_id linking it to the evidence index" % doc_id)
        items = doc.get("items") or doc.get("checkpoints") or []
        if isinstance(items, dict):
            items = [items]
        if not isinstance(items, list):
            items = []
            errors.append("%s items is not a list" % doc_id)
        normalized_items = []
        dimensions = set()
        for raw_item in items:
            if not isinstance(raw_item, dict):
                errors.append("%s contains a non-object item" % doc_id)
                continue
            item = dict(raw_item)
            item["item_id"] = str(item.get("item_id") or "%s.item%03d" % (doc_id, len(normalized_items) + 1))
            item["dimension"] = str(item.get("dimension") or "uncategorized")
            item["checkpoint"] = str(item.get("checkpoint") or item["item_id"])
            item["judgment"] = str(item.get("judgment") or item.get("label") or "insufficient_evidence")
            item["rationale"] = str(item.get("rationale") or "")
            if item["judgment"] not in LABELS:
                errors.append("%s/%s has unsupported label %s" % (doc_id, item["item_id"], item["judgment"]))
            if not item["rationale"]:
                errors.append("%s/%s has no rationale" % (doc_id, item["item_id"]))
            dimensions.add(item["dimension"])
            valid, total = evidence_for_item(item, doc, passage_map, passage_positions,
                                             errors, evidence_records, counter)
            item["evidence_count"] = valid
            if item["judgment"] not in {"not_applicable", "not_reported", "insufficient_evidence"} and valid == 0:
                errors.append("%s/%s has no valid supporting evidence" % (doc_id, item["item_id"]))
            if item["judgment"] in {"not_reported", "insufficient_evidence"} and not item.get("absence_scope"):
                errors.append("%s/%s lacks an explicit absence_scope" % (doc_id, item["item_id"]))
            if item["judgment"] == "not_applicable" and not item["rationale"]:
                errors.append("%s/%s not_applicable lacks rationale" % (doc_id, item["item_id"]))
            if total > valid:
                warnings.append("%s/%s has %d invalid evidence entries" % (doc_id, item["item_id"], total - valid))
            normalized_items.append(item)
        doc["items"] = normalized_items
        doc["overall_risk"] = aggregate(normalized_items)
        missing = [dimension for dimension in CORE_DIMENSIONS if dimension not in dimensions]
        coverage[doc_id] = {"item_count": len(normalized_items),
                            "missing_core_dimensions": missing,
                            "valid_evidence_count": sum(item["evidence_count"] for item in normalized_items),
                            "overall_risk": doc["overall_risk"]}
        if missing:
            errors.append("%s misses core dimensions: %s" % (doc_id, ", ".join(missing)))
        normalized_docs.append(doc)
    for source_id in sorted(indexed_sources):
        if source_id not in appraised_sources:
            coverage[source_id] = {"item_count": 0,
                                   "missing_core_dimensions": list(CORE_DIMENSIONS),
                                   "valid_evidence_count": 0, "overall_risk": "insufficient_evidence"}
            errors.append("indexed source %s was not appraised" % source_id)
    overall = aggregate([{"judgment": doc["overall_risk"]} for doc in normalized_docs])
    if not normalized_docs:
        overall = "insufficient_evidence"
    candidates = appraisal.get("candidates") or appraisal.get("candidate_papers") or []
    if isinstance(candidates, dict):
        candidates = [candidates]
    if not isinstance(candidates, list):
        errors.append("candidates is not a list")
        candidates = []
    candidates = merge_search_candidates(index, candidates, errors)
    normalized_candidates = []
    for number, candidate in enumerate(candidates, 1):
        if not isinstance(candidate, dict):
            errors.append("candidate %d is not an object" % number)
            continue
        candidate = dict(candidate)
        candidate["candidate_id"] = str(candidate.get("candidate_id") or "cand%03d" % number)
        candidate_id = candidate["candidate_id"]
        for required in ("title", "source", "relevance"):
            if candidate.get(required) in (None, "", []):
                errors.append("candidate %s lacks %s" % (candidate_id, required))
        decision = str(candidate.get("decision") or "unscreened")
        candidate["decision"] = decision
        if decision not in {"included", "excluded", "uncertain"}:
            errors.append("candidate %s has unsupported or unscreened decision %s" % (candidate_id, decision))
        if decision == "excluded" and not candidate.get("exclusion_reason"):
            errors.append("excluded candidate %s lacks exclusion_reason" % candidate_id)
        normalized_candidates.append(candidate)
    candidates = normalized_candidates
    search_trace = appraisal.get("search_trace") or appraisal.get("search_log") or {}
    omissions = appraisal.get("omissions") or []
    if not search_trace:
        errors.append("no search_trace supplied; retrieval coverage cannot be reviewed")
    elif not isinstance(search_trace, dict):
        errors.append("search_trace is not an object")
    uncertainties = []
    for value in appraisal.get("uncertainties") or []:
        uncertainties.append(str(value))
    uncertainties.extend(str(value) for value in index.get("uncertainties", []))
    uncertainties.extend("validation: " + value for value in errors)
    uncertainties.extend("warning: " + value for value in warnings)
    if not fields:
        uncertainties.append("case has no recognizable output_contract fields")
    status = "success" if not errors and normalized_docs else "partial"
    key_findings = [{"document_id": doc["document_id"], "item_id": item["item_id"],
                     "judgment": item["judgment"], "rationale": item["rationale"]}
                    for doc in normalized_docs for item in doc["items"]
                    if item["judgment"] not in {"low", "not_applicable"}]
    result = {
        "case_id": case_id(case), "status": status, "output_contract": {},
        "main_results": {"appraisals": normalized_docs, "candidates": candidates,
                         "search_trace": search_trace, "omissions": omissions,
                         "coverage": coverage, "overall_risk": overall,
                         "key_findings": key_findings,
                         "validation": {"ok": not errors, "errors": errors, "warnings": warnings,
                                        "checked_quotes": len(evidence_records)}},
        "evidence": {"index": os.path.abspath(args.index),
                     "appraisal": os.path.abspath(args.appraisal), "records": evidence_records,
                     "search_ledger": index.get("search_ledger") or {},
                      "report": os.path.join(output_dir, "quality_report.md")},
        "uncertainties": list(dict.fromkeys(uncertainties)),
        "change_records": list(appraisal.get("change_records") or []) + [
            {"step": "finalize_appraisal", "action": "checked quotes and recomputed overall risk",
             "document_count": len(normalized_docs), "evidence_count": len(evidence_records)}],
    }
    unknown = []
    for field in fields:
        value = value_for_field(field, result)
        result["output_contract"][field] = value
        if value is None:
            unknown.append(field)
        if field not in result:
            result[field] = value
    if unknown:
        result["uncertainties"].append("以下 output_contract 字段无法由本技能安全推断，保留 null: %s" % ", ".join(unknown))
    write_json(os.path.join(output_dir, "result.json"), result)
    make_report(result, os.path.join(output_dir, "quality_report.md"))
    print("result.json written: %s (status=%s, errors=%d, evidence=%d)" %
          (os.path.join(output_dir, "result.json"), status, len(errors), len(evidence_records)))
    print("quality_report written: %s" % os.path.join(output_dir, "quality_report.md"))
    return 0


if __name__ == "__main__":
    sys.exit(main())
