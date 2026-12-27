#!/usr/bin/env python3
"""Failure reproductions for conservative cross-document direction claims."""
from __future__ import annotations

import copy
import sys
import unittest
from pathlib import Path

sys.dont_write_bytecode = True
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

from estimand_core import (  # noqa: E402
    evaluate_operation, load_all_corpus_documents, load_json, validate_operation_requests,
    validate_records,
)


class DirectionConservatismTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.input_root = ROOT / "example" / "input"
        cls.case = load_json(cls.input_root / "case.json")
        cls.workorder = load_json(cls.input_root / "comparison-workorder.json")
        cls.envelope = load_json(ROOT / "example" / "work" / "estimands.json")
        cls.documents = load_all_corpus_documents(cls.input_root, cls.case["corpus_documents"])
        task_text = (cls.input_root / "task.md").read_text(encoding="utf-8")
        cls.indexed = validate_records(
            cls.envelope["records"], cls.documents, cls.case["case_id"],
            cls.workorder["task_id"], task_text,
        )
        cls.requests = validate_operation_requests(cls.workorder["operation_requests"], cls.indexed)

    def direction_request(self, ids: list[str]) -> dict:
        return {
            "operation_id": "direction-reproduction",
            "operation": "DIRECTION",
            "estimand_ids": ids,
            "caveats": ["Directions are qualitative; no cross-document consensus is asserted unless the estimands match."],
        }

    def test_unlike_metrics_and_populations_never_yield_consensus(self) -> None:
        result = evaluate_operation(self.direction_request(["a-decolorization", "b-adsorption"]), self.indexed)
        self.assertTrue(result["allowed"])
        self.assertEqual(result["direction_relation"], "not_assessable")
        self.assertTrue(any("No cross-document consensus" in item for item in result["caveats"]))

    def test_same_estimand_with_same_direction_is_consistent(self) -> None:
        indexed = copy.deepcopy(self.indexed)
        indexed["c-decolorization-hours"] = copy.deepcopy(indexed["a-decolorization"])
        indexed["c-decolorization-hours"]["estimand_id"] = "c-decolorization-hours"
        indexed["c-decolorization-hours"]["source_document_id"] = "paper-c"
        indexed["c-decolorization-hours"]["evidence"] = copy.deepcopy(indexed["a-decolorization"]["evidence"])
        # Reuse the exact paper-c paragraph while preserving all semantic dimensions.
        quote = self.documents["paper-c"]["paragraphs"]["p2"]
        indexed["c-decolorization-hours"]["evidence"] = [{
            "source_document_id": "paper-c", "paragraph_id": "p2", "quote": quote,
        }]
        result = evaluate_operation(self.direction_request(["a-decolorization", "c-decolorization-hours"]), indexed)
        self.assertEqual(result["direction_relation"], "consistent")

    def test_same_estimand_with_opposite_directions_is_divergent(self) -> None:
        indexed = copy.deepcopy(self.indexed)
        indexed["c-decolorization-hours"] = copy.deepcopy(indexed["a-decolorization"])
        indexed["c-decolorization-hours"]["estimand_id"] = "c-decolorization-hours"
        indexed["c-decolorization-hours"]["source_document_id"] = "paper-c"
        indexed["c-decolorization-hours"]["estimate"]["direction"] = "increase"
        indexed["c-decolorization-hours"]["evidence"] = [{
            "source_document_id": "paper-c", "paragraph_id": "p2",
            "quote": self.documents["paper-c"]["paragraphs"]["p2"],
        }]
        result = evaluate_operation(self.direction_request(["a-decolorization", "c-decolorization-hours"]), indexed)
        self.assertEqual(result["direction_relation"], "divergent")

    def test_unknown_population_prevents_consensus_claim(self) -> None:
        indexed = copy.deepcopy(self.indexed)
        indexed["c-decolorization-hours"] = copy.deepcopy(indexed["a-decolorization"])
        indexed["c-decolorization-hours"]["estimand_id"] = "c-decolorization-hours"
        indexed["c-decolorization-hours"]["source_document_id"] = "paper-c"
        indexed["c-decolorization-hours"]["population"] = "not_reported"
        indexed["c-decolorization-hours"]["evidence"] = [{
            "source_document_id": "paper-c", "paragraph_id": "p2",
            "quote": self.documents["paper-c"]["paragraphs"]["p2"],
        }]
        result = evaluate_operation(self.direction_request(["a-decolorization", "c-decolorization-hours"]), indexed)
        self.assertTrue(result["allowed"])
        self.assertEqual(result["direction_relation"], "not_assessable")


if __name__ == "__main__":
    unittest.main()
