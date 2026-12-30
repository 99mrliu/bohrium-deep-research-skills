#!/usr/bin/env python3
"""Failure-first R3 regressions for real-input adaptation and contracts.

Every fixture is synthetic and derived from the public task contract. No hidden
case, prepared official answer, or benchmark result is used.
"""

import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest


SKILL_ROOT = Path(__file__).resolve().parents[1]
SCRIPT = SKILL_ROOT / "scripts" / "render.py"
RULES = SKILL_ROOT / "references" / "rules.json"


class CompletenessR3Tests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.case_path = self.root / "case.json"
        self.task_path = self.root / "task.md"
        self.task_path.write_text("Synthetic R3 fixture, not an official case.", encoding="utf-8")

    def tearDown(self):
        self.tmp.cleanup()

    def run_case(self, case):
        self.case_path.write_text(json.dumps(case, ensure_ascii=False), encoding="utf-8")
        env = dict(os.environ, PYTHONDONTWRITEBYTECODE="1")
        proc = subprocess.run(
            [sys.executable, str(SCRIPT), "--case", str(self.case_path),
             "--task", str(self.task_path), "--material-dir", str(self.root),
             "--rules", str(RULES), "--work-dir", str(self.root / "work"),
             "--output-dir", str(self.root / "output")],
            capture_output=True, text=True, env=env, check=False,
        )
        result = json.loads((self.root / "output" / "result.json").read_text(encoding="utf-8"))
        return proc, result

    def test_equivalent_unit_aliases_do_not_conflict(self):
        proc, result = self.run_case({
            "case_id": "synthetic-unit-alias",
            "records": [{"row_id": "r1", "property": "temperature",
                         "value": "25 °C", "unit": "C"}],
        })
        self.assertEqual(0, proc.returncode, proc.stderr)
        row = result["cleaned_rows"][0]
        self.assertEqual("298.15", row["value_exact"])
        self.assertEqual("K", row["unit"])
        self.assertNotIn("UNIT_CONFLICT", row["anomaly_flags"])

    def test_unmapped_numeric_property_retains_baseline_numeric_path(self):
        proc, result = self.run_case({
            "case_id": "synthetic-unknown-numeric-property",
            "records": [{"row_id": "r1", "property": "novel metric",
                         "value": "12 furlong"}],
        })
        self.assertEqual(0, proc.returncode, proc.stderr)
        row = result["cleaned_rows"][0]
        self.assertEqual("number", row["data_type"])
        self.assertIsNone(row["value_exact"])
        self.assertIsNone(row["value"])
        self.assertEqual("unknown_unit", row["numeric_status"])
        self.assertIn("UNKNOWN_UNIT", row["anomaly_flags"])
        number_changes = [c for c in result["change_records"] if c["rule_id"] == "N-NUMBER"]
        self.assertEqual(["12"], number_changes[0]["new_value"]["decimal_endpoints"])

    def test_plain_text_notes_are_sources_not_data_rows(self):
        (self.root / "notes.txt").write_text(
            "These are synthetic provenance notes.\nThey are not a delimited table.\n",
            encoding="utf-8",
        )
        proc, result = self.run_case({
            "case_id": "synthetic-plain-text",
            "records": [{"row_id": "r1", "property": "yield", "value": "50%"}],
        })
        self.assertEqual(0, proc.returncode, proc.stderr)
        self.assertEqual(1, len(result["cleaned_rows"]))
        notes = [s for s in result["sources"] if s.get("kind") == "non_tabular_text"]
        self.assertEqual(1, len(notes))
        self.assertTrue(notes[0].get("sha256"))

    def test_additional_json_material_is_loaded_once(self):
        (self.root / "material.json").write_text(json.dumps({
            "records": [{"row_id": "json-1", "property": "time", "value": "2 min"}]
        }), encoding="utf-8")
        proc, result = self.run_case({
            "case_id": "synthetic-json-material",
            "records": [{"row_id": "case-1", "property": "yield", "value": "50%"}],
        })
        self.assertEqual(0, proc.returncode, proc.stderr)
        self.assertEqual(2, len(result["cleaned_rows"]))
        self.assertEqual({"case-1", "json-1"},
                         {row["input_row_id"] for row in result["cleaned_rows"]})
        material = [s for s in result["sources"]
                    if s.get("kind") == "json_material" and s.get("path", "").endswith("material.json")]
        self.assertEqual(1, len(material))
        self.assertEqual(120, result["cleaned_rows"][1]["value"])

    def test_fields_and_required_fields_are_merged(self):
        proc, result = self.run_case({
            "case_id": "synthetic-contract-merge",
            "records": [{"row_id": "r1", "property": "yield", "value": "50%"}],
            "output_contract": {
                "fields": [{"name": "row_count", "type": "integer"}],
                "required_fields": ["change_count"],
            },
        })
        self.assertEqual(0, proc.returncode, proc.stderr)
        self.assertEqual(1, result["row_count"])
        self.assertIn("change_count", result)
        self.assertIsInstance(result["change_count"], int)
        self.assertNotIsInstance(result["change_count"], bool)


if __name__ == "__main__":
    unittest.main()
