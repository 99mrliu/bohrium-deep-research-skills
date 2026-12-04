#!/usr/bin/env python3
"""v3 correctness self-check with real subprocesses; standard library, no network.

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


def run_case(script, root, name, case, expected_exit, materials=None, pdf=False, raw_files=None, overrides=None):
    case_root = root / name
    input_dir = case_root / "input"
    write_json(input_dir / "case.json", case)
    for filename, data in (materials or {}).items():
        write_json(input_dir / filename, data)
    if pdf:
        (input_dir / "unread.pdf").write_bytes(b"%PDF-1.4\n% synthetic unread test\n%%EOF\n")
    for filename, content in (raw_files or {}).items():
        target = input_dir / filename
        target.parent.mkdir(parents=True, exist_ok=True)
        if isinstance(content, bytes):
            target.write_bytes(content)
        else:
            target.write_text(content, encoding="utf-8")
    if overrides is not None:
        write_json(case_root / "work" / "review_overrides.json", overrides)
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
            "candidate_screening": load_json(output / "candidate_screening.json"),
            "review_register": load_json(output / "review_register.json"),
            "repair_plan": load_json(output / "repair_plan.json"),
            "source_manifest": load_json(case_root / "work" / "source_manifest.json"),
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
        assert report["screening_results"]["value_source"] == "canonical:candidate_screening"
        assert result["screening_results"] == result["candidate_screening"] == result["candidates"]
        assert result["screening_results"] != data["matrix"]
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
            query("same-supp", "supplemental", "10.99999/self.multi", [hit("10.99999/self.multi", "Synthetic Multi")], iteration=1),
            query("same-supp", "supplemental", "10.99999/self.multi", [hit("10.99999/self.multi", "Synthetic Multi")], iteration=2)
        ])
        data = run_case(script, root, "multi_supplemental_same_reference", multi_case, 0)
        assert data["repair"]["before"]["verified_reference_ids"] == []
        assert data["repair"]["after"]["verified_reference_ids"] == ["REF-0001"]
        assert data["repair"]["new_strict_reference_ids"] == ["REF-0001"]
        assert data["repair"]["delta_verified_hits"] == 1 and len(data["repair"]["repairs"]) == 1
        assert [row["delta"] for row in data["repair"]["per_run"]] == [1, 0]
        assert data["repair"]["per_run"][1]["repeat_reference_ids"] == ["REF-0001"]
        assert data["repair"]["repairs"][0]["run_uid"] == data["repair"]["per_run"][0]["run_uid"]
        assert [item["run_uid"] for item in data["repair"]["repairs"][0]["confirming_hits"]] == [data["repair"]["per_run"][1]["run_uid"]]
        assert data["result"]["validation_report"]["passed"] is True
        checks.append("multiple supplemental runs hit same reference: after-before is unique new strict ID set; delta=1 then 0; primary belongs to delta run")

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
        validation = data["result"]["validation_report"]
        assert validation["passed"] is True and {check["name"] for check in validation["checks"]} == {
            "matrix_foreign_keys", "after_before_new_ids", "repair_delta_owner",
            "residual_closure_consistency", "query_returned_empty_hits"}
        checks.append("no baseline miss: complete without supplemental search; unified validation report passes all five invariant groups")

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

        original_bytes = b"synthetic original private material"
        original_hash = hashlib.sha256(original_bytes).hexdigest()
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
        data = run_case(script, root, "sidecar_provenance", sidecar_case, 2, materials={"canonical_sidecar.json": sidecar},
                        raw_files={"private-original.pdf": original_bytes})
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

        nested_container = one_reference_case("SELF-EXPLICIT-CONTAINER-QUERY-DESCENDANTS", isolated_ref, [
            query("q", text="10.99999/self.once", hits=[hit("10.99999/self.once", "Synthetic Once")])])
        nested_container["reference_graph"] = {
            "search_history": [{"response": {"candidates": [ref("nested-history", "10.99999/nested.history")]}}],
            "queries": [{"screening": {"known_references": [ref("nested-query", "10.99999/nested.query")]}}],
            "response": {"hits": [ref("nested-response", "10.99999/nested.response")]},
            "hits": [ref("nested-hit", "10.99999/nested.hit")],
            "candidates": [ref("nested-candidate", "10.99999/nested.candidate")],
            "screening": {"eligible_references": [ref("nested-screening", "10.99999/nested.screening")]}
        }
        data = run_case(script, root, "explicit_container_query_descendants", nested_container, 0)
        assert data["manifest"]["counts"]["raw_records"] == 1
        assert len(data["ledger"][0]["provenance"]) == 1
        checks.append("explicit reference_graph collector propagates blocked through history/queries/response/hits/candidates/screening")

        null_response = one_reference_case("SELF-NULL-RESPONSE-PLACEHOLDERS", ref("null", "10.99999/self.null", "Synthetic Null"), [
            {"query_id": "null-q", "phase": "baseline", "iteration": 0, "query": "10.99999/self.null",
             "source": "s", "error": None, "response_status": None}])
        data = run_case(script, root, "null_response_placeholders", null_response, 2)
        q = data["result"]["queries"][0]
        assert q["has_response"] is False and q["empty_result"] is False
        assert q["response_observation"] == "definition_only" and q["response_status"] == "definition_only"
        checks.append("error:null + response_status:null without hits/final status remains definition-only and partial")

        http_errors = {"case_id": "SELF-HTTP-ERROR-STATUSES", "notice": NOTICE,
                       "reference_set": [ref("http", "10.99999/self.http", "Synthetic HTTP")], "queries": []}
        for index, status in enumerate([400, 401, 403, 404, 429, 500, 503], 1):
            http_errors["queries"].append(query("http-%s" % status, "supplemental", "10.99999/self.http", [],
                                                iteration=index, target_reference_ids=["http"], response_status=status))
        data = run_case(script, root, "http_error_statuses", http_errors, 2)
        assert all(q["has_response"] and q["response_observation"] == "error_or_timeout" and not q["empty_result"]
                   for q in data["result"]["queries"])
        assert data["repair"]["residual"][0]["repair_outcome"] == "targeted_source_error"
        checks.append("HTTP 400/401/403/404/429/5xx are actual error responses, never empty success")

        nonmatching = one_reference_case("SELF-DIRECTED-NONMATCHING", ref("nonmatch", "10.99999/self.nonmatch", "Synthetic Nonmatch"), [
            query("directed-other", "supplemental", "10.99999/self.nonmatch",
                  [hit("10.99999/self.unrelated", "Completely Unrelated", 2020)], iteration=1,
                  target_reference_ids=["nonmatch"], response_status=200)])
        data = run_case(script, root, "directed_nonmatching", nonmatching, 0)
        q = data["result"]["queries"][0]
        residual = data["repair"]["residual"][0]
        assert q["returned_hit_count"] == 1 and q["empty_result"] is False
        assert residual["repair_outcome"] == "targeted_nonmatching_response" and residual["closure_state"] == "closed_nonmatching"
        checks.append("directed unrelated hit is nonmatching + closed_nonmatching, not targeted_empty")

        pending = one_reference_case("SELF-PENDING-NOT-RESPONSE", ref("pending", "10.99999/self.pending", "Synthetic Pending"), [
            query("pending-q", "supplemental", "10.99999/self.pending", [], iteration=1,
                  target_reference_ids=["pending"], response_status="pending")])
        data = run_case(script, root, "pending_not_response", pending, 2)
        q = data["result"]["queries"][0]
        assert q["has_response"] is False and q["response_observation"] == "pending" and q["empty_result"] is False
        assert data["repair"]["residual"][0]["repair_outcome"] == "targeted_no_response"
        checks.append("pending directed query is no-response/open and partial")

        pdf_bytes = b"%PDF-1.4\n% synthetic unread test\n%%EOF\n"
        ordinary_pdf_ref = ref("ordinary-pdf", "10.99999/self.ordinarypdf", "Synthetic Ordinary PDF")
        ordinary_pdf_ref["original_provenance"] = {"source_file": "unread.pdf", "sha256": hashlib.sha256(pdf_bytes).hexdigest(),
                                                   "page": 1, "excerpt": "ordinary provenance is not a canonical sidecar"}
        ordinary_pdf = one_reference_case("SELF-ORDINARY-PROVENANCE-PDF-BYPASS", ordinary_pdf_ref, [
            query("ordinary-q", text="10.99999/self.ordinarypdf",
                  hits=[hit("10.99999/self.ordinarypdf", "Synthetic Ordinary PDF")], response_status=200)])
        data = run_case(script, root, "ordinary_provenance_pdf_bypass", ordinary_pdf, 2, pdf=True)
        assert data["result"]["coverage"]["after"]["strict"]["numerator"] == 1
        assert data["ledger"][0]["provenance"][0]["sidecar_adapted"] is False
        assert any("PDF 无角色" in item for item in data["result"]["uncertainty"])
        checks.append("ordinary reference original_provenance cannot release the PDF blocker")

        def mismatched_sidecar(source_file, digest):
            provenance = {"source_file": source_file, "sha256": digest, "page": 2, "excerpt": "synthetic sidecar evidence"}
            return {"canonical_sidecar": True, "records": [
                        dict(ref("bad-sidecar", "10.99999/self.badsidecar", "Synthetic Bad Sidecar"),
                             record_role="known_reference", known_relevant=True, original_provenance=provenance)],
                    "queries": [dict(query("bad-sidecar-q", text="10.99999/self.badsidecar",
                                           hits=[hit("10.99999/self.badsidecar", "Synthetic Bad Sidecar")], response_status=200),
                                     record_role="query", source_provenance=provenance)]}

        data = run_case(script, root, "sidecar_wrong_path", {"case_id": "SELF-SIDECAR-WRONG-PATH", "notice": NOTICE}, 2,
                        materials={"canonical_sidecar.json": mismatched_sidecar("wrong.pdf", hashlib.sha256(pdf_bytes).hexdigest())},
                        raw_files={"unread.pdf": pdf_bytes})
        assert data["manifest"]["counts"]["raw_records"] == 0 and data["result"]["queries"] == []
        assert len([x for x in data["result"]["uncertainty"] if "source_file+sha256" in x]) >= 2
        checks.append("sidecar wrong source path excludes both reference and query and forces partial")

        data = run_case(script, root, "sidecar_wrong_hash", {"case_id": "SELF-SIDECAR-WRONG-HASH", "notice": NOTICE}, 2,
                        materials={"canonical_sidecar.json": mismatched_sidecar("unread.pdf", hashlib.sha256(b"wrong hash").hexdigest())},
                        raw_files={"unread.pdf": pdf_bytes})
        assert data["manifest"]["counts"]["raw_records"] == 0 and data["result"]["queries"] == []
        checks.append("sidecar wrong hash excludes both reference and query and forces partial")

        data = run_case(script, root, "sidecar_split_path_hash", {"case_id": "SELF-SIDECAR-SPLIT-PAIR", "notice": NOTICE}, 2,
                        materials={"canonical_sidecar.json": mismatched_sidecar("a.pdf", hashlib.sha256(b"contents-b").hexdigest())},
                        raw_files={"a.pdf": b"contents-a", "b.pdf": b"contents-b"})
        assert data["manifest"]["counts"]["raw_records"] == 0 and data["result"]["queries"] == []
        assert any("a.pdf" in x for x in data["result"]["uncertainty"]) and any("b.pdf" in x for x in data["result"]["uncertainty"])
        checks.append("sidecar path from A plus hash from B is not accepted as a valid evidence pair")

        valid_pdf = b"synthetic validated canonical source"
        valid_provenance = {"source_file": "source.pdf", "sha256": hashlib.sha256(valid_pdf).hexdigest(),
                            "page": 7, "excerpt": "validated synthetic source excerpt"}
        valid_sidecar = {"canonical_sidecar": True, "records": [
                             dict(ref("valid-sidecar", "10.99999/self.validsidecar", "Synthetic Valid Sidecar"),
                                  record_role="known_reference", known_relevant=True, original_provenance=valid_provenance)],
                         "queries": [dict(query("valid-sidecar-q", text="10.99999/self.validsidecar",
                                                hits=[hit("10.99999/self.validsidecar", "Synthetic Valid Sidecar")], response_status=200),
                                          record_role="query", source_provenance=valid_provenance)]}
        data = run_case(script, root, "valid_sidecar_pair", {"case_id": "SELF-VALID-SIDECAR-PAIR", "notice": NOTICE}, 0,
                        materials={"canonical_sidecar.json": valid_sidecar}, raw_files={"source.pdf": valid_pdf})
        assert data["manifest"]["counts"]["raw_records"] == 1
        assert data["result"]["coverage"]["after"]["strict"]["numerator"] == 1
        assert data["result"]["validation_report"]["passed"] is True
        checks.append("fully validated canonical sidecar pair preserves legal reference/query evidence and completes")

        sparse_ref = ref("sparse", "10.99999/self.sparse", "Synthetic Sparse")
        sparse_definition = {"query_id": "sparse-q", "phase": "baseline", "iteration": 0,
                             "query": "10.99999/self.sparse", "source": "s"}
        sparse_case = one_reference_case("SELF-SPARSE-RESPONSE-JOIN", sparse_ref, [sparse_definition])
        sparse_response = {"query_runs": [{"query_id": "sparse-q", "response_status": 200,
                                            "hits": [hit("10.99999/self.sparse", "Synthetic Sparse")]}]}
        data = run_case(script, root, "sparse_response_join", sparse_case, 0, materials={"response.json": sparse_response})
        assert len(data["result"]["queries"]) == 1
        q = data["result"]["queries"][0]
        assert q["query_text"] == "10.99999/self.sparse" and q["source"] == "s" and q["iteration"] == "0"
        assert q["returned_hit_count"] == 1 and q["strict_reference_ids"] == ["REF-0001"]
        assert data["result"]["candidates"][0]["run_uid"] == q["run_uid"]
        checks.append("sparse query_id/status/hits response joins one unique definition and every hit uses the final run")

        ambiguous_case = {"case_id": "SELF-SPARSE-RESPONSE-AMBIGUOUS", "notice": NOTICE,
                          "reference_set": [sparse_ref], "queries": [
                              dict(sparse_definition, query_id="ambiguous-q", source="s1"),
                              dict(sparse_definition, query_id="ambiguous-q", source="s2")]}
        data = run_case(script, root, "sparse_response_ambiguous", ambiguous_case, 2,
                        materials={"response.json": {"query_runs": [dict(sparse_response["query_runs"][0], query_id="ambiguous-q")]}})
        ambiguous = [q for q in data["result"]["queries"] if q["join_ambiguous"]]
        assert len(ambiguous) == 1 and ambiguous[0]["response_observation"] == "ambiguous_definition"
        assert ambiguous[0]["query_text"] == "" and ambiguous[0]["has_response"] is False
        assert any("多个可能定义" in item for item in data["result"]["uncertainty"])
        checks.append("sparse response with multiple possible definitions stays unassigned with ambiguity issue + partial")

        fragment_lines = [
            {"query_id": "fragment-q", "phase": "baseline", "iteration": 0, "source": "s", "response_status": 200,
             "hits": [hit("10.99999/self.sparse", "Synthetic Sparse")]},
            {"query_id": "fragment-q", "phase": "baseline", "iteration": 0, "source": "s", "response_status": 200, "hits": []}
        ]
        fragment_text = "\n".join(json.dumps(item, ensure_ascii=False) for item in fragment_lines) + "\n"
        fragment_case = one_reference_case("SELF-JSONL-GLOBAL-HIT-COUNT", sparse_ref, [])
        data = run_case(script, root, "jsonl_global_hit_count", fragment_case, 0, raw_files={"fragments.jsonl": fragment_text})
        q = data["result"]["queries"][0]
        assert len(data["result"]["queries"]) == 1 and q["returned_hit_count"] == 1
        assert q["empty_result"] is False and q["strict_reference_ids"] == ["REF-0001"]
        assert data["result"]["validation_report"]["passed"] is True
        checks.append("JSONL hit-first/empty-second fragments recompute one global hit count; empty never coexists with strict IDs")

        error_lines = [
            {"query_id": "status-q", "phase": "baseline", "iteration": 0, "source": "s", "response_status": 200, "hits": []},
            {"query_id": "status-q", "phase": "baseline", "iteration": 0, "source": "s", "response_status": 500, "hits": []}
        ]
        error_text = "\n".join(json.dumps(item) for item in error_lines) + "\n"
        data = run_case(script, root, "jsonl_200_then_500", one_reference_case("SELF-200-THEN-500", sparse_ref, []), 2,
                        raw_files={"statuses.jsonl": error_text})
        q = data["result"]["queries"][0]
        assert q["response_status"] == 500 and q["response_status_history"] == [200, 500]
        assert q["response_observation"] == "error_or_timeout" and q["empty_result"] is False
        checks.append("same run 200 then 500 retains error precedence and forces partial")

        strict_schema = {"type": "object", "required": ["coverage"],
                         "properties": {"coverage": {"type": "number"}}}
        after_schema = {"type": "object", "required": ["strict"], "properties": {"strict": strict_schema}}
        coverage_schema = {"type": "object", "required": ["after"], "properties": {"after": after_schema}}
        nested_valid_contract = {
            "type": "object", "required": ["coverage"], "required_fields": ["coverage.after.strict.coverage"],
            "properties": {"coverage": coverage_schema}}
        nested_valid = one_reference_case("SELF-NESTED-CONTRACT-VALID", ref("nested-ok", "10.99999/self.nestedok", "Synthetic Nested OK"), [
            query("nested-ok-q", text="10.99999/self.nestedok",
                  hits=[hit("10.99999/self.nestedok", "Synthetic Nested OK")], response_status=200)],
            output_contract=nested_valid_contract)
        data = run_case(script, root, "nested_contract_valid", nested_valid, 0)
        report = {row["field"]: row for row in data["result"]["contract_mapping_report"]}
        assert data["result"]["coverage"]["after"]["strict"]["coverage"] == 1.0
        assert report["coverage"]["type_valid"] is True and report["coverage"]["nested_errors"] == []
        assert report["coverage.after.strict.coverage"]["recognized"] is True
        assert "coverage.after.strict.coverage" not in data["result"]
        checks.append("nested output_contract accepts valid coverage.after.strict.coverage and canonical dotted paths")

        nested_bad_contract = {"type": "object", "required": ["summary"], "properties": {
            "summary": {"type": "object", "required": ["must_exist"], "properties": {"must_exist": {"type": "string"}}}}}
        nested_bad = one_reference_case("SELF-NESTED-CONTRACT-TYPE-FAILURE", ref("nested-bad", "10.99999/self.nestedbad", "Synthetic Nested Bad"), [
            query("nested-bad-q", text="10.99999/self.nestedbad",
                  hits=[hit("10.99999/self.nestedbad", "Synthetic Nested Bad")], response_status=200)],
            output_contract=nested_bad_contract)
        data = run_case(script, root, "nested_contract_type_failure", nested_bad, 2)
        row = next(row for row in data["result"]["contract_mapping_report"] if row["field"] == "summary")
        assert data["result"]["summary"] is None and row["recognized"] is True
        assert row["type_valid"] is False and row["value_type"] == "null"
        assert any("summary.must_exist" in error for error in row["nested_errors"])
        assert any("mapping/type" in item for item in data["result"]["uncertainty"])
        checks.append("object contract projected as string + missing summary.must_exist yields type failure/null/uncertainty/partial")

        csv_header = "query_id,phase,iteration,query,source,response_status,target_reference_ids\n"
        csv_empty = csv_header + "csv-empty,supplemental,1,10.99999/self.csvempty,s,200,csv-empty\n"
        csv_empty_case = {"case_id": "SELF-PURE-CSV-EMPTY", "notice": NOTICE,
                          "reference_set": [ref("csv-empty", "10.99999/self.csvempty", "Synthetic CSV Empty")], "queries": []}
        data = run_case(script, root, "pure_csv_empty", csv_empty_case, 0, raw_files={"empty.csv": csv_empty})
        q = data["result"]["queries"][0]
        assert q["has_response"] is True and q["empty_result"] is True and q["returned_hit_count"] == 0
        assert data["repair"]["residual"][0]["repair_outcome"] == "targeted_empty"
        checks.append("pure CSV row without DOI/title creates an actual empty response and targeted_empty closure")

        csv_placeholders = csv_header + "csv-blank,supplemental,1,10.99999/self.csvempty,s,,csv-empty\n" + \
            "csv-pending,supplemental,2,10.99999/self.csvempty,s,pending,csv-empty\n" + \
            "csv-queued,supplemental,3,10.99999/self.csvempty,s,queued,csv-empty\n" + \
            "csv-running,supplemental,4,10.99999/self.csvempty,s,running,csv-empty\n" + \
            "csv-not-run,supplemental,5,10.99999/self.csvempty,s,not_run,csv-empty\n"
        data = run_case(script, root, "pure_csv_placeholders", csv_empty_case, 2, raw_files={"placeholders.csv": csv_placeholders})
        assert len(data["result"]["queries"]) == 5
        assert all(not q["has_response"] and not q["empty_result"] for q in data["result"]["queries"])
        assert data["repair"]["residual"][0]["repair_outcome"] == "targeted_no_response"
        checks.append("CSV blank placeholders and pending/queued/running/not_run never count as successful responses")

        variant_case = {"case_id": "SELF-IDENTITY-VARIANT-UPPER-BOUND", "notice": NOTICE,
                        "reference_set": [
                            ref("variant-a1", "10.99999/self.variant", "Synthetic Variant A"),
                            ref("variant-a2", "DOI:10.99999/SELF.VARIANT", "Synthetic Variant A"),
                            ref("variant-b", "10.99999/self.variant", "Synthetic Variant B")],
                        "queries": [query("variant-q", text="no match", hits=[], response_status=200)]}
        data = run_case(script, root, "identity_variant_upper_bound", variant_case, 2)
        assert data["manifest"]["counts"]["raw_records"] == 3 and data["manifest"]["counts"]["unique_works"] == 1
        assert data["manifest"]["denominator_upper_bound"] == 2
        assert data["result"]["coverage"]["denominator_upper_bound"] == 2
        assert data["ledger"][0]["identity_variant_count"] == 2
        checks.append("unresolved cluster upper bound uses identity_variant_count=2, not raw_record_count=3")

        # v3 second phase: candidate relevance, sampled review and executable handoff.
        screening_ref = ref("screen", "10.99999/self.screen", "Synthetic Screening Known")
        unmatched_hit = hit("10.99999/self.unmatched", "Synthetic Unmatched Candidate", 2020,
                            abstract="Synthetic abstract actually present in the input")
        screening_case = one_reference_case("SELF-CANDIDATE-DEFAULT-PENDING", screening_ref, [
            query("screen-q", text="synthetic screening", response_status=200,
                  hits=[hit("10.99999/self.screen", "Synthetic Screening Known"), unmatched_hit])])
        data = run_case(script, root, "candidate_default_pending", screening_case, 0)
        candidates = data["candidate_screening"]["screening_results"]
        assert len(candidates) == 2 and data["result"]["status"] == "complete"
        unmatched = next(item for item in candidates if item["doi"] == "10.99999/self.unmatched")
        known = next(item for item in candidates if item["doi"] == "10.99999/self.screen")
        assert unmatched["match_status"] == "no_match" and unmatched["relevance_status"] == "not_assessed"
        assert unmatched["screening_decision"] == "pending" and unmatched["abstract"].startswith("Synthetic abstract")
        assert known["relevance_status"] == "known_relevant" and known["screening_decision"] == "include"
        assert "inclusion" in known["relevance_basis"] and known["rationale"]
        assert data["result"]["screening_status"] == "pending" and data["result"]["candidate_screening_summary"]["pending"] == 1
        checks.append("unmatched hit defaults not_assessed/pending (never irrelevant); strict frozen reference is known_relevant/include; core stays complete")

        valid_candidate_override = {"candidate_decisions": [{
            "candidate_uid": unmatched["candidate_uid"], "relevance_status": "relevant", "screening_decision": "include",
            "rationale": "Synthetic reviewer judged the abstract topically relevant",
            "evidence_locator": "case.json#synthetic-abstract-review"}], "review_decisions": []}
        data = run_case(script, root, "candidate_valid_override", screening_case, 0, overrides=valid_candidate_override)
        overridden = next(item for item in data["candidate_screening"]["screening_results"]
                          if item["candidate_uid"] == unmatched["candidate_uid"])
        assert overridden["relevance_status"] == "relevant" and overridden["screening_decision"] == "include"
        assert overridden["decision_source"].startswith("review_overrides.json#candidate_decisions")
        assert data["result"]["screening_status"] == "complete" and data["result"]["status"] == "complete"
        assert data["source_manifest"]["review_overrides"]["role"] == "agent_review_input_not_original_input"
        assert all(source["path"] != "review_overrides.json" for source in data["source_manifest"]["sources"])
        checks.append("valid candidate override persists from work, completes screening, and is not disguised as original input")

        invalid_candidate_override = {"candidate_decisions": [
            {"candidate_uid": unmatched["candidate_uid"], "relevance_status": "maybe", "screening_decision": "include",
             "rationale": "illegal status", "evidence_locator": "synthetic"},
            {"candidate_uid": unmatched["candidate_uid"], "relevance_status": "irrelevant", "screening_decision": "exclude",
             "rationale": "missing evidence"}], "review_decisions": []}
        data = run_case(script, root, "candidate_invalid_override", screening_case, 0, overrides=invalid_candidate_override)
        rejected = next(item for item in data["candidate_screening"]["screening_results"]
                        if item["candidate_uid"] == unmatched["candidate_uid"])
        assert rejected["screening_decision"] == "pending" and rejected["relevance_status"] == "not_assessed"
        assert data["result"]["screening_status"] == "pending" and data["result"]["status"] == "complete"
        assert len([item for item in data["result"]["uncertainty"] if "candidate_decisions" in item and "未应用" in item]) == 2
        checks.append("illegal/incomplete candidate overrides are rejected with limitations and do not alter core coverage")

        dedup_case = one_reference_case("SELF-CANDIDATE-DEDUP-AGGREGATE", ref("other", "10.99999/self.otherdedup", "Other Work"), [
            query("dedup-q", text="duplicate", iteration=0, response_status=200,
                  hits=[hit("10.99999/self.duplicate", "Synthetic Duplicate", 2022, abstract="actual abstract")]),
            query("dedup-q", text="duplicate", iteration=1, response_status=200,
                  hits=[hit("DOI:10.99999/SELF.DUPLICATE", "Synthetic Duplicate", 2022, abstract="actual abstract")])])
        data = run_case(script, root, "candidate_dedup_aggregate", dedup_case, 2)
        deduped = data["candidate_screening"]["screening_results"]
        assert len(deduped) == 1 and len(deduped[0]["run_uids"]) == 2 and len(deduped[0]["provenance"]) == 2
        assert deduped[0]["candidate_uid"].startswith("CAND-") and deduped[0]["abstract"] == "actual abstract"
        checks.append("compatible hits deduplicate to one stable candidate_uid while aggregating runs and exact provenance")

        candidate_conflict_case = one_reference_case("SELF-CANDIDATE-IDENTITY-CONFLICT", ref("outside", "10.99999/self.outside", "Outside Work"), [
            query("variant-q", text="variant", iteration=0, response_status=200,
                  hits=[hit("10.99999/self.variantcandidate", "Synthetic Variant A", 2022, version="preprint")]),
            query("variant-q", text="variant", iteration=1, response_status=200,
                  hits=[hit("10.99999/self.variantcandidate", "Synthetic Variant B", 2022, version="vor")])])
        data = run_case(script, root, "candidate_identity_conflict", candidate_conflict_case, 2)
        conflicted = data["candidate_screening"]["screening_results"]
        assert len(conflicted) == 1 and conflicted[0]["identity_conflict"] is True
        assert len(conflicted[0]["title_variants"]) == 2 and len(conflicted[0]["provenance"]) == 2
        assert conflicted[0]["screening_decision"] == "pending" and conflicted[0]["audit_priority"] == "high"
        checks.append("same-DOI title/version variants remain an explicit high-priority identity conflict, never a silent merge")

        data = run_case(script, root, "review_unreviewed_null", screening_case, 0)
        summary = data["review_register"]["review_summary"]
        assert summary["selected"] > 0 and summary["reviewed"] == 0 and summary["observed_agreement"] is None
        assert summary["inter_reviewer_agreement"] is None and summary["review_status"] == "pending"
        assert all(sample["agreement"] is None and sample["review_status"] == "pending"
                   for sample in data["review_register"]["samples"])
        checks.append("selected but unreviewed audit sample has reviewed=0, agreement=null and pending without invented human review")

        first = run_case(script, root, "review_deterministic", screening_case, 0)
        second = run_case(script, root, "review_deterministic", screening_case, 0)
        assert first["review_register"] == second["review_register"]
        assert first["candidate_screening"] == second["candidate_screening"]
        assert len(first["review_register"]["samples"]) <= 12
        strata_counts = {}
        for sample in first["review_register"]["samples"]:
            strata_counts[sample["stratum"]] = strata_counts.get(sample["stratum"], 0) + 1
        assert all(count <= 2 for count in strata_counts.values())
        checks.append("review sampling and candidate screening are byte-equivalent across reruns, with total<=12 and stratum<=2")

        sample = first["review_register"]["samples"][0]
        valid_review_override = {"candidate_decisions": [], "review_decisions": [{
            "review_uid": sample["review_uid"], "reviewer_label": sample["script_decision"],
            "rationale": "Synthetic reviewer confirmed the script evidence",
            "evidence_locator": sample["evidence_locator"]}]}
        data = run_case(script, root, "review_valid_override", screening_case, 0, overrides=valid_review_override)
        reviewed = next(item for item in data["review_register"]["samples"] if item["review_uid"] == sample["review_uid"])
        summary = data["review_register"]["review_summary"]
        assert reviewed["agreement"] is True and reviewed["review_status"] == "reviewed"
        assert summary["reviewed"] == 1 and summary["agree"] == 1 and summary["observed_agreement"] == 1.0
        assert summary["inter_reviewer_agreement"] is None
        checks.append("valid reviewer override is retained and yields reviewer-vs-script agreement=1.0, never inter-reviewer agreement")

        strict_sample = next(item for item in first["review_register"]["samples"] if item["script_decision"] == "strict")
        wrong_review_override = {"candidate_decisions": [], "review_decisions": [{
            "review_uid": strict_sample["review_uid"], "reviewer_label": "no_match",
            "rationale": "Synthetic reviewer intentionally disagreed for the test",
            "evidence_locator": strict_sample["evidence_locator"]}]}
        data = run_case(script, root, "review_disagreement", screening_case, 0, overrides=wrong_review_override)
        summary = data["review_register"]["review_summary"]
        reviewed = next(item for item in data["review_register"]["samples"] if item["review_uid"] == strict_sample["review_uid"])
        assert reviewed["agreement"] is False and summary["disagree"] == 1 and summary["observed_agreement"] == 0.0
        checks.append("valid but different reviewer label produces disagreement and observed_agreement=0.0")

        data = run_case(script, root, "repair_plan_only_planned", missing, 2)
        plan = data["repair_plan"]["plans"][0]
        assert plan["reference_id"] == "REF-0001" and plan["phase"] == "supplemental"
        assert plan["query"] == 'doi:"10.99999/self.miss"' and plan["target_reference_ids"]
        assert plan["executed"] is False and plan["status"] == "planned" and plan["outcome"] == "planned"
        assert plan["response_work_path"].endswith(plan["plan_uid"] + ".json") and not plan["run_uids"]
        assert {"candidate_screening", "review_register", "repair_plan", "review_summary"} <= set(data["result"]["artifacts"])
        checks.append("baseline miss gets a stable executable plan/work path, but no response remains planned rather than executed")

        data = run_case(script, root, "repair_plan_closed_report", all_repaired, 0)
        assert all(plan["executed"] is True and plan["status"] == "executed" for plan in data["repair_plan"]["plans"])
        assert all(plan["outcome"] == "targeted_empty" and plan["run_uids"] for plan in data["repair_plan"]["plans"])
        residual_report = data["report"].split("## 逐残余原因与证据入口", 1)[1]
        baseline_uid = next(q["run_uid"] for q in data["result"]["queries"] if q["phase"] == "baseline")
        assert baseline_uid not in residual_report
        assert "closed_empty" in data["result"]["user_conclusion"] and "请补检" not in data["result"]["user_conclusion"]
        assert "screening_status" in data["report"]
        checks.append("executed plans link directed runs/closure; closed residuals show actual empty outcomes and reports collapse unrelated runs")

        # v3.1 release blockers: multi-delta ownership, strict response joins and review integrity.
        multi_delta_refs = [ref("delta-a", "10.99999/self.deltaa", "Synthetic Delta A"),
                            ref("delta-b", "10.99999/self.deltab", "Synthetic Delta B")]
        multi_delta_case = {"case_id": "SELF-ONE-RUN-TWO-NEW-STRICT", "notice": NOTICE,
                            "reference_set": multi_delta_refs,
                            "queries": [query("multi-base", "baseline", "no match", [], response_status=200),
                                        query("multi-repair", "supplemental", "two exact repairs", iteration=1,
                                              target_reference_ids=["delta-a", "delta-b"], response_status=200,
                                              hits=[hit("10.99999/self.deltaa", "Synthetic Delta A"),
                                                    hit("10.99999/self.deltab", "Synthetic Delta B")])]}
        data = run_case(script, root, "one_run_two_new_strict", multi_delta_case, 0)
        assert data["result"]["status"] == "complete" and data["result"]["validation_report"]["passed"] is True
        assert data["repair"]["delta_verified_hits"] == 2 and len(data["repair"]["repairs"]) == 2
        assert len(data["repair"]["per_run"]) == 1 and data["repair"]["per_run"][0]["delta"] == 2
        owner_uid = data["repair"]["per_run"][0]["run_uid"]
        assert data["repair"]["per_run"][0]["new_strict_reference_ids"] == ["REF-0001", "REF-0002"]
        assert all(item["run_uid"] == owner_uid and item["delta"] == 1 for item in data["repair"]["repairs"])
        assert not any("运行异常" in item for item in data["result"]["uncertainty"])
        checks.append("one supplemental run adds two strict IDs: run.delta=2, two primary repairs share that run, complete and validation passed")

        sparse_text_definition = {"query_id": "sparse-text-q", "phase": "baseline", "iteration": 0,
                                  "query": "10.99999/self.sparse", "source": "s"}
        sparse_text_case = one_reference_case("SELF-SPARSE-SAME-TEXT-JOIN", sparse_ref, [sparse_text_definition])
        sparse_text_response = {"query_runs": [{"query_id": "sparse-text-q", "query": "10.99999/self.sparse",
                                                 "response_status": 200,
                                                 "hits": [hit("10.99999/self.sparse", "Synthetic Sparse")]}]}
        data = run_case(script, root, "sparse_same_text_join", sparse_text_case, 0,
                        materials={"response.json": sparse_text_response})
        assert len(data["result"]["queries"]) == 1
        q = data["result"]["queries"][0]
        assert q["query_text"] == "10.99999/self.sparse" and q["source"] == "s" and q["iteration"] == "0"
        assert q["returned_hit_count"] == 1 and q["strict_reference_ids"] == ["REF-0001"]
        assert data["result"]["candidates"][0]["run_uid"] == q["run_uid"]
        checks.append("sparse response with matching query_id+query_text but omitted source/phase/iteration joins the unique definition")

        sparse_text_conflict = {"query_runs": [dict(sparse_text_response["query_runs"][0], query="different query text")]}
        data = run_case(script, root, "sparse_conflicting_text", sparse_text_case, 2,
                        materials={"response.json": sparse_text_conflict})
        assert len(data["result"]["queries"]) == 2
        definition = next(q for q in data["result"]["queries"] if not q["join_ambiguous"])
        conflicted = next(q for q in data["result"]["queries"] if q["join_ambiguous"])
        assert definition["query_text"] == "10.99999/self.sparse" and definition["returned_hit_count"] == 0
        assert definition["strict_reference_ids"] == [] and conflicted["returned_hit_count"] == 1
        assert data["result"]["coverage"]["after"]["strict"]["numerator"] == 0
        assert any("query_text" in item and "冲突" in item for item in data["result"]["uncertainty"])
        checks.append("sparse response with conflicting query_text stays a separate ambiguous run; hits never enter the definition run")

        same_key_conflict_response = {"query_runs": [{"query_id": "sparse-text-q", "phase": "baseline", "iteration": 0,
                                                       "source": "s", "query": "conflicting full-key response",
                                                       "response_status": 200,
                                                       "hits": [hit("10.99999/self.sparse", "Synthetic Sparse")]}]}
        data = run_case(script, root, "same_key_conflicting_text", sparse_text_case, 2,
                        materials={"response.json": same_key_conflict_response})
        assert len(data["result"]["queries"]) == 2
        definition = next(q for q in data["result"]["queries"] if not q["join_ambiguous"])
        conflicted = next(q for q in data["result"]["queries"] if q["join_ambiguous"])
        assert definition["run_uid"] != conflicted["run_uid"] and definition["returned_hit_count"] == 0
        assert definition["strict_reference_ids"] == [] and conflicted["returned_hit_count"] == 1
        assert data["result"]["coverage"]["after"]["strict"]["numerator"] == 0
        assert any("query_text" in item and "冲突" in item for item in data["result"]["uncertainty"])
        checks.append("identical query_id/source/phase/iteration cannot silently merge conflicting query_text fragments")

        false_review_override = {"candidate_decisions": [{
            "candidate_uid": unmatched["candidate_uid"], "relevance_status": "relevant", "screening_decision": "include",
            "rationale": False, "evidence_locator": False}], "review_decisions": [{
            "review_uid": strict_sample["review_uid"], "reviewer_label": "strict",
            "rationale": False, "evidence_locator": False}]}
        data = run_case(script, root, "false_review_evidence", screening_case, 0, overrides=false_review_override)
        false_candidate = next(item for item in data["candidate_screening"]["screening_results"]
                               if item["candidate_uid"] == unmatched["candidate_uid"])
        false_sample = next(item for item in data["review_register"]["samples"]
                            if item["review_uid"] == strict_sample["review_uid"])
        assert false_candidate["screening_decision"] == "pending" and false_candidate["review_status"] == "pending"
        assert false_sample["review_status"] == "pending" and false_sample["agreement"] is None
        assert data["review_register"]["review_summary"]["reviewed"] == 0
        assert data["review_register"]["review_summary"]["observed_agreement"] is None
        checks.append("boolean false rationale/evidence_locator cannot create reviewed candidate/sample or agreement")

        duplicate_candidate_decisions = [
            {"candidate_uid": unmatched["candidate_uid"], "relevance_status": "relevant", "screening_decision": "include",
             "rationale": "first conflicting synthetic decision", "evidence_locator": "synthetic-title-A"},
            {"candidate_uid": unmatched["candidate_uid"], "relevance_status": "irrelevant", "screening_decision": "exclude",
             "rationale": "second conflicting synthetic decision", "evidence_locator": "synthetic-title-B"}]
        duplicate_review_decisions = [
            {"review_uid": strict_sample["review_uid"], "reviewer_label": "strict",
             "rationale": "first conflicting synthetic review", "evidence_locator": "synthetic-matrix-A"},
            {"review_uid": strict_sample["review_uid"], "reviewer_label": "candidate",
             "rationale": "second conflicting synthetic review", "evidence_locator": "synthetic-matrix-B"}]
        duplicate_overrides = {"candidate_decisions": duplicate_candidate_decisions,
                               "review_decisions": duplicate_review_decisions}
        duplicate_first = run_case(script, root, "duplicate_overrides_original_order", screening_case, 0,
                                   overrides=duplicate_overrides)
        duplicate_candidate = next(item for item in duplicate_first["candidate_screening"]["screening_results"]
                                   if item["candidate_uid"] == unmatched["candidate_uid"])
        duplicate_sample = next(item for item in duplicate_first["review_register"]["samples"]
                                if item["review_uid"] == strict_sample["review_uid"])
        assert duplicate_candidate["screening_decision"] == "pending" and duplicate_candidate["relevance_status"] == "not_assessed"
        assert duplicate_sample["review_status"] == "pending" and duplicate_sample["agreement"] is None
        assert duplicate_first["review_register"]["review_summary"]["reviewed"] == 0
        assert len([item for item in duplicate_first["result"]["uncertainty"] if "重复" in item]) == 4
        checks.append("duplicate candidate_uid/review_uid invalidates every override (original order), leaving pending and clear uncertainty")

        reversed_overrides = {"candidate_decisions": list(reversed(duplicate_candidate_decisions)),
                              "review_decisions": list(reversed(duplicate_review_decisions))}
        duplicate_reversed = run_case(script, root, "duplicate_overrides_reversed_order", screening_case, 0,
                                      overrides=reversed_overrides)
        assert duplicate_reversed["candidate_screening"] == duplicate_first["candidate_screening"]
        assert duplicate_reversed["review_register"] == duplicate_first["review_register"]
        assert duplicate_reversed["review_register"]["review_summary"]["observed_agreement"] is None
        assert len([item for item in duplicate_reversed["result"]["uncertainty"] if "重复" in item]) == 4
        checks.append("reversing conflicting duplicate overrides is order-independent: no first-wins decision survives")

        nullable_case = dict(no_miss)
        nullable_case["case_id"] = "SELF-NULLABLE-REQUIRED-SCHEMA"
        nullable_case["output_contract"] = {"type": "object", "required": ["review_register"], "properties": {
            "review_register": {"type": "object", "required": ["review_summary"], "properties": {
                "review_summary": {"type": "object", "required": ["inter_reviewer_agreement"], "properties": {
                    "inter_reviewer_agreement": {"type": "null"}}}}}}}
        data = run_case(script, root, "nullable_required_schema", nullable_case, 0)
        row = next(row for row in data["result"]["contract_mapping_report"] if row["field"] == "review_register")
        assert row["type_valid"] is True and row["nested_errors"] == []
        assert data["result"]["status"] == "complete" and isinstance(data["result"]["review_register"], dict)
        assert data["result"]["review_register"]["review_summary"]["inter_reviewer_agreement"] is None
        assert data["result"]["review_register"]["samples"]
        checks.append("required nullable review_register.review_summary.inter_reviewer_agreement passes without clearing the register")

        directed_error_case = one_reference_case("SELF-DIRECTED-500-CONCLUSION", ref("directed500", "10.99999/self.directed500", "Synthetic Directed 500"), [
            query("directed-500", "supplemental", "10.99999/self.directed500", [], iteration=1,
                  target_reference_ids=["directed500"], response_status=500)])
        data = run_case(script, root, "directed_500_conclusion", directed_error_case, 2)
        plan = data["repair_plan"]["plans"][0]
        conclusion = data["result"]["user_conclusion"]
        assert plan["executed"] is True and plan["outcome"] == "targeted_source_error"
        assert plan["plan_uid"] in conclusion and "重试或更换实际本地接口" in conclusion
        assert "executed 仍为 true" in conclusion and "仅执行 repair_plan.json 中 executed=false" not in conclusion
        checks.append("executed directed HTTP 500 keeps executed=true and conclusion retries/replaces the interface on the existing plan_uid")

        data = run_case(script, root, "no_match_directed_pool", all_repaired, 0)
        no_match_samples = [sample for sample in data["review_register"]["samples"] if sample["stratum"] == "no_match"]
        matrix_by_pair = {(row["reference_id"], row["run_uid"]): row for row in data["matrix"]}
        directed_pairs = {(reference_id, run["run_uid"]) for run in data["repair"]["per_run"]
                          for reference_id in run.get("directed_reference_ids", [])}
        assert no_match_samples
        for sample in no_match_samples:
            pair = (sample["reference_id"], sample["run_uid"])
            row = matrix_by_pair[pair]
            assert row["phase"] == "baseline" or pair in directed_pairs
        assert "unrelated supplemental cells excluded" in data["review_register"]["selection_rule"]["no_match_pool"]
        checks.append("every sampled no_match cell is baseline or directed_toward that reference; unrelated directed cells are excluded")

        bundle = script.resolve().parents[1]
        packaged_jsonl = [path for path in bundle.rglob("*.jsonl") if root not in path.parents]
        assert not packaged_jsonl, "bundle must not contain packaged .jsonl resources: %s" % packaged_jsonl
        checks.append("bundle resource guard: no packaged .jsonl files (temporary runtime JSONL is excluded and removed)")

        print(json.dumps({"status": "ok", "check_count": len(checks), "checks": checks, "notice": NOTICE}, ensure_ascii=False, indent=2))
        return 0
    finally:
        if root.exists():
            shutil.rmtree(root)


if __name__ == "__main__":
    sys.exit(main())
