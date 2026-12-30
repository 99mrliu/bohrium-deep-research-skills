#!/usr/bin/env python3
"""Failure-first R4 regressions for structured intake and result semantics.

All fixtures are synthetic and derived from public contracts and the historical
public 76-point method reference. No official case or prepared answer is used.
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


class CompletenessR4Tests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.case_path = self.root / "case.json"
        self.task_path = self.root / "task.md"
        self.task_path.write_text("Synthetic R4 fixture, not an official case.", encoding="utf-8")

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

    def test_extended_json_records_and_columnar_rows(self):
        proc, result = self.run_case({
            "case_id": "synthetic-json-shapes",
            "payload": {"measurements": [
                {"material": "A", "property": "time", "value": "1 ks"}
            ]},
            "table": {"columns": ["material", "property", "value"],
                      "rows": [["B", "time", "2 min"]]},
        })
        self.assertEqual(0, proc.returncode, proc.stderr)
        self.assertEqual(2, len(result["cleaned_rows"]))
        first, second = result["cleaned_rows"]
        self.assertEqual(("1000", "s"), (first["value_exact"], first["unit"]))
        self.assertEqual(("120", "s"), (second["value_exact"], second["unit"]))
        self.assertEqual("B", second["entity"])
        self.assertEqual('["B","time","2 min"]', second["raw_input"])

    def test_header_default_unit_and_exact_ev_conversion(self):
        proc, result = self.run_case({
            "case_id": "synthetic-header-energy",
            "records": [
                {"Metric": "band gap", "Value_kJ": "0.05"},
                {"property": "band gap", "value": "1 eV"},
            ],
        })
        self.assertEqual(0, proc.returncode, proc.stderr)
        first, second = result["cleaned_rows"]
        self.assertEqual("band_gap", first["property"])
        self.assertEqual(("50", "J"), (first["value_exact"], first["unit"]))
        self.assertEqual("kJ", first["unit_raw"])
        self.assertEqual("0.0000000000000000001602176634", second["value_exact"])
        self.assertEqual("J", second["unit"])

    def test_same_experiment_across_files_is_duplicate_candidate(self):
        header = "row_id,source_id,experiment_id,entity,property,value,source_locator\n"
        (self.root / "a.csv").write_text(
            header + "a1,10.0000/synthetic,E1,A,temperature,25 °C,Table 1\n", encoding="utf-8")
        (self.root / "b.csv").write_text(
            header + "b1,10.0000/synthetic,E1,A,temperature,298.15 K,Table 2\n", encoding="utf-8")
        proc, result = self.run_case({"case_id": "synthetic-cross-file-duplicate", "records": []})
        self.assertEqual(0, proc.returncode, proc.stderr)
        first, second = result["cleaned_rows"]
        self.assertEqual("exact_group_representative", first["duplicate_status"])
        self.assertEqual("R000001", second["duplicate_of"])
        self.assertEqual("exact_duplicate_candidate", second["duplicate_status"])

    def test_contract_paths_flags_and_input_fingerprint(self):
        proc, result = self.run_case({
            "case_id": "synthetic-contract-semantics",
            "records": [{"property": "yield", "value": "50%"}],
            "output_contract": {"properties": {
                "cleaned_csv": {"type": "string"},
                "audit_report": {"type": "string"},
                "anomalies": {"type": "array"},
                "partial": {"type": "boolean"},
                "unresolved_contract_fields": {"type": "array"},
                "input_fingerprint": {"type": "string"},
            }},
        })
        self.assertEqual(0, proc.returncode, proc.stderr)
        self.assertTrue(result["cleaned_csv"].endswith("/cleaned_rows.csv"))
        self.assertTrue(result["audit_report"].endswith("/quality_report.md"))
        self.assertEqual([], result["anomalies"])
        self.assertIs(False, result["partial"])
        self.assertEqual([], result["unresolved_contract_fields"])
        self.assertRegex(result["input_fingerprint"], r"^[0-9a-f]{64}$")

    def test_emergency_contract_extras_are_honest(self):
        proc, result = self.run_case({
            "case_id": "synthetic-emergency-contract",
            "records": [{"property": "time", "value": "1 s"}],
            "rules": {"unit_rules": [{
                "id": "U-BROKEN", "dimension": "time", "canonical": "other",
                "aliases": ["other"], "scale": "1", "offset": "0", "formula": "s = other"
            }]},
            "output_contract": {"properties": {
                "partial": {"type": "boolean"}, "errors": {"type": "array"},
                "cleaned_csv": {"type": "string"},
                "unresolved_contract_fields": {"type": "array"},
                "unknown_custom": {"type": "string"}
            }},
        })
        self.assertEqual(2, proc.returncode)
        self.assertEqual("partial", result["status"])
        self.assertIs(True, result["partial"])
        self.assertTrue(result["errors"])
        self.assertTrue(Path(result["cleaned_csv"]).is_file())
        self.assertEqual(["unknown_custom"], result["unresolved_contract_fields"])
        self.assertIsNone(result["unknown_custom"])

    def test_missing_entity_does_not_invent_value_conflict(self):
        proc, result = self.run_case({
            "case_id": "synthetic-unknown-entities",
            "records": [
                {"property": "band gap", "value": "1 eV"},
                {"property": "band gap", "value": "2 eV"},
            ],
        })
        self.assertEqual(0, proc.returncode, proc.stderr)
        self.assertNotIn("VALUE_CONFLICT_SAME_CONTEXT",
                         {item["code"] for item in result["review_queue"]})

    def test_millisecond_and_megapascal_rules(self):
        proc, result = self.run_case({
            "case_id": "synthetic-extra-units",
            "records": [
                {"property": "time", "value": "250 ms"},
                {"property": "pressure", "value": "2 MPa"},
            ],
        })
        self.assertEqual(0, proc.returncode, proc.stderr)
        first, second = result["cleaned_rows"]
        self.assertEqual(("0.25", "s"), (first["value_exact"], first["unit"]))
        self.assertEqual(("2000000", "Pa"), (second["value_exact"], second["unit"]))


if __name__ == "__main__":
    unittest.main()
