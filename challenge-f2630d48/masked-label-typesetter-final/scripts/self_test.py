#!/usr/bin/env python3
"""Actual offline regression tests; writes their real outcome beside the example."""
from __future__ import annotations

import argparse
import copy
import io
import json
import tempfile
import unittest
import xml.etree.ElementTree as ET
from pathlib import Path

import PIL
from PIL import Image

from audit_labels import audit, pixel_preservation, reconstruct_draw_text
from contract import infer_role, write_result
from label_layout import CLOSING, OPENING, atomic_tokens, layout_plan, wrap_paragraph
from mask_compose import composite, render_text_layer
from raster_common import FontSet, PlanError, discover_fonts, dump_json, font_cmap, load_json, rect_intersection, selected_text, union_masks
from run_case import run


class OfflineTests(unittest.TestCase):
    example: Path

    @classmethod
    def setUpClass(cls) -> None:
        cls.plan = load_json(cls.example / "plan.json")
        cls.rendered = load_json(cls.example / "work" / "plan.rendered.json")

    def test_01_scientific_tokens_are_indivisible(self) -> None:
        tokens = [value for kind, value in atomic_tokens("浓度 H₂O 10⁻⁶ mol·L⁻¹ Na+/K+-ATPase") if kind == "text"]
        for scientific in ("H₂O", "10⁻⁶", "mol·L⁻¹", "Na+/K+-ATPase"):
            self.assertIn(scientific, tokens)

    def test_02_soft_wrap_reconstructs_exact_spaces(self) -> None:
        font_data = self.rendered["labels"][0]["layout"]["font"]
        fonts = FontSet([Path(path) for path in font_data["paths"]], 20, font_data["indexes"])
        original = "Sample concentration 10⁻⁶ mol·L⁻¹"
        lines = wrap_paragraph(original, fonts, 180)
        self.assertGreater(len(lines), 1)
        self.assertEqual("".join(line["text"] + (line["break"] or "") for line in lines), original)
        self.assertTrue(any("mol·L⁻¹" in line["text"] for line in lines))

    def test_03_language_modes_do_not_leak(self) -> None:
        label = {"id": "mode", "text": {"zh": "中文", "en": "English"}}
        self.assertEqual(selected_text(label, "zh")[0], "中文")
        self.assertEqual(selected_text(label, "en")[0], "English")
        self.assertEqual(selected_text(label, "bilingual")[0], "中文\nEnglish")
        label["language_order"] = ["en", "zh"]
        self.assertEqual(selected_text(label, "bilingual")[0], "English\n中文")

    def test_04_example_exact_text_and_audits_pass(self) -> None:
        report = load_json(self.example / "label_audit.json")
        self.assertTrue(report["passed"])
        self.assertEqual(report["labels_checked"], 2)
        for label in self.rendered["labels"]:
            self.assertEqual(reconstruct_draw_text(label["layout"]), label["layout"]["expected_text"])

    def test_05_example_has_zero_outside_mask_changes(self) -> None:
        report = load_json(self.example / "pixel_preservation.json")
        self.assertTrue(report["passed"])
        self.assertEqual(report["outside_changed_pixels"], 0)
        self.assertEqual(report["max_outside_channel_difference"], 0)

    def test_06_tampered_outside_pixel_is_detected(self) -> None:
        source = Image.open(self.example / "source.png").convert("RGB")
        changed = source.copy()
        masks = [Image.open(self.example / "masks" / f"label_{index}.png").convert("L") for index in (1, 2)]
        union = union_masks(masks, source.size)
        self.assertEqual(union.getpixel((0, 0)), 0)
        before = changed.getpixel((0, 0))
        changed.putpixel((0, 0), (255 - before[0], before[1], before[2]))
        report = pixel_preservation(source, changed, union)
        self.assertFalse(report["passed"])
        self.assertEqual(report["outside_changed_pixels"], 1)

    def test_07_dynamic_result_paths_exist(self) -> None:
        result = load_json(self.example / "result.json")
        self.assertEqual(result["status"], "complete")
        for key in ("corrected_image", "label_audit", "pixel_preservation"):
            self.assertTrue((self.example / result[key]).is_file(), key)

    def test_08_json_schema_partial_has_required_keys_and_no_fake_image(self) -> None:
        case = {
            "case_id": "partial-schema-test",
            "output_contract": {
                "type": "object", "additionalProperties": False,
                "required": ["case_id", "status", "corrected", "audit", "errors"],
                "properties": {
                    "case_id": {"type": "string"}, "status": {"type": "string", "enum": ["complete", "partial"]},
                    "corrected": {"type": "string"}, "audit": {"type": "string"}, "errors": {"type": "array"},
                },
            },
        }
        with tempfile.TemporaryDirectory(prefix=".test_contract_", dir=self.example) as temporary:
            result = write_result(case, temporary, {}, True, [])
            self.assertEqual(result["status"], "partial")
            self.assertEqual(set(result), {"case_id", "status", "corrected", "audit", "errors"})
            self.assertFalse((Path(temporary) / "corrected.png").exists())
            self.assertGreaterEqual(len(result["errors"]), 2)

    def test_09_missing_model_reconstruction_is_honest_partial(self) -> None:
        plan = copy.deepcopy(self.plan)
        plan["case_id"] = "missing-model-test"
        plan["source_image"] = str((self.example / "source.png").resolve())
        plan["labels"] = [copy.deepcopy(plan["labels"][0])]
        plan["labels"][0]["mask"] = str((self.example / "masks" / "label_1.png").resolve())
        plan["labels"][0]["background"] = {"strategy": "model"}
        case = {"case_id": "missing-model-test", "output_contract": {"corrected_image": "corrected.png", "label_audit": "label_audit.json", "pixel_preservation": "pixel_preservation.json"}}
        with tempfile.TemporaryDirectory(prefix=".test_partial_", dir=self.example) as temporary:
            root = Path(temporary)
            dump_json(root / "plan.json", plan)
            dump_json(root / "case.json", case)
            ok, errors = run(root / "case.json", root / "plan.json", root / "out", root / "work")
            result = load_json(root / "out" / "result.json")
            self.assertFalse(ok)
            self.assertEqual(result["status"], "partial")
            self.assertFalse((root / "out" / "corrected.png").exists())
            self.assertTrue(any("image edit tool" in error for error in errors))

    def test_10_protected_collision_rejects_layout(self) -> None:
        plan = copy.deepcopy(self.plan)
        plan["protected_objects"] = [{"id": "deliberate_test_obstacle", "bbox": [0, 0, 1000, 240]}]
        with self.assertRaises(PlanError):
            layout_plan(plan, self.example / "plan.json")

    def test_11_minimum_size_never_splits_long_token(self) -> None:
        plan = copy.deepcopy(self.plan)
        plan["labels"] = [copy.deepcopy(plan["labels"][0])]
        plan["labels"][0]["text"] = {"zh": "浓度", "en": "10⁻⁶mol·L⁻¹"}
        plan["labels"][0]["bounds"] = [48, 73, 105, 207]
        plan["labels"][0]["min_font_size"] = 26
        plan["labels"][0]["max_font_size"] = 26
        with self.assertRaises(PlanError) as context:
            layout_plan(plan, self.example / "plan.json")
        self.assertIn("indivisible", str(context.exception))

    def test_12_custom_nested_contract_and_status_enum(self) -> None:
        plan = copy.deepcopy(self.plan)
        plan["case_id"] = "custom-contract-test"
        plan["source_image"] = str((self.example / "source.png").resolve())
        for index, label in enumerate(plan["labels"], 1):
            label["mask"] = str((self.example / "masks" / f"label_{index}.png").resolve())
        case = {
            "case_id": "custom-contract-test",
            "output_contract": {
                "type": "object", "additionalProperties": False,
                "required": ["case_id", "run_status", "final_figure", "verification", "preservation", "errors"],
                "properties": {
                    "case_id": {"type": "string"},
                    "run_status": {"type": "string", "enum": ["success", "failed"]},
                    "final_figure": {"type": "string", "default": "art/final.png"},
                    "verification": {"type": "string", "default": "reports/labels.json"},
                    "preservation": {"type": "string", "default": "reports/pixels.json"},
                    "errors": {"type": "array"},
                },
            },
        }
        with tempfile.TemporaryDirectory(prefix=".test_custom_", dir=self.example) as temporary:
            root = Path(temporary)
            dump_json(root / "plan.json", plan)
            dump_json(root / "case.json", case)
            ok, errors = run(root / "case.json", root / "plan.json", root / "out", root / "work")
            result = load_json(root / "out" / "result.json")
            self.assertTrue(ok, errors)
            self.assertEqual(result["run_status"], "success")
            self.assertTrue((root / "out" / "art" / "final.png").is_file())
            self.assertTrue((root / "out" / "reports" / "labels.json").is_file())
            self.assertTrue((root / "out" / "reports" / "pixels.json").is_file())

    def test_13_audit_result_name_keeps_audit_role(self) -> None:
        self.assertEqual(infer_role("audit_result", "audit_result.json"), "label_audit")
        self.assertEqual(infer_role("label_check_result", "label_check_result.json"), "label_audit")

    def test_14_contract_image_extension_controls_encoded_format(self) -> None:
        case = {
            "case_id": "jpeg-contract-test",
            "output_contract": {"corrected_image": "art/final.jpg"},
        }
        with tempfile.TemporaryDirectory(prefix=".test_jpeg_", dir=self.example) as temporary:
            result = write_result(case, temporary, {"image": self.example / "corrected.png"}, True, [])
            with Image.open(Path(temporary) / result["corrected_image"]) as image:
                self.assertEqual(image.format, "JPEG")

    def test_15_svg_contract_emits_editable_svg_not_mislabeled_png(self) -> None:
        self.assertEqual(infer_role("editable_svg", "final.svg"), "image")
        case = {
            "case_id": "svg-contract-test",
            "output_contract": {"corrected_image": "art/final.svg"},
        }
        artifacts = {
            "image": self.example / "corrected.png",
            "pretext": self.example / "work" / "pretext.png",
            "plan": self.example / "work" / "plan.rendered.json",
        }
        with tempfile.TemporaryDirectory(prefix=".test_svg_", dir=self.example) as temporary:
            result = write_result(case, temporary, artifacts, True, [])
            svg_path = Path(temporary) / result["corrected_image"]
            text = svg_path.read_text(encoding="utf-8")
            self.assertTrue(text.startswith("<?xml"))
            self.assertIn("<svg", text)
            self.assertIn("<text", text)
            self.assertIn("样本浓度", text)
            self.assertIn("Sample concentration", text)

    def test_16_missing_explicit_font_is_not_silently_replaced(self) -> None:
        plan = copy.deepcopy(self.plan)
        plan["labels"] = [copy.deepcopy(plan["labels"][0])]
        plan["labels"][0]["mask"] = str((self.example / "masks" / "label_1.png").resolve())
        plan["font_paths"] = ["/definitely/missing/f2630d48-font.ttf"]
        with self.assertRaises(PlanError) as context:
            layout_plan(plan, self.example / "plan.json")
        self.assertIn("font", str(context.exception).lower())

    def test_17_explicit_fonts_do_not_gain_undeclared_fallbacks(self) -> None:
        latin_only = next(
            (path for path in discover_fonts() if ord("中") not in font_cmap(path, 0)),
            None,
        )
        self.assertIsNotNone(latin_only, "test requires one discovered font without CJK coverage")
        plan = copy.deepcopy(self.plan)
        plan["labels"] = [copy.deepcopy(plan["labels"][0])]
        plan["labels"][0]["mask"] = str((self.example / "masks" / "label_1.png").resolve())
        plan["labels"][0]["text"] = {"zh": "中", "en": "English"}
        plan["language_mode"] = "zh"
        plan["font_paths"] = [str(latin_only)]
        with self.assertRaises(PlanError) as context:
            layout_plan(plan, self.example / "plan.json")
        self.assertIn("missing glyph", str(context.exception).lower())

    def test_18_partial_never_uses_success_only_status_enum(self) -> None:
        case = {
            "case_id": "impossible-status-test",
            "output_contract": {
                "type": "object",
                "required": ["case_id", "status", "errors"],
                "properties": {
                    "case_id": {"type": "string"},
                    "status": {"type": "string", "enum": ["success"]},
                    "errors": {"type": "array"},
                },
            },
        }
        with tempfile.TemporaryDirectory(prefix=".test_status_", dir=self.example) as temporary:
            result = write_result(case, temporary, {}, False, ["deliberate incomplete run"])
            self.assertNotEqual(result["status"], "success")
            self.assertIn("deliberate incomplete run", result["errors"])

    def test_19_placement_uses_obstacle_edges_not_only_fixed_grid(self) -> None:
        font_data = self.rendered["labels"][0]["layout"]["font"]
        with tempfile.TemporaryDirectory(prefix=".test_edges_", dir=self.example) as temporary:
            root = Path(temporary)
            source = Image.new("RGB", (1000, 100), "white")
            source_path = root / "source.png"
            source.save(source_path)
            plan = {
                "schema_version": "1.0",
                "case_id": "obstacle-edge-test",
                "source_image": "source.png",
                "language_mode": "en",
                "font_paths": [font_data["paths"][0]],
                "min_font_size": 20,
                "max_font_size": 20,
                "padding": 0,
                "protected_objects": [
                    {"id": "left", "bbox": [0, 0, 100, 100]},
                    {"id": "right", "bbox": [160, 0, 1000, 100]},
                ],
                "labels": [{
                    "id": "edge",
                    "mask_rect": [0, 0, 1000, 100],
                    "bounds": [0, 0, 1000, 100],
                    "text": {"zh": "边缘", "en": "AB"},
                    "align": "left",
                    "valign": "top",
                    "background": {"strategy": "solid", "color": [255, 255, 255]},
                }],
            }
            plan_path = root / "plan.json"
            dump_json(plan_path, plan)
            rendered, _, _ = layout_plan(plan, plan_path)
            layout = rendered["labels"][0]["layout"]
            x0, _, x1, _ = layout["text_rect"]
            self.assertGreaterEqual(x0, 100)
            self.assertLessEqual(x1, 160)

    def test_20_italic_ink_overhang_is_kept_clear_of_protected_objects(self) -> None:
        italic_candidates = [
            Path("/System/Library/Fonts/Supplemental/Arial Italic.ttf"),
            Path("/System/Library/Fonts/Supplemental/Times New Roman Italic.ttf"),
            *discover_fonts(),
        ]
        italic = next((path for path in italic_candidates if "italic" in path.name.lower() and path.is_file()), None)
        if italic is None:
            self.skipTest("no local italic font available for overhang regression")
        with tempfile.TemporaryDirectory(prefix=".test_overhang_", dir=self.example) as temporary:
            root = Path(temporary)
            source = Image.new("RGB", (200, 100), "white")
            source_path = root / "source.png"
            source.save(source_path)
            plan = {
                "schema_version": "1.0",
                "case_id": "italic-overhang-test",
                "source_image": "source.png",
                "language_mode": "en",
                "font_paths": [str(italic)],
                "min_font_size": 40,
                "max_font_size": 40,
                "padding": 0,
                "protected_objects": [{"id": "overhang_guard", "bbox": [32, 20, 45, 80]}],
                "labels": [{
                    "id": "italic_f",
                    "mask_rect": [0, 0, 200, 100],
                    "bounds": [20, 20, 180, 80],
                    "text": {"zh": "斜体", "en": "f"},
                    "align": "left",
                    "valign": "top",
                    "background": {"strategy": "solid", "color": [255, 255, 255]},
                }],
            }
            plan_path = root / "plan.json"
            dump_json(plan_path, plan)
            rendered, _, _ = layout_plan(plan, plan_path)
            label = rendered["labels"][0]
            ink_bbox = render_text_layer(label, source.size).getchannel("A").getbbox()
            self.assertIsNotNone(ink_bbox)
            self.assertFalse(rect_intersection(ink_bbox, (32, 20, 45, 80)))
            rendered["protected_objects"] = [{"id": "forced_ink_collision", "bbox": list(ink_bbox)}]
            rendered_path = root / "plan.rendered.json"
            dump_json(rendered_path, rendered)
            final, prepared, _, _ = composite(rendered, rendered_path)
            corrected_path = root / "corrected.png"
            pretext_path = root / "pretext.png"
            final.save(corrected_path)
            prepared.save(pretext_path)
            label_report, _ = audit(rendered, rendered_path, corrected_path, pretext_path)
            self.assertFalse(label_report["passed"])
            self.assertIn(
                "forced_ink_collision",
                label_report["labels"][0]["actual_ink_protected_collision_ids"],
            )

    def test_21_mixed_cjk_opening_punctuation_moves_to_next_line(self) -> None:
        font_data = self.rendered["labels"][0]["layout"]["font"]
        fonts = FontSet([Path(path) for path in font_data["paths"]], 20, font_data["indexes"])
        original = "中文（ A"
        lines = wrap_paragraph(original, fonts, int(fonts.width("中文（")) + 1)
        self.assertEqual("".join(line["text"] + (line["break"] or "") for line in lines), original)
        self.assertFalse(any(line["text"].endswith("（") for line in lines[:-1]))
        self.assertTrue(any(line["text"].startswith("（") for line in lines[1:]))

    def test_22_layout_and_audit_use_the_same_actual_ink_contrast_region(self) -> None:
        font_path = self.rendered["labels"][0]["layout"]["font"]["paths"][0]
        with tempfile.TemporaryDirectory(prefix=".test_contrast_region_", dir=self.example) as temporary:
            root = Path(temporary)
            source_path = root / "source.png"
            Image.new("RGB", (240, 140), "white").save(source_path)
            plan = {
                "schema_version": "1.0", "case_id": "contrast-region-test",
                "source_image": "source.png", "language_mode": "en",
                "font_paths": [font_path], "min_font_size": 40, "max_font_size": 40,
                "padding": 0, "color": [0, 0, 0],
                "labels": [{
                    "id": "A", "mask_rect": [10, 10, 230, 130], "bounds": [20, 20, 180, 120],
                    "text": {"zh": "甲", "en": "A"}, "align": "left", "valign": "top",
                    "background": {"strategy": "original"},
                }],
            }
            plan_path = root / "plan.json"
            dump_json(plan_path, plan)
            rendered, _, _ = layout_plan(plan, plan_path)
            text_rect = rendered["labels"][0]["layout"]["text_rect"]
            noise_xy = (text_rect[2] - 1, text_rect[3] - 1)
            alpha = render_text_layer(rendered["labels"][0], (240, 140)).getchannel("A")
            self.assertEqual(alpha.getpixel(noise_xy), 0, "noise must be outside actual ink")
            source = Image.open(source_path).convert("RGB")
            source.putpixel(noise_xy, (0, 0, 0))
            source.save(source_path)
            case_path = root / "case.json"
            dump_json(case_path, {
                "case_id": "contrast-region-test",
                "output_contract": {"corrected_image": "corrected.png", "label_audit": "label_audit.json", "pixel_preservation": "pixel_preservation.json"},
            })
            ok, errors = run(case_path, plan_path, root / "out", root / "work")
            self.assertTrue(ok, errors)
            report = load_json(root / "out" / "label_audit.json")
            self.assertEqual(report["labels"][0]["contrast_basis"], "minimum_pretext_background_pixel")

    def test_23_svg_records_explicit_font_fallback_for_every_editable_run(self) -> None:
        case = {"case_id": "svg-fallback-metadata-test", "output_contract": {"corrected_image": "art/final.svg"}}
        artifacts = {
            "image": self.example / "corrected.png", "pretext": self.example / "work" / "pretext.png",
            "plan": self.example / "work" / "plan.rendered.json",
        }
        with tempfile.TemporaryDirectory(prefix=".test_svg_fallback_", dir=self.example) as temporary:
            result = write_result(case, temporary, artifacts, True, [])
            root = ET.parse(Path(temporary) / result["corrected_image"]).getroot()
            spans = root.findall(".//{http://www.w3.org/2000/svg}tspan")
            self.assertTrue(spans)
            for span in spans:
                self.assertIn("data-font-path", span.attrib)
                self.assertIn("data-font-index", span.attrib)
                self.assertIn("data-font-fallback-paths", span.attrib)
                self.assertNotEqual(span.attrib["font-family"], "sans-serif")

    def test_24_rgba_transparent_and_translucent_pixels_remain_exact_outside_mask(self) -> None:
        font_path = self.rendered["labels"][0]["layout"]["font"]["paths"][0]
        with tempfile.TemporaryDirectory(prefix=".test_rgba_", dir=self.example) as temporary:
            root = Path(temporary)
            source = Image.new("RGBA", (220, 120), (237, 242, 248, 255))
            source.putpixel((10, 10), (17, 33, 49, 0))
            source.putpixel((11, 10), (90, 80, 70, 128))
            source_path = root / "source.png"
            source.save(source_path)
            plan = {
                "schema_version": "1.0", "case_id": "rgba-preservation-test",
                "source_image": "source.png", "language_mode": "en",
                "font_paths": [font_path], "min_font_size": 30, "max_font_size": 30, "padding": 4,
                "labels": [{
                    "id": "rgba", "mask_rect": [30, 20, 200, 100], "bounds": [34, 24, 196, 96],
                    "text": {"zh": "透明", "en": "RGBA"}, "background": {"strategy": "original"},
                }],
            }
            plan_path = root / "plan.json"
            case_path = root / "case.json"
            dump_json(plan_path, plan)
            dump_json(case_path, {
                "case_id": "rgba-preservation-test",
                "output_contract": {"corrected_image": "corrected.png", "label_audit": "label_audit.json", "pixel_preservation": "pixel_preservation.json"},
            })
            ok, errors = run(case_path, plan_path, root / "out", root / "work")
            self.assertTrue(ok, errors)
            pixels = load_json(root / "out" / "pixel_preservation.json")
            self.assertEqual(pixels["outside_changed_pixels"], 0)
            self.assertEqual(pixels["max_outside_channel_difference"], 0)
            final = Image.open(root / "out" / "corrected.png").convert("RGBA")
            self.assertEqual(final.getpixel((10, 10)), (17, 33, 49, 0))
            self.assertEqual(final.getpixel((11, 10)), (90, 80, 70, 128))

    def test_25_complex_bilingual_fallback_runs_preserve_exact_unicode(self) -> None:
        paths = discover_fonts()
        latin = next((path for path in paths if ord("中") not in font_cmap(path, 0)), None)
        cjk = next((path for path in paths if ord("中") in font_cmap(path, 0)), None)
        self.assertIsNotNone(latin, "test requires a Latin-only local font")
        self.assertIsNotNone(cjk, "test requires a CJK local font")
        with tempfile.TemporaryDirectory(prefix=".test_bilingual_fallback_", dir=self.example) as temporary:
            root = Path(temporary)
            source_path = root / "source.png"
            Image.new("RGB", (520, 260), "white").save(source_path)
            zh = "细胞 Na+/K+-ATPase 10⁻⁶ mol·L⁻¹"
            en = "Membrane potential (mV) & rate"
            plan = {
                "schema_version": "1.0", "case_id": "bilingual-fallback-test",
                "source_image": "source.png", "language_mode": "bilingual",
                "font_paths": [str(latin), str(cjk)], "font_indexes": [0, 0],
                "min_font_size": 14, "max_font_size": 27, "padding": 5,
                "labels": [{
                    "id": "mixed", "mask_rect": [10, 10, 510, 250], "bounds": [15, 15, 505, 245],
                    "text": {"zh": zh, "en": en}, "language_order": ["zh", "en"],
                    "background": {"strategy": "original"},
                }],
            }
            plan_path = root / "plan.json"
            dump_json(plan_path, plan)
            rendered, _, _ = layout_plan(plan, plan_path)
            layout = rendered["labels"][0]["layout"]
            self.assertEqual(reconstruct_draw_text(layout), zh + "\n" + en)
            fonts = FontSet([Path(path) for path in layout["font"]["paths"]], layout["font_size"], layout["font"]["indexes"])
            used_indexes = {index for line in layout["lines"] for index, _ in fonts.runs(line["text"])}
            self.assertEqual(used_indexes, {0, 1})

    def test_26_svg_xml_special_characters_and_soft_breaks_are_lossless(self) -> None:
        plan = copy.deepcopy(self.plan)
        plan["case_id"] = "svg-special-characters-test"
        plan["source_image"] = str((self.example / "source.png").resolve())
        for index, label in enumerate(plan["labels"], 1):
            label["mask"] = str((self.example / "masks" / f"label_{index}.png").resolve())
        plan["labels"] = [copy.deepcopy(plan["labels"][0])]
        plan["labels"][0]["text"] = {"zh": "中文（A&B）", "en": "A & B < C"}
        with tempfile.TemporaryDirectory(prefix=".test_svg_special_", dir=self.example) as temporary:
            root = Path(temporary)
            plan_path = root / "plan.json"
            case_path = root / "case.json"
            dump_json(plan_path, plan)
            dump_json(case_path, {"case_id": plan["case_id"], "output_contract": {"corrected_image": "final.svg"}})
            ok, errors = run(case_path, plan_path, root / "out", root / "work")
            self.assertTrue(ok, errors)
            svg_root = ET.parse(root / "out" / "final.svg").getroot()
            texts = svg_root.findall(".//{http://www.w3.org/2000/svg}text")
            self.assertEqual(["".join(span.text or "" for span in text) for text in texts], [line["text"] for line in load_json(root / "work" / "plan.rendered.json")["labels"][0]["layout"]["lines"]])

    def test_27_consecutive_cjk_opening_punctuation_moves_as_a_run(self) -> None:
        font_data = self.rendered["labels"][0]["layout"]["font"]
        fonts = FontSet([Path(path) for path in font_data["paths"]], 20, font_data["indexes"])
        original = "中文（（A"
        lines = wrap_paragraph(original, fonts, int(fonts.width("中文（（")) + 1)
        self.assertEqual("".join(line["text"] + (line["break"] or "") for line in lines), original)
        self.assertFalse(any(line["text"].endswith(tuple(OPENING)) for line in lines[:-1]))
        self.assertEqual(lines[-1]["text"], "（（A")

    def test_28_whitespace_separated_closing_punctuation_stays_off_line_start(self) -> None:
        font_data = self.rendered["labels"][0]["layout"]["font"]
        fonts = FontSet([Path(path) for path in font_data["paths"]], 20, font_data["indexes"])
        original = "中文A） ）"
        lines = wrap_paragraph(original, fonts, int(fonts.width("中文A）")) + 1)
        self.assertEqual("".join(line["text"] + (line["break"] or "") for line in lines), original)
        self.assertFalse(any(line["text"].startswith(tuple(CLOSING)) for line in lines[1:]))
        self.assertEqual(lines[-1]["text"], "A） ）")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    default_example = Path(__file__).resolve().parents[2] / "outputs" / "example"
    parser.add_argument("--example-dir", default=str(default_example))
    args = parser.parse_args()
    OfflineTests.example = Path(args.example_dir).resolve()
    suite = unittest.TestLoader().loadTestsFromTestCase(OfflineTests)
    test_ids = [test.id() for test in suite]
    stream = io.StringIO()
    result = unittest.TextTestRunner(stream=stream, verbosity=2).run(suite)
    print(stream.getvalue(), end="")
    report = {
        "status": "passed" if result.wasSuccessful() else "failed",
        "pillow_version": PIL.__version__,
        "tests_run": result.testsRun,
        "failures": len(result.failures), "errors": len(result.errors), "skipped": len(result.skipped),
        "test_ids": test_ids,
        "failure_details": [trace for _, trace in result.failures],
        "error_details": [trace for _, trace in result.errors],
    }
    dump_json(OfflineTests.example / "self_tests.json", report)
    return 0 if result.wasSuccessful() else 1


if __name__ == "__main__":
    raise SystemExit(main())
