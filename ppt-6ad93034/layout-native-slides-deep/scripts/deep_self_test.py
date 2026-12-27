#!/usr/bin/env python3
"""Deep regression reproductions for ppt-6ad93034. Synthetic fixtures only."""
from __future__ import annotations
import argparse, hashlib, json, os, shutil, subprocess, sys, tempfile, unittest, zipfile
from pathlib import Path

sys.dont_write_bytecode = True
import pymupdf
from pptx import Presentation
from pptx.util import Inches, Pt
from pptx.dml.color import RGBColor

SCRIPT = Path(__file__).resolve().with_name("slide_tx.py")


def sha(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def write_json(path, value):
    Path(path).parent.mkdir(parents=True, exist_ok=True)
    Path(path).write_text(json.dumps(value, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def make_paper(path, pages):
    doc = pymupdf.open()
    for lines in pages:
        page = doc.new_page(width=612, height=792)
        page.insert_text((54, 60), "Synthetic deep regression source", fontsize=14)
        y = 100
        for line in lines:
            page.insert_text((54, y), line, fontsize=11)
            y += 20
        page.insert_text((54, 750), "Synthetic fixture only; not an official case or scientific result.", fontsize=8)
    doc.save(path)
    doc.close()


def grounding(text, terms=(), kind="paraphrase"):
    return {"kind": kind, "text": text, "source_ref_index": 0, "required_terms": list(terms), "number_policy": "subset"}


def ref(page=1, quote="Observed: 37 ms under the synthetic condition."):
    return [{"source": "paper.pdf", "page": page, "quote": quote}]


class DeepRegression(unittest.TestCase):
    maxDiff = None

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(prefix="ppt-deep-")
        self.root = Path(self.tmp.name)
        self.input = self.root / "input"
        self.work = self.root / "work"
        self.output = self.root / "output"
        self.input.mkdir()
        make_paper(self.input / "paper.pdf", [[
            "The baseline was 42 ms under the synthetic condition.",
            "Observed: 37 ms under the synthetic condition.",
            "Template sentinel text is not a source claim.",
        ]])
        prs = Presentation()
        prs.slide_width, prs.slide_height = Inches(13.333333), Inches(7.5)
        prs.save(self.input / "template.pptx")
        (self.input / "task.md").write_text("Prepare an editable academic presentation from the supplied materials.\n", encoding="utf-8")

    def tearDown(self):
        self.tmp.cleanup()

    def case(self, mode=None, materials=None, extra=None):
        value = {"case_id": "synthetic-deep", "materials": materials or {"template": "template.pptx", "paper": "paper.pdf"},
                 "output_contract": {"fields": ["case_id", "status", "editable_source", "export_artifact", "content_map",
                                                  {"name": "compliance_checks", "type": "object"},
                                                  {"name": "exceptions", "type": "array"}, "sources",
                                                  {"name": "uncertainty", "type": "array"}, "change_log"]}}
        if mode:
            value["mode"] = mode
        if extra:
            value.update(extra)
        write_json(self.input / "case.json", value)

    def run_cli(self, *args, expect=0):
        env = dict(os.environ, PYTHONDONTWRITEBYTECODE="1")
        p = subprocess.run([sys.executable, str(SCRIPT), *map(str, args)], text=True, capture_output=True, env=env)
        if expect == 0 and p.returncode != 0:
            self.fail(f"command failed ({p.returncode}): {' '.join(map(str, args))}\n{p.stdout}\n{p.stderr}")
        if expect != 0 and p.returncode == 0:
            self.fail(f"command unexpectedly succeeded: {' '.join(map(str, args))}\n{p.stdout}\n{p.stderr}")
        return p

    def inspect(self):
        self.run_cli("inspect", "--input", self.input, "--work", self.work, "--output", self.output)
        return json.loads((self.work / "inspection.json").read_text())

    def apply(self, operations, expect=0):
        write_json(self.work / "operations.json", operations)
        return self.run_cli("apply", "--input", self.input, "--work", self.work, "--output", self.output,
                            "--operations", self.work / "operations.json", expect=expect)

    def tx(self, inspection, operations):
        return {"schema_version": "slide-transaction-v1", "transaction_id": "deep-regression",
                "base": inspection["authoring_base"], "operations": operations}

    def add_sentinel_to_template(self):
        prs = Presentation(str(self.input / "template.pptx"))
        slide = prs.slides.add_slide(prs.slide_layouts[6])
        box = slide.shapes.add_textbox(Inches(1), Inches(1), Inches(8), Inches(1))
        box.text = "TEMPLATE SENTINEL MUST NOT SURVIVE CREATE"
        prs.save(self.input / "template.pptx")

    def test_create_drops_template_sample_slides_and_preserves_template_parts(self):
        self.add_sentinel_to_template()
        self.case("create")
        inspection = self.inspect()
        ops = self.tx(inspection, [
            {"op_id": "new-page", "op": "add_slide", "slide_key": "new", "layout_name": "Blank",
             "expected_before": {"slide_absent": True}, "reason": "Create one requested page.", "source_refs": ref()},
            {"op_id": "new-text", "op": "add_text", "slide_key": "new", "shape_key": "new-text",
             "expected_before": {"shape_absent": True}, "bbox_in": {"left": 1, "top": 1, "width": 10, "height": 1},
             "text": "Observed: 37 ms", "font_size_pt": 24, "reason": "Insert the sourced result.",
             "source_refs": ref(), "grounding": grounding("Observed: 37 ms", ["37 ms"], "verbatim")},
        ])
        self.apply(ops)
        prs = Presentation(str(self.output / "presentation.pptx"))
        self.assertEqual(len(prs.slides), 1, "create must not retain template sample slides")
        self.assertNotIn("TEMPLATE SENTINEL", "\n".join(s.text for slide in prs.slides for s in slide.shapes if s.has_text_frame))
        with zipfile.ZipFile(self.input / "template.pptx") as before, zipfile.ZipFile(self.output / "presentation.pptx") as after:
            for name in before.namelist():
                if name.startswith(("ppt/slideMasters/", "ppt/slideLayouts/", "ppt/theme/")) and name.endswith(".xml"):
                    self.assertEqual(before.read(name), after.read(name), f"template part changed: {name}")
        audit = json.loads((self.output / "template_audit.json").read_text())
        self.assertTrue(audit["template_parts_unchanged"])
        self.assertTrue(audit["masters_layouts_themes_preserved"])

    def test_replace_text_preserves_rich_runs_and_paragraph_style(self):
        prs = Presentation(str(self.input / "template.pptx"))
        slide = prs.slides.add_slide(prs.slide_layouts[6])
        box = slide.shapes.add_textbox(Inches(1), Inches(1), Inches(10), Inches(1))
        tf = box.text_frame
        tf.clear()
        p = tf.paragraphs[0]
        p.alignment = 2
        for text, bold in [("Baseline: ", False), ("42", True), (" ms", False)]:
            run = p.add_run(); run.text = text; run.font.bold = bold; run.font.size = Pt(24)
            run.font.color.rgb = RGBColor(20, 40, 60)
        prs.save(self.input / "starting.pptx")
        self.case("edit", {"starting_deck": "starting.pptx", "template": "template.pptx", "paper": "paper.pdf"})
        inspection = self.inspect()
        body = next(s for s in inspection["state"]["slides"][0]["shapes"] if s["shape_id"] == box.shape_id)
        ops = self.tx(inspection, [{"op_id": "rich-replace", "op": "replace_text_in_shape", "slide_index": 1,
             "shape_key": body["shape_key"], "expected_before": body["text"], "old": "42", "new": "37",
             "reason": "Replace only the numeric run.", "source_refs": ref(),
             "grounding": grounding("37", ["37"], "verbatim")}])
        self.apply(ops)
        out = Presentation(str(self.output / "presentation.pptx"))
        shape = next(s for s in out.slides[0].shapes if s.shape_id == box.shape_id)
        self.assertEqual(shape.text, "Baseline: 37 ms")
        self.assertEqual(len(shape.text_frame.paragraphs[0].runs), 3, "rich runs were collapsed")
        self.assertEqual([r.font.bold for r in shape.text_frame.paragraphs[0].runs], [False, True, False])
        self.assertEqual(shape.text_frame.paragraphs[0].alignment, 2)

    def test_source_grounding_rejects_numeric_drift_atomically(self):
        prs = Presentation(str(self.input / "template.pptx"))
        slide = prs.slides.add_slide(prs.slide_layouts[6])
        box = slide.shapes.add_textbox(Inches(1), Inches(1), Inches(10), Inches(1)); box.text = "Observed: 37 ms"
        prs.save(self.input / "starting.pptx")
        self.case("edit", {"starting_deck": "starting.pptx", "template": "template.pptx", "paper": "paper.pdf"})
        inspection = self.inspect(); before = sha(self.work / "current.pptx")
        body = inspection["state"]["slides"][0]["shapes"][0]
        ops = self.tx(inspection, [{"op_id": "bad-number", "op": "update_text", "slide_index": 1,
             "shape_key": body["shape_key"], "expected_before": body["text"], "text": "Observed: 99 ms",
             "reason": "This must be rejected because 99 is not grounded.", "source_refs": ref(),
             "grounding": grounding("Observed: 99 ms", ["99 ms"])}])
        p = self.apply(ops, expect=2)
        self.assertIn("grounding", p.stderr)
        self.assertEqual(sha(self.work / "current.pptx"), before)
        self.assertFalse((self.output / "presentation.pptx").exists())

    def test_runtime_workorder_and_material_metadata_select_real_starting_deck(self):
        prs = Presentation(str(self.input / "template.pptx"))
        slide = prs.slides.add_slide(prs.slide_layouts[6])
        slide.shapes.add_textbox(Inches(1), Inches(1), Inches(8), Inches(1)).text = "REAL STARTING DECK"
        prs.save(self.input / "editing-starting-deck.pptx")
        self.case(materials={"target_template": "template.pptx", "source_pdf": "paper.pdf"})
        write_json(self.input / "material.json", {"mode": "edit", "materials": {"starting_deck": "editing-starting-deck.pptx",
                                                                                 "template": "template.pptx", "paper": "paper.pdf"}})
        write_json(self.input / "artifacts" / "slide-workorder.json", {"mode": "adapt", "slide_count": 1,
                  "materials": {"starting_deck": "editing-starting-deck.pptx", "template": "template.pptx"}})
        inspection = self.inspect()
        self.assertEqual(inspection["mode"], "adapt")
        self.assertEqual(Path(inspection["selected_input"]).name, "editing-starting-deck.pptx")
        self.assertEqual(inspection["workorder"]["slide_count"], 1)

    def test_cross_slide_shape_key_cannot_hit_identical_object_on_another_page(self):
        prs = Presentation(str(self.input / "template.pptx"))
        ids = []
        for _ in range(2):
            slide = prs.slides.add_slide(prs.slide_layouts[6])
            box = slide.shapes.add_textbox(Inches(1), Inches(1), Inches(8), Inches(1)); box.text = "Same guarded text"
            ids.append(box.shape_id)
        self.assertEqual(ids[0], ids[1])
        prs.save(self.input / "starting.pptx")
        self.case("edit", {"starting_deck": "starting.pptx", "template": "template.pptx", "paper": "paper.pdf"})
        inspection = self.inspect(); before = sha(self.work / "current.pptx")
        wrong_key = inspection["state"]["slides"][1]["shapes"][0]["shape_key"]
        ops = self.tx(inspection, [{"op_id": "cross-page", "op": "update_text", "slide_index": 1,
             "shape_key": wrong_key, "expected_before": "Same guarded text", "text": "WRONG PAGE",
             "reason": "Cross-page identity must be rejected.", "source_refs": ref(),
             "grounding": grounding("WRONG PAGE", [], "navigation")}])
        p = self.apply(ops, expect=2)
        self.assertIn("shape_key", p.stderr)
        self.assertEqual(sha(self.work / "current.pptx"), before)

    def test_fill_placeholder_uses_layout_slot_and_remains_editable(self):
        self.case("create")
        inspection = self.inspect()
        ops = self.tx(inspection, [
            {"op_id": "slot-page", "op": "add_slide", "slide_key": "slot", "layout_name": "Title and Content",
             "expected_before": {"slide_absent": True}, "reason": "Create a layout-based page.", "source_refs": ref()},
            {"op_id": "slot-title", "op": "fill_placeholder", "slide_key": "slot", "placeholder_idx": 0,
             "expected_before": "", "text": "Observed: 37 ms", "reason": "Fill the inherited title slot.",
             "source_refs": ref(), "grounding": grounding("Observed: 37 ms", ["37 ms"], "verbatim")},
        ])
        self.apply(ops)
        prs = Presentation(str(self.output / "presentation.pptx"))
        placeholders = list(prs.slides[0].placeholders)
        self.assertTrue(any(p.text == "Observed: 37 ms" for p in placeholders if p.has_text_frame))
        audit = json.loads((self.output / "editability_audit.json").read_text())
        self.assertGreaterEqual(audit["editable_text_shapes"], 1)
        self.assertGreaterEqual(audit["placeholder_text_shapes"], 1)

    def test_workorder_slide_count_gate_rejects_before_publication(self):
        self.case("create")
        write_json(self.input / "artifacts" / "slide-workorder.json", {"mode": "create", "slide_count": 2,
                  "materials": {"template": "template.pptx", "paper": "paper.pdf"}})
        inspection = self.inspect()
        ops = self.tx(inspection, [
            {"op_id": "only-one", "op": "add_slide", "slide_key": "one", "layout_name": "Blank",
             "expected_before": {"slide_absent": True}, "reason": "Create one page although two were requested.", "source_refs": ref()},
            {"op_id": "one-text", "op": "add_text", "slide_key": "one", "shape_key": "one-text",
             "expected_before": {"shape_absent": True}, "bbox_in": {"left": 1, "top": 1, "width": 10, "height": 1},
             "text": "Observed: 37 ms", "reason": "Add sourced text.", "source_refs": ref(),
             "grounding": grounding("Observed: 37 ms", ["37 ms"], "verbatim")},
        ])
        p = self.apply(ops, expect=2)
        self.assertIn("Workorder requires 2 slides", p.stderr)
        self.assertFalse((self.output / "presentation.pptx").exists())
        failure = json.loads((self.output / "transaction" / "prepublication_failure.json").read_text())
        self.assertTrue(failure["prior_formal_render_preserved"])


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--root", help="Optional persistent artifact directory")
    args = ap.parse_args()
    if args.root:
        root = Path(args.root)
        if root.exists():
            raise SystemExit(f"Refusing to overwrite existing root: {root}")
        root.mkdir(parents=True)
        original = DeepRegression.setUp
        def persistent_setup(self):
            original(self)
            destination = root / self._testMethodName
            destination.parent.mkdir(parents=True, exist_ok=True)
            shutil.copytree(self.root, destination)
            self.root = destination
            self.input = destination / "input"; self.work = destination / "work"; self.output = destination / "output"
        DeepRegression.setUp = persistent_setup
    suite = unittest.defaultTestLoader.loadTestsFromTestCase(DeepRegression)
    result = unittest.TextTestRunner(verbosity=2).run(suite)
    return 0 if result.wasSuccessful() else 1


if __name__ == "__main__":
    raise SystemExit(main())
