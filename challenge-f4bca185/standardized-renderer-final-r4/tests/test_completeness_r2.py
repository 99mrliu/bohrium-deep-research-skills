#!/usr/bin/env python3
"""Failure-first regressions for R2 cleaning and contract completeness.

All fixtures are synthetic. They encode the public challenge's explicit
requirements, not hidden cases or prepared official answers.
"""

import importlib.util
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest


SKILL_ROOT = Path(__file__).resolve().parents[1]
SCRIPT = SKILL_ROOT / "scripts" / "render.py"
SPEC = importlib.util.spec_from_file_location("renderer_r2", SCRIPT)
RENDERER = importlib.util.module_from_spec(SPEC)
assert SPEC.loader is not None
SPEC.loader.exec_module(RENDERER)


class CompletenessR2Tests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.case_path = self.root / "case.json"
        self.task_path = self.root / "task.md"
        self.task_path.write_text("Synthetic R2 fixture, not an official case.", encoding="utf-8")
        self.rules_path = SKILL_ROOT / "references" / "rules.json"

    def tearDown(self):
        self.tmp.cleanup()

    def write_case(self, case):
        self.case_path.write_text(json.dumps(case, ensure_ascii=False), encoding="utf-8")

    def run_cli(self):
        env = dict(os.environ, PYTHONDONTWRITEBYTECODE="1")
        proc = subprocess.run(
            [sys.executable, str(SCRIPT), "--case", str(self.case_path),
             "--task", str(self.task_path), "--material-dir", str(self.root),
             "--rules", str(self.rules_path), "--work-dir", str(self.root / "work"),
             "--output-dir", str(self.root / "output")],
            capture_output=True, text=True, env=env, check=False,
        )
        output = self.root / "output"
        result = json.loads((output / "result.json").read_text(encoding="utf-8"))
        return proc, result

    def test_case_supplied_rules_cover_custom_property_and_units(self):
        self.write_case({
            "case_id": "synthetic-custom-rules",
            "rules": {
                "field_rules": [{"id": "F-ASSAY", "priority": 120,
                                 "canonical": "assay_status", "aliases": ["assay_state"]}],
                "property_rules": [{"id": "P-MASS", "priority": 70, "canonical": "mass",
                                    "aliases": ["sample mass"], "target_unit": "kg",
                                    "decimal_places": 12, "valid_min": "0"}],
                "unit_rules": [
                    {"id": "U-KILOGRAM", "dimension": "mass", "canonical": "kg",
                     "aliases": ["kg"], "scale": "1", "offset": "0", "formula": "kg = kg * 1 + 0"},
                    {"id": "U-MILLIGRAM", "dimension": "mass", "canonical": "mg",
                     "aliases": ["mg"], "scale": "0.000001", "offset": "0", "formula": "kg = mg * 0.000001 + 0"},
                ],
            },
            "records": [{"row_id": "r1", "property": "sample mass", "value": "250 mg",
                         "assay_state": "passed"}],
        })
        proc, result = self.run_cli()
        self.assertEqual(0, proc.returncode, proc.stderr)
        row = result["cleaned_rows"][0]
        self.assertEqual("kg", row["unit"])
        self.assertEqual("0.00025", row["value_exact"])
        self.assertEqual("passed", row["mapped_fields"]["assay_status"])
        self.assertTrue(any(s.get("kind") == "case_rules" for s in result["sources"]))

    def test_compound_unicode_unit_and_affine_interval(self):
        self.write_case({"case_id": "synthetic-compound", "records": [
            {"row_id": "r1", "property": "concentration", "value": "2 μg/L"},
            {"row_id": "r2", "property": "temperature", "value": "-20–-10 °C"},
            {"row_id": "r3", "property": "molar energy", "value": "1.5 kJ mol⁻¹"},
        ]})
        proc, result = self.run_cli()
        self.assertEqual(0, proc.returncode, proc.stderr)
        rows = result["cleaned_rows"]
        self.assertEqual("0.002", rows[0]["value_exact"])
        self.assertEqual("mg/L", rows[0]["unit"])
        self.assertEqual(("253.15", "263.15"), (rows[1]["value_min_exact"], rows[1]["value_max_exact"]))
        self.assertEqual("1.5", rows[2]["value_exact"])
        self.assertEqual("kJ/mol", rows[2]["unit"])

    def test_boolean_and_allowed_category_are_typed(self):
        self.write_case({"case_id": "synthetic-types", "rules": {
            "property_rules": [{"id": "P-STATUS", "priority": 80, "canonical": "status",
                                "aliases": ["status"], "value_type": "categorical",
                                "allowed_values": {"accepted": ["pass", "passed", "accepted"]}}],
            "field_rules": [{"id": "F-FLAG", "priority": 120, "canonical": "assay_valid",
                             "aliases": ["assay_valid"]}],
        }, "records": [
            {"row_id": "r1", "property": "status", "value": "PASSED", "verified": "yes"},
            {"row_id": "r2", "property": "status", "value": "rejected", "verified": "no"},
            {"row_id": "r3", "property": "status", "value": "maybe", "verified": "perhaps"},
        ]})
        proc, result = self.run_cli()
        self.assertEqual(0, proc.returncode, proc.stderr)
        rows = result["cleaned_rows"]
        self.assertEqual("accepted", rows[0]["value_text"])
        self.assertEqual(True, rows[0]["verified"])
        self.assertEqual(False, rows[1]["verified"])
        self.assertEqual("categorical", rows[0]["data_type"])
        codes = [q["code"] for q in result["review_queue"]]
        self.assertIn("INVALID_ALLOWED_VALUE", codes)
        self.assertIn("INVALID_BOOLEAN", codes)

    def test_missing_source_id_does_not_merge_across_files(self):
        for filename, marker in (("a.csv", "a"), ("b.csv", "b")):
            (self.root / filename).write_text(
                "row_id,entity,property,value,unit\nr1,Sample,temperature,25 °C\n" if marker == "a"
                else "row_id,entity,property,value,unit\nr1,Sample,temperature,25 °C\n",
                encoding="utf-8",
            )
        self.write_case({"case_id": "synthetic-cross-file", "records": []})
        proc, result = self.run_cli()
        self.assertEqual(0, proc.returncode, proc.stderr)
        self.assertEqual(2, len(result["cleaned_rows"]))
        self.assertTrue(all(r["duplicate_of"] is None for r in result["cleaned_rows"]))

    def test_duplicate_input_ids_and_same_context_value_conflict_are_reviewed(self):
        self.write_case({"case_id": "synthetic-conflict", "records": [
            {"row_id": "same", "source_id": "S", "entity": "A", "property": "yield",
             "value": "50%", "context": "run 1", "source_locator": "Table 1"},
            {"row_id": "same", "source_id": "S", "entity": "A", "property": "yield",
             "value": "60%", "context": "run 1", "source_locator": "Table 1"},
        ]})
        proc, result = self.run_cli()
        self.assertEqual(0, proc.returncode, proc.stderr)
        codes = [q["code"] for q in result["review_queue"]]
        self.assertIn("DUPLICATE_INPUT_ROW_ID", codes)
        self.assertIn("VALUE_CONFLICT_SAME_CONTEXT", codes)

    def test_encoding_recovery_is_explicit_and_lossless(self):
        (self.root / "legacy.csv").write_bytes(
            "row_id,entity,property,value,unit\nr1,Café,temperature,25 °C\n".encode("cp1252")
        )
        self.write_case({"case_id": "synthetic-encoding", "records": []})
        proc, result = self.run_cli()
        self.assertEqual(0, proc.returncode, proc.stderr)
        self.assertEqual("Café", result["cleaned_rows"][0]["entity"])
        self.assertIn("ENCODING_RECOVERED", [q["code"] for q in result["review_queue"]])

    def test_numeric_and_boolean_contract_mismatch_fails_gate(self):
        self.write_case({"case_id": "synthetic-contract", "records": [
            {"row_id": "r1", "property": "yield", "value": "50%"}],
            "output_contract": {"properties": {"case_id": {"type": "string"},
                "validated": {"type": "boolean"}, "row_count": {"type": "integer"}},
                "required": ["case_id", "validated", "row_count"]}})
        proc, result = self.run_cli()
        self.assertEqual(2, proc.returncode, proc.stderr)
        gates = {g["name"]: g for g in result["quality_gates"]["gates"]}
        self.assertEqual("fail", gates["output_contract_coverage"]["status"])

    def test_invalid_rules_target_is_rejected_with_partial(self):
        self.write_case({"case_id": "synthetic-invalid-rules", "rules": {
            "property_rules": [{"id": "P-BAD", "priority": 90, "canonical": "bad",
                                "aliases": ["bad"], "target_unit": "not-a-real-unit"}]},
            "records": [{"row_id": "r1", "property": "bad", "value": "1"}]})
        proc, result = self.run_cli()
        self.assertEqual(1, proc.returncode, proc.stderr)
        self.assertEqual("partial", result["status"])
        self.assertIn("target_unit", " ".join(q["message"] for q in result["review_queue"]))

    def test_source_coverage_and_rule_integrity_gates_exist(self):
        self.write_case({"case_id": "synthetic-gates", "records": [
            {"row_id": "r1", "source_id": "S", "property": "yield", "value": "50%",
             "source_locator": "Table 1"}]})
        proc, result = self.run_cli()
        self.assertEqual(0, proc.returncode, proc.stderr)
        names = {g["name"] for g in result["quality_gates"]["gates"]}
        self.assertIn("rulebook_integrity", names)
        self.assertIn("source_coverage", names)
        self.assertIn("source_coverage", result)


if __name__ == "__main__":
    unittest.main()
