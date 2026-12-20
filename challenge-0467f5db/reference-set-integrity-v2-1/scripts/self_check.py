#!/usr/bin/env python3
"""Extended v2 self-check with synthetic local cases; standard library, no network.

All temporary files stay below --root (default: bundled examples/.self_check_tmp)
and are removed on success or failure. Exit 0 means every assertion passed.
"""

import argparse
import csv
import hashlib
import json
from pathlib import Path
import shutil
import subprocess
import sys

NOTICE = "合成示例，非正式案例结果"


def write_json(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def load_json(path):
    return json.loads(path.read_text(encoding="utf-8"))


def ref(raw_id, doi=None, title=None, year=2024, **extra):
    item = {"reference_id": raw_id, "title": title or ("Synthetic " + raw_id), 
            "authors": ["A Synthetic"], "year": year}
    if doi:
        item["doi"] = doi
    item.update(extra)
    return item


def hit(doi=None, title=None, year=2024, **extra):
    item = {"title": title or "Synthetic Work", "authors": ["A Synthetic"], "year": year}
    if doi:
        item["doi"] = doi
    item.update(extra)
    return item


def query(query_id="q", phase="baseline", text="synthetic", hits=None, **extra):
    item = {"query_id": query_id, "phase": phase, "query": text, "source": "synthetic-local",
            "hits": hits if hits is not None else []}
    item.update(extra)
    return item


def run_case(script, root, name, case, expected_exit, materials=None, pdf=False):
    case_root = root / name
    input_dir = case_root / "input"
    write_json(input_dir / "case.json", case)
    for filename, data in (materials or {}).items():
        write_json(input_dir / filename, data)
    if pdf:
        (input_dir / "unread.pdf").write_bytes(b"%PDF-1.4\n% synthetic unread test\n%%EOF\n")
    command = [sys.executable, str(script), "--input", str(input_dir),
               "--work", str(case_root / "work"), "--output", str(case_root / "output")]
    completed = subprocess.run(command, text=True, capture_output=True, timeout=30, check=False)
    assert completed.returncode == expected_exit, (
        "%s exit=%s expected=%s stdout=%s stderr=%s" %
        (name, completed.returncode, expected_exit, completed.stdout, completed.stderr))
    output = case_root / "output"
    with (output / "hit_matrix.csv").open(encoding="utf-8-sig", newline="") as handle:
        matrix = list(csv.DictReader(handle))
    return {"result": load_json(output / "result.json"),
            "manifest": load_json(output / "denominator_manifest.json"),
            "identity": load_json(output / "identity_decisions.json"),
            "repair": load_json(output / "repair_register.json"),
            "ledger": load_json(output / "reference_ledger.json"), "matrix": matrix,
            "report": (output / "coverage_report.md").read_text(encoding="utf-8")}


def one_reference_case(case_id, reference, queries, **extra):
    case = {"case_id": case_id, "notice": NOTICE, "reference_set": [reference], "queries": queries}
    case.update(extra)
    return case


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--script", default=str(Path(__file__).with_name("freeze_reference_set.py")))
    parser.add_argument("--root", default=str(Path(__file__).resolve().parents[1] / "examples" / ".self_check_tmp"))
    args = parser.parse_args()
    script = Path(args.script).resolve()
    root = Path(args.root).resolve()
    assert script.is_file(), "missing freeze_reference_set.py: %s" % script
    assert root.name == ".self_check_tmp", "refusing to clean a root not named .self_check_tmp: %s" % root
    if root.exists():
        shutil.rmtree(root)
    root.mkdir(parents=True)
    checks = []
    try:
        conflict = {
            "case_id": "SELF-SAME-DOI-TITLE-CONFLICT", "notice": NOTICE,
            "reference_set": [
                {"reference_id": "a", "doi": "10.99999/self.conflict", "title": "Synthetic Original Title", "authors": ["A Self"], "year": 2024},
                {"reference_id": "b", "doi": "DOI:10.99999/SELF.CONFLICT", "title": "Synthetic Conflicting Title", "authors": ["B Self"], "year": 2024}
            ],
            "queries": [query("q", text="10.99999/self.conflict", hits=[hit("10.99999/self.conflict", "Synthetic Original Title")])]
        }
        data = run_case(script, root, "same_doi_title_conflict", conflict, 2)
        counts = data["manifest"]["counts"]
        assert (counts["raw_records"], counts["unique_works"], counts["eligible_unique_works"], counts["unresolved"]) == (2, 1, 1, 1)
        assert data["manifest"]["denominator_upper_bound"] == 2
        assert data["manifest"]["coverage_lower_bound"] == 0.0
        assert data["result"]["coverage"]["after"]["strict"]["numerator"] == 0
        assert len(data["repair"]["residual"]) == 1
        assert len(data["ledger"]) == 1 and len(data["ledger"][0]["provenance"]) == 2
        assert len(data["ledger"][0]["title_variants"]) == 2
        assert any(d["type"] == "identity_conflict" and d.get("action") == "retained_in_one_unresolved_identity_cluster" for d in data["identity"]["decisions"])
        assert all(row["verified_hit"] == "false" and row["match_strength"] == "candidate" for row in data["matrix"] if row["hit_count"] != "0")
        checks.append("shared DOI + title conflict: one unresolved cluster, raw=2/unique=1/eligible=1, variants+provenance retained, strict=0")

        title_conflict = {
            "case_id": "SELF-SAME-TITLE-DOI-CONFLICT", "notice": NOTICE,
            "reference_set": [
                {"doi": "10.99999/self.one", "title": "Synthetic Shared Title", "authors": ["A Self"], "year": 2024, "version": "preprint"},
                {"doi": "10.99999/self.two", "title": "Synthetic Shared Title", "authors": ["A Self"], "year": 2024, "version": "vor"}
            ],
            "queries": [query("q", text="Synthetic Shared Title")]
        }
        data = run_case(script, root, "same_title_doi_conflict", title_conflict, 2)
        assert data["manifest"]["counts"]["unique_works"] == 2
        assert data["manifest"]["counts"]["unresolved"] == 2
        assert any(d["type"] == "identity_conflict" and d.get("action") == "kept_separate_and_marked_unresolved" for d in data["identity"]["decisions"])
        checks.append("same title + different DOI/version: two unresolved works; no preprint/VOR merge")

        compatible = one_reference_case("SELF-COMPATIBLE-DUPLICATE", ref("a", "10.99999/self.compatible", "Synthetic Compatible"),
                                        [query("q", text="10.99999/self.compatible", hits=[hit("10.99999/self.compatible", "Synthetic Compatible")])])
        compatible["reference_graph"] = [ref("a-copy", "DOI:10.99999/SELF.COMPATIBLE", "Synthetic Compatible")]
        data = run_case(script, root, "compatible_duplicate", compatible, 0)
        assert data["manifest"]["counts"]["raw_records"] == 2 and data["manifest"]["counts"]["unique_works"] == 1
        assert data["manifest"]["denominator_upper_bound"] == 1 and data["repair"]["delta_verified_hits"] == 0
        checks.append("compatible shared-ID duplicate: merged and strict; upper denominator not inflated")

        empty = {"case_id": "SELF-EMPTY-REFERENCE-SET", "notice": NOTICE, "reference_set": [],
                 "queries": [query("q-empty", text="no denominator")]}
        data = run_case(script, root, "empty_reference_set", empty, 2)
        assert data["result"]["status"] == "partial" and data["manifest"]["counts"]["raw_records"] == 0
        assert data["manifest"]["counts"]["eligible_unique_works"] == 0
        assert data["result"]["coverage"]["after"]["strict"]["coverage"] is None
        checks.append("empty reference set: partial, zero denominator, null coverage")

        malformed = one_reference_case("SELF-MALFORMED-NUMERIC-ID", {"reference_id": "bad", "pmid": "PMID:abc123"},
                                       [query("q", text="PMID:123", hits=[{"pmid": "123"}])])
        data = run_case(script, root, "malformed_numeric_id", malformed, 2)
        assert data["manifest"]["counts"]["unresolved"] == 1
        assert data["result"]["coverage"]["after"]["strict"]["numerator"] == 0
        assert all(row["verified_hit"] == "false" for row in data["matrix"])
        checks.append("malformed PMID: letters are never stripped to manufacture a strict numeric-ID hit")

        contract_fields = ["case_id", "status", "run_status", "coverage_after", "miss_list", "omissions",
                           "known_reference_set", "search_history", "search_results", "candidate_papers",
                           "screening_results", "supplemental_search", "status_notes", "limitations",
                           "summary", "conclusion", "evidence_records", "mystery_field"]
        contract = one_reference_case("SELF-CONTRACT-FIELDS", ref("ok", "10.99999/self.ok", "Synthetic Contract Work", 2023),
                                      [query("q-ok", text="doi:10.99999/self.ok", hits=[hit("10.99999/SELF.OK", "Synthetic Contract Work", 2023)])],
                                      output_contract={"required_fields": contract_fields})
        data = run_case(script, root, "contract_all_fields", contract, 2)
        result = data["result"]
        assert set(contract_fields) <= set(result)
        assert result["mystery_field"] is None and result["coverage_after"] == 1.0
        assert result["miss_list"] == [] and result["omissions"] == []
        assert result["status"] == result["run_status"] == "partial"
        assert result["unknown_output_contract_fields"] == ["mystery_field"]
        assert result["output_contract"] == contract["output_contract"]
        report = {row["field"]: row for row in result["contract_mapping_report"]}
        assert set(contract_fields) == set(report)
        assert all(report[name]["recognized"] for name in contract_fields if name != "mystery_field")
        assert not report["mystery_field"]["recognized"] and report["mystery_field"]["value_type"] == "null"
        assert report["screening_results"]["value_source"] == "canonical:screening_results"
        checks.append("expanded output_contract aliases + raw contract + per-field mapping report; unknown=null/partial")

        repeat_ref = ref("repeat", "10.99999/self.repeat", "Synthetic Repeat")
        repeat_case = one_reference_case("SELF-SAME-QUERY-ID-ACROSS-PHASE", repeat_ref, [
            query("same-q", "baseline", "10.99999/self.repeat", [hit("10.99999/self.repeat", "Synthetic Repeat")]),
            query("same-q", "supplemental", "10.99999/self.repeat", [hit("10.99999/self.repeat", "Synthetic Repeat")])
        ])
        data = run_case(script, root, "same_query_id_across_phase", repeat_case, 0)
        assert len(data["result"]["queries"]) == 2
        assert len({q["run_uid"] for q in data["result"]["queries"]}) == 2
        assert {q["query_id"] for q in data["result"]["queries"]} == {"same-q"}
        assert data["repair"]["delta_verified_hits"] == 0
        assert data["repair"]["per_run"][0]["delta"] == 0
        assert data["repair"]["per_run"][0]["repeat_reference_ids"] == ["REF-0001"]
        assert all(row["run_uid"] for row in data["matrix"])
        checks.append("same query_id across phases: distinct run_uid; repeat confirmation delta=0")

        join_ref = ref("join", "10.99999/self.join", "Synthetic Join")
        join_definition = {"query_id": "join-q", "phase": "baseline", "iteration": 0,
                           "query": "10.99999/self.join", "source": "synthetic-local"}
        join_case = one_reference_case("SELF-JOIN-DEFINITION-RESPONSE", join_ref, [join_definition])
        join_response = {"query_runs": [{"query_id": "join-q", "phase": "baseline", "iteration": 0,
                                          "source": "synthetic-local", "response_status": 200,
                                          "hits": [hit("10.99999/self.join", "Synthetic Join")]}]}
        data = run_case(script, root, "join_definition_response", join_case, 0,
                        materials={"response.json": join_response})
        assert len(data["result"]["queries"]) == 1
        joined = data["result"]["queries"][0]
        assert joined["has_response"] is True and joined["returned_hit_count"] == 1
        assert joined["response_status"] == 200 and joined["response_observation"] == "hits_returned"
        assert joined["query_text"] == "10.99999/self.join"
        checks.append("query definition + separate response: one run_uid; response status and hits replace placeholders")

        multi_case = one_reference_case("SELF-MULTI-SUPP-SAME-REFERENCE", ref("multi", "10.99999/self.multi", "Synthetic Multi"), [
            query("base", "baseline", "no match"),
            query("probe-0", "supplemental", "10.99999/self.multi", [hit("10.99999/self.multi", "Synthetic Multi")], iteration=1, source="local"),
            query("probe-0", "supplemental", "10.99999/self.multi", [hit("10.99999/self.multi", "Synthetic Multi")], iteration=2, source="local")
        ])
        data = run_case(script, root, "multi_supplemental_same_reference", multi_case, 0)
        assert data["repair"]["before"]["verified_reference_ids"] == []
        assert data["repair"]["after"]["verified_reference_ids"] == ["REF-0001"]
        assert data["repair"]["new_strict_reference_ids"] == ["REF-0001"]
        assert data["repair"]["delta_verified_hits"] == 1 and len(data["repair"]["repairs"]) == 1
        assert [row["delta"] for row in data["repair"]["per_run"]] == [1, 0]
        assert data["repair"]["per_run"][1]["repeat_reference_ids"] == ["REF-0001"]
        assert data["repair"]["repairs"][0]["run_uid"] == data["repair"]["per_run"][0]["run_uid"]
        assert data["repair"]["repairs"][0]["run_uid"] != data["repair"]["per_run"][1]["run_uid"]
        checks.append("multiple supplemental runs hit same reference: after-before is unique new strict ID set; delta=1 then 0; primary evidence cites the allocated first delta run")

        missing = one_reference_case("SELF-MISS-NO-REPAIR", ref("miss", "10.99999/self.miss", "Synthetic Miss"),
                                     [query("base", text="no match")])
        data = run_case(script, root, "miss_without_repair", missing, 2)
        assert data["repair"]["residual"][0]["repair_outcome"] == "untargeted"
        assert data["repair"]["residual"][0]["closure_state"] == "open"
        assert data["result"]["status"] == "partial"
        checks.append("baseline miss without directed supplemental run: partial/open")

        two_refs = [ref("a", "10.99999/self.a", "Synthetic A"), ref("b", "10.99999/self.b", "Synthetic B")]
        one_repair = {"case_id": "SELF-TWO-MISSES-ONE-REPAIR", "notice": NOTICE, "reference_set": two_refs,
                      "queries": [query("base", text="no match"),
                                  query("repair-a", "supplemental", "10.99999/self.a", [], target_reference_ids=["a"], response_status=200)]}
        data = run_case(script, root, "two_misses_one_repair", one_repair, 2)
        outcomes = {r["reference_id"]: r["repair_outcome"] for r in data["repair"]["residual"]}
        assert sorted(outcomes.values()) == ["targeted_empty", "untargeted"]
        checks.append("two misses but only one directed supplemental run: partial")

        all_repaired = {"case_id": "SELF-ALL-MISSES-DIRECTED-EMPTY", "notice": NOTICE, "reference_set": two_refs,
                        "queries": [query("base", text="no match"),
                                    query("repair-a", "supplemental", "doi:10.99999/self.a", [], response_status=200),
                                    query("repair-b", "supplemental", "Synthetic B", [], response_status=200)]}
        data = run_case(script, root, "all_misses_directed_empty", all_repaired, 0)
        assert len(data["repair"]["residual"]) == 2
        assert all(r["repair_outcome"] == "targeted_empty" and r["closure_state"] == "closed_empty" for r in data["repair"]["residual"])
        assert all(row["delta"] == 0 for row in data["repair"]["per_run"])
        assert "逐残余原因与证据入口" in data["report"]
        checks.append("all misses have directed empty responses (DOI or exact full title): complete with traceable delta=0")

        no_miss = one_reference_case("SELF-NO-MISS-NO-SUPPLEMENT", ref("done", "10.99999/self.done", "Synthetic Done"),
                                     [query("base", text="10.99999/self.done", hits=[hit("10.99999/self.done", "Synthetic Done")])])
        data = run_case(script, root, "no_miss_no_supplement", no_miss, 0)
        assert data["repair"]["residual"] == [] and data["repair"]["per_run"] == []
        assert data["result"]["status"] == "complete"
        assert "Reference-set integrity v2.1" in data["report"]
        checks.append("no baseline miss: complete without supplemental search; report version matches generator")

        candidate_case = one_reference_case("SELF-DIRECTED-CANDIDATE-ONLY", ref("cand", "10.99999/self.cand", "Synthetic Candidate Works"), [
            query("base", text="no match"),
            query("repair-cand", "supplemental", "10.99999/self.cand",
                  [hit("10.99999/self.lookalike", "Synthetic Candidate Work")], response_status=200)
        ])
        data = run_case(script, root, "directed_candidate_only", candidate_case, 0)
        residual = data["repair"]["residual"][0]
        assert residual["repair_outcome"] == "targeted_candidate_only" and residual["closure_state"] == "closed_candidate_only"
        assert residual["repair_run_uids"] and data["repair"]["per_run"][0]["delta"] == 0
        checks.append("directed candidate-only response: residual remains unverified but closure evidence is complete")

        isolated_ref = ref("once", "10.99999/self.once", "Synthetic Once")
        isolation = {"case_id": "SELF-ANCESTOR-ISOLATION", "notice": NOTICE, "reference_set": [isolated_ref],
                     "queries": [{"query_id": "q", "phase": "baseline", "query": "Synthetic Once",
                                  "response": {"included_references": [isolated_ref], "eligible_references": [isolated_ref], "hits": []}}]}
        data = run_case(script, root, "ancestor_isolation", isolation, 2)
        assert data["manifest"]["counts"]["raw_records"] == 1
        assert data["manifest"]["counts"]["unique_works"] == 1
        assert len(data["ledger"][0]["provenance"]) == 1
        checks.append("query/response included_references + eligible_references: no implicit denominator duplication")

        original_hash = hashlib.sha256(b"synthetic original private material").hexdigest()
        def original(page):
            return {"source_file": "private-original.pdf", "sha256": original_hash,
                    "page": page, "excerpt": "Synthetic original excerpt on page %d" % page}
        sidecar = {"canonical_sidecar": True, "records": [
            dict(ref("sidecar-ok", "10.99999/self.sidecar", "Synthetic Sidecar"), record_role="known_reference",
                 known_relevant=True, original_provenance=original(3)),
            dict(ref("sidecar-no-role", "10.99999/self.norole", "Synthetic No Role"), known_relevant=True,
                 original_provenance=original(4)),
            dict(ref("sidecar-no-locator", "10.99999/self.nolocator", "Synthetic No Locator"), record_role="known_reference",
                 known_relevant=True, original_provenance={"source_file": "private-original.pdf", "sha256": original_hash, "excerpt": "no locator"})
        ], "queries": [dict(query("sidecar-q", text="10.99999/self.sidecar",
                                   hits=[hit("10.99999/self.sidecar", "Synthetic Sidecar")]),
                            record_role="query", source_provenance=original(5))]}
        sidecar_case = {"case_id": "SELF-SIDECAR-PROVENANCE", "notice": NOTICE}
        data = run_case(script, root, "sidecar_provenance", sidecar_case, 2, materials={"canonical_sidecar.json": sidecar})
        assert data["manifest"]["counts"]["raw_records"] == 1 and data["manifest"]["counts"]["unique_works"] == 1
        assert data["ledger"][0]["original_provenance"][0]["page"] == 3
        assert data["ledger"][0]["provenance"][0]["original_provenance"]["sha256"] == original_hash
        assert data["result"]["coverage"]["after"]["strict"]["numerator"] == 1
        assert any("sidecar 参考" in item for item in data["result"]["uncertainty"])
        checks.append("canonical sidecar: explicit roles + source hash + page/excerpt preserved; missing role/locator excluded")

        time_case = one_reference_case("SELF-TIME-WINDOW", ref("time", "10.99999/self.time", "Synthetic Time", 2019),
                                       [query("q", text="Synthetic Time", time_window="2020-2021", response_status=200)])
        data = run_case(script, root, "time_window_attribution", time_case, 2)
        attribution = data["repair"]["residual"][0]["per_query_attribution"][0]
        assert attribution["cause"] == "time_window_excluded" and attribution["evidence_mode"] == "inferred_from_observed_fields"
        assert attribution["observed_facts"]["reference_year"] == "2019"
        checks.append("residual attribution: explicit year outside explicit window => inferred time_window_excluded")

        field_case = one_reference_case("SELF-IDENTIFIER-FIELD", ref("field", "10.99999/self.field", "Synthetic Field"),
                                        [query("q", text="doi:\"10.99999/self.field\"", searched_fields=["title"], response_status=200)])
        data = run_case(script, root, "identifier_field_attribution", field_case, 2)
        attribution = data["repair"]["residual"][0]["per_query_attribution"][0]
        assert attribution["cause"] == "identifier_field_excluded" and attribution["evidence_mode"] == "inferred_from_observed_fields"
        assert attribution["observed_facts"]["identifier_field_exclusion"]["target_identifier"] == "doi"
        checks.append("residual attribution: exact target DOI + explicit title-only fields => inferred identifier_field_excluded")

        error_case = one_reference_case("SELF-SOURCE-ERROR", ref("error", "10.99999/self.error", "Synthetic Error"),
                                        [query("q", text="10.99999/self.error", response_status="timeout", error="synthetic timeout")])
        data = run_case(script, root, "source_error_attribution", error_case, 2)
        q = data["result"]["queries"][0]
        attribution = data["repair"]["residual"][0]["per_query_attribution"][0]
        assert q["empty_result"] is False and q["response_observation"] == "error_or_timeout"
        assert attribution["cause"] == "source_error" and attribution["evidence_mode"] == "observed"
        checks.append("actual timeout/error: observed source_error, never mislabeled as an empty result")

        query_conflict = one_reference_case("SELF-QUERY-REFERENCE-CONFLICT", ref("qc", "10.99999/self.qc", "Synthetic QC"),
                                            [query("q", text="Synthetic QC", hits=[hit("10.99999/self.other", "Synthetic QC")])])
        data = run_case(script, root, "query_reference_conflict", query_conflict, 2)
        assert data["result"]["coverage"]["after"]["strict"]["numerator"] == 0
        assert any(d["type"] == "query_reference_identity_conflict" for d in data["identity"]["decisions"])
        assert any(a["cause"] == "identity_conflict" and a["evidence_mode"] == "observed"
                   for a in data["repair"]["residual"][0]["per_query_attribution"])
        checks.append("query/reference same-title DOI conflict: candidate only + observed identity_conflict decision")

        data = run_case(script, root, "pdf_without_extraction", no_miss, 2, pdf=True)
        assert any("PDF" in item for item in data["result"]["uncertainty"])
        assert data["result"]["coverage"]["after"]["strict"]["numerator"] == 1
        checks.append("PDF without actual extraction sidecar: partial even when tabular coverage is otherwise complete")

        crossref_conflict = one_reference_case(
            "SELF-CROSSREF-ARRAY-TITLE-CONFLICT",
            ref("crossref-conflict", "10.99999/self.crossref.conflict", ["Known Crossref Title"]),
            [query("q-crossref-conflict", text="10.99999/self.crossref.conflict",
                   hits=[hit("10.99999/self.crossref.conflict", ["Conflicting Crossref Title"])])])
        data = run_case(script, root, "crossref_array_title_conflict", crossref_conflict, 2)
        assert data["ledger"][0]["title"] == "Known Crossref Title"
        assert data["result"]["coverage"]["after"]["strict"]["numerator"] == 0
        assert data["repair"]["residual"][0]["repair_outcome"] == "untargeted"
        assert any(d["type"] == "query_reference_identity_conflict" for d in data["identity"]["decisions"])

        crossref_equal = one_reference_case(
            "SELF-CROSSREF-ARRAY-TITLE-EQUAL",
            ref("crossref-equal", "10.99999/self.crossref.equal", ["Equal Crossref Title"]),
            [query("q-crossref-equal", text="10.99999/self.crossref.equal",
                   hits=[hit("10.99999/self.crossref.equal", ["Equal Crossref Title"])])])
        equal_data = run_case(script, root, "crossref_array_title_equal", crossref_equal, 0)
        assert equal_data["ledger"][0]["title"] == "Equal Crossref Title"
        assert equal_data["result"]["coverage"]["after"]["strict"]["numerator"] == 1
        checks.append("Crossref array-valued titles: first scalar title retained; equal title strict, conflicting title candidate-only/partial")

        pending_ref = ref("pending", "10.99999/self.pending", "Synthetic Pending")
        pending_repair = query("repair-pending", "supplemental", "doi:10.99999/self.pending", [],
                               target_reference_ids=["pending"], status="pending")
        pending_repair.pop("hits")
        pending_case = one_reference_case("SELF-PENDING-NOT-RESPONSE", pending_ref, [
            query("base-pending", text="no match", response_status=200), pending_repair])
        data = run_case(script, root, "pending_not_response", pending_case, 2)
        pending_query = next(q for q in data["result"]["queries"] if q["query_id"] == "repair-pending")
        assert pending_query["has_response"] is False
        assert pending_query["response_observation"] == "definition_only"
        assert data["repair"]["residual"][0]["repair_outcome"] == "targeted_no_response"
        assert data["repair"]["residual"][0]["closure_state"] == "open"
        checks.append("pending supplemental definition without a response body: no fabricated empty response; targeted_no_response/open")

        http_404_case = one_reference_case("SELF-HTTP-404-NOT-EMPTY", pending_ref, [
            query("base-404", text="no match", response_status=200),
            query("repair-404", "supplemental", "doi:10.99999/self.pending", [],
                  target_reference_ids=["pending"], response_status=404)])
        data = run_case(script, root, "http_404_not_empty", http_404_case, 2)
        failed_query = next(q for q in data["result"]["queries"] if q["query_id"] == "repair-404")
        assert failed_query["response_observation"] == "error_or_timeout"
        assert failed_query["empty_result"] is False
        assert data["repair"]["residual"][0]["repair_outcome"] == "targeted_source_error"
        assert data["repair"]["residual"][0]["closure_state"] == "open"
        checks.append("HTTP 404 supplemental response: source error/open, never a successful empty closure")

        nested_case = {
            "case_id": "SELF-NESTED-RETAINED-GRAPH", "notice": NOTICE,
            "reference_graph": [ref("parent", "10.99999/self.parent", "Synthetic Parent",
                                    references=[ref("child", "10.99999/self.child", "Synthetic Child")])],
            "queries": [query("base-graph", text="no match", response_status=200)],
        }
        data = run_case(script, root, "nested_retained_graph", nested_case, 2)
        assert data["manifest"]["counts"]["raw_records"] == 2
        assert data["manifest"]["counts"]["eligible_unique_works"] == 2
        assert len(data["repair"]["residual"]) == 2
        assert {r["title"] for r in data["ledger"]} == {"Synthetic Parent", "Synthetic Child"}
        assert any(p["locator"].endswith(".references[0]") for r in data["ledger"] for p in r["provenance"])
        checks.append("nested retained reference graph: child references enter frozen denominator with exact JSON provenance")

        typed_contract = one_reference_case(
            "SELF-TYPED-STRICT-COVERAGE", ref("typed", "10.99999/self.typed", "Synthetic Typed"),
            [query("q-typed", text="10.99999/self.typed", hits=[hit("10.99999/self.typed", "Synthetic Typed")])],
            output_contract={"type": "object", "required": ["case_id", "status", "strict_coverage"],
                             "properties": {"case_id": {"type": "string"}, "status": {"type": "string"},
                                            "strict_coverage": {"type": "number"}}})
        data = run_case(script, root, "typed_strict_coverage", typed_contract, 0)
        assert data["result"]["strict_coverage"] == 1.0
        typed_mapping = {row["field"]: row for row in data["result"]["contract_mapping_report"]}
        assert typed_mapping["strict_coverage"]["value_type"] == "number"
        assert typed_mapping["strict_coverage"]["value_source"] == "canonical:coverage.after.strict.coverage"
        checks.append("typed output contract: strict_coverage is final numeric strict coverage, not the full coverage object")

        bundle = script.resolve().parents[1]
        assert not list(bundle.rglob("*.jsonl")), "bundle must not contain .jsonl resources"
        checks.append("bundle resource guard: no .jsonl files (JSONL remains runtime-input only)")
        submission = bundle / "SUBMISSION.md"
        assert submission.is_file(), "submission root must contain SUBMISSION.md"
        submission_text = submission.read_text(encoding="utf-8")
        assert all(heading in submission_text for heading in ("## 好任务", "## 好作品", "## 好效果"))
        checks.append("submission contract: root SUBMISSION.md contains required task, method, and evidence sections")

        print(json.dumps({"status": "ok", "check_count": len(checks), "checks": checks, "notice": NOTICE}, ensure_ascii=False, indent=2))
        return 0
    finally:
        if root.exists():
            shutil.rmtree(root)


if __name__ == "__main__":
    sys.exit(main())
