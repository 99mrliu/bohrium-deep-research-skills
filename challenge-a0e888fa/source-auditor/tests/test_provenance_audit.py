#!/usr/bin/env python3
"""Standard-library regression tests for the synthetic provenance example."""

import copy
import csv
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

BUNDLE = Path(__file__).resolve().parents[1]
SCRIPT = BUNDLE / "scripts" / "provenance_audit.py"
INPUT = BUNDLE / "examples" / "input"


class ProvenanceAuditTests(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory(prefix="synthetic-provenance-test-")
        self.root = Path(self.temporary.name)
        self.output = self.root / "output"
        self.work = self.root / "work"

    def tearDown(self):
        self.temporary.cleanup()

    def run_audit(self, corrections=None, source=None):
        if corrections is None:
            corrections = INPUT / "synthetic_corrections.json"
        if source is None:
            source = INPUT / "synthetic_source.txt"
        command = [
            sys.executable,
            str(SCRIPT),
            "--case",
            str(INPUT / "synthetic_case.json"),
            "--table",
            str(INPUT / "synthetic_table.csv"),
            "--input-dir",
            str(INPUT),
            "--work",
            str(self.work),
            "--output",
            str(self.output),
            "--source",
            str(source),
            "--corrections",
            str(corrections),
        ]
        environment = dict(os.environ)
        environment["PYTHONDONTWRITEBYTECODE"] = "1"
        return subprocess.run(command, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, env=environment)

    def modified_corrections(self, modify):
        value = json.loads((INPUT / "synthetic_corrections.json").read_text(encoding="utf-8"))
        modify(value["corrections"][0])
        path = self.root / "synthetic_invalid_corrections.json"
        path.write_text(json.dumps(value, ensure_ascii=False), encoding="utf-8")
        return path

    def recovered_rows(self):
        with (self.output / "recovered_table.csv").open(encoding="utf-8", newline="") as handle:
            return list(csv.DictReader(handle))

    def assert_rejected_without_edit(self, completed, expected_error):
        self.assertEqual(completed.returncode, 2, completed.stderr)
        result = json.loads((self.output / "result.json").read_text(encoding="utf-8"))
        self.assertEqual(result["status"], "failed")
        self.assertIn(expected_error, result["errors"][0]["message"])
        self.assertEqual(self.recovered_rows()[1]["yield_mg"], "7.20")
        self.assertEqual(result["changes"], [])
        ledger = json.loads((self.output / "cell_ledger.json").read_text(encoding="utf-8"))
        crosswalk = json.loads((self.output / "source_crosswalk.json").read_text(encoding="utf-8"))
        self.assertTrue(all("correction" not in cell for cell in ledger["cells"]))
        self.assertTrue(all("correction" not in cell for cell in crosswalk["numeric_cells"]))

    def test_synthetic_success_path_is_honestly_partial(self):
        completed = self.run_audit()
        self.assertEqual(completed.returncode, 0, completed.stderr)
        result = json.loads((self.output / "result.json").read_text(encoding="utf-8"))
        self.assertEqual(result["status"], "partial")
        self.assertEqual(result["case_id"], "SYNTHETIC-PROVENANCE-001")
        self.assertIn("review_note", result)
        self.assertEqual(result["counts"]["corrected"], 1)
        self.assertEqual(result["counts"]["unresolved_unmatched"], 1)
        rows = self.recovered_rows()
        self.assertEqual(rows[1]["yield_mg"], "7.25")
        self.assertEqual(rows[2]["yield_mg"], "not_reported")
        self.assertEqual(rows[3]["yield_mg"], "8888")
        crosswalk = json.loads((self.output / "source_crosswalk.json").read_text(encoding="utf-8"))
        first, second, fourth = crosswalk["numeric_cells"]
        self.assertEqual(first["matches"][0]["token"], "12.50")
        self.assertEqual(first["matches"][0]["row_anchor_matches"], ["SYN-001"])
        self.assertIs(first["matches"][0]["column_context_match"], True)
        self.assertEqual(first["matches"][0]["evidence_strength"], "row_and_column")
        self.assertEqual(first["canonical_value"], "12.5")
        self.assertEqual(second["original_status"], "unmatched")
        self.assertEqual(second["correction"]["source_row_anchors"], ["SYN-002"])
        self.assertEqual(second["correction"]["source_evidence"]["page"], 1)
        self.assertEqual(fourth["final_value"], "8888")
        for name in (
            "source_crosswalk.json",
            "provenance_report.md",
            "cell_ledger.json",
            "recovered_table.csv",
            "input_manifest.json",
            "result.json",
        ):
            self.assertTrue((self.output / name).is_file(), name)

    def test_wrong_old_value_is_nonzero_and_atomic(self):
        def modify(correction):
            correction["old_value"] = "7.21"

        path = self.modified_corrections(modify)
        self.assert_rejected_without_edit(self.run_audit(path), "old_value mismatch")

    def test_unapproved_correction_is_nonzero(self):
        def modify(correction):
            correction["approved"] = False

        path = self.modified_corrections(modify)
        self.assert_rejected_without_edit(self.run_audit(path), "approved must be")

    def test_wrong_source_hash_is_nonzero(self):
        def modify(correction):
            correction["source_sha256"] = "0" * 64

        path = self.modified_corrections(modify)
        self.assert_rejected_without_edit(self.run_audit(path), "source hash mismatch")

    def test_wrong_source_row_anchors_are_nonzero_and_atomic(self):
        def modify(correction):
            correction["source_row_anchors"] = ["SYN-001"]

        path = self.modified_corrections(modify)
        self.assert_rejected_without_edit(
            self.run_audit(path), "no source candidate whose evidence line contains all source_row_anchors"
        )

    def test_source_row_anchors_must_be_a_nonempty_string_list(self):
        invalid_values = (None, [], [""], ["SYN-002", 7])
        for invalid in invalid_values:
            with self.subTest(invalid=invalid):
                def modify(correction):
                    if invalid is None:
                        correction.pop("source_row_anchors")
                    else:
                        correction["source_row_anchors"] = invalid

                path = self.modified_corrections(modify)
                expected = "missing required fields" if invalid is None else "source_row_anchors"
                self.assert_rejected_without_edit(self.run_audit(path), expected)

    def test_ambiguous_source_candidate_is_nonzero_and_atomic(self):
        source = self.root / "synthetic_ambiguous_source.txt"
        original = (INPUT / "synthetic_source.txt").read_text(encoding="utf-8")
        source.write_text(original.rstrip("\n") + "\nSYN-002 yield_mg 7.25\n", encoding="utf-8")

        def modify(correction):
            correction.pop("source_line")

        path = self.modified_corrections(modify)
        self.assert_rejected_without_edit(self.run_audit(path, source=source), "is ambiguous")

    def test_value_only_match_does_not_claim_row_alignment(self):
        source = self.root / "synthetic_value_only_source.txt"
        original = (INPUT / "synthetic_source.txt").read_text(encoding="utf-8")
        source.write_text(original.replace("SYN-001 yield_mg 12.50", "yield_mg 12.50"), encoding="utf-8")
        completed = self.run_audit(source=source)
        self.assertEqual(completed.returncode, 0, completed.stderr)
        crosswalk = json.loads((self.output / "source_crosswalk.json").read_text(encoding="utf-8"))
        match = crosswalk["numeric_cells"][0]["matches"][0]
        self.assertEqual(match["row_anchor_matches"], [])
        self.assertIs(match["column_context_match"], True)
        self.assertEqual(match["evidence_strength"], "value_only")
        report = (self.output / "provenance_report.md").read_text(encoding="utf-8")
        self.assertIn("No row alignment is claimed", report)

    def test_valid_first_correction_is_not_applied_when_second_fails(self):
        value = json.loads((INPUT / "synthetic_corrections.json").read_text(encoding="utf-8"))
        second = copy.deepcopy(value["corrections"][0])
        second["row_anchor"] = "row:4"
        second["old_value"] = "8887"
        value["corrections"].append(second)
        path = self.root / "synthetic_two_corrections.json"
        path.write_text(json.dumps(value), encoding="utf-8")
        completed = self.run_audit(path)
        self.assertEqual(completed.returncode, 2, completed.stderr)
        self.assertEqual(self.recovered_rows()[1]["yield_mg"], "7.20")


if __name__ == "__main__":
    unittest.main()
