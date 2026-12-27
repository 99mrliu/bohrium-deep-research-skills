#!/usr/bin/env python3
"""Synthetic regression cases for template/edit/source/render invariants."""
from __future__ import annotations
import copy
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest
import zipfile

sys.dont_write_bytecode = True
HERE = Path(__file__).resolve().parent
SKILL = HERE.parent
SCRIPT = SKILL / "scripts" / "slide_tx.py"
FIXTURES = SKILL / "examples" / "make_fixtures.py"
AUTHOR = SKILL / "examples" / "make_operations.py"
PYTHON = sys.executable


def load_module(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def run(*args, expect=0):
    proc = subprocess.run([str(x) for x in args], text=True, capture_output=True)
    if proc.returncode != expect:
        raise AssertionError(f"exit={proc.returncode}, expected={expect}\nSTDOUT:\n{proc.stdout}\nSTDERR:\n{proc.stderr}")
    return proc


def sha(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


class FinalRegression(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.engine = load_module("slide_tx_final", SCRIPT)
        cls.root = Path(os.environ.get("SLIDE_TEST_ROOT") or tempfile.mkdtemp(prefix="ppt-final-regression-"))
        cls.root.mkdir(parents=True, exist_ok=True)
        cls.input = cls.root / "input"
        run(PYTHON, FIXTURES, "--root", cls.input, "--kind", "edit")
        # Give one body three runs with distinct styles and use a real layout
        # placeholder to check inheritance without reconstructing any master.
        from pptx import Presentation
        from pptx.dml.color import RGBColor
        from pptx.util import Pt
        prs = Presentation(str(cls.input / "starting.pptx"))
        body = next(s for s in prs.slides[2].shapes if s.name == "Body")
        tf = body.text_frame
        tf.clear()
        for text, color, bold, italic in [
            ("alpha ", RGBColor(200, 20, 20), True, False),
            ("beta ", RGBColor(20, 20, 200), False, True),
            ("gamma", RGBColor(20, 160, 20), True, False),
        ]:
            run_ = tf.paragraphs[0].add_run()
            run_.text = text
            run_.font.size = Pt(24)
            run_.font.color.rgb = color
            run_.font.bold = bold
            run_.font.italic = italic
        prs.save(cls.input / "starting.pptx")
        cls.base_work = cls.root / "base-work"
        cls.base_output = cls.root / "base-output"
        run(PYTHON, SCRIPT, "inspect", "--input", cls.input, "--work", cls.base_work, "--output", cls.base_output)
        cls.inspection = json.loads((cls.base_work / "inspection.json").read_text())
        cls.state = cls.inspection["state"]

    def fresh(self, name):
        root = self.root / name
        root.mkdir()
        work, output = root / "work", root / "output"
        shutil.copytree(self.base_work, work)
        shutil.copytree(self.base_output, output)
        return work, output

    def edit_ops(self):
        run(PYTHON, AUTHOR, "--inspection", self.base_work / "inspection.json", "--kind", "edit",
            "--output", self.base_work / "regression-operations.json")
        ops = json.loads((self.base_work / "regression-operations.json").read_text())
        # This inspected body is the rich-text fixture created in setUpClass.
        ops["operations"][1]["old"] = "alpha beta gamma"
        ops["operations"][1]["new"] = "alpha beta DELTA"
        return ops

    def test_01_template_parts_are_fingerprinted_and_tampering_detected(self):
        self.assertIn("template_parts", self.state, "inspection must fingerprint inherited template parts")
        before = self.engine.template_state(self.input / "starting.pptx")
        self.assertEqual(before["deck_fingerprint"], self.state["template_parts"]["deck_fingerprint"])
        tampered = self.root / "tampered-template.pptx"
        with zipfile.ZipFile(self.input / "starting.pptx") as src, zipfile.ZipFile(tampered, "w") as dst:
            for item in src.infolist():
                data = src.read(item.filename)
                if item.filename.startswith("ppt/slideMasters/") and item.filename.endswith(".xml"):
                    data = data.replace(b"Click to edit Master title style", b"TAMPERED master title style")
                dst.writestr(item, data)
        self.assertNotEqual(before["deck_fingerprint"], self.engine.template_state(tampered)["deck_fingerprint"])

    def test_02_create_inherits_layout_and_preserves_template_parts(self):
        root = self.root / "layout-inheritance"
        root.mkdir()
        ops = {"_input_dir": str(self.input), "operations": [{
            "op_id": "inherit", "op": "add_slide", "slide_key": "inherited",
            "layout_name": "Title and Content", "expected_before": {"slide_absent": True},
        }]}
        candidate = root / "candidate.pptx"
        shutil.copyfile(self.input / "starting.pptx", candidate)
        self.engine.apply_mutations(candidate, ops, {})
        from pptx import Presentation
        slide = Presentation(str(candidate)).slides[-1]
        self.assertEqual(slide.slide_layout.name, "Title and Content")
        self.assertTrue(any(s.is_placeholder for s in slide.shapes))
        self.assertEqual(self.engine.template_state(candidate), self.engine.template_state(self.input / "starting.pptx"))

    def test_03_rich_text_replacement_preserves_unaffected_runs(self):
        work, _ = self.fresh("rich-runs")
        candidate = work / "candidate.pptx"
        shutil.copyfile(work / "current.pptx", candidate)
        body = next(s for s in self.state["slides"][2]["shapes"] if s["name"] == "Body")
        ops = {"_input_dir": str(self.input), "operations": [{
            "op_id": "rich-replace", "op": "replace_text_in_shape", "slide_index": 3,
            "shape_key": body["shape_key"], "old": "beta", "new": "DELTA",
        }]}
        self.engine.apply_mutations(candidate, ops, {})
        from pptx import Presentation
        result = next(s for s in Presentation(str(candidate)).slides[2].shapes if s.name == "Body")
        runs = result.text_frame.paragraphs[0].runs
        self.assertEqual([r.text for r in runs], ["alpha ", "DELTA ", "gamma"])
        self.assertEqual([str(r.font.color.rgb) for r in runs], ["C81414", "1414C8", "14A014"])
        self.assertEqual([r.font.bold for r in runs], [True, False, True])
        self.assertEqual([r.font.italic for r in runs], [False, True, False])

    def test_04_source_number_drift_rejected_before_mutation(self):
        ops = self.edit_ops()
        ops["operations"][1]["new"] = "Cohort A: 99 samples"
        with self.assertRaises(self.engine.TxError) as caught:
            self.engine.validate_operations(ops, self.state, self.input, self.inspection)
        self.assertIn("source_refs", str(caught.exception))
        self.assertIn("99", str(caught.exception))

    def test_05_repeated_apply_is_byte_deterministic(self):
        hashes = []
        for n in (1, 2):
            work, output = self.fresh(f"determinism-{n}")
            path = work / "operations.json"
            path.write_text(json.dumps(self.edit_ops()), encoding="utf-8")
            run(PYTHON, SCRIPT, "apply", "--input", self.input, "--work", work, "--output", output,
                "--operations", path)
            hashes.append(sha(output / "presentation.pptx"))
        self.assertEqual(hashes[0], hashes[1], "same synthetic input/operations must produce identical PPTX bytes")

    def test_06_fixture_uses_declared_runtime_dependencies(self):
        fixture = load_module("make_fixtures_final", FIXTURES)
        path = self.root / "dependency-check.pdf"
        fixture.paper(path)
        import pymupdf
        with pymupdf.open(path) as doc:
            self.assertEqual(len(doc), 5)
            self.assertIn("Synthetic paper page 1", doc[0].get_text())


if __name__ == "__main__":
    print("Synthetic regression root:", os.environ.get("SLIDE_TEST_ROOT") or "temporary directory retained for inspection")
    unittest.main(verbosity=2)
