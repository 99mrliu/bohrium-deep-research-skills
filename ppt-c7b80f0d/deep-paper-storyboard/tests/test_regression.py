#!/usr/bin/env python3
"""Regression suite for storyboard mapping, provenance, editing and render QA.

Set DEEP_SKILL_DIR to run the same behavioural tests against an older skill.
"""
import copy
import importlib.util
import json
import os
import sys
import tempfile
import unittest
from pathlib import Path

SKILL = Path(os.environ.get("DEEP_SKILL_DIR", Path(__file__).resolve().parents[1])).resolve()
sys.path.insert(0, str(SKILL / "scripts"))


def module(name):
    spec = importlib.util.spec_from_file_location(f"deep_{name}", SKILL / "scripts" / f"{name}.py")
    value = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(value)
    return value


gate_mod = module("evidence_gate")
builder = module("deck_builder")


def fixture():
    records = []
    for n, (role, quote) in enumerate([
        ("title", "Synthetic Evidence Study"),
        ("question", "Question. Does the synthetic treatment reduce measurement drift?"),
        ("method", "Methods. A controlled comparison used the same acquisition schedule."),
        ("result", "Results. Drift fell by 12.5% at 25 °C across n = 4 runs."),
        ("limitation", "Limitations. Only the illustrated condition was tested."),
        ("conclusion", "Conclusion. The evidence supports only the tested condition."),
        ("caption", "Figure 1. Synthetic drift traces under the tested condition."),
    ], 1):
        records.append({"evidence_id": f"e{n}", "source_id": "S1", "source_path": "/fixture/paper.pdf",
                        "relative_path": "paper.pdf", "page": n, "block": n,
                        "bbox": [10, 10, 500, 100], "kind": role, "quote": quote})
    records[-1]["page"] = 4
    index = {"records": records, "sources": [{"source_id": "S1", "source_path": "/fixture/paper.pdf",
             "relative_path": "paper.pdf", "page_count": 7, "page_sizes": [[600, 800]] * 7,
             "assets": [{"asset_id": "fig1", "page": 4, "bbox": [20, 200, 580, 450]}]}],
             "structure": [{"section_id": f"sec{n}", "evidence_id": f"e{n}", "title": role,
                            "page": n, "role_hint": role} for n, role in enumerate(
                            ["title", "question", "method", "result", "limitation", "conclusion", "caption"], 1)]}
    slides = []
    roles = ["title", "question", "method", "result", "limitation", "conclusion"]
    for n, role in enumerate(roles, 1):
        rec = records[n - 1]
        slides.append({"slide_id": f"s{n:02d}", "source_slide": n if n > 1 else None, "role": role,
                       "title": f"{role.title()} headline", "claim": rec["quote"],
                       "strength": "established" if role == "result" else "contextual",
                       "evidence_ids": [] if role == "title" else [rec["evidence_id"]],
                       "bullets": [{"text": rec["quote"], "evidence_ids": [rec["evidence_id"]]}] if role != "title" else [],
                       "speaker_notes": {"explanation": f"Interpretive context for {role} beyond the visible words.",
                                         "transition": "Connect this evidence to the next argument step.", "caveat": "Synthetic scope."},
                       "time_sec": 50, "layout_name": None,
                       "storyboard": {"section_ids": [f"sec{n}"], "narrative_function": f"Establish {role}",
                                      "source_evidence_ids": [] if role == "title" else [rec["evidence_id"]],
                                      "coverage": "primary"}})
    slides[3]["visual"] = {"asset_id": "fig1", "source_path": "/fixture/paper.pdf", "page": 4,
                            "bbox": [20, 200, 580, 450], "caption_evidence_id": "e7", "label": "Figure 1",
                            "supports_evidence_ids": ["e4"], "relationship": "Direct illustration of the measured drift reduction."}
    plan = {"case_id": "fixture", "mode": "create", "template_path": None,
            "research_question": "Does the synthetic treatment reduce measurement drift?",
            "mainline": ["Define drift problem", "Establish controlled method", "Show direct reduction", "Bound the claim"],
            "paper_structure": index["structure"], "source_limitations": ["Synthetic condition only."],
            "duration_sec": 300, "slides": slides,
            "storyboard": {"narrative_order": roles, "argument_beats": [
                {"beat_id": f"b{i}", "slide_ids": [f"s{i:02d}"], "evidence_ids": [] if i == 1 else [f"e{i}"]}
                for i in range(2, 7)]}}
    contract = {"case_id": "fixture", "slide_count": 6, "mode": "create", "duration_sec": 300}
    return plan, index, contract


class StructuralRegression(unittest.TestCase):
    def setUp(self):
        self.plan, self.index, self.contract = fixture()

    def validate(self):
        return gate_mod.validate(self.plan, self.index, self.contract)

    def assertCode(self, code):
        report = self.validate()
        self.assertEqual(report["status"], "fail", report)
        self.assertIn(code, {e["code"] for e in report["errors"]}, report)

    def test_valid_storyboard_passes(self):
        self.assertEqual(self.validate()["status"], "pass", self.validate())

    def test_argument_cannot_start_with_results(self):
        self.plan["slides"][1]["role"], self.plan["slides"][3]["role"] = "result", "question"
        self.assertCode("narrative_order")

    def test_conclusion_must_be_last_content_slide(self):
        self.plan["slides"][-1]["role"] = "backup"
        self.assertCode("narrative_order")

    def test_every_slide_needs_section_mapping(self):
        self.plan["slides"][2].pop("storyboard")
        self.assertCode("missing_storyboard_mapping")

    def test_mapping_must_resolve_to_paper_structure(self):
        self.plan["slides"][2]["storyboard"]["section_ids"] = ["missing"]
        self.assertCode("unknown_section")

    def test_primary_result_section_cannot_silently_disappear(self):
        self.plan["slides"][3]["storyboard"]["section_ids"] = ["sec3"]
        self.assertCode("uncovered_section")

    def test_argument_beat_must_point_to_real_slide(self):
        self.plan["storyboard"]["argument_beats"][2]["slide_ids"] = ["s99"]
        self.assertCode("unknown_beat_slide")

    def test_visual_requires_claim_support_link(self):
        self.plan["slides"][3]["visual"].pop("supports_evidence_ids")
        self.assertCode("visual_support_missing")

    def test_visual_cannot_claim_support_from_another_source(self):
        self.plan["slides"][3]["visual"]["supports_evidence_ids"] = ["e2"]
        self.assertCode("visual_support_uncited")

    def test_edit_mode_cannot_silently_append(self):
        self.plan["mode"] = self.contract["mode"] = "edit"
        self.plan["slides"][1]["source_slide"] = None
        self.assertCode("unmapped_source_slide")

    def test_edit_mode_must_preserve_original_order(self):
        self.plan["mode"] = self.contract["mode"] = "edit"
        self.plan["slides"][1]["source_slide"] = 3
        self.plan["slides"][2]["source_slide"] = 2
        self.assertCode("source_slide_order")

    def test_edit_mode_cannot_exceed_template(self):
        self.plan["mode"] = self.contract["mode"] = "edit"
        self.contract["template_slide_count"] = 3
        self.assertCode("source_slide_range")

    def test_uncertainty_cannot_be_removed_from_result(self):
        self.plan["slides"][4]["speaker_notes"]["caveat"] = ""
        self.assertCode("missing_caveat")

    def test_numeric_drift_still_fails(self):
        self.plan["slides"][3]["claim"] = "Drift fell by 50% at 25 °C."
        self.assertCode("ungrounded_number")


class BuildRegression(unittest.TestCase):
    def test_render_never_accepts_stale_pdf(self):
        render_mod = module("render_preview")
        from unittest.mock import patch
        plan, _, _ = fixture()
        with tempfile.TemporaryDirectory() as tmp:
            tmp = Path(tmp)
            for slide in plan["slides"]:
                slide.pop("visual", None)
            builder.build(plan, {}, tmp, tmp / "work")
            (tmp / "presentation.pdf").write_bytes(b"stale")
            class Result:
                returncode = 0
                stdout = "no output"
                stderr = ""
            with patch.object(render_mod, "find_soffice", return_value="/fake/soffice"), \
                 patch.object(render_mod.subprocess, "run", return_value=Result()):
                record = render_mod.render(plan, tmp, tmp / "work")
            self.assertFalse(record["office_export_verified"])
            self.assertEqual(record["renderer"], "plan-direct-fallback")

    def test_edit_mode_uses_only_mapped_slides(self):
        from pptx import Presentation
        plan, index, _ = fixture()
        with tempfile.TemporaryDirectory() as tmp:
            tmp = Path(tmp)
            template = tmp / "template.pptx"
            prs = Presentation()
            for _ in range(6):
                prs.slides.add_slide(prs.slide_layouts[1])
            prs.save(template)
            plan["mode"] = "edit"
            plan["template_path"] = str(template)
            for n, slide in enumerate(plan["slides"], 1):
                slide["source_slide"] = n
            plan["slides"][3].pop("visual")
            report, _ = builder.build(plan, index, tmp / "out", tmp / "work")
            self.assertEqual(report["slide_count"], 6)
            self.assertEqual(report["mode"], "edit")
            self.assertFalse(report["slides"][-1]["action"].startswith("added"))

    def test_qa_rejects_offslide_shape(self):
        qa_mod = module("deck_qa")
        from pptx import Presentation
        from pptx.util import Inches
        plan, index, _ = fixture()
        with tempfile.TemporaryDirectory() as tmp:
            tmp = Path(tmp)
            for slide in plan["slides"]:
                slide.pop("visual", None)
            builder.build(plan, index, tmp / "out", tmp / "work")
            path = tmp / "out" / "presentation.pptx"
            prs = Presentation(path)
            box = prs.slides[1].shapes.add_textbox(Inches(12), Inches(5), Inches(4), Inches(4))
            box.text = "outside"
            prs.save(path)
            report = qa_mod.inspect_pptx(path, plan, tmp / "out" / "evidence_map.json")
            self.assertEqual(report["status"], "fail")
            self.assertIn("offslide_shape", {e["code"] for e in report["errors"]})


if __name__ == "__main__":
    unittest.main(verbosity=2)
