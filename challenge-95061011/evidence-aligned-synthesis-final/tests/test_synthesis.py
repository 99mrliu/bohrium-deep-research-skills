#!/usr/bin/env python3
from __future__ import annotations

import copy
import hashlib
import json
import shutil
import sys
import tempfile
import unittest
from pathlib import Path

sys.dont_write_bytecode = True
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

from compare_estimands import run  # noqa: E402
from estimand_core import SchemaError, load_json  # noqa: E402


class SynthesisTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        self.input = self.root / "input"
        self.work = self.root / "work"
        shutil.copytree(ROOT / "example" / "input", self.input)
        shutil.copytree(ROOT / "example" / "work", self.work)
        self.envelope = load_json(self.work / "estimands.json")

    def tearDown(self) -> None:
        self.temp.cleanup()

    def execute(self, name: str = "output") -> dict:
        (self.work / "estimands.json").write_text(
            json.dumps(self.envelope, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
        )
        return run(self.input, self.work, self.root / name)

    def test_consensus_and_partial_consensus_are_scoped(self) -> None:
        result = self.execute()
        topics = {item["topic_id"]: item for item in result["synthesis"]["topics"]}
        self.assertEqual(topics["dye-removal-direction"]["classification"], "consensus")
        self.assertEqual(topics["dye-removal-direction"]["quantitative_scope_state"], "not_applicable")
        self.assertEqual(topics["quantitative-comparability"]["classification"], "partial_consensus")
        self.assertEqual(topics["quantitative-comparability"]["quantitative_scope_state"], "not_established")
        self.assertEqual(result["status"], "success")

    def test_disagreement_without_explanation_is_honest_partial(self) -> None:
        topic = self.envelope["synthesis_topics"][0]
        topic["claims"][1]["polarity"] = "opposes"
        topic["claims"][1]["direction"] = "increase"
        topic["claims"][1]["statement"] = "Negative-control claim used only to exercise disagreement classification."
        topic["explanations"] = []
        result = self.execute()
        self.assertEqual(result["status"], "partial")
        codes = {item["code"] for item in result["uncertainty"]}
        self.assertIn("DISAGREEMENT_UNEXPLAINED", codes)
        self.assertIn("INCOMPLETE_WORK", codes)

    def test_disagreement_with_unresolved_explanation_remains_completed(self) -> None:
        topic = self.envelope["synthesis_topics"][0]
        topic["claims"][1]["polarity"] = "opposes"
        topic["claims"][1]["direction"] = "increase"
        topic["claims"][1]["statement"] = "Negative-control claim used only to exercise disagreement classification."
        topic["explanations"] = [{
            "explanation_id": "unresolved-direction-conflict",
            "category": "unresolved",
            "dimensions": ["estimate.direction"],
            "statement": "The supplied claims conflict, but the fixture does not establish why.",
            "status": "unresolved",
            "evidence": [{
                "source_document_id": "paper-b",
                "paragraph_id": "p3",
                "quote": "a decrease in aqueous dye concentration was the qualitative direction.",
            }],
        }]
        result = self.execute()
        self.assertEqual(result["status"], "success")
        codes = {item["code"] for item in result["uncertainty"]}
        self.assertIn("UNRESOLVED_DIFFERENCE", codes)
        self.assertNotIn("DISAGREEMENT_UNEXPLAINED", codes)

    def test_nonexact_claim_quote_is_rejected(self) -> None:
        self.envelope["synthesis_topics"][0]["claims"][0]["evidence"][0]["quote"] = "Invented claim quotation"
        with self.assertRaises(SchemaError):
            self.execute()

    def test_claim_evidence_cannot_cross_sources(self) -> None:
        self.envelope["synthesis_topics"][0]["claims"][0]["evidence"][0]["source_document_id"] = "paper-b"
        with self.assertRaises(SchemaError):
            self.execute()

    def test_primary_evidence_field_path_must_exist(self) -> None:
        self.envelope["records"][0]["evidence"][0]["fields"].append("invented.field")
        with self.assertRaises(SchemaError):
            self.execute()

    def test_field_coverage_detects_unlinked_cells_without_erasing_result(self) -> None:
        for evidence in self.envelope["records"][0]["evidence"]:
            evidence.pop("fields", None)
        result = self.execute()
        row = next(item for item in result["coverage"]["fields"] if item["estimand_id"] == "a-decolorization")
        self.assertEqual(row["linked_fields"], [])
        self.assertEqual(row["coverage_ratio"], 0.0)
        self.assertEqual(result["status"], "success")
        self.assertTrue(any(item["code"] == "FIELD_EVIDENCE_UNLINKED" for item in result["uncertainty"]))

    def test_missing_synthesis_topics_is_honest_partial(self) -> None:
        self.envelope.pop("synthesis_topics")
        result = self.execute()
        self.assertEqual(result["status"], "partial")
        self.assertEqual(result["synthesis"]["topics"], [])
        self.assertIn("SYNTHESIS_TOPICS_MISSING", {item["code"] for item in result["uncertainty"]})

    def test_limitation_quote_must_be_exact(self) -> None:
        self.envelope["records"][0]["limitations"][0]["evidence"][0]["quote"] = "Invented limitation quotation"
        with self.assertRaises(SchemaError):
            self.execute()

    def test_dynamic_contract_synthesis_fields_preserve_types(self) -> None:
        case = load_json(self.input / "case.json")
        case["output_contract"] = {
            "status": "",
            "synthesis": {},
            "evidence_alignment": [],
            "evidence_cards": [],
            "coverage": {},
            "synthesis_report": "",
            "custom_list": [],
        }
        (self.input / "case.json").write_text(json.dumps(case, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        result = self.execute()
        self.assertEqual(set(result), set(case["output_contract"]) | {"case_id"})
        self.assertIsInstance(result["synthesis"], dict)
        self.assertIsInstance(result["evidence_alignment"], list)
        self.assertIsInstance(result["evidence_cards"], list)
        self.assertIsInstance(result["coverage"], dict)
        self.assertEqual(result["synthesis_report"], "synthesis-report.md")
        self.assertEqual(result["custom_list"], [])
        self.assertEqual(result["status"], "partial")

    def test_evidence_cards_cover_claims_and_explanations(self) -> None:
        result = self.execute()
        cards = result["evidence_cards"]
        self.assertEqual(len(cards), 10)
        self.assertEqual(sum(item["card_type"] == "claim" for item in cards), 6)
        self.assertEqual(sum(item["card_type"] == "difference_explanation" for item in cards), 4)
        self.assertTrue(all(item["evidence"] for item in cards))

    def test_repeated_runs_are_byte_identical(self) -> None:
        first = self.execute("first")
        second = self.execute("second")
        self.assertEqual(first, second)
        names = ["comparison-matrix.md", "comparison-operations.md", "synthesis-report.md",
                 "evidence-cards.jsonl.txt", "result.json"]
        for name in names:
            first_bytes = (self.root / "first" / name).read_bytes()
            second_bytes = (self.root / "second" / name).read_bytes()
            self.assertEqual(first_bytes, second_bytes, name)
            self.assertEqual(hashlib.sha256(first_bytes).hexdigest(), hashlib.sha256(second_bytes).hexdigest(), name)


if __name__ == "__main__":
    unittest.main()
