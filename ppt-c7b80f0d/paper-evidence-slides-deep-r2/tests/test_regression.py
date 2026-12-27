#!/usr/bin/env python3
"""Focused regressions for evidence closure, narrative order and render honesty.

The suite deliberately uses the baseline plan fields only.  It can be pointed at
an older candidate with R2_SKILL_DIR to reproduce the failures this revision fixes.
"""
import importlib.util
import json
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

SKILL = Path(os.environ.get("R2_SKILL_DIR", Path(__file__).resolve().parents[1])).resolve()
sys.path.insert(0, str(SKILL / "scripts"))


def module(name):
    spec = importlib.util.spec_from_file_location(f"r2_{name}", SKILL / "scripts" / f"{name}.py")
    value = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(value)
    return value


gate_mod = module("evidence_gate")
builder = module("deck_builder")
render_mod = module("render_preview")


def fixture():
    roles = ["title", "question", "method", "result", "limitation", "conclusion"]
    quotes = [
        "Synthetic Evidence Study",
        "Question. Does the synthetic treatment reduce measurement drift?",
        "Methods. A controlled comparison used the same acquisition schedule.",
        "Results. Drift fell by 12.5% at 25 °C across n = 4 runs.",
        "Limitations. Only the illustrated condition was tested.",
        "Conclusion. The evidence supports only the tested condition.",
        "Figure 1. Synthetic drift traces under the tested condition.",
    ]
    records = []
    for number, (role, quote) in enumerate(zip(roles + ["caption"], quotes), 1):
        records.append({
            "evidence_id": f"e{number}", "source_id": "S1",
            "source_path": "/fixture/paper.pdf", "relative_path": "paper.pdf",
            "page": 4 if role == "caption" else number, "block": number,
            "bbox": [10, 10, 500, 100], "kind": role, "quote": quote,
        })
    index = {
        "records": records,
        "sources": [{
            "source_id": "S1", "source_path": "/fixture/paper.pdf",
            "relative_path": "paper.pdf", "page_count": 7,
            "page_sizes": [[600, 800]] * 7,
        }],
    }
    slides = []
    for number, (role, quote) in enumerate(zip(roles, quotes), 1):
        evidence = [] if role == "title" else [f"e{number}"]
        slides.append({
            "slide_id": f"s{number:02d}", "source_slide": number,
            "role": role, "title": f"{role.title()} headline", "claim": quote,
            "strength": "not_applicable" if role == "title" else "contextual",
            "evidence_ids": evidence,
            "bullets": [] if role == "title" else [
                {"text": quote, "evidence_ids": [f"e{number}"]}
            ],
            "speaker_notes": {
                "explanation": f"Interpretive context for {role} beyond the visible words.",
                "transition": "Connect this evidence to the next argument step.",
                "caveat": "Synthetic scope." if role == "limitation" else "",
            },
            "time_sec": 50, "layout_name": None, "visual": None,
        })
    slides[3]["strength"] = "established"
    slides[3]["visual"] = {
        "source_path": "/fixture/paper.pdf", "page": 4,
        "bbox": [20, 200, 580, 450], "caption_evidence_id": "e7",
        "label": "Figure 1",
    }
    # A valid page explicitly cites the figure caption as part of its evidence.
    slides[3]["evidence_ids"].append("e7")
    plan = {
        "case_id": "fixture", "mode": "create", "template_path": None,
        "research_question": "Does the synthetic treatment reduce measurement drift?",
        "mainline": ["Define the problem", "Establish the method", "Show the result", "Bound the claim"],
        "source_limitations": ["Synthetic condition only."],
        "duration_sec": 300, "slides": slides,
    }
    contract = {"case_id": "fixture", "slide_count": 6, "mode": "create", "duration_sec": 300}
    return plan, index, contract


class GateRegression(unittest.TestCase):
    def setUp(self):
        self.plan, self.index, self.contract = fixture()

    def validate(self):
        return gate_mod.validate(self.plan, self.index, self.contract)

    def assertCode(self, code):
        report = self.validate()
        self.assertEqual(report["status"], "fail", report)
        self.assertIn(code, {error["code"] for error in report["errors"]}, report)

    def test_valid_baseline_shape_passes(self):
        self.assertEqual(self.validate()["status"], "pass", self.validate())

    def test_numeric_drift_is_rejected(self):
        self.plan["slides"][3]["claim"] = "Drift fell by 50% at 25 °C."
        self.assertCode("ungrounded_number")

    def test_unknown_evidence_is_rejected(self):
        self.plan["slides"][2]["evidence_ids"] = ["missing"]
        self.assertCode("unknown_evidence")

    def test_method_must_precede_first_result(self):
        self.plan["slides"][2]["role"] = "result"
        self.plan["slides"][3]["role"] = "method"
        self.assertCode("narrative_order")

    def test_conclusion_must_be_last_content_slide(self):
        self.plan["slides"][4]["role"] = "conclusion"
        self.plan["slides"][5]["role"] = "limitation"
        self.plan["slides"][5]["speaker_notes"]["caveat"] = "Synthetic scope."
        self.assertCode("narrative_order")

    def test_visual_caption_must_be_cited_by_page_claim(self):
        self.plan["slides"][3]["evidence_ids"] = ["e4"]
        self.assertCode("visual_claim_unlinked")

    def test_edit_mode_rejects_unmapped_source_slide(self):
        self.plan["mode"] = self.contract["mode"] = "edit"
        self.plan["slides"][1]["source_slide"] = None
        self.assertCode("unmapped_source_slide")

    def test_edit_mode_rejects_duplicate_source_slide(self):
        self.plan["mode"] = self.contract["mode"] = "edit"
        self.plan["slides"][2]["source_slide"] = 2
        self.assertCode("duplicate_source_slide")

    def test_edit_mode_rejects_reordered_source_slides(self):
        self.plan["mode"] = self.contract["mode"] = "edit"
        self.plan["slides"][1]["source_slide"] = 3
        self.plan["slides"][2]["source_slide"] = 2
        self.assertCode("source_slide_order")


class ArtifactRegression(unittest.TestCase):
    def plan_without_visual(self):
        plan, index, contract = fixture()
        plan["slides"][3].pop("visual")
        plan["slides"][3]["evidence_ids"] = ["e4"]
        return plan, index, contract

    def test_evidence_map_contains_derived_storyboard(self):
        plan, index, _ = self.plan_without_visual()
        with tempfile.TemporaryDirectory() as tmp:
            tmp = Path(tmp)
            builder.build(plan, index, tmp / "out", tmp / "work")
            evidence_map = json.loads((tmp / "out" / "evidence_map.json").read_text(encoding="utf-8"))
        storyboard = evidence_map["storyboard"]
        self.assertEqual(storyboard["narrative_order"], [slide["role"] for slide in plan["slides"]])
        self.assertEqual(storyboard["mainline"], plan["mainline"])
        self.assertEqual(storyboard["slides"][3]["evidence_ids"], ["e4"])

    def test_pptx_keeps_editable_text_notes_and_sources(self):
        from pptx import Presentation
        plan, index, _ = self.plan_without_visual()
        with tempfile.TemporaryDirectory() as tmp:
            tmp = Path(tmp)
            builder.build(plan, index, tmp / "out", tmp / "work")
            prs = Presentation(tmp / "out" / "presentation.pptx")
            self.assertEqual(len(prs.slides), 6)
            self.assertIn("Result headline", " ".join(shape.text for shape in prs.slides[3].shapes if hasattr(shape, "text_frame")))
            self.assertTrue(any("Sources:" in shape.text for shape in prs.slides[3].shapes if hasattr(shape, "text_frame")))
            self.assertIn("Interpretive context", prs.slides[3].notes_slide.notes_text_frame.text)

    def test_render_never_accepts_stale_pdf(self):
        plan, _, _ = self.plan_without_visual()
        with tempfile.TemporaryDirectory() as tmp:
            tmp = Path(tmp)
            builder.build(plan, {}, tmp / "out", tmp / "work")
            (tmp / "out" / "presentation.pdf").write_bytes(b"stale")

            class Result:
                returncode = 0
                stdout = "no output"
                stderr = ""

            with patch.object(render_mod, "find_soffice", return_value="/fake/soffice"), \
                 patch.object(render_mod.subprocess, "run", return_value=Result()):
                record = render_mod.render(plan, tmp / "out", tmp / "work")
            self.assertFalse(record["office_export_verified"])
            self.assertEqual(record["renderer"], "plan-direct-fallback")


if __name__ == "__main__":
    unittest.main(verbosity=2)
