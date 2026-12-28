#!/usr/bin/env python3
"""Self-contained regression for the search-quality auditor (synthetic fixtures).

Covers real response shapes (Crossref message.items, EuropePMC resultList.result),
identity extraction, window-boundary semantics, snapshot hand-off, supplied
assessments without rationale (no extra acceptance gate), failed/missing runs,
and byte-identical reruns. All fixtures are synthetic; no network requests.
"""
import json
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "scripts" / "audit_search.py"
CHECKS = 0


def check(name, condition, detail=""):
    global CHECKS
    CHECKS += 1
    assert condition, f"{name}: {detail}"
    print("PASS", name)


def invoke(case, out, work):
    return subprocess.run(["python3", str(SCRIPT), "--case", str(case), "--output", str(out),
                           "--work", str(work), "--relative-paths"], text=True, capture_output=True)


def base_case():
    return {
        "case_id": "regression-fixture",
        "research_question": "Synthetic regression question about perovskite moisture stability.",
        "window": {"start": "2026-12-08T00:00:00Z", "end": "2026-12-16T00:00:00Z"},
        "scope": {
            "facets": [{"id": "MATERIAL", "terms": ["perovskite"], "required": True},
                       {"id": "STABILITY", "terms": ["moisture stability", "humidity"], "required": True}],
            "expected_sources": ["Crossref"],
            "query_families": ["core"],
        },
        "search_runs": ["runs.json"],
        "output_contract": {"required": ["case_id", "candidates", "status", "uncertainty"]},
    }


def write_case(temp, case, runs, name="case"):
    case_path = temp / f"{name}.json"
    runs_path = temp / "runs.json"
    runs_path.write_text(json.dumps(runs), encoding="utf-8")
    case_path.write_text(json.dumps(case), encoding="utf-8")
    return case_path


def main():
    with tempfile.TemporaryDirectory(prefix="audit-regression-") as temporary:
        temp = Path(temporary)

        # 1. Crossref real response shape with full identity metadata.
        (temp / "prev.json").write_text(json.dumps({"items": []}), encoding="utf-8")
        crossref_item = {
            "DOI": "10.1000/REG.CROSSREF",
            "title": ["Perovskite moisture stability under humidity cycling"],
            "abstract": "Synthetic perovskite humidity stability measurement.",
            "author": [{"given": "Ada", "family": "Lovelace"}, {"name": "Consortium Author"}],
            "container-title": ["Synthetic Materials Letters"],
            "type": "journal-article",
            "issued": {"date-parts": [[2026, 12, 9]]},
            "created": {"date-time": "2026-12-10T00:00:00Z"},
            "deposited": {"date-time": "2026-12-11T00:00:00Z"},
            "indexed": {"date-time": "2026-12-12T00:00:00Z"},
            "publisher": "Synthetic Press",
            "URL": "https://doi.org/10.1000/REG.CROSSREF",
        }
        runs = {"runs": [{"run_id": "cr-1", "source": "Crossref", "query_family": "core",
                          "query": "perovskite humidity", "status": "success",
                          "response": {"message": {"items": [crossref_item]}}}]}
        case1 = base_case()
        case1["previous_snapshot"] = "prev.json"
        case_path = write_case(temp, case1, runs, "crossref")
        completed = invoke(case_path, temp / "o1", temp / "w1")
        check("crossref_shape.run", completed.returncode == 0, completed.stderr)
        result = json.loads((temp / "o1" / "result.json").read_text(encoding="utf-8"))
        identity = result["candidates"][0]["identity"]
        check("crossref_shape.identity", identity["doi"] == "10.1000/reg.crossref"
              and identity["doi_url"] == "https://doi.org/10.1000/reg.crossref"
              and identity["authors"] == ["Ada Lovelace", "Consortium Author"]
              and identity["venue"] == "Synthetic Materials Letters"
              and identity["publication_date"] == "2026-12-09"
              and identity["indexed_date"] == "2026-12-12T00:00:00Z"
              and identity["indexed_date_basis"] == "indexed", json.dumps(identity, ensure_ascii=False))
        check("crossref_shape.decision", result["included"] and result["status"] == "complete",
              "single fully matched candidate with loaded empty snapshot and full coverage must stay complete")
        check("crossref_shape.window", result["incremental_results"][0]["window_relation"] == "within_window",
              result["incremental_results"][0])

        # 2. EuropePMC real response shape with authorString/pubYear/pmid.
        europepmc_item = {
            "doi": "10.1000/REG.EPMC",
            "title": "Humidity response of perovskite films",
            "abstract": "Synthetic humidity study of perovskite stability.",
            "authorString": "Lovelace A, Hopper G,",
            "journalTitle": "Synthetic Stability Journal",
            "pubYear": "2026",
            "firstPublicationDate": "2026-12-13",
            "pmid": "99999999",
            "pmcid": "PMC9999999",
            "id": "99999999",
            "source": "MED",
        }
        runs = {"runs": [{"run_id": "epmc-1", "source": "EuropePMC", "query_family": "core",
                          "query": "perovskite humidity", "status": "success",
                          "response": {"resultList": {"result": [europepmc_item]}}}]}
        case_path = write_case(temp, base_case(), runs, "europepmc")
        completed = invoke(case_path, temp / "o2", temp / "w2")
        check("europepmc_shape.run", completed.returncode == 0, completed.stderr)
        result = json.loads((temp / "o2" / "result.json").read_text(encoding="utf-8"))
        identity = result["candidates"][0]["identity"]
        check("europepmc_shape.identity", identity["authors"] == ["Lovelace A", "Hopper G"]
              and identity["venue"] == "Synthetic Stability Journal"
              and identity["publication_date"] == "2026-12-13"
              and identity["publication_date_basis"] == "firstPublicationDate"
              and identity["source_ids"].get("pmid") == "99999999"
              and identity["source_ids"].get("pmcid") == "PMC9999999", json.dumps(identity, ensure_ascii=False))

        # 3. Window-boundary semantics: end-exclusive, partial dates as intervals.
        boundary_items = [
            {"DOI": "10.1000/REG.ATEND", "title": "Perovskite humidity at window end",
             "abstract": "perovskite moisture stability", "indexed_at": "2026-12-16T00:00:00Z"},
            {"DOI": "10.1000/REG.BEFORE", "title": "Perovskite humidity before window",
             "abstract": "perovskite moisture stability", "indexed_at": "2026-12-07T23:59:59Z"},
            {"DOI": "10.1000/REG.YEARONLY", "title": "Perovskite humidity year-only date",
             "abstract": "perovskite moisture stability", "issued": {"date-parts": [[2026]]}},
        ]
        runs = {"runs": [{"run_id": "cr-2", "source": "Crossref", "query_family": "core",
                          "query": "perovskite humidity", "status": "success", "candidates": boundary_items}]}
        case_path = write_case(temp, base_case(), runs, "boundary")
        completed = invoke(case_path, temp / "o3", temp / "w3")
        check("boundary.run", completed.returncode == 0, completed.stderr)
        result = json.loads((temp / "o3" / "result.json").read_text(encoding="utf-8"))
        relations = {row["doi"]: row["window_relation"] for row in result["candidates"]}
        check("boundary.semantics", relations == {"10.1000/reg.atend": "after_window",
                                                  "10.1000/reg.before": "before_window",
                                                  "10.1000/reg.yearonly": "boundary_ambiguous"}, relations)

        # 4. Supplied assessment without rationale stays accepted (no new gate).
        supplied_item = {"DOI": "10.1000/REG.SUPPLIED", "title": "Unrelated topic",
                         "screening": {"decision": "exclude"}}
        runs = {"runs": [{"run_id": "cr-3", "source": "Crossref", "query_family": "core",
                          "query": "q", "status": "success", "candidates": [supplied_item]}]}
        case_path = write_case(temp, base_case(), runs, "supplied")
        completed = invoke(case_path, temp / "o4", temp / "w4")
        check("supplied.run", completed.returncode == 0, completed.stderr)
        result = json.loads((temp / "o4" / "result.json").read_text(encoding="utf-8"))
        check("supplied.no_new_gate", result["excluded"] and result["excluded"][0]["screening"]["origin"] == "supplied_assessment",
              "supplied decision without rationale must remain accepted as in the baseline")

        # 5. Snapshot hand-off round-trip.
        case5 = base_case()
        snapshot_path = temp / "o1" / "snapshot.json"
        case5["previous_snapshot"] = str(snapshot_path)
        case_path = write_case(temp, case5, runs, "roundtrip")
        # reuse the crossref runs for the round-trip
        runs_crossref = {"runs": [{"run_id": "cr-1", "source": "Crossref", "query_family": "core",
                                   "query": "perovskite humidity", "status": "success",
                                   "response": {"message": {"items": [crossref_item]}}}]}
        case_path = write_case(temp, case5, runs_crossref, "roundtrip")
        completed = invoke(case_path, temp / "o5", temp / "w5")
        check("roundtrip.run", completed.returncode == 0, completed.stderr)
        result = json.loads((temp / "o5" / "result.json").read_text(encoding="utf-8"))
        check("roundtrip.seen", all(item["baseline_membership"] == "seen_in_previous" for item in result["incremental_results"])
              and result["counts"]["new_relative_to_snapshot"] == 0, result["counts"])

        # 6. Missing snapshot: honest baseline_unknown, not a fabricated novelty claim.
        case6 = base_case()
        case6["previous_snapshot"] = "absent-snapshot.json"
        case_path = write_case(temp, case6, runs_crossref, "nosnapshot")
        completed = invoke(case_path, temp / "o6", temp / "w6")
        check("missing_snapshot.run", completed.returncode == 0, completed.stderr)
        result = json.loads((temp / "o6" / "result.json").read_text(encoding="utf-8"))
        check("missing_snapshot.honest", result["status"] == "partial"
              and all(item["novelty"] == "baseline_unknown" for item in result["incremental_results"])
              and any("Previous snapshot" in item for item in result["omissions"]), result["omissions"])

        # 7. Failed run preserved; coverage gap registered.
        runs_failed = {"runs": [{"run_id": "epmc-x", "source": "EuropePMC", "query_family": "core",
                                 "query": "q", "status": "rate_limited", "error": "synthetic 429", "candidates": []}]}
        case_path = write_case(temp, base_case(), runs_failed, "failed")
        completed = invoke(case_path, temp / "o7", temp / "w7")
        check("failed_run.run", completed.returncode == 0, completed.stderr)
        result = json.loads((temp / "o7" / "result.json").read_text(encoding="utf-8"))
        check("failed_run.honest", result["status"] == "partial" and result["coverage"][0]["status"] == "rate_limited"
              and result["coverage"][0]["error"] == "synthetic 429", result["coverage"])

        # 8. Determinism across all artifacts on the bundled example.
        for attempt in ("r1", "r2"):
            completed = invoke(ROOT / "examples" / "case.json", temp / attempt, temp / f"w{attempt}")
            check(f"determinism.{attempt}", completed.returncode == 0, completed.stderr)
        for artifact in ("result.json", "replay.json", "screening.csv", "coverage.md", "tracking_report.md", "snapshot.json"):
            check(f"determinism.{artifact}", (temp / "r1" / artifact).read_bytes() == (temp / "r2" / artifact).read_bytes(),
                  "repeated run not byte-identical")

        # 9. Empty runs stay refused with an honest scaffold (existing behavior).
        case9 = base_case()
        case9["search_runs"] = []
        case_path = write_case(temp, case9, {"runs": []}, "empty")
        completed = invoke(case_path, temp / "o9", temp / "w9")
        check("empty_runs.refused", completed.returncode != 0, "empty runs must not become a successful empty search")
        scaffold = json.loads((temp / "o9" / "result.json").read_text(encoding="utf-8"))
        check("empty_runs.scaffold", scaffold["status"] == "partial"
              and all(field in scaffold for field in case9["output_contract"]["required"]), scaffold["status"])

    print(f"\nregression: {CHECKS}/{CHECKS} checks passed (synthetic fixtures only)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
