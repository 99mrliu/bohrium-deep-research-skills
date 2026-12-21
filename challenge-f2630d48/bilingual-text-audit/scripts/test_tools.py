#!/usr/bin/env python3
"""Stdlib regression tests for exact label and dynamic result handling."""

from __future__ import annotations

import argparse
import json
from pathlib import Path
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "skill" / "scripts"))

from build_result import build, coerce_contract  # noqa: E402
from validate_labels import lines_match_target, validate  # noqa: E402


def ledger(target: str = "IL-6 (pg mL⁻¹)", language: str = "en") -> dict:
    return {
        "case_id": "unit",
        "output_language": "en",
        "labels": [{"id": "x", "target": target, "language": language}],
    }


def observed(text: str) -> dict:
    return {
        "case_id": "unit",
        "output_language": "en",
        "labels": [{"id": "x", "text": text, "method": "unit"}],
    }


class ExactLabelTests(unittest.TestCase):
    def test_exact_text_passes(self) -> None:
        self.assertTrue(validate(ledger(), observed("IL-6 (pg mL⁻¹)"))["passed"])

    def test_hyphen_and_exponent_mismatch_fails(self) -> None:
        self.assertFalse(validate(ledger(), observed("IL6 (pg mL^-1)"))["passed"])

    def test_unicode_normalization_is_not_applied(self) -> None:
        composed = "Café"
        decomposed = "Cafe\u0301"
        self.assertFalse(validate(ledger(composed), observed(decomposed))["passed"])

    def test_english_reflow_only_at_existing_separator(self) -> None:
        self.assertTrue(lines_match_target("Untreated control", ["Untreated", "control"], True, "en"))
        self.assertFalse(lines_match_target("Untreated control", ["Untreat", "ed control"], True, "en"))

    def test_existing_hyphen_can_end_line(self) -> None:
        self.assertTrue(lines_match_target("Low-dose treatment", ["Low-", "dose treatment"], True, "en"))
        self.assertFalse(lines_match_target("Lowdose treatment", ["Low-", "dose treatment"], True, "en"))

    def test_chinese_reflow_does_not_need_spaces(self) -> None:
        self.assertTrue(lines_match_target("未处理对照", ["未处理", "对照"], True, "zh"))

    def test_missing_label_fails(self) -> None:
        data = observed("IL-6 (pg mL⁻¹)")
        data["labels"] = []
        report = validate(ledger(), data)
        self.assertFalse(report["passed"])
        self.assertIn("missing_observed", {item["code"] for item in report["errors"]})

    def test_bilingual_pair_is_required(self) -> None:
        data = {
            "case_id": "unit",
            "output_language": "bilingual",
            "labels": [{"id": "x", "pair_id": "p", "target": "处理组", "language": "zh"}],
        }
        actual = {
            "case_id": "unit",
            "output_language": "bilingual",
            "labels": [{"id": "x", "text": "处理组", "method": "unit"}],
        }
        self.assertFalse(validate(data, actual)["passed"])


class ResultTests(unittest.TestCase):
    def setUp(self) -> None:
        work_parent = ROOT / "outputs" / "example"
        work_parent.mkdir(parents=True, exist_ok=True)
        self.temp = tempfile.TemporaryDirectory(prefix="tool-test-", dir=work_parent)
        self.output = Path(self.temp.name)
        self.case = {
            "case_id": "unit-result",
            "output_language": "bilingual",
            "output_contract": {
                "type": "object",
                "additionalProperties": False,
                "required": ["case_id", "status", "corrected_png", "label_audit", "language", "limitations"],
                "properties": {
                    "case_id": {"type": "string"},
                    "status": {"type": "string", "enum": ["success", "partial"]},
                    "corrected_png": {"type": "string"},
                    "label_audit": {"type": "string"},
                    "language": {"type": "string"},
                    "limitations": {"type": "array", "items": {"type": "string"}},
                },
            },
        }
        self.case_path = self.output / "case.json"
        self.case_path.write_text(json.dumps(self.case), encoding="utf-8")
        (self.output / "figure.png").write_bytes(b"test placeholder, not an image-validation test")
        (self.output / "audit.json").write_text('{"passed": true}\n', encoding="utf-8")

    def tearDown(self) -> None:
        self.temp.cleanup()

    def args(self, status: str = "success") -> argparse.Namespace:
        return argparse.Namespace(
            case=self.case_path,
            output_dir=self.output,
            image=self.output / "figure.png",
            svg=None,
            audit=self.output / "audit.json",
            candidate=None,
            status=status,
        )

    def test_dynamic_success_result(self) -> None:
        result, errors, _ = build(self.args())
        self.assertEqual(errors, [])
        self.assertEqual(result["case_id"], "unit-result")
        self.assertEqual(result["corrected_png"], "figure.png")
        self.assertEqual(result["label_audit"], "audit.json")
        self.assertEqual(result["language"], "bilingual")
        self.assertEqual(result["status"], "success")

    def test_missing_artifact_becomes_partial(self) -> None:
        args = self.args("partial")
        args.image = self.output / "missing.png"
        result, errors, _ = build(args)
        self.assertTrue(errors)
        self.assertEqual(result["status"], "partial")
        self.assertIsNone(result["corrected_png"])
        self.assertTrue(result["limitations"])

    def test_simple_fields_contract(self) -> None:
        schema = coerce_contract({"fields": {"case_id": "string", "status": "string"}})
        self.assertIsNotNone(schema)
        self.assertEqual(set(schema["required"]), {"case_id", "status"})


if __name__ == "__main__":
    unittest.main(verbosity=2)
