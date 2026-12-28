#!/usr/bin/env python3
"""Regression suite for the signal auditor; all fixtures are synthetic."""
import copy
import csv
import json
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "scripts" / "signal_audit.py"
EXAMPLE = ROOT / "example"


class SignalAuditorTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.base = Path(self.tmp.name)
        self.input = self.base / "input"
        self.work = self.base / "work"
        self.output = self.base / "output" / "result.json"
        shutil.copytree(EXAMPLE, self.input)
        self.conclusions = json.loads((self.input / "conclusions.json").read_text())

    def tearDown(self):
        self.tmp.cleanup()

    def command(self, stage, *extra):
        args = [sys.executable, str(SCRIPT), stage, "--case", str(self.input / "case.json"),
                "--task", str(self.input / "task.md"), "--work", str(self.work), "--output", str(self.output)]
        if stage == "analyze":
            args += ["--observations", str(self.input / "observations.csv"), "--paired", str(self.input / "paired.csv")]
        if stage == "finalize":
            args += ["--conclusions", str(self.input / "conclusions.json")]
        return subprocess.run(args + list(extra), capture_output=True, text=True)

    def pipeline(self):
        for stage in ("init", "analyze"):
            proc = self.command(stage)
            self.assertEqual(proc.returncode, 0, proc.stderr)
        proc = self.command("finalize")
        return proc

    def result(self):
        return json.loads(self.output.read_text())

    def test_success_and_determinism(self):
        self.assertEqual(self.pipeline().returncode, 0)
        first = self.output.read_bytes()
        first_analysis = (self.work / "analysis.json").read_bytes()
        self.assertEqual(self.pipeline().returncode, 0)
        self.assertEqual(first, self.output.read_bytes())
        self.assertEqual(first_analysis, (self.work / "analysis.json").read_bytes())
        result = self.result()
        self.assertEqual(result["analysis"]["paired_test"]["two_sided_p"], 0.0625)
        self.assertTrue(result["verification"]["checked_claim_count"] >= 1)

    def test_quantitative_claim_mismatch_rejected(self):
        self.conclusions["claims"] = [{
            "kind": "loo_point", "series_id": "curve_D", "x": 4,
            "expected_absolute_deviation": 999.0,
        }]
        (self.input / "conclusions.json").write_text(json.dumps(self.conclusions), encoding="utf-8")
        proc = self.pipeline()
        self.assertEqual(proc.returncode, 2)
        self.assertIn("claim_value_mismatch", proc.stderr)
        self.assertEqual(self.result()["status"], "partial")

    def test_valid_quantitative_claim_verified(self):
        self.conclusions["claims"] = [
            {"kind": "loo_point", "series_id": "curve_D", "x": 4, "expected_absolute_deviation": 5.0},
            {"kind": "paired_test", "expected_two_sided_p": 0.0625},
        ]
        (self.input / "conclusions.json").write_text(json.dumps(self.conclusions), encoding="utf-8")
        proc = self.pipeline()
        self.assertEqual(proc.returncode, 0, proc.stderr)
        verification = self.result()["verification"]
        self.assertEqual(verification["checked_claim_count"], 2)
        self.assertEqual(verification["failed_claim_count"], 0)

    def test_group_conflict_blocks_success(self):
        path = self.input / "observations.csv"
        with path.open() as handle:
            rows = list(csv.DictReader(handle))
        rows[0]["group_id"] = "other_group"
        with path.open("w", newline="") as handle:
            writer = csv.DictWriter(handle, fieldnames=rows[0].keys())
            writer.writeheader(); writer.writerows(rows)
        proc = self.pipeline()
        self.assertEqual(proc.returncode, 2)
        self.assertIn("series_group_conflict", proc.stderr)

    def test_unit_conflict_blocks_success(self):
        path = self.input / "observations.csv"
        with path.open() as handle:
            rows = list(csv.DictReader(handle))
        rows[0]["unit"] = "different_unit"
        with path.open("w", newline="") as handle:
            writer = csv.DictWriter(handle, fieldnames=rows[0].keys())
            writer.writeheader(); writer.writerows(rows)
        proc = self.pipeline()
        self.assertEqual(proc.returncode, 2)
        self.assertIn("unit_conflict", proc.stderr)

    def test_invalid_contract_default_cannot_hide_bad_config(self):
        case = json.loads((self.input / "case.json").read_text())
        case["audit"]["mad_multiplier"] = -1
        (self.input / "case.json").write_text(json.dumps(case), encoding="utf-8")
        proc = self.pipeline()
        self.assertEqual(proc.returncode, 2)
        self.assertIn("invalid_audit_parameter", proc.stderr)

    def test_missing_summary_rejected_without_stale_reuse(self):
        del self.conclusions["contract_fields"]["summary"]
        (self.input / "conclusions.json").write_text(json.dumps(self.conclusions), encoding="utf-8")
        proc = self.pipeline()
        self.assertEqual(proc.returncode, 2)
        self.assertIsNone(self.result().get("summary"))
        self.assertTrue(any("summary" in error for error in self.result()["validation_errors"]))

    def test_saturation_is_explicit_and_detected(self):
        case = json.loads((self.input / "case.json").read_text())
        case["audit"]["saturation"] = {"min": 0, "max": 25}
        (self.input / "case.json").write_text(json.dumps(case), encoding="utf-8")
        self.assertEqual(self.pipeline().returncode, 0)
        codes = [item["code"] for item in self.result()["analysis"]["qc"]]
        self.assertIn("explicit_saturation_limit_reached", codes)

    def test_duplicate_paired_rows_block_success(self):
        path = self.input / "paired.csv"
        lines = path.read_text().splitlines()
        path.write_text("\n".join(lines + [lines[1]]) + "\n")
        proc = self.pipeline()
        self.assertEqual(proc.returncode, 2)
        self.assertIn("duplicate_split_estimator", proc.stderr)

    def test_unknown_claim_kind_rejected(self):
        self.conclusions["claims"] = [{"kind": "invented_metric", "expected": 1}]
        (self.input / "conclusions.json").write_text(json.dumps(self.conclusions), encoding="utf-8")
        proc = self.pipeline()
        self.assertEqual(proc.returncode, 2)
        self.assertIn("unknown_claim_kind", proc.stderr)


if __name__ == "__main__":
    unittest.main(verbosity=2)
