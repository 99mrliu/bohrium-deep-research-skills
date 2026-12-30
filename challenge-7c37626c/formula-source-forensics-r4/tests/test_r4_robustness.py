#!/usr/bin/env python3
"""Failure-first regressions for partial delivery and numeric/MathML robustness."""
from __future__ import annotations

from fractions import Fraction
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

from numeric_core import NumericError, evaluate, mathml_ast  # noqa: E402
from units import UnitError, parse_unit  # noqa: E402


class R4RobustnessTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(prefix="formula-r4-test-")
        self.root = Path(self.temp.name)

    def tearDown(self):
        self.temp.cleanup()

    def test_scaffold_only_finalizes_honest_partial(self):
        root = self.root / "scaffold-only"
        shutil.copytree(FIXTURE / "input", root / "input")
        env = dict(os.environ, PYTHONDONTWRITEBYTECODE="1")
        commands = [
            [sys.executable, "-B", str(SCRIPTS / "bootstrap.py"),
             "--input-dir", str(root / "input"), "--work-dir", str(root / "work"),
             "--output-dir", str(root / "output")],
            [sys.executable, "-B", str(SCRIPTS / "mathml_forensics.py"),
             "--manifest", str(root / "work/bootstrap_manifest.json")],
            [sys.executable, "-B", str(SCRIPTS / "scaffold_analysis.py"),
             "--manifest", str(root / "work/bootstrap_manifest.json"),
             "--catalog", str(root / "work/formula_catalog.json"),
             "--output", str(root / "analysis.json")],
            [sys.executable, "-B", str(SCRIPTS / "finalize.py"),
             "--manifest", str(root / "work/bootstrap_manifest.json"),
             "--catalog", str(root / "work/formula_catalog.json"),
             "--analysis", str(root / "analysis.json")],
        ]
        done = None
        for command in commands:
            done = subprocess.run(command, capture_output=True, text=True, env=env)
            if done.returncode:
                break
        self.assertIsNotNone(done)
        self.assertEqual(done.returncode, 0, done.stdout + done.stderr)
        result = json.loads((root / "output/result.json").read_text(encoding="utf-8"))
        self.assertEqual(result["status"], "partial")
        self.assertTrue(result["validation"]["required_fields_present"])
        self.assertEqual(result["validation"]["errors"], [])
        self.assertTrue(any("explanation is empty" in item for item in result["validation"]["issues"]))
        self.assertEqual(result["recomputation"]["status"], "not_performed")
        self.assertTrue(all(item["origin"] == "not_reported" for item in result["variable_definitions"]))

    def test_si_prefixes_in_real_public_context_preserve_dimensions(self):
        # ms, mM and mV occur in the bundled real-public PLOS source context.
        self.assertEqual(parse_unit("ms"), parse_unit("s"))
        self.assertEqual(parse_unit("mM"), parse_unit("mol/L"))
        self.assertEqual(parse_unit("mV"), parse_unit("V"))
        self.assertEqual(parse_unit("nA"), parse_unit("A"))
        self.assertEqual(parse_unit("µM"), parse_unit("mol/L"))
        self.assertEqual(parse_unit("mmol"), parse_unit("mol"))

    def test_unit_subtraction_requires_matching_dimensions(self):
        self.assertEqual(parse_unit("m-m"), parse_unit("m"))
        with self.assertRaises(UnitError):
            parse_unit("m-s")

    def test_sqrt_accepts_multiple_mathml_children(self):
        root = ET.fromstring("<msqrt><mn>1</mn><mo>+</mo><mn>3</mn></msqrt>")
        ast, _ = mathml_ast(root)
        self.assertEqual(evaluate(ast, {}), Fraction(2))

    def test_negative_integer_power_is_exact_and_zero_is_blocked(self):
        root = ET.fromstring("<msup><mi>x</mi><mrow><mo>-</mo><mn>2</mn></mrow></msup>")
        ast, _ = mathml_ast(root)
        self.assertEqual(evaluate(ast, {"x": Fraction(2)}), Fraction(1, 4))
        with self.assertRaises(NumericError):
            evaluate(ast, {"x": Fraction(0)})

    def test_mfenced_sequence_is_not_misread_as_multiplication(self):
        root = ET.fromstring("<mfenced><mi>x</mi><mi>y</mi></mfenced>")
        with self.assertRaises(NumericError):
            mathml_ast(root)


if __name__ == "__main__":
    unittest.main()
