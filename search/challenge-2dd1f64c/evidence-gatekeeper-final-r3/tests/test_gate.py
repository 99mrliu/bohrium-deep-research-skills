#!/usr/bin/env python3
"""Regression tests for the reduced evidence gate; synthetic records only."""
import copy
import importlib.util
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "scripts" / "criterion_gate.py"
SPEC = importlib.util.spec_from_file_location("criterion_gate", SCRIPT)
gate = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(gate)


def case(records=None, k=None):
    value = {
        "case_id": "synthetic-test",
        "research_question": "Adults with disease X: randomized trials of treatment Y and clinical outcome Z.",
        "candidates": records if records is not None else [{
            "record_id": "A", "title": "Treatment Y in adults with disease X",
            "abstract": "Adults with disease X were randomly assigned to treatment Y. Clinical outcome Z was measured."
        }],
        "output_contract": {"case_id": "id", "screening_results": "decisions", "ranking": "order",
                            "evidence_records": "evidence", "source_register": "sources",
                            "status": "state", "uncertainty": "limits", "omission_notes": "scope",
                            "top_k_records": "explicit top-k"}
    }
    if k is not None:
        value["requested_top_k"] = k
    return value


def assessments(records, required=("population", "intervention", "method", "outcome")):
    quotes = {
        "population": "Adults with disease X",
        "intervention": "treatment Y",
        "method": "randomly assigned",
        "outcome": "Clinical outcome Z",
    }
    return {
        "case_id": "synthetic-test",
        "criterion_set": {
            "research_question_interpretation": "Synthetic requirement.",
            "required_facets": list(required),
            "facet_definitions": {name: "Explicit synthetic condition." for name in gate.FACETS},
            "exclusion_rules": [], "scope_note": "No unstated restrictions."
        },
        "decisions": [{
            "record_id": record["record_id"], "relevance": "direct", "confidence": 0.9,
            "facets": {name: {"status": "match", "evidence": {"field": "abstract", "quote": quote},
                              "note": "Explicit synthetic match."} for name, quote in quotes.items()},
            "exclusion": {"status": "clear", "rule": None, "evidence": None},
            "rationale": "Synthetic all-required-facets match."
        } for record in records]
    }


def execute(case_value, assessment_value=None, env=None):
    with tempfile.TemporaryDirectory() as temp:
        base = Path(temp)
        case_path, work, output = base / "case.json", base / "work", base / "output"
        case_path.write_text(json.dumps(case_value), encoding="utf-8")
        command = [sys.executable, str(SCRIPT), "--case", str(case_path),
                   "--work", str(work), "--output", str(output)]
        if assessment_value is not None:
            assessment_path = base / "assessments.json"
            assessment_path.write_text(json.dumps(assessment_value), encoding="utf-8")
            command += ["--assessments", str(assessment_path)]
        proc = subprocess.run(command, capture_output=True, text=True, env=env)
        result = json.loads((output / "result.json").read_text()) if (output / "result.json").exists() else None
        files = {path.name: path.read_bytes() for path in output.glob("*") if path.is_file()} if output.exists() else {}
        return proc, result, files


class EvidenceGateRegression(unittest.TestCase):
    def test_01_baseline_synthetic_labels(self):
        c = json.loads((ROOT / "examples/input/case.json").read_text())
        a = json.loads((ROOT / "examples/input/assessments.json").read_text())
        proc, result, _ = execute(c, a)
        self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)
        self.assertEqual({r["record_id"]: r["label"] for r in result["screened_records"]},
                         {"G1": "keep", "G2": "exclude", "G3": "keep", "G4": "pending", "G5": "exclude"})
        self.assertEqual(result["status"]["state"], "complete")

    def test_02_bootstrap_is_honest_partial(self):
        proc, result, _ = execute(case())
        self.assertEqual(proc.returncode, 0)
        self.assertEqual(result["status"]["state"], "partial")
        self.assertEqual(result["screened_records"][0]["label"], "pending")
        self.assertFalse(any(item["part"] == "criterion_set" for item in result["status"]["incomplete"]))

    def test_03_empty_candidate_pool(self):
        proc, result, _ = execute(case([]), assessments([]))
        self.assertEqual(proc.returncode, 0)
        self.assertEqual(result["screened_records"], [])
        self.assertEqual(result["ranking"], [])

    def test_04_missing_quote_never_terminal(self):
        c, a = case(), assessments(case()["candidates"])
        a["decisions"][0]["facets"]["method"]["evidence"] = None
        proc, result, _ = execute(c, a)
        item = result["screened_records"][0]
        self.assertEqual((item["label"], item["decision_basis"]), ("pending", "evidence_defect"))
        self.assertEqual(result["status"]["state"], "partial")

    def test_05_quote_from_other_record_rejected(self):
        c, a = case(), assessments(case()["candidates"])
        a["decisions"][0]["facets"]["method"]["evidence"]["quote"] = "not in this record"
        _, result, _ = execute(c, a)
        self.assertEqual(result["screened_records"][0]["label"], "pending")

    def test_06_missing_required_information_pending(self):
        c, a = case(), assessments(case()["candidates"])
        a["decisions"][0]["facets"]["outcome"]["status"] = "unknown"
        a["decisions"][0]["facets"]["outcome"]["evidence"] = None
        _, result, _ = execute(c, a)
        self.assertEqual((result["screened_records"][0]["label"], result["status"]["state"]),
                         ("pending", "complete"))

    def test_07_explicit_required_mismatch_excluded(self):
        c, a = case(), assessments(case()["candidates"])
        a["decisions"][0]["facets"]["population"] = {
            "status": "mismatch", "evidence": {"field": "abstract", "quote": "Adults with disease X"},
            "note": "Synthetic contradictory input; mismatch must still be evidenced."}
        _, result, _ = execute(c, a)
        self.assertEqual(result["screened_records"][0]["label"], "exclude")

    def test_08_indirect_is_after_direct(self):
        records = [{"record_id": rid, "title": "Synthetic " + rid, "abstract": "Adults with disease X were randomly assigned to treatment Y. Clinical outcome Z was measured."}
                   for rid in ("D", "I")]
        c, a = case(records), assessments(records)
        a["decisions"][1]["relevance"] = "indirect"
        a["decisions"][1]["facets"]["method"] = {"status": "not_applicable", "evidence": None, "note": "Mechanistic scope."}
        _, result, _ = execute(c, a)
        self.assertEqual([r["record_id"] for r in result["ranking"]], ["D", "I"])
        self.assertEqual(result["ranking"][1]["label"], "keep")

    def test_09_none_with_all_required_matches_is_pending(self):
        c, a = case(), assessments(case()["candidates"])
        a["decisions"][0]["relevance"] = "none"
        _, result, _ = execute(c, a)
        self.assertEqual(result["screened_records"][0]["label"], "pending")

    def test_10_empty_required_facets_is_pending(self):
        c, a = case(), assessments(case()["candidates"], required=())
        _, result, _ = execute(c, a)
        self.assertEqual((result["screened_records"][0]["label"], result["status"]["state"]),
                         ("pending", "partial"))

    def test_11_malformed_required_facets_is_honest(self):
        c, a = case(), assessments(case()["candidates"])
        a["criterion_set"]["required_facets"] = "population"
        proc, result, _ = execute(c, a)
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertEqual(result["screened_records"][0]["label"], "pending")

    def test_12_case_id_mismatch_rejected(self):
        c, a = case(), assessments(case()["candidates"])
        a["case_id"] = "different-case"
        proc, result, output = execute(c, a)
        self.assertEqual(proc.returncode, 2)
        self.assertIsNone(result)
        self.assertNotIn("result.json", output)

    def test_13_explicit_top_k_only_keeps(self):
        records = [{"record_id": rid, "title": "Synthetic " + rid,
                    "abstract": "Adults with disease X were randomly assigned to treatment Y. Clinical outcome Z was measured."}
                   for rid in ("B", "A", "C")]
        c, a = case(records, k=2), assessments(records)
        a["decisions"][2]["facets"]["intervention"] = {
            "status": "mismatch", "evidence": {"field": "abstract", "quote": "treatment Y"},
            "note": "Synthetic explicit mismatch."}
        _, result, _ = execute(c, a)
        self.assertEqual([r["record_id"] for r in result["top_k"]], ["A", "B"])
        self.assertEqual(result["k_policy"]["effective_k"], 2)
        self.assertEqual(result["k_policy"]["requested_k"], 2)

    def test_14_missing_k_never_invented(self):
        proc, result, _ = execute(case(), assessments(case()["candidates"]))
        self.assertEqual(proc.returncode, 0)
        self.assertEqual(result["k_policy"]["requested_k"], 0)
        self.assertEqual(result["top_k"], [])

    def test_15_negative_k_clamped(self):
        _, result, _ = execute(case(k=-2), assessments(case()["candidates"]))
        self.assertEqual(result["k_policy"]["effective_k"], 0)
        self.assertEqual(result["top_k"], [])

    def test_16_duplicate_assessment_first_retained(self):
        c, a = case(), assessments(case()["candidates"])
        bad = copy.deepcopy(a["decisions"][0])
        bad["relevance"] = "none"
        a["decisions"].append(bad)
        _, result, _ = execute(c, a)
        self.assertEqual(result["screened_records"][0]["label"], "keep")
        self.assertEqual(len(result["rejected_assessments"]), 1)

    def test_17_duplicate_source_ids_preserve_positions(self):
        c, a = case(), assessments(case()["candidates"])
        c["candidates"].append(copy.deepcopy(c["candidates"][0]))
        a["decisions"].append(copy.deepcopy(a["decisions"][0]))
        _, result, _ = execute(c, a)
        self.assertEqual([r["record_id"] for r in result["screened_records"]], ["A", "A~2"])
        self.assertEqual([r["source"]["input_index"] for r in result["screened_records"]], [0, 1])

    def test_18_nan_confidence_is_safe(self):
        c, a = case(), assessments(case()["candidates"])
        a["decisions"][0]["confidence"] = "NaN"
        proc, result, _ = execute(c, a)
        self.assertEqual(proc.returncode, 0)
        self.assertEqual(result["screened_records"][0]["confidence"], 0.0)

    def test_19_byte_determinism(self):
        c, a = case(), assessments(case()["candidates"])
        proc1, _, out1 = execute(c, a)
        proc2, _, out2 = execute(c, a)
        self.assertEqual(proc1.returncode, 0, proc1.stdout + proc1.stderr)
        self.assertEqual(proc2.returncode, 0, proc2.stdout + proc2.stderr)
        for name in ("result.json", "criterion_ledger.json"):
            self.assertEqual(out1[name], out2[name])

    def test_20_bad_json_nonzero(self):
        with tempfile.TemporaryDirectory() as temp:
            base = Path(temp)
            (base / "case.json").write_text("{broken", encoding="utf-8")
            proc = subprocess.run([sys.executable, str(SCRIPT), "--case", str(base / "case.json"),
                                   "--work", str(base / "work"), "--output", str(base / "output")],
                                  capture_output=True, text=True)
            self.assertNotEqual(proc.returncode, 0)
            self.assertFalse((base / "output/result.json").exists())

    def test_21_malformed_facet_is_unknown_not_crash(self):
        c, a = case(), assessments(case()["candidates"])
        a["decisions"][0]["facets"]["method"] = ["match"]
        proc, result, _ = execute(c, a)
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertEqual(result["screened_records"][0]["label"], "pending")

    def test_22_non_string_evidence_field_rejected(self):
        c, a = case(), assessments(case()["candidates"])
        a["decisions"][0]["facets"]["method"]["evidence"]["field"] = ["abstract"]
        proc, result, _ = execute(c, a)
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertEqual(result["screened_records"][0]["decision_basis"], "evidence_defect")

    def test_23_boolean_confidence_not_numeric(self):
        c, a = case(), assessments(case()["candidates"])
        a["decisions"][0]["confidence"] = True
        _, result, _ = execute(c, a)
        self.assertEqual(result["screened_records"][0]["confidence"], 0.0)

    def test_24_missing_abstract_preserves_pending(self):
        c, a = case(), assessments(case()["candidates"])
        del c["candidates"][0]["abstract"]
        proc, result, _ = execute(c, a)
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertEqual(result["screened_records"][0]["label"], "pending")
        self.assertEqual(result["screened_records"][0]["decision_basis"], "evidence_defect")

    def test_25_ties_use_record_id_not_input_position(self):
        records = [{"record_id": rid, "title": "Synthetic " + rid,
                    "abstract": "Adults with disease X were randomly assigned to treatment Y. Clinical outcome Z was measured."}
                   for rid in ("B", "A")]
        c, a = case(records, k=1), assessments(records)
        _, result1, _ = execute(c, a)
        c["candidates"].reverse()
        _, result2, _ = execute(c, a)
        self.assertEqual([r["record_id"] for r in result1["ranking"]], ["A", "B"])
        self.assertEqual(result1["ranking"], result2["ranking"])
        self.assertEqual([r["record_id"] for r in result1["top_k"]], ["A"])

    def test_26_boolean_k_is_not_a_cutoff(self):
        _, result, _ = execute(case(k=True), assessments(case()["candidates"]))
        self.assertEqual(result["k_policy"]["requested_k"], 0)

    def test_27_non_object_criterion_set_is_honest(self):
        c, a = case(), assessments(case()["candidates"])
        a["criterion_set"] = ["population"]
        proc, result, _ = execute(c, a)
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertEqual(result["screened_records"][0]["label"], "pending")
        self.assertEqual(result["status"]["state"], "partial")

    def test_28_missing_assessment_remains_partial(self):
        c, a = case(), assessments(case()["candidates"])
        a["decisions"] = []
        _, result, _ = execute(c, a)
        self.assertEqual(result["screened_records"][0]["decision_basis"], "not_assessed")
        self.assertEqual(result["status"]["state"], "partial")

    def test_29_none_without_evidence_remains_pending(self):
        c, a = case(), assessments(case()["candidates"])
        a["decisions"][0]["relevance"] = "none"
        for facet in a["decisions"][0]["facets"].values():
            facet.update(status="not_applicable", evidence=None)
        _, result, _ = execute(c, a)
        self.assertEqual(result["screened_records"][0]["decision_basis"], "evidence_defect")

    def test_30_validation_rejects_tampered_top_k(self):
        c, a = case(k=1), assessments(case()["candidates"])
        _, result, _ = execute(c, a)
        result["top_k"] = []
        self.assertTrue(any("top_k" in problem for problem in gate.validate_result(c, "case.json", result)))

    def test_31_unknown_rejections_are_byte_deterministic_across_hash_seeds(self):
        c, a = case(), assessments(case()["candidates"])
        for rid in ("Z-unknown", "A-unknown", "M-unknown"):
            decision = copy.deepcopy(a["decisions"][0])
            decision["record_id"] = rid
            a["decisions"].append(decision)
        env1 = dict(os.environ, PYTHONHASHSEED="1")
        env2 = dict(os.environ, PYTHONHASHSEED="2")
        proc1, _, out1 = execute(c, a, env=env1)
        proc2, _, out2 = execute(c, a, env=env2)
        self.assertEqual(proc1.returncode, 0, proc1.stdout + proc1.stderr)
        self.assertEqual(proc2.returncode, 0, proc2.stdout + proc2.stderr)
        self.assertEqual(out1["result.json"], out2["result.json"])

    def test_32_unsupported_required_facet_is_reported(self):
        c, a = case(), assessments(case()["candidates"])
        a["criterion_set"]["required_facets"] = ["population", "unsupported_facet"]
        proc, result, _ = execute(c, a)
        self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)
        self.assertEqual(result["screened_records"][0]["label"], "pending")
        self.assertEqual(result["status"]["state"], "partial")
        self.assertTrue(any("unsupported" in issue for issue in result["status"]["incomplete"][0]["issues"]))

    def test_33_non_string_required_facet_does_not_crash(self):
        c, a = case(k=1), assessments(case()["candidates"], required=("population",))
        a["criterion_set"]["required_facets"] = ["population", {"facet": "method"}]
        proc, result, _ = execute(c, a)
        self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)
        self.assertEqual(result["screened_records"][0]["label"], "pending")
        self.assertEqual(result["status"]["state"], "partial")

    def test_34_duplicate_required_facets_are_counted_once(self):
        c, a = case(), assessments(case()["candidates"], required=("population", "method", "outcome"))
        a["criterion_set"]["required_facets"] = ["population", "population", "method", "outcome"]
        proc, result, _ = execute(c, a)
        self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)
        self.assertEqual(result["criterion_set"]["required_facets"], ["population", "method", "outcome"])
        self.assertEqual(result["screened_records"][0]["required_facets_total"], 3)


if __name__ == "__main__":
    unittest.main(verbosity=2)
