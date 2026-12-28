#!/usr/bin/env python3
"""CLI-level success and honest-partial regressions."""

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


class EndToEndTests(unittest.TestCase):
    def run_cli(self, case: Path, task: Path, material: Path, output: Path):
        env = dict(os.environ)
        env["PYTHONDONTWRITEBYTECODE"] = "1"
        return subprocess.run(
            [
                sys.executable,
                str(SCRIPT),
                "--case",
                str(case),
                "--task",
                str(task),
                "--material-dir",
                str(material),
                "--rules",
                str(RULES),
                "--work-dir",
                str(output.parent / "work"),
                "--output-dir",
                str(output),
            ],
            text=True,
            capture_output=True,
            env=env,
            check=False,
        )

    def test_synthetic_example_success(self):
        with tempfile.TemporaryDirectory() as tmp:
            output = Path(tmp) / "output"
            proc = self.run_cli(
                SKILL_ROOT / "examples" / "input" / "case.json",
                SKILL_ROOT / "examples" / "input" / "task.md",
                SKILL_ROOT / "examples" / "input",
                output,
            )
            self.assertEqual(0, proc.returncode, proc.stderr)
            result = json.loads((output / "result.json").read_text(encoding="utf-8"))
            self.assertEqual("success", result["status"])
            self.assertEqual(8, len(result["cleaned_rows"]))
            self.assertEqual(7, len(result["quality_gates"]["gates"]))
            self.assertTrue(
                all(item["status"] == "pass" for item in result["quality_gates"]["gates"])
            )
            self.assertEqual(34, len(result["change_records"]))
            self.assertTrue((output / "change_records.json").is_file())
            self.assertFalse((output / "change_records.jsonl").exists())

    def test_duplicate_json_key_writes_partial_and_exits_one(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            case = root / "case.json"
            task = root / "task.md"
            case.write_text(
                '{"case_id":"x","case_id":"y","records":[]}', encoding="utf-8"
            )
            task.write_text("synthetic", encoding="utf-8")
            output = root / "output"
            proc = self.run_cli(case, task, root, output)
            self.assertEqual(1, proc.returncode, proc.stderr)
            result = json.loads((output / "result.json").read_text(encoding="utf-8"))
            self.assertEqual("partial", result["status"])
            self.assertIn("duplicate JSON key", result["review_queue"][0]["message"])

    def test_duplicate_columns_write_partial_and_exit_two(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            case = root / "case.json"
            task = root / "task.md"
            case.write_text('{"case_id":"x","records":[]}', encoding="utf-8")
            task.write_text("synthetic", encoding="utf-8")
            (root / "material.csv").write_text(
                "row_id,value,value\nr1,1,2\n", encoding="utf-8"
            )
            output = root / "output"
            proc = self.run_cli(case, task, root, output)
            self.assertEqual(2, proc.returncode, proc.stderr)
            result = json.loads((output / "result.json").read_text(encoding="utf-8"))
            self.assertEqual("partial", result["status"])
            self.assertTrue(
                any(
                    "duplicate columns" in item["message"]
                    for item in result["review_queue"]
                )
            )


if __name__ == "__main__":
    unittest.main()
