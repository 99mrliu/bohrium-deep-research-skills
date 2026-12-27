#!/usr/bin/env python3
"""Failure reproductions for the final-r3 input-validation corrections."""
from __future__ import annotations

import copy
import sys
import unittest
from pathlib import Path

sys.dont_write_bytecode = True
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

from estimand_core import (  # noqa: E402
    SchemaError, load_all_corpus_documents, load_json, validate_operation_requests,
    validate_records,
)


class FinalR3RegressionTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.input_root = ROOT / "example" / "input"
        cls.case = load_json(cls.input_root / "case.json")
        cls.workorder = load_json(cls.input_root / "comparison-workorder.json")
        cls.envelope = load_json(ROOT / "example" / "work" / "estimands.json")
        cls.documents = load_all_corpus_documents(cls.input_root, cls.case["corpus_documents"])
        cls.task_text = (cls.input_root / "task.md").read_text(encoding="utf-8")
        cls.indexed = validate_records(
            cls.envelope["records"], cls.documents, cls.case["case_id"],
            cls.workorder["task_id"], cls.task_text,
        )

    def validate(self, records: list) -> None:
        validate_records(records, self.documents, self.case["case_id"],
                         self.workorder["task_id"], self.task_text)

    def test_non_finite_estimate_is_rejected(self) -> None:
        records = copy.deepcopy(self.envelope["records"])
        records[0]["estimate"]["value"] = float("nan")
        with self.assertRaises(SchemaError):
            self.validate(records)

    def test_non_finite_measurement_is_rejected(self) -> None:
        records = copy.deepcopy(self.envelope["records"])
        records[0]["budget"]["value"] = float("inf")
        with self.assertRaises(SchemaError):
            self.validate(records)

    def test_malformed_operation_fields_raise_schema_error(self) -> None:
        for field, value in (("operation", []), ("estimand_ids", ["a-decolorization", []])):
            with self.subTest(field=field):
                request = copy.deepcopy(self.workorder["operation_requests"][0])
                request[field] = value
                with self.assertRaises(SchemaError):
                    validate_operation_requests([request], self.indexed)


if __name__ == "__main__":
    unittest.main()
