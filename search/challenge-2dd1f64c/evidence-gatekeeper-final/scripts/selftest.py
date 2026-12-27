#!/usr/bin/env python3
"""Standard-library regression and failure-path tests for the submitted skill."""
import copy
import importlib.util
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "scripts" / "criterion_gate.py"
SPEC = importlib.util.spec_from_file_location("criterion_gate", SCRIPT)
GATE = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(GATE)


class GateTests(unittest.TestCase):
    def setUp(self):
        self.case = json.loads((ROOT / "examples/input/case.json").read_text(encoding="utf-8"))
        self.assessments = json.loads((ROOT / "examples/input/assessments.json").read_text(encoding="utf-8"))

    def evaluate(self, case=None, assessments=None):
        case = copy.deepcopy(case or self.case)
        if assessments is None:
            assessments = copy.deepcopy(self.assessments)
        records, pool_path = GATE.candidate_pool(case)
        entries = GATE.indexed_records(records)
        case_id = GATE.case_identifier(case, "case.json")
        criteria, output, rejected, changes, review = GATE.apply_gates(case_id, entries, assessments)
        result = GATE.build_result(case, "case.json", assessments, output, criteria,
                                   rejected, changes, review, pool_path)
        self.assertEqual(GATE.validate_result(case, "case.json", result), [])
        return result

    def test_enhanced_example_labels_and_top_k(self):
        result = self.evaluate()
        rows = {row["record_id"]: row for row in result["screened_records"]}
        self.assertEqual(result["top_k"][0]["record_id"], "G1")
        self.assertEqual(result["top_k"][1]["record_id"], "G7")
        self.assertEqual(rows["G1"]["version_status"], "canonical")
        self.assertEqual(rows["G6"]["label"], "exclude")
        self.assertEqual(rows["G6"]["version_status"], "duplicate_version")
        self.assertEqual(rows["G3"]["label"], "keep")
        self.assertEqual(rows["G3"]["relevance"], "indirect")
        self.assertEqual(rows["G4"]["label"], "pending")
        self.assertEqual(rows["G8"]["decision_basis"], "unresolved_conflict")
        self.assertEqual(rows["G5"]["label"], "exclude")
        self.assertEqual(rows["G2"]["label"], "exclude")
        self.assertEqual(result["summary"]["total_input_records"], 8)
        self.assertEqual(result["summary"]["unique_representatives"], 7)

    def test_exact_duplicate_family_keeps_every_export(self):
        result = self.evaluate()
        family = result["version_families"][0]
        self.assertEqual(family["relation"], "same_normalized_doi_and_title")
        self.assertEqual(family["canonical_record_id"], "G1")
        self.assertEqual(family["record_ids"], ["G1", "G6"])
        self.assertEqual(len(result["screened_records"]), 8)

    def test_explicit_family_requires_basis_and_known_members(self):
        case = copy.deepcopy(self.case)
        case["candidates"][5]["doi"] = "10.0000/not-a-duplicate"
        assessments = copy.deepcopy(self.assessments)
        assessments["families"] = [{"record_ids": ["G1", "G6"], "canonical_record_id": "G1",
                                    "relation": "same_work", "basis": "Synthetic explicit adjudication."}]
        result = self.evaluate(case, assessments)
        self.assertEqual(result["version_families"][0]["canonical_record_id"], "G1")
        assessments["families"][0]["basis"] = ""
        result = self.evaluate(case, assessments)
        self.assertTrue(any(item["part"] == "version_families" for item in result["status"]["incomplete"]))
        self.assertFalse(any(row["version_status"] == "duplicate_version" for row in result["screened_records"]))

    def test_invalid_quote_suppresses_terminal_label(self):
        assessments = copy.deepcopy(self.assessments)
        assessments["decisions"][0]["facets"]["population"]["evidence"]["quote"] = "NOT IN THE ABSTRACT"
        result = self.evaluate(assessments=assessments)
        row = next(row for row in result["screened_records"] if row["record_id"] == "G1")
        self.assertEqual(row["screening_label"], "pending")
        self.assertEqual(row["screening_decision_basis"], "evidence_defect")
        self.assertEqual(result["status"]["state"], "partial")

    def test_unresolved_conflict_cannot_be_excluded(self):
        result = self.evaluate()
        row = next(row for row in result["screened_records"] if row["record_id"] == "G8")
        self.assertEqual(row["label"], "pending")
        conflict = row["conflicts"][0]
        self.assertTrue(conflict["unresolved"])
        self.assertEqual(conflict["supporting_evidence"]["field"], "title")
        self.assertEqual(conflict["opposing_evidence"]["field"], "abstract")
        self.assertGreaterEqual(conflict["supporting_evidence"]["start"], 0)

    def test_contradictory_none_claim_is_pending(self):
        assessments = copy.deepcopy(self.assessments)
        next(item for item in assessments["decisions"] if item["record_id"] == "G7")["relevance"] = "none"
        result = self.evaluate(assessments=assessments)
        row = next(row for row in result["screened_records"] if row["record_id"] == "G7")
        self.assertEqual((row["label"], row["decision_basis"]), ("pending", "contradictory_relevance_claim"))

    def test_nonfinite_or_boolean_confidence_is_not_used(self):
        for value in (float("nan"), float("inf"), True):
            assessments = copy.deepcopy(self.assessments)
            next(item for item in assessments["decisions"] if item["record_id"] == "G7")["confidence"] = value
            result = self.evaluate(assessments=assessments)
            row = next(row for row in result["screened_records"] if row["record_id"] == "G7")
            self.assertEqual(row["confidence"], 0.0)

    def test_no_required_facets_cannot_create_direct_keep(self):
        assessments = copy.deepcopy(self.assessments)
        assessments["criterion_set"]["required_facets"] = []
        result = self.evaluate(assessments=assessments)
        self.assertFalse(any(row["label"] == "keep" for row in result["screened_records"]))
        self.assertTrue(any(row["decision_basis"] == "no_required_facets_defined" for row in result["screened_records"]))

    def test_missing_assessments_are_honest_partial(self):
        case = copy.deepcopy(self.case)
        records, pool_path = GATE.candidate_pool(case)
        entries = GATE.indexed_records(records)
        criteria, output, rejected, changes, review = GATE.apply_gates("synthetic", entries, None)
        result = GATE.build_result(case, "case.json", None, output, criteria,
                                   rejected, changes, review, pool_path)
        self.assertEqual(result["status"]["state"], "partial")
        self.assertTrue(all(row["label"] == "pending" for row in result["screened_records"]))
        self.assertEqual(result["k_policy"]["effective_k"], 0)

    def test_empty_candidate_set_is_valid_partial(self):
        case = copy.deepcopy(self.case)
        case["candidates"] = []
        result = self.evaluate(case, {})
        self.assertEqual(result["summary"]["total_input_records"], 0)
        self.assertEqual(result["status"]["state"], "partial")
        self.assertEqual(result["top_k"], [])

    def test_duplicate_source_ids_get_stable_instance_suffix(self):
        case = copy.deepcopy(self.case)
        case["candidates"].append(copy.deepcopy(case["candidates"][0]))
        records, _ = GATE.candidate_pool(case)
        ids = [row[0] for row in GATE.indexed_records(records)]
        self.assertEqual(ids.count("G1"), 1)
        self.assertIn("G1~2", ids)

    def test_k_clamping_and_ties_are_explainable(self):
        case = copy.deepcopy(self.case)
        case["requested_top_k"] = 99
        result = self.evaluate(case)
        self.assertEqual(result["k_policy"]["requested_k"], 99)
        self.assertEqual(result["k_policy"]["effective_k"], 3)
        self.assertEqual(result["k_policy"]["unfilled_slots"], 96)
        ties = result["tie_groups"]
        self.assertTrue(any(set(group["record_ids"]) == {"G1", "G7"} for group in ties))
        case["requested_top_k"] = -2
        result = self.evaluate(case)
        self.assertEqual(result["k_policy"]["effective_k"], 0)
        self.assertIsNone(result["sensitivity_report"]["top_k_stability_ratio"])

    def test_shuffled_input_preserves_semantic_order(self):
        baseline = self.evaluate()
        shuffled = copy.deepcopy(self.case)
        shuffled["candidates"] = list(reversed(shuffled["candidates"]))
        result = self.evaluate(shuffled)
        baseline_order = [(row["record_id"], row["label"], row["priority_score"]) for row in baseline["screened_records"]]
        shuffled_order = [(row["record_id"], row["label"], row["priority_score"]) for row in result["screened_records"]]
        self.assertEqual(baseline_order, shuffled_order)
        self.assertEqual([row["record_id"] for row in baseline["top_k"]],
                         [row["record_id"] for row in result["top_k"]])

    def test_cli_determinism_and_malformed_json_failure(self):
        with tempfile.TemporaryDirectory() as tmp:
            tmp = Path(tmp)
            outputs = []
            for name in ("one", "two"):
                out = tmp / name
                cmd = [sys.executable, str(SCRIPT), "--case", str(ROOT / "examples/input/case.json"),
                       "--assessments", str(ROOT / "examples/input/assessments.json"),
                       "--work", str(tmp / (name + "-work")), "--output", str(out)]
                completed = subprocess.run(cmd, capture_output=True, text=True)
                self.assertEqual(completed.returncode, 0, completed.stderr)
                outputs.append(out)
            for filename in ("result.json", "criterion_ledger.json", "screening_report.md"):
                self.assertEqual((outputs[0] / filename).read_bytes(), (outputs[1] / filename).read_bytes())
            bad = tmp / "bad.json"
            bad.write_text("{not json", encoding="utf-8")
            completed = subprocess.run([sys.executable, str(SCRIPT), "--case", str(bad),
                                        "--work", str(tmp / "bad-work"), "--output", str(tmp / "bad-out")],
                                       capture_output=True, text=True)
            self.assertEqual(completed.returncode, 2)
            self.assertFalse((tmp / "bad-out" / "result.json").exists())
            mismatch = copy.deepcopy(self.assessments)
            mismatch["case_id"] = "wrong-case"
            mismatch_path = tmp / "mismatch.json"
            mismatch_path.write_text(json.dumps(mismatch), encoding="utf-8")
            completed = subprocess.run([sys.executable, str(SCRIPT), "--case", str(ROOT / "examples/input/case.json"),
                                        "--assessments", str(mismatch_path), "--work", str(tmp / "mismatch-work"),
                                        "--output", str(tmp / "mismatch-out")], capture_output=True, text=True)
            self.assertEqual(completed.returncode, 2)
            self.assertFalse((tmp / "mismatch-out" / "result.json").exists())


if __name__ == "__main__":
    unittest.main(verbosity=2)
