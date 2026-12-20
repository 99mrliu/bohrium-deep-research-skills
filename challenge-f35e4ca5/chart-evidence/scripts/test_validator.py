#!/usr/bin/env python3
"""Standard-library mutation tests for the structural evidence gate."""

import copy
import hashlib
import shutil
import sys
import tempfile
import unittest
from pathlib import Path

sys.dont_write_bytecode = True
from common import JsonInputError, discover_sources, load_json, loads_json, output_contract_fields, scaffold_result
from validate_result import validate_result

BUNDLE = Path(__file__).resolve().parents[1]
FIXTURES = BUNDLE / "examples" / "synthetic-case"


class ValidatorTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.valid = load_json(FIXTURES / "valid-result.json")
        cls.case = load_json(FIXTURES / "input" / "case.json")

    def codes(self, result, material_root=None):
        return {issue["code"] for issue in validate_result(result, self.case, material_root)}

    def source_codes(self, result):
        return self.codes(result, FIXTURES / "input")

    def mutate(self):
        return copy.deepcopy(self.valid)

    def test_valid_result(self):
        self.assertEqual(validate_result(self.valid, self.case), [])

    def test_valid_result_with_source_content(self):
        self.assertEqual(validate_result(self.valid, self.case, FIXTURES / "input"), [])

    def test_wrong_table_number(self):
        result = self.mutate()
        result["observations"][0]["value"]["value"] = 8.1
        self.assertIn("E_TABLE_VALUE_MISMATCH", self.source_codes(result))
        self.assertNotIn("E_TABLE_VALUE_MISMATCH", self.codes(result))

    def test_wrong_table_unit(self):
        for observation_id in ("obs-control-mean", "obs-control-n"):
            with self.subTest(observation_id=observation_id):
                result = self.mutate()
                obs = next(item for item in result["observations"] if item["observation_id"] == observation_id)
                obs["value"]["unit"] = "wrong-unit"
                self.assertIn("E_TABLE_UNIT_MISMATCH", self.source_codes(result))

    def test_bad_caption_quote_is_source_specific(self):
        result = self.mutate()
        obs = next(item for item in result["observations"] if item["observation_id"] == "obs-caption-no-tests")
        # This text occurs in task.md, not in the registered caption source.
        obs["locators"][0]["quote"] = "Distinguish direct, estimated, inferred"
        self.assertIn("E_CAPTION_QUOTE_MISMATCH", self.source_codes(result))
        self.assertNotIn("E_CAPTION_QUOTE_MISMATCH", self.codes(result))

    def test_integer_row_and_column_locators(self):
        result = self.mutate()
        result["observations"][0]["locators"][0]["cell"] = {"row": 1, "column": 2}
        self.assertEqual(validate_result(result, self.case, FIXTURES / "input"), [])

    def test_bad_row_locators(self):
        for row in ("Missing", 0, 3):
            with self.subTest(row=row):
                result = self.mutate()
                result["observations"][0]["locators"][0]["cell"]["row"] = row
                self.assertIn("E_TABLE_ROW_LOCATOR", self.source_codes(result))

    def test_bad_column_locators(self):
        for column in ("Missing", 0, 5):
            with self.subTest(column=column):
                result = self.mutate()
                result["observations"][0]["locators"][0]["cell"]["column"] = column
                self.assertIn("E_TABLE_COLUMN_LOCATOR", self.source_codes(result))

    def test_complex_table_cell_is_not_pretended_numeric(self):
        result = self.mutate()
        result["observations"][0]["locators"][0]["cell"]["column"] = "Group"
        self.assertIn("E_TABLE_CELL_NUMERIC", self.source_codes(result))

    def test_tsv_scientific_decimal_and_square_bracket_unit(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            shutil.copytree(FIXTURES / "input", root, dirs_exist_ok=True)
            table = root / "table.tsv"
            table.write_text("Group\tMean response (mg/L)\tSD [mg/L]\tn\nControl\t8.0\t6e-1\t3\nTreated\t12.0\t0.8\t3\n", encoding="utf-8")
            (root / "table.csv").unlink()
            result = self.mutate()
            source = next(item for item in result["sources"] if item["kind"] == "original_table")
            source["path"] = "table.tsv"
            source["sha256"] = hashlib.sha256(table.read_bytes()).hexdigest()
            obs = next(item for item in result["observations"] if item["observation_id"] == "obs-control-sd")
            obs["locators"][0]["cell"]["column"] = "SD [mg/L]"
            requirement = next(item for item in result["required_elements"] if item["requirement_id"] == "req-cell-control-mean")
            self.assertEqual(requirement["cell"]["column"], "Mean response (mg/L)")
            self.assertEqual(validate_result(result, self.case, root), [])

    def test_honest_partial_scaffold(self):
        sources = discover_sources(FIXTURES / "input")
        result = scaffold_result(self.case, sources)
        self.assertEqual(result["status"], "partial")
        self.assertEqual(validate_result(result, self.case), [])

    def test_input_error_is_representable(self):
        result = scaffold_result(self.case, discover_sources(FIXTURES / "input"))
        result["status"] = "input_error"
        result["status_reason"] = "Synthetic input-error state."
        result["pending_work"] = []
        result["input_errors"] = [{"code": "missing_test_input", "message": "No reading attempted."}]
        self.assertEqual(validate_result(result, self.case), [])

    def test_duplicate_json_key_rejected(self):
        with self.assertRaises(JsonInputError):
            loads_json('{"case_id":"a","case_id":"b"}')

    def test_nonfinite_json_rejected(self):
        for token in ("NaN", "Infinity", "-Infinity"):
            with self.subTest(token=token), self.assertRaises(JsonInputError):
                loads_json('{"value":%s}' % token)

    def test_malformed_reference_arrays_fail_without_crash(self):
        result = self.mutate()
        result["observations"][0]["conflict_ids"] = None
        result["claims"][0]["conflict_ids"] = None
        result["uncertainties"][0]["observation_ids"] = None
        result["gaps"][0]["related_requirement_ids"] = None
        result["sources"][0]["mentions"] = None
        result["element_dispositions"][0]["observation_ids"] = None
        codes = self.codes(result)
        self.assertIn("E_STRING_LIST", codes)
        self.assertIn("E_MENTIONS", codes)

    def test_case_id_mismatch(self):
        result = self.mutate()
        result["case_id"] = "other-case"
        self.assertIn("E_CASE_ID", self.codes(result))

    def test_output_contract_must_be_original(self):
        result = self.mutate()
        result["output_contract"]["answer_summary"]["type"] = "number"
        self.assertIn("E_OUTPUT_CONTRACT", self.codes(result))

    def test_contract_field_cannot_be_omitted(self):
        result = self.mutate()
        del result["answer_summary"]
        self.assertIn("E_CONTRACT_FIELD_MISSING", self.codes(result))

    def test_contract_field_cannot_stay_null_on_success(self):
        result = self.mutate()
        result["answer_summary"] = None
        self.assertIn("E_CONTRACT_FIELD_PENDING", self.codes(result))

    def test_new_output_contract_forms(self):
        forms = [
            {"fields": [{"key": "answer_summary"}]},
            [{"name": "answer_summary"}],
            [{"field": "answer_summary"}],
            [{"path": "answer_summary"}],
            '["answer_summary"]',
            '{"fields":"answer_summary"}',
            '{"answer_summary":{"type":"string"}}',
            "answer_summary",
        ]
        for contract in forms:
            with self.subTest(contract=contract):
                case = copy.deepcopy(self.case)
                result = self.mutate()
                case["output_contract"] = contract
                result["output_contract"] = contract
                self.assertEqual(validate_result(result, case), [])

    def test_contract_descriptors_and_delimited_strings(self):
        descriptors = [{"name": "a"}, {"key": "b"}, {"field": "c"}, {"path": "d"}, "a"]
        self.assertEqual(output_contract_fields(descriptors), ["a", "b", "c", "d"])
        self.assertEqual(output_contract_fields("a,b;c\nd"), ["a", "b", "c", "d"])
        self.assertEqual(output_contract_fields({"fields": "a;b"}), ["a", "b"])

    def test_malformed_contract_forms_do_not_crash(self):
        cyclic = {}
        cyclic["fields"] = cyclic
        for contract in (None, 1, {"fields": None}, [None, 1, {}, {"name": None}], cyclic, "{not-json"):
            with self.subTest(contract=repr(contract)):
                self.assertIsInstance(output_contract_fields(contract), list)

    def test_duplicate_observation_id(self):
        result = self.mutate()
        result["observations"].append(copy.deepcopy(result["observations"][0]))
        self.assertIn("E_DUPLICATE_ID", self.codes(result))

    def test_duplicate_claim_id(self):
        result = self.mutate()
        result["claims"].append(copy.deepcopy(result["claims"][0]))
        self.assertIn("E_DUPLICATE_ID", self.codes(result))

    def test_supplied_table_cannot_be_omitted(self):
        result = self.mutate()
        result["required_elements"] = [item for item in result["required_elements"] if item["requirement_id"] != "req-table-1"]
        self.assertIn("E_SUPPLIED_TABLE_OMITTED", self.codes(result))

    def test_unknown_evidence_source(self):
        result = self.mutate()
        result["observations"][0]["source_ids"] = ["src-does-not-exist"]
        self.assertIn("E_UNKNOWN_SOURCE", self.codes(result))

    def test_figure_observation_requires_panel_locator(self):
        result = self.mutate()
        obs = next(item for item in result["observations"] if item["observation_id"] == "obs-panelb-treated")
        del obs["locators"][0]["panel_id"]
        self.assertIn("E_PANEL_LOCATOR", self.codes(result))

    def test_table_observation_requires_cell(self):
        result = self.mutate()
        del result["observations"][0]["locators"][0]["cell"]
        self.assertIn("E_CELL_LOCATOR", self.codes(result))

    def test_numeric_unit_required(self):
        result = self.mutate()
        del result["observations"][0]["value"]["unit"]
        self.assertIn("E_UNIT_REQUIRED", self.codes(result))

    def test_direct_claim_cannot_rest_on_estimate(self):
        result = self.mutate()
        claim = next(item for item in result["claims"] if item["claim_id"] == "claim-panelb-estimate")
        claim["strength"] = "direct"
        self.assertIn("E_CLAIM_STRENGTH", self.codes(result))

    def test_direct_claim_value_must_match_evidence(self):
        result = self.mutate()
        result["claims"][0]["value"]["value"] = 8.1
        self.assertIn("E_CLAIM_VALUE", self.codes(result))

    def test_estimate_requires_uncertainty(self):
        result = self.mutate()
        obs = next(item for item in result["observations"] if item["observation_id"] == "obs-panelb-treated")
        obs["uncertainty_ids"] = []
        self.assertIn("E_UNCERTAINTY_REQUIRED", self.codes(result))

    def test_unreadable_requires_uncertainty(self):
        result = self.mutate()
        result["observations"][0]["quality_flags"] = ["unreadable"]
        self.assertIn("E_UNCERTAINTY_REQUIRED", self.codes(result))

    def test_required_disposition_cannot_be_omitted(self):
        result = self.mutate()
        result["element_dispositions"] = [item for item in result["element_dispositions"] if item["requirement_id"] != "req-error-b"]
        self.assertIn("E_REQUIRED_DISPOSITION_MISSING", self.codes(result))

    def test_conflicting_disposition_requires_uncertainty(self):
        result = self.mutate()
        item = next(item for item in result["element_dispositions"] if item["requirement_id"] == "req-error-b")
        item["disposition"] = "conflicting"
        self.assertIn("E_UNCERTAINTY_REQUIRED", self.codes(result))

    def test_success_with_pending_work_rejected(self):
        result = self.mutate()
        result["pending_work"] = [{"task_id": "still-reading", "description": "Panel B remains under review.", "related_requirement_ids": ["req-panel-b"]}]
        self.assertIn("E_SUCCESS_PENDING", self.codes(result))

    def test_success_with_unresolved_conflict_rejected(self):
        result = self.mutate()
        result["conflicts"] = [{
            "conflict_id": "conflict-synthetic",
            "description": "Synthetic unresolved transcription conflict.",
            "observation_ids": ["obs-control-mean", "obs-treated-mean"],
            "resolution": "unresolved"
        }]
        result["observations"][0]["conflict_ids"] = ["conflict-synthetic"]
        result["observations"][3]["conflict_ids"] = ["conflict-synthetic"]
        self.assertIn("E_SUCCESS_CONFLICT", self.codes(result))

    def test_caption_only_figure_gap_cannot_be_hidden(self):
        result = self.mutate()
        result["gaps"] = []
        self.assertIn("E_CAPTION_GAP", self.codes(result))

    def test_not_determinable_cannot_assert_number(self):
        result = self.mutate()
        obs = next(item for item in result["observations"] if item["observation_id"] == "obs-figure2-gap")
        obs["value"] = {"kind": "number", "value": 2, "unit": "1"}
        self.assertIn("E_NOT_DETERMINABLE_VALUE", self.codes(result))


if __name__ == "__main__":
    unittest.main(verbosity=2)
