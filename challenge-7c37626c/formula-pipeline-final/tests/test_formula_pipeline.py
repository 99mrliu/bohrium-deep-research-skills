#!/usr/bin/env python3
"""Regression tests for the fused source-forensics and derivation pipeline."""
from __future__ import annotations

import copy
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest

SKILL = Path(__file__).resolve().parents[1]
SCRIPTS = SKILL / "scripts"
FIXTURE = SKILL / "examples" / "fixture"
sys.path.insert(0, str(SCRIPTS))

from expr import ExpressionError, canonical  # noqa: E402
from derivation_core import check_steps, validate_derivation  # noqa: E402


class FormulaPipelineTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(prefix="formula-final-test-")
        self.root = Path(self.temp.name)

    def tearDown(self):
        self.temp.cleanup()

    def run_pipeline(self, name="main", mutate_analysis=None):
        root = self.root / name
        shutil.copytree(FIXTURE / "input", root / "input")
        analysis = json.loads((FIXTURE / "analysis.json").read_text(encoding="utf-8"))
        if mutate_analysis:
            mutate_analysis(analysis)
        (root / "analysis.json").write_text(json.dumps(analysis, ensure_ascii=False), encoding="utf-8")
        env = dict(os.environ, PYTHONDONTWRITEBYTECODE="1")
        commands = [
            [sys.executable, "-B", str(SCRIPTS / "bootstrap.py"), "--input-dir", str(root / "input"),
             "--work-dir", str(root / "work"), "--output-dir", str(root / "output")],
            [sys.executable, "-B", str(SCRIPTS / "mathml_forensics.py"), "--manifest", str(root / "work/bootstrap_manifest.json")],
            [sys.executable, "-B", str(SCRIPTS / "finalize.py"), "--manifest", str(root / "work/bootstrap_manifest.json"),
             "--catalog", str(root / "work/formula_catalog.json"), "--analysis", str(root / "analysis.json")],
        ]
        for command in commands:
            completed = subprocess.run(command, capture_output=True, text=True, env=env)
            if completed.returncode:
                return completed, root
        return completed, root

    def test_safe_xml_txt_content_detection_and_exact_pipeline(self):
        completed, root = self.run_pipeline()
        self.assertEqual(completed.returncode, 0, completed.stderr)
        result = json.loads((root / "output/result.json").read_text())
        self.assertEqual(result["status"], "success")
        self.assertEqual(result["recomputation"]["verdict_counts"]["exact_verified"], 4)
        self.assertEqual(result["recomputation"]["steps"][-1]["samples"][0]["value"], "0")
        report = (root / "output/formula_report.md").read_text()
        self.assertIn("EXACT_VERIFIED", report)
        self.assertNotIn("No derivation was claimed", report)

    def test_actual_runtime_xml_suffix_still_supported(self):
        def mutate(analysis):
            analysis["derivation"] = None
        completed, root = self.run_pipeline("xml-suffix", mutate)
        self.assertEqual(completed.returncode, 0, completed.stderr)
        for old, new in (("publisher-source.xml.txt", "publisher-source.xml"),
                         ("source-formulas.xml.txt", "source-formulas.xml")):
            (root / "input/artifacts" / old).rename(root / "input/artifacts" / new)
        case_path = root / "input/case.json"
        case = json.loads(case_path.read_text())
        for artifact in case["artifacts"]:
            artifact["path"] = artifact["path"].replace(".xml.txt", ".xml")
        case_path.write_text(json.dumps(case), encoding="utf-8")
        analysis_path = root / "analysis.json"
        analysis = json.loads(analysis_path.read_text())
        analysis["derivation"] = None
        analysis_path.write_text(json.dumps(analysis).replace(".xml.txt", ".xml"), encoding="utf-8")
        env = dict(os.environ, PYTHONDONTWRITEBYTECODE="1")
        for script, extra in (("bootstrap.py", ["--input-dir", str(root / "input"), "--work-dir", str(root / "work2"), "--output-dir", str(root / "output2")]),
                              ("mathml_forensics.py", ["--manifest", str(root / "work2/bootstrap_manifest.json")]),
                              ("finalize.py", ["--manifest", str(root / "work2/bootstrap_manifest.json"), "--catalog", str(root / "work2/formula_catalog.json"), "--analysis", str(root / "analysis.json")])):
            done = subprocess.run([sys.executable, "-B", str(SCRIPTS / script)] + extra, capture_output=True, text=True, env=env)
            self.assertEqual(done.returncode, 0, done.stderr)
        catalog = json.loads((root / "output2/formula_catalog.json").read_text())
        self.assertEqual(catalog["formula_count"], 5)

    def test_wrong_rewrite_is_valid_partial_not_success(self):
        def mutate(analysis):
            analysis["derivation"]["steps"][-1]["expression"] = "1/2*3 + 1/2*1 + 2*1"
        completed, root = self.run_pipeline("wrong", mutate)
        self.assertEqual(completed.returncode, 0, completed.stderr)
        result = json.loads((root / "output/result.json").read_text())
        self.assertEqual(result["status"], "partial")
        self.assertEqual(result["recomputation"]["verdict_counts"]["violated"], 1)

    def test_missing_nonzero_guard_blocks(self):
        def mutate(analysis):
            analysis["derivation"]["steps"][1]["guards"] = []
        completed, root = self.run_pipeline("guard", mutate)
        self.assertEqual(completed.returncode, 0, completed.stderr)
        result = json.loads((root / "output/result.json").read_text())
        self.assertEqual(result["status"], "partial")
        self.assertEqual(result["recomputation"]["verdict_counts"]["blocked"], 3)
        self.assertEqual(result["recomputation"]["steps"][1]["verdict"], "blocked")

    def test_unknown_derivation_source_fails_closed(self):
        def mutate(analysis):
            analysis["derivation"]["steps"][0]["source"]["formula_id"] = "FABRICATED"
        completed, root = self.run_pipeline("source", mutate)
        self.assertNotEqual(completed.returncode, 0)
        result = json.loads((root / "output/result.json").read_text())
        self.assertEqual(result["status"], "failed")
        self.assertTrue(any("unknown formula_id" in x for x in result["uncertainties"]))

    def test_nonfinite_and_invalid_expression_rejected(self):
        with self.assertRaises(ExpressionError):
            canonical("1/0")
        derivation = json.loads((FIXTURE / "analysis.json").read_text())["derivation"]
        validate_derivation(derivation, derivation["case_id"])
        derivation["samples"][0]["values"]["V"] = "nan"
        with self.assertRaises(ValueError):
            validate_derivation(derivation, derivation["case_id"])

    def test_identifier_occurrence_is_not_definition(self):
        def mutate(analysis):
            analysis["variable_definitions"] = [x for x in analysis["variable_definitions"] if x["symbol"] != "δ"]
        completed, root = self.run_pipeline("delta", mutate)
        self.assertEqual(completed.returncode, 0, completed.stderr)
        result = json.loads((root / "output/result.json").read_text())
        self.assertEqual(result["status"], "partial")
        self.assertTrue(any("lack agent-authored definitions" in x for x in result["uncertainties"]))

    def test_no_formula_never_uses_supplied_derivation(self):
        root = self.root / "missing"
        (root / "input").mkdir(parents=True)
        (root / "input/artifacts").mkdir()
        (root / "input/artifacts/note.txt").write_text("SYNTHETIC prose only", encoding="utf-8")
        (root / "input/task.md").write_text("SYNTHETIC no formula", encoding="utf-8")
        case = json.loads((FIXTURE / "input/case.json").read_text())
        case["artifacts"] = [{"path": "artifacts/note.txt"}]
        (root / "input/case.json").write_text(json.dumps(case), encoding="utf-8")
        analysis = json.loads((FIXTURE / "analysis.json").read_text())
        analysis["variable_definitions"] = []
        analysis["formula_explanations"] = []
        (root / "analysis.json").write_text(json.dumps(analysis), encoding="utf-8")
        env = dict(os.environ, PYTHONDONTWRITEBYTECODE="1")
        for script, extra in (("bootstrap.py", ["--input-dir", str(root / "input"), "--work-dir", str(root / "work"), "--output-dir", str(root / "output")]),
                              ("mathml_forensics.py", ["--manifest", str(root / "work/bootstrap_manifest.json")]),
                              ("finalize.py", ["--manifest", str(root / "work/bootstrap_manifest.json"), "--catalog", str(root / "work/formula_catalog.json"), "--analysis", str(root / "analysis.json")])):
            done = subprocess.run([sys.executable, "-B", str(SCRIPTS / script)] + extra, capture_output=True, text=True, env=env)
            self.assertEqual(done.returncode, 0, done.stderr)
        result = json.loads((root / "output/result.json").read_text())
        self.assertEqual(result["status"], "insufficient_evidence")
        self.assertFalse(result["recomputation"]["steps"])


if __name__ == "__main__":
    unittest.main()
