#!/usr/bin/env python3
"""Failure-first regressions for safe input discovery and artifact naming."""

import importlib.util
import json
from pathlib import Path
import tempfile
import unittest


SKILL_ROOT = Path(__file__).resolve().parents[1]
SCRIPT = SKILL_ROOT / "scripts" / "render.py"
SPEC = importlib.util.spec_from_file_location("renderer", SCRIPT)
RENDERER = importlib.util.module_from_spec(SPEC)
assert SPEC.loader is not None
SPEC.loader.exec_module(RENDERER)


class RendererRegressionTests(unittest.TestCase):
    def test_duplicate_json_keys_are_rejected(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "case.json"
            path.write_text(
                '{"case_id":"a","case_id":"b","records":[]}', encoding="utf-8"
            )
            with self.assertRaises(RENDERER.FatalInputError):
                RENDERER.load_json(path)

    def test_duplicate_delimited_columns_are_rejected(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            case_path = root / "case.json"
            case_path.write_text('{"case_id":"x","records":[]}', encoding="utf-8")
            (root / "material.csv").write_text(
                "row_id,value,value\nr1,1,2\n", encoding="utf-8"
            )
            case = RENDERER.load_json(case_path)
            _records, _sources, errors = RENDERER.discover_records(
                case, case_path, root
            )
            self.assertTrue(any("duplicate columns" in message for message in errors), errors)

    def test_tab_delimited_txt_material_is_discovered(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            case_path = root / "case.json"
            case_path.write_text('{"case_id":"x","records":[]}', encoding="utf-8")
            (root / "material.txt").write_text(
                "row_id\tproperty\tvalue\nr1\ttemperature\t25 °C\n",
                encoding="utf-8",
            )
            case = RENDERER.load_json(case_path)
            records, _sources, errors = RENDERER.discover_records(
                case, case_path, root
            )
            self.assertEqual([], errors)
            self.assertEqual(1, len(records))
            self.assertEqual("25 °C", records[0]["raw"]["value"])

    def test_change_records_are_json_not_jsonl(self):
        self.assertIn("change_records.json", RENDERER.CORE_ARTIFACTS)
        self.assertNotIn("change_records.jsonl", RENDERER.CORE_ARTIFACTS)


if __name__ == "__main__":
    unittest.main()
