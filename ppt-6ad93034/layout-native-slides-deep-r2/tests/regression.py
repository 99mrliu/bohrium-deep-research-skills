#!/usr/bin/env python3
"""High-confidence regression cases for deep-r2; synthetic data only."""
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


def load_engine():
    spec = importlib.util.spec_from_file_location("slide_tx_r2", SCRIPT)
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


class DeepR2Regression(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.engine = load_engine()
        cls.root = Path(os.environ.get("SLIDE_TEST_ROOT") or tempfile.mkdtemp(prefix="deep-r2-regression-"))
        cls.input = cls.root / "input"
        run(PYTHON, FIXTURES, "--root", cls.input, "--kind", "edit")
        # A real placeholder from the template must remain linked to its layout.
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
            p = tf.paragraphs[0]
            r = p.add_run()
            r.text = text
            r.font.size = Pt(24)
            r.font.color.rgb = color
            r.font.bold = bold
            r.font.italic = italic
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
        # The inspected third-page body is the rich-text fixture used above.
        ops["operations"][1]["old"] = "alpha beta gamma"
        ops["operations"][1]["new"] = "alpha beta DELTA"
        return ops

    def test_01_template_parts_are_fingerprinted_and_tampering_is_detected(self):
        self.assertIn("template_parts", self.state, "inspection must fingerprint template/master/layout/theme parts")
        before = self.engine.template_state(self.input / "starting.pptx")
        self.assertEqual(before["deck_fingerprint"], self.state["template_parts"]["deck_fingerprint"])
        tampered = self.root / "tampered-template.pptx"
        with zipfile.ZipFile(self.input / "starting.pptx") as src, zipfile.ZipFile(tampered, "w") as dst:
            for item in src.infolist():
                data = src.read(item.filename)
                if item.filename.startswith("ppt/slideMasters/") and item.filename.endswith(".xml"):
                    data = data.replace(b"Click to edit Master title style", b"TAMPERED master title style")
                dst.writestr(item, data)
        after = self.engine.template_state(tampered)
        self.assertNotEqual(before["deck_fingerprint"], after["deck_fingerprint"])

    def test_02_rich_text_run_replacement_preserves_unaffected_runs(self):
        work, _ = self.fresh("rich-runs")
        candidate = work / "candidate.pptx"
        shutil.copyfile(work / "current.pptx", candidate)
        slide = self.state["slides"][2]
        body = next(s for s in slide["shapes"] if s["name"] == "Body")
        ops = {"_input_dir": str(self.input), "operations": [{
            "op_id": "rich-replace", "op": "replace_text_in_shape", "slide_index": 3,
            "shape_key": body["shape_key"], "old": "beta", "new": "DELTA",
        }]}
        self.engine.apply_mutations(candidate, ops, {})
        from pptx import Presentation
        prs = Presentation(str(candidate))
        result = next(s for s in prs.slides[2].shapes if s.name == "Body")
        runs = result.text_frame.paragraphs[0].runs
        self.assertEqual([r.text for r in runs], ["alpha ", "DELTA ", "gamma"])
        self.assertEqual([str(r.font.color.rgb) for r in runs], ["C81414", "1414C8", "14A014"])
        self.assertEqual([r.font.bold for r in runs], [True, False, True])
        self.assertEqual([r.font.italic for r in runs], [False, True, False])

    def test_03_source_number_drift_is_rejected_before_mutation(self):
        ops = self.edit_ops()
        ops["operations"][1]["new"] = "Cohort A: 99 samples"
        with self.assertRaises(self.engine.TxError) as caught:
            self.engine.validate_operations(ops, self.state, self.input, self.inspection)
        self.assertIn("source", str(caught.exception).lower())
        self.assertIn("99", str(caught.exception))

    def test_04_cross_page_shape_identity_is_rejected(self):
        ops = self.edit_ops()
        body2 = next(s for s in self.state["slides"][1]["shapes"] if s["name"] == "Body")
        ops["operations"][1]["shape_key"] = body2["shape_key"]
        with self.assertRaises(self.engine.TxError) as caught:
            self.engine.validate_operations(ops, self.state, self.input, self.inspection)
        self.assertIn("shape_key", str(caught.exception))

    def test_05_create_inherits_real_layout_placeholders_and_template_parts(self):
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
        prs = Presentation(str(candidate))
        slide = prs.slides[-1]
        self.assertEqual(slide.slide_layout.name, "Title and Content")
        self.assertTrue(any(s.is_placeholder for s in slide.shapes))
        self.assertEqual(self.engine.template_state(candidate), self.engine.template_state(self.input / "starting.pptx"))

    def test_06_repeated_independent_apply_is_byte_deterministic(self):
        hashes = []
        for n in (1, 2):
            work, output = self.fresh(f"determinism-{n}")
            ops_path = work / "operations.json"
            ops_path.write_text(json.dumps(self.edit_ops()), encoding="utf-8")
            run(PYTHON, SCRIPT, "apply", "--input", self.input, "--work", work, "--output", output,
                "--operations", ops_path)
            hashes.append(sha(output / "presentation.pptx"))
        self.assertEqual(hashes[0], hashes[1], "identical synthetic input and operations must yield identical PPTX bytes")

    def test_07_bad_quote_is_atomic_and_cross_page_guard_stays_strict(self):
        work, output = self.fresh("bad-quote")
        original = sha(output / "presentation.pptx") if (output / "presentation.pptx").exists() else sha(work / "current.pptx")
        ops = self.edit_ops()
        ops["operations"][0]["source_refs"][0]["quote"] = "This quote does not exist on the declared page."
        path = work / "bad-quote.json"
        path.write_text(json.dumps(ops), encoding="utf-8")
        proc = run(PYTHON, SCRIPT, "apply", "--input", self.input, "--work", work, "--output", output,
                   "--operations", path, expect=2)
        self.assertIn("quote", proc.stderr)
        self.assertEqual(original, sha(work / "current.pptx"))

    def test_08_cyclic_replacement_is_rejected_without_saving_candidate(self):
        work, _ = self.fresh("cyclic-replace")
        candidate = work / "candidate.pptx"
        shutil.copyfile(work / "current.pptx", candidate)
        original = sha(candidate)
        body = next(s for s in self.state["slides"][2]["shapes"] if s["name"] == "Body")
        ops = {"_input_dir": str(self.input), "operations": [{
            "op_id": "cyclic", "op": "replace_text_in_shape", "slide_index": 3,
            "shape_key": body["shape_key"], "old": "beta", "new": "beta beta",
        }]}
        with self.assertRaises(self.engine.TxError) as caught:
            self.engine.apply_mutations(candidate, ops, {})
        self.assertIn("cyclic", str(caught.exception))
        self.assertEqual(original, sha(candidate))


if __name__ == "__main__":
    print("Synthetic regression root:", os.environ.get("SLIDE_TEST_ROOT") or "temporary directory retained for inspection")
    unittest.main(verbosity=2)
