#!/usr/bin/env python3
"""Failure-first regressions for the second-round completeness release."""
from __future__ import annotations

import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest
import xml.etree.ElementTree as ET

SKILL = Path(__file__).resolve().parents[1]
SCRIPTS = SKILL / "scripts"
FIXTURE = SKILL / "examples" / "fixture"
sys.path.insert(0, str(SCRIPTS))

from mathml_forensics import Converter  # noqa: E402


class R2CompletenessTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(prefix="formula-r2-test-")
        self.root = Path(self.temp.name)

    def tearDown(self):
        self.temp.cleanup()

    def run_commands(self, root, commands):
        env = dict(os.environ, PYTHONDONTWRITEBYTECODE="1")
        for command in commands:
            done = subprocess.run(command, capture_output=True, text=True, env=env)
            if done.returncode:
                return done
        return done

    def pipeline(self, name="main", mutate_analysis=None):
        root = self.root / name
        shutil.copytree(FIXTURE / "input", root / "input")
        analysis = json.loads((FIXTURE / "analysis.json").read_text(encoding="utf-8"))
        if mutate_analysis:
            mutate_analysis(analysis)
        (root / "analysis.json").write_text(json.dumps(analysis, ensure_ascii=False), encoding="utf-8")
        commands = [
            [sys.executable, "-B", str(SCRIPTS / "bootstrap.py"), "--input-dir", str(root / "input"),
             "--work-dir", str(root / "work"), "--output-dir", str(root / "output")],
            [sys.executable, "-B", str(SCRIPTS / "mathml_forensics.py"), "--manifest", str(root / "work/bootstrap_manifest.json")],
            [sys.executable, "-B", str(SCRIPTS / "finalize.py"), "--manifest", str(root / "work/bootstrap_manifest.json"),
             "--catalog", str(root / "work/formula_catalog.json"), "--analysis", str(root / "analysis.json")],
        ]
        return self.run_commands(root, commands), root

    def test_fabricated_source_explicit_quote_is_rejected(self):
        def mutate(analysis):
            analysis["variable_definitions"][0]["evidence_text"] = "FABRICATED QUOTE NOT IN SOURCE"
        done, root = self.pipeline("fabricated", mutate)
        self.assertNotEqual(done.returncode, 0, done.stdout + done.stderr)
        result = json.loads((root / "output/result.json").read_text())
        self.assertEqual(result["status"], "failed")
        self.assertTrue(any("evidence_text" in x for x in result["uncertainties"]))

    def test_explanation_reference_and_locator_must_identify_same_formula(self):
        def mutate(analysis):
            explanation = analysis["formula_explanations"][0]
            explanation["source_locator"]["source_id"] = "eq-residual"
            explanation["source_locator"]["xpath"] = "/article[1]/body[1]/disp-formula[2]/math[1]"
        done, root = self.pipeline("locator", mutate)
        self.assertNotEqual(done.returncode, 0, done.stdout + done.stderr)
        result = json.loads((root / "output/result.json").read_text())
        self.assertEqual(result["status"], "failed")
        self.assertTrue(any("different formula" in x for x in result["uncertainties"]))

    def test_contract_payload_type_is_validated(self):
        def mutate(analysis):
            analysis["contract_payload"]["answer"] = 123
        done, root = self.pipeline("contract", mutate)
        self.assertNotEqual(done.returncode, 0, done.stdout + done.stderr)
        result = json.loads((root / "output/result.json").read_text())
        self.assertEqual(result["status"], "failed")
        self.assertTrue(any("answer" in x and "string" in x for x in result["uncertainties"]))

    def test_numeric_substitution_and_unit_check_are_executed(self):
        def mutate(analysis):
            analysis["numeric_checks"] = [{
                "id": "rate-substitution",
                "formula_id": "F1",
                "values": {"V": "2", "K": "3", "S": "1", "v": "1/2"},
                "expected_value": "1/2",
                "input_units": {"V": "1", "K": "1", "S": "1", "v": "1"},
                "expected_unit": "1",
            }]
        done, root = self.pipeline("numeric", mutate)
        self.assertEqual(done.returncode, 0, done.stdout + done.stderr)
        result = json.loads((root / "output/result.json").read_text())
        self.assertIn("numeric_verification", result)
        self.assertEqual(result["numeric_verification"]["checks"][0]["status"], "verified")
        self.assertEqual(result["numeric_verification"]["checks"][0]["exact_value"], "1/2")
        self.assertTrue((root / "output/numeric_check.json").is_file())

    def test_analysis_scaffold_covers_formulas_symbols_and_contract(self):
        root = self.root / "scaffold"
        shutil.copytree(FIXTURE / "input", root / "input")
        commands = [
            [sys.executable, "-B", str(SCRIPTS / "bootstrap.py"), "--input-dir", str(root / "input"),
             "--work-dir", str(root / "work"), "--output-dir", str(root / "output")],
            [sys.executable, "-B", str(SCRIPTS / "mathml_forensics.py"), "--manifest", str(root / "work/bootstrap_manifest.json")],
            [sys.executable, "-B", str(SCRIPTS / "scaffold_analysis.py"), "--manifest", str(root / "work/bootstrap_manifest.json"),
             "--catalog", str(root / "work/formula_catalog.json"), "--output", str(root / "analysis_skeleton.json")],
        ]
        done = self.run_commands(root, commands)
        self.assertEqual(done.returncode, 0, done.stdout + done.stderr)
        skeleton = json.loads((root / "analysis_skeleton.json").read_text())
        self.assertEqual({x["symbol"] for x in skeleton["variable_definitions"]},
                         {"E", "k", "m", "c", "β", "Q", "i", "x", "λ", "δ", "V", "K", "S", "v"})
        self.assertEqual(len(skeleton["formula_explanations"]), 3)
        self.assertIn("answer", skeleton["contract_payload"])
        workplan = json.loads((root / "work/workplan.json").read_text())
        self.assertEqual(workplan["formula_count"], 5)
        self.assertGreaterEqual(len(workplan["required_fields"]), 9)

    def test_non_xml_text_with_less_than_is_not_a_parse_failure(self):
        root = self.root / "plain"
        (root / "input/artifacts").mkdir(parents=True)
        (root / "input/artifacts/note.txt").write_text("The inequality a < b is prose, not XML.", encoding="utf-8")
        (root / "input/task.md").write_text("SYNTHETIC no formula", encoding="utf-8")
        case = json.loads((FIXTURE / "input/case.json").read_text())
        case["case_id"] = "plain-text"
        case["artifacts"] = [{"path": "artifacts/note.txt", "media_type": "text/plain"}]
        (root / "input/case.json").write_text(json.dumps(case), encoding="utf-8")
        commands = [
            [sys.executable, "-B", str(SCRIPTS / "bootstrap.py"), "--input-dir", str(root / "input"),
             "--work-dir", str(root / "work"), "--output-dir", str(root / "output")],
            [sys.executable, "-B", str(SCRIPTS / "mathml_forensics.py"), "--manifest", str(root / "work/bootstrap_manifest.json")],
        ]
        done = self.run_commands(root, commands)
        self.assertEqual(done.returncode, 0, done.stdout + done.stderr)
        manifest = json.loads((root / "work/bootstrap_manifest.json").read_text())
        self.assertFalse(manifest["artifacts"][0]["xml"]["parse_error"])
        self.assertEqual(manifest["early_status"], "insufficient_evidence")

    def test_mathvariant_and_string_nodes_are_lossless(self):
        xml = '<math xmlns="http://www.w3.org/1998/Math/MathML"><mrow><mi mathvariant="bold">x</mi><mo>=</mo><ms><mi>hello</mi><mi>world</mi></ms></mrow></math>'
        converter = Converter("/article[1]/math[1]")
        latex = converter.convert(ET.fromstring(xml))
        self.assertIn(r"\mathbf{x}", latex)
        self.assertIn(r"\text{helloworld}", latex)
        self.assertFalse(any(x["code"] == "unknown_mathml_node" for x in converter.warnings))

    def test_formula_context_candidates_are_source_located(self):
        root = self.root / "context"
        (root / "input/artifacts").mkdir(parents=True)
        (root / "input/artifacts/source.xml").write_text(
            '<article><body><sec id="s1"><p id="p1">Here v is the speed and t is time.</p>'
            '<disp-formula id="F1"><label>(1)</label><math xmlns="http://www.w3.org/1998/Math/MathML">'
            '<mrow><mi>v</mi><mo>=</mo><mi>a</mi><mo>⁢</mo><mi>t</mi></mrow></math></disp-formula>'
            '<p id="p2">The acceleration a is constant.</p></sec></body></article>', encoding="utf-8")
        (root / "input/task.md").write_text("SYNTHETIC context", encoding="utf-8")
        case = json.loads((FIXTURE / "input/case.json").read_text())
        case["case_id"] = "context"
        case["artifacts"] = [{"path": "artifacts/source.xml", "media_type": "application/xml"}]
        (root / "input/case.json").write_text(json.dumps(case), encoding="utf-8")
        commands = [
            [sys.executable, "-B", str(SCRIPTS / "bootstrap.py"), "--input-dir", str(root / "input"),
             "--work-dir", str(root / "work"), "--output-dir", str(root / "output")],
            [sys.executable, "-B", str(SCRIPTS / "mathml_forensics.py"), "--manifest", str(root / "work/bootstrap_manifest.json")],
        ]
        done = self.run_commands(root, commands)
        self.assertEqual(done.returncode, 0, done.stdout + done.stderr)
        catalog = json.loads((root / "work/formula_catalog.json").read_text())
        formula = catalog["formulas"][0]
        self.assertEqual(formula["formula_number"], "(1)")
        self.assertTrue(formula["context_candidates"])
        self.assertTrue(any("speed" in x["text"] for x in formula["context_candidates"]))
        self.assertTrue(all(x["xpath"] and x["text_sha256"] for x in formula["context_candidates"]))

    def test_external_jats_doctype_is_allowed_but_entity_is_rejected(self):
        root = self.root / "doctype"
        (root / "input/artifacts").mkdir(parents=True)
        source = root / "input/artifacts/source.xml"
        source.write_text('<!DOCTYPE article PUBLIC "-//NLM//DTD JATS (Z39.96) Journal Article DTD v1.0d1//EN" "http://jats.nlm.nih.gov/archiving/DTD/JATS/jats.dtd">'
                          '<article><body><disp-formula id="F1"><label>(1)</label>'
                          '<math xmlns="http://www.w3.org/1998/Math/MathML"><mi>x</mi><mo>=</mo><mn>1</mn></math>'
                          '</disp-formula></body></article>', encoding="utf-8")
        (root / "input/task.md").write_text("SYNTHETIC DOCTYPE", encoding="utf-8")
        case = json.loads((FIXTURE / "input/case.json").read_text())
        case["case_id"] = "doctype"
        case["artifacts"] = [{"path": "artifacts/source.xml", "media_type": "application/xml"}]
        (root / "input/case.json").write_text(json.dumps(case), encoding="utf-8")
        commands = [
            [sys.executable, "-B", str(SCRIPTS / "bootstrap.py"), "--input-dir", str(root / "input"),
             "--work-dir", str(root / "work"), "--output-dir", str(root / "output")],
            [sys.executable, "-B", str(SCRIPTS / "mathml_forensics.py"), "--manifest", str(root / "work/bootstrap_manifest.json")],
        ]
        done = self.run_commands(root, commands)
        self.assertEqual(done.returncode, 0, done.stdout + done.stderr)
        catalog = json.loads((root / "work/formula_catalog.json").read_text())
        self.assertEqual(catalog["formula_count"], 1)
        source.write_text('<!DOCTYPE article [<!ENTITY danger "expanded">]><article>&danger;</article>', encoding="utf-8")
        done = self.run_commands(root, [
            [sys.executable, "-B", str(SCRIPTS / "bootstrap.py"), "--input-dir", str(root / "input"),
             "--work-dir", str(root / "work-entity"), "--output-dir", str(root / "output-entity")],
            [sys.executable, "-B", str(SCRIPTS / "mathml_forensics.py"), "--manifest", str(root / "work-entity/bootstrap_manifest.json")],
        ])
        self.assertNotEqual(done.returncode, 0)

    def test_numeric_unit_mismatch_is_a_valid_partial_finding(self):
        def mutate(analysis):
            analysis["numeric_checks"] = [{
                "id": "wrong-unit", "formula_id": "F1",
                "values": {"V": "2", "K": "3", "S": "1", "v": "1/2"},
                "expected_value": "1/2", "input_units": {"V": "m", "K": "s", "S": "s", "v": "m"},
                "expected_unit": "kg",
            }]
        done, root = self.pipeline("unit", mutate)
        self.assertEqual(done.returncode, 0, done.stdout + done.stderr)
        result = json.loads((root / "output/result.json").read_text())
        self.assertEqual(result["status"], "partial")
        self.assertEqual(result["numeric_verification"]["checks"][0]["status"], "violated")

    def test_unknown_numeric_formula_fails_closed(self):
        def mutate(analysis):
            analysis["numeric_checks"] = [{"id": "bad-ref", "formula_id": "FABRICATED", "values": {}}]
        done, root = self.pipeline("numeric-ref", mutate)
        self.assertNotEqual(done.returncode, 0, done.stdout + done.stderr)
        result = json.loads((root / "output/result.json").read_text())
        self.assertEqual(result["status"], "failed")

    def test_structure_hash_ignores_tail_outside_formula(self):
        root = self.root / "tail"
        shutil.copytree(FIXTURE / "input", root / "input")
        subset = root / "input/artifacts/source-formulas.xml.txt"
        subset.write_text(subset.read_text().replace("</math>", "</math>different outside tail"), encoding="utf-8")
        commands = [
            [sys.executable, "-B", str(SCRIPTS / "bootstrap.py"), "--input-dir", str(root / "input"),
             "--work-dir", str(root / "work"), "--output-dir", str(root / "output")],
            [sys.executable, "-B", str(SCRIPTS / "mathml_forensics.py"), "--manifest", str(root / "work/bootstrap_manifest.json")],
        ]
        done = self.run_commands(root, commands)
        self.assertEqual(done.returncode, 0, done.stdout + done.stderr)
        catalog = json.loads((root / "work/formula_catalog.json").read_text())
        self.assertFalse(catalog["comparison"]["structure_mismatches_for_same_source_id"])


if __name__ == "__main__":
    unittest.main()
