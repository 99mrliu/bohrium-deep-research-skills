#!/usr/bin/env python3
"""Regression tests for result.json delivery; fixture geometry is synthetic."""
from __future__ import annotations

import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

BUNDLE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BUNDLE / "examples"))
from generate_case import make_case


class DeliveryContractTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(prefix="xrd-contract-test-")
        self.root = Path(self.tmp.name)
        self.case = self.root / "case"
        make_case(self.case, ["name-1"])
        self.artifacts = self.root / "artifacts"
        proc = subprocess.run(
            [sys.executable, "-X", "utf8", str(BUNDLE / "fix_figure.py"),
             str(self.case), str(self.artifacts)],
            capture_output=True, text=True, timeout=120,
        )
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertEqual({p.name for p in self.artifacts.iterdir()},
                         {"figure.svg", "figure.png", "issues.json"})
        self.contract = json.loads((BUNDLE / "examples" / "result_case.json").read_text(encoding="utf-8"))

    def tearDown(self):
        self.tmp.cleanup()

    def run_contract(self, case, output, *extra):
        return subprocess.run(
            [sys.executable, "-X", "utf8", str(BUNDLE / "scripts" / "result_contract.py"),
             str(case), "--artifacts-dir", str(self.artifacts),
             "--output-dir", str(output), *extra],
            capture_output=True, text=True, timeout=30,
        )

    def write_case(self, value, name="case.json"):
        path = self.root / name
        path.write_text(json.dumps(value, ensure_ascii=False), encoding="utf-8")
        return path

    def test_complete_delivery_preserves_artifact_bytes(self):
        case_path = self.write_case(self.contract)
        output = self.root / "delivery"
        proc = self.run_contract(case_path, output)
        self.assertEqual(proc.returncode, 0, proc.stderr)
        result = json.loads((output / "result.json").read_text(encoding="utf-8"))
        self.assertEqual(result["case_id"], "synthetic-public-contract-01")
        self.assertEqual(result["status"], "complete")
        self.assertTrue(result["complete"])
        self.assertEqual(result["errors"], [])
        self.assertEqual(set(result), set(self.contract["output_contract"]["properties"]))
        for field, filename in (("figure_svg", "figure.svg"),
                                ("figure_png", "figure.png"),
                                ("issues_json", "issues.json")):
            self.assertEqual(result[field], filename)
            self.assertEqual((output / filename).read_bytes(),
                             (self.artifacts / filename).read_bytes())

    def test_missing_artifact_is_honest_partial(self):
        (self.artifacts / "figure.png").unlink()
        case_path = self.write_case(self.contract)
        output = self.root / "delivery"
        proc = self.run_contract(case_path, output)
        self.assertEqual(proc.returncode, 2, proc.stderr)
        result = json.loads((output / "result.json").read_text(encoding="utf-8"))
        self.assertEqual(result["case_id"], "synthetic-public-contract-01")
        self.assertEqual(result["status"], "partial")
        self.assertFalse(result["complete"])
        self.assertIn("figure.png", result["figure_png"])
        self.assertTrue(any("figure_png" in message for message in result["errors"]))
        self.assertFalse((output / "figure.png").exists())

    def test_forced_partial_records_reason_without_claiming_success(self):
        case_path = self.write_case(self.contract)
        output = self.root / "delivery"
        proc = self.run_contract(case_path, output, "--partial", "--error", "visual review failed")
        self.assertEqual(proc.returncode, 2, proc.stderr)
        result = json.loads((output / "result.json").read_text(encoding="utf-8"))
        self.assertEqual(result["status"], "partial")
        self.assertFalse(result["complete"])
        self.assertIn("visual review failed", result["errors"])

    def test_declared_nested_paths_and_list_contract(self):
        value = {
            "case_id": "list-contract-01",
            "output_contract": [
                {"name": "svg", "path": "vector/editable.svg", "required": True},
                {"name": "png", "path": "preview/raster.png", "required": True},
                {"name": "issues", "path": "audit/issues.json", "required": True},
                {"name": "status", "required": True},
                {"name": "errors", "required": True},
            ],
        }
        case_path = self.write_case(value)
        output = self.root / "delivery"
        proc = self.run_contract(case_path, output)
        self.assertEqual(proc.returncode, 0, proc.stderr)
        result = json.loads((output / "result.json").read_text(encoding="utf-8"))
        self.assertEqual(result["case_id"], "list-contract-01")
        self.assertEqual(result["svg"], "vector/editable.svg")
        self.assertEqual(result["png"], "preview/raster.png")
        self.assertEqual(result["issues"], "audit/issues.json")
        self.assertTrue((output / "vector/editable.svg").is_file())
        self.assertTrue((output / "preview/raster.png").is_file())
        self.assertTrue((output / "audit/issues.json").is_file())

    def test_unsafe_declared_path_fails_without_escape(self):
        value = json.loads(json.dumps(self.contract))
        value["output_contract"]["properties"]["figure_svg"]["path"] = "../escape.svg"
        case_path = self.write_case(value)
        output = self.root / "delivery"
        proc = self.run_contract(case_path, output)
        self.assertNotEqual(proc.returncode, 0)
        self.assertFalse((self.root / "escape.svg").exists())


if __name__ == "__main__":
    unittest.main(verbosity=2)
