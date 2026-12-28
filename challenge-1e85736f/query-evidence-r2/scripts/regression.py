#!/usr/bin/env python3
"""Failure-first regressions for query-evidence-r2.

Run against the copied baseline before the fixes: six checks intentionally fail.
All records below are synthetic and no network request is made.
"""
import importlib.util
import json
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.dont_write_bytecode = True
SPEC = importlib.util.spec_from_file_location("audit_search", ROOT / "scripts" / "audit_search.py")
AUDIT = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(AUDIT)


def invoke(case, run_payload, previous=None):
    temp = tempfile.TemporaryDirectory(prefix="query-evidence-regression-")
    base = Path(temp.name)
    case_path = base / "case.json"
    run_path = base / "runs.json"
    case_path.write_text(json.dumps(case), encoding="utf-8")
    run_path.write_text(json.dumps(run_payload), encoding="utf-8")
    args = type("Args", (), {"case": str(case_path), "runs": None, "previous": None,
                             "output": str(base / "out"), "work": str(base / "work"),
                             "relative_paths": True})()
    result = AUDIT.execute(args)
    return temp, result


def base_case(facets):
    return {"case_id": "synthetic-regression", "research_question": "synthetic",
            "scope": {"facets": facets, "expected_sources": ["Crossref"]},
            "search_runs": ["runs.json"], "output_contract": {"required": ["case_id", "status", "sources"]}}


def main():
    failures = []
    def check(name, condition, detail):
        if condition:
            print("PASS", name)
        else:
            failures.append(name)
            print("FAIL", name, detail)

    # 1. A term must match a lexical boundary, not an unrelated substring.
    case = base_case([{"id": "A", "terms": ["art"], "required": True},
                      {"id": "B", "terms": ["stability"], "required": True}])
    payload = {"runs": [{"run_id": "r1", "source": "Crossref", "status": "success",
                         "candidates": [{"DOI": "10.1000/A", "title": "Synthetic record",
                                         "abstract": "cart stability only"}]}]}
    temp, result = invoke(case, payload)
    check("lexical_boundary", result["counts"].get("include", 0) == 0 and result["counts"].get("exclude", 0) == 1, result["counts"])
    temp.cleanup()

    # 2. Identical titles with conflicting explicit DOIs are distinct works.
    case = base_case([])
    payload = {"runs": [{"run_id": "r1", "source": "Crossref", "status": "success", "candidates": [
        {"DOI": "10.1000/A", "title": "Same synthetic title", "abstract": "alpha beta"},
        {"DOI": "10.1000/B", "title": "Same synthetic title", "abstract": "alpha beta"}]}]}
    temp, result = invoke(case, payload)
    check("distinct_doi_not_merged", result["counts"]["unique_review_units"] == 2 and result["counts"]["exact_duplicate_candidates"] == 0, result["counts"])
    temp.cleanup()

    # 3. Crossref nested response evidence must point to message.items.
    case = base_case([])
    payload = {"runs": [{"run_id": "r1", "source": "Crossref", "status": "success",
                         "response": {"message": {"items": [{"DOI": "10.1000/A", "title": "Nested"}]}}}]}
    temp, result = invoke(case, payload)
    check("crossref_locator", result["candidates"][0]["locator"].endswith("/response/message/items/0"), result["candidates"][0]["locator"])
    temp.cleanup()

    # 4. A root array uses /0, not a fabricated /runs/0 wrapper.
    case = base_case([])
    payload = [{"run_id": "r1", "source": "Crossref", "status": "success", "candidates": []}]
    temp, result = invoke(case, payload)
    check("array_root_pointer", result["coverage"][0]["response_locator"].endswith("#/0"), result["coverage"][0]["response_locator"])
    temp.cleanup()

    # 5. A supplied assessment with no rationale is not reviewable evidence.
    case = base_case([{"id": "A", "terms": ["alpha"], "required": True}])
    payload = {"runs": [{"run_id": "r1", "source": "Crossref", "status": "success",
                         "candidates": [{"DOI": "10.1000/A", "title": "Alpha", "abstract": "alpha",
                                         "screening": {"decision": "include", "rationale": ""}}]}]}
    temp, result = invoke(case, payload)
    check("nonempty_rationale", bool(result["screening_log"][0]["rationale"].strip()), result["screening_log"][0])
    temp.cleanup()

    # 6. Same title in a DOI-bearing previous record is not the same work.
    case = base_case([])
    case["previous_snapshot"] = "previous.json"
    payload = {"runs": [{"run_id": "r1", "source": "Crossref", "status": "success",
                         "candidates": [{"DOI": "10.1000/B", "title": "Same synthetic title"}]}]}
    temp = tempfile.TemporaryDirectory(prefix="query-evidence-previous-")
    base = Path(temp.name)
    (base / "previous.json").write_text(json.dumps([{"DOI": "10.1000/A", "title": "Same synthetic title"}]), encoding="utf-8")
    case_path = base / "case.json"
    case_path.write_text(json.dumps(case), encoding="utf-8")
    (base / "runs.json").write_text(json.dumps(payload), encoding="utf-8")
    args = type("Args", (), {"case": str(case_path), "runs": None, "previous": None,
                             "output": str(base / "out"), "work": str(base / "work"),
                             "relative_paths": True})()
    result = AUDIT.execute(args)
    check("doi_conflict_blocks_title_membership", result["candidates"][0]["baseline_membership"] == "not_in_previous", result["candidates"][0]["baseline_membership"])
    temp.cleanup()

    if failures:
        print("EXPECTED_BASELINE_FAILURES=" + ",".join(failures))
        return 1
    print("PASS: all six failure-first regressions")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
