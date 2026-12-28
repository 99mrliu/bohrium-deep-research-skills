#!/usr/bin/env python3
"""Regression suite for the causal verifier; all fixtures are synthetic."""
import copy
import hashlib
import json
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "scripts" / "adjudicate.py"
EXAMPLE = ROOT / "examples"


class CausalVerifierTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.base = Path(self.tmp.name)
        self.input = self.base / "input"
        self.work = self.base / "work"
        self.output = self.base / "output"
        shutil.copytree(EXAMPLE, self.input)
        self.case = json.loads((self.input / "case.json").read_text())
        self.review = json.loads((self.input / "review.json").read_text())

    def tearDown(self):
        self.tmp.cleanup()

    def run_review(self, review, name="run"):
        work = self.base / name / "work"
        output = self.base / name / "output"
        review_path = self.base / name / "review.json"
        review_path.parent.mkdir(parents=True, exist_ok=True)
        review_path.write_text(json.dumps(review, ensure_ascii=False), encoding="utf-8")
        return subprocess.run([
            sys.executable, str(SCRIPT), "adjudicate", "--case", str(self.input / "case.json"),
            "--review", str(review_path), "--input-dir", str(self.input),
            "--work-dir", str(work), "--output-dir", str(output),
        ], capture_output=True, text=True)

    def load_result(self, name="run"):
        return json.loads((self.base / name / "output" / "result.json").read_text())

    def test_success_and_stable_hashes(self):
        first = self.run_review(self.review, "first")
        second = self.run_review(self.review, "second")
        self.assertEqual(first.returncode, 0, first.stderr)
        self.assertEqual(second.returncode, 0, second.stderr)
        a = self.load_result("first")
        b = self.load_result("second")
        self.assertEqual(a, b)
        self.assertTrue(all(item.get("sha256") for item in a["sources"]))
        self.assertEqual(a["experimental_plan"][0]["id"], "Q-HIGH")

    def test_stale_source_hash_rejected(self):
        self.review["observations"][0]["source"]["expected_sha256"] = "0" * 64
        proc = self.run_review(self.review)
        self.assertEqual(proc.returncode, 2)
        result = self.load_result()
        self.assertEqual(result["status"], "partial")
        self.assertIn("source_hash_mismatch", proc.stderr)

    def test_nonexistent_json_pointer_rejected(self):
        self.review["observations"][0]["source"]["locator"] = "$.materials.does_not_exist"
        proc = self.run_review(self.review)
        self.assertEqual(proc.returncode, 2)
        self.assertIn("locator_not_resolvable", proc.stderr)

    def test_source_hash_verified_for_nested_pointer(self):
        source = self.review["observations"][0]["source"]
        source["locator"] = "/materials/run_log/0/reference_delta_mm"
        source["expected_sha256"] = hashlib.sha256((self.input / "case.json").read_bytes()).hexdigest()
        proc = self.run_review(self.review)
        self.assertEqual(proc.returncode, 0, proc.stderr)
        source_row = next(item for item in self.load_result()["sources"] if item["file"] == "case.json")
        self.assertEqual(source_row["locator_semantics"], "json_pointer_resolved")

    def test_prediction_without_observable_content_rejected(self):
        self.review["checks"][0]["predictions"] = {"H1": "more likely", "H2": "less likely"}
        proc = self.run_review(self.review)
        self.assertEqual(proc.returncode, 2)
        self.assertIn("non_observable_prediction", proc.stderr)

    def test_prediction_graph_reports_every_distinguished_pair(self):
        self.review["candidates"].append({
            "id": "H3", "statement": "A third observable alternative",
            "support_ids": [], "oppose_ids": [], "untested_assumptions": ["No direct support supplied"],
        })
        self.review["checks"][0]["predictions"]["H3"] = "Reference delta remains within 0.03 mm while response shift rises."
        self.review["checks"][1]["predictions"]["H3"] = self.review["checks"][1]["predictions"]["H2"]
        proc = self.run_review(self.review)
        self.assertEqual(proc.returncode, 0, proc.stderr)
        result = self.load_result()
        self.assertIn("H3", result["evidence_and_risks"]["candidates_without_support"])
        self.assertEqual(result["experimental_plan"][0]["discrimination"]["distinguished_pair_count"], 3)

    def test_unsupported_contract_shape_is_partial(self):
        self.case["output_contract"] = {"opaque": "not a field list"}
        (self.input / "case.json").write_text(json.dumps(self.case), encoding="utf-8")
        proc = self.run_review(self.review)
        self.assertEqual(proc.returncode, 2)
        self.assertEqual(self.load_result()["status"], "partial")

    def test_missing_cost_and_confirmation_fail_closed(self):
        self.review["checks"][0]["cost"] = 0
        self.review["checks"][0]["required_confirmation"] = True
        proc = self.run_review(self.review)
        self.assertEqual(proc.returncode, 2)
        self.assertIn("invalid_cost", proc.stderr)
        self.assertIn("missing_required_confirmation", proc.stderr)

    def test_no_discriminating_action_fails_closed(self):
        for check in self.review["checks"]:
            check["predictions"]["H2"] = check["predictions"]["H1"]
        proc = self.run_review(self.review)
        self.assertEqual(proc.returncode, 2)
        self.assertIn("no_discriminating_action", proc.stderr)

    def test_broken_review_is_unable(self):
        review_path = self.base / "broken.json"
        review_path.write_text("{", encoding="utf-8")
        proc = subprocess.run([
            sys.executable, str(SCRIPT), "adjudicate", "--case", str(self.input / "case.json"),
            "--review", str(review_path), "--input-dir", str(self.input),
            "--work-dir", str(self.work), "--output-dir", str(self.output),
        ], capture_output=True, text=True)
        self.assertEqual(proc.returncode, 3)
        result = json.loads((self.output / "result.json").read_text())
        self.assertEqual(result["status"], "unable_to_determine")


if __name__ == "__main__":
    unittest.main(verbosity=2)
