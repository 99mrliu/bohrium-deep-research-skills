#!/usr/bin/env python3
"""Synthetic regression and negative controls for numeric reading tools."""

import copy
import csv
import json
import math
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

sys.dont_write_bytecode = True
from reading_tools import (
    ReadingError,
    calibrate_axis,
    locate_caption,
    lookup_table,
    reconcile_values,
)

BUNDLE = Path(__file__).resolve().parents[1]


def axis_plan():
    return {
        "axis_id": "B-y",
        "figure_id": "Figure 1",
        "panel_id": "B",
        "axis": "y",
        "type": "linear",
        "unit": "mg/L",
        "pixel_sigma": 0.5,
        "ticks": [{"pixel": 250, "value": 0}, {"pixel": 50, "value": 20}],
        "source_id": "src-0003",
        "region": "Panel B y-axis ticks 0 and 20",
        "measurements": [
            {"series_id": "series-b-treated", "legend_label": "Treated", "pixel": {"x": 482.5, "y": 125}}
        ],
    }


class ReadingToolTests(unittest.TestCase):
    def test_linear_axis_calibration(self):
        result = calibrate_axis(axis_plan())
        point = result["points"][0]
        self.assertAlmostEqual(point["y"], 12.5)
        self.assertEqual(point["unit"], "mg/L")
        self.assertEqual(result["reading"], "estimate")
        self.assertGreater(point["y_plus_minus"], 0)
        self.assertEqual(point["panel_id"], "B")
        self.assertEqual(point["series_id"], "series-b-treated")
        self.assertEqual(point["legend_label"], "Treated")

    def test_reversed_pixel_axis_is_not_assumed(self):
        plan = axis_plan()
        plan["ticks"] = [{"pixel": 50, "value": 0}, {"pixel": 250, "value": 20}]
        plan["measurements"] = []
        result = calibrate_axis(plan)
        self.assertAlmostEqual(result["calibration"]["slope"], 0.1)
        self.assertAlmostEqual(result["calibration"]["intercept"], -5.0)

    def test_log_axis_uses_log10_transformation(self):
        plan = axis_plan()
        plan.update({"type": "log", "ticks": [{"pixel": 250, "value": 0.1}, {"pixel": 50, "value": 100}], "measurements": []})
        result = calibrate_axis(plan)
        calibration = result["calibration"]
        self.assertAlmostEqual(calibration["intercept"] + calibration["slope"] * 150, 0.5)
        self.assertEqual(result["axis_type"], "log")

    def test_nonpositive_log_tick_rejected(self):
        plan = axis_plan()
        plan.update({"type": "log", "ticks": [{"pixel": 250, "value": 0}, {"pixel": 50, "value": 100}]})
        with self.assertRaises(ReadingError):
            calibrate_axis(plan)

    def test_insufficient_or_duplicate_ticks_rejected(self):
        for ticks in ([{"pixel": 250, "value": 0}], [{"pixel": 250, "value": 0}, {"pixel": 250, "value": 20}]):
            with self.subTest(ticks=ticks):
                plan = axis_plan()
                plan["ticks"] = ticks
                with self.assertRaises(ReadingError):
                    calibrate_axis(plan)

    def test_unit_and_panel_binding_preserved(self):
        result = calibrate_axis(axis_plan())
        self.assertEqual(result["points"][0]["figure_id"], "Figure 1")
        plan = axis_plan()
        plan["measurements"][0]["panel_id"] = "A"
        with self.assertRaises(ReadingError):
            calibrate_axis(plan)

    def test_numeric_point_cannot_be_direct(self):
        plan = axis_plan()
        plan["reading"] = "direct"
        with self.assertRaises(ReadingError):
            calibrate_axis(plan)

    def test_csv_exact_cell_lookup_and_hash(self):
        table = BUNDLE / "examples" / "synthetic-case" / "input" / "table.csv"
        result = lookup_table(table, rows=["Treated"], columns=["Mean response (mg/L)"])
        cell = result["cells"][0]
        self.assertEqual(cell["raw"], "12.0")
        self.assertEqual(cell["numeric_value"], 12.0)
        self.assertEqual(cell["unit"], "mg/L")
        self.assertEqual(cell["line_number"], 3)
        self.assertEqual(len(result["sha256"]), 64)
        self.assertEqual(cell["statistic"], "mean")

    def test_tsv_lookup(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "table.tsv"
            path.write_text("Group\tValue\nTreated\t2.5\n", encoding="utf-8")
            result = lookup_table(path, rows=["Treated"], columns=["Value"], unit="mM")
            self.assertEqual(result["cells"][0]["numeric_value"], 2.5)
            self.assertEqual(result["cells"][0]["unit"], "mM")

    def test_missing_row_or_column_is_error_not_blank(self):
        table = BUNDLE / "examples" / "synthetic-case" / "input" / "table.csv"
        with self.assertRaises(ReadingError):
            lookup_table(table, rows=["Absent"], columns=["Mean response (mg/L)"])
        with self.assertRaises(ReadingError):
            lookup_table(table, rows=["Treated"], columns=["Absent"])

    def test_blank_cell_and_compound_text_are_preserved(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "table.csv"
            path.write_text("Group,Mean (mg/L),Text\nControl,,8.0 ± 0.6\n", encoding="utf-8")
            result = lookup_table(path, rows=["Control"], columns=["Mean (mg/L)", "Text"])
            self.assertEqual(result["cells"][0]["raw"], "")
            self.assertIsNone(result["cells"][0]["numeric_value"])
            self.assertEqual(result["cells"][1]["raw"], "8.0 ± 0.6")
            self.assertIsNone(result["cells"][1]["numeric_value"])

    def test_duplicate_headers_rejected(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "table.csv"
            path.write_text("Group,Mean (mg/L),Mean (mg/L)\nControl,1,2\n", encoding="utf-8")
            with self.assertRaises(ReadingError):
                lookup_table(path, rows=["Control"], columns=["Mean (mg/L)"])

    def test_caption_quote_must_be_verbatim(self):
        caption = BUNDLE / "examples" / "synthetic-case" / "input" / "caption.txt"
        result = locate_caption(caption, "Panel B shows an unlabeled Treated bar", figure_id="Figure 1", panel_id="B", series_label="Treated")
        self.assertTrue(result["found"])
        self.assertEqual(result["line_number"], 1)
        self.assertEqual(result["panel_id"], "B")
        with self.assertRaises(ReadingError):
            locate_caption(caption, "Panel B shows a labelled Treated bar", figure_id="Figure 1", panel_id="B", series_label="Treated")

    def test_caption_rejects_cross_panel_binding(self):
        caption = BUNDLE / "examples" / "synthetic-case" / "input" / "caption.txt"
        with self.assertRaises(ReadingError):
            locate_caption(caption, "Panel B shows an unlabeled Treated bar", figure_id="Figure 1", panel_id="C", series_label="Treated")

    def test_caption_inventory_locates_panels(self):
        caption = BUNDLE / "examples" / "synthetic-case" / "input" / "caption.txt"
        result = locate_caption(caption, None)
        self.assertEqual([item["panel_id"] for item in result["panel_mentions"]], ["A", "B"])
        self.assertEqual([item["figure_id"] for item in result["figure_mentions"]], ["Figure 1", "Figure 2"])

    def test_reconcile_preserves_direct_and_estimate(self):
        result = reconcile_values(12.0, 12.5, 0.2, "mg/L", "mean")
        self.assertEqual(result["difference_estimate_minus_direct"], 0.5)
        self.assertFalse(result["within_combined_uncertainty"])
        self.assertEqual(result["disposition"], "review_discrepancy_preserve_both")
        self.assertEqual(result["direct_value"], 12.0)
        self.assertEqual(result["estimated_value"], 12.5)

    def test_reconcile_rejects_unit_or_statistic_mismatch(self):
        with self.assertRaises(ReadingError):
            reconcile_values(12.0, 12.5, 0.2, "mg/L", "mean", figure_unit="g/L")
        with self.assertRaises(ReadingError):
            reconcile_values(12.0, 12.5, 0.2, "mg/L", "mean", figure_statistic="median")

    def test_reconcile_rejects_negative_uncertainty(self):
        with self.assertRaises(ReadingError):
            reconcile_values(12.0, 12.5, -0.2, "mg/L", "mean")

    def test_cli_is_deterministic(self):
        script = BUNDLE / "scripts" / "reading_tools.py"
        plan = axis_plan()
        with tempfile.TemporaryDirectory() as directory:
            plan_path = Path(directory) / "plan.json"
            plan_path.write_text(json.dumps(plan), encoding="utf-8")
            command = [sys.executable, str(script), "axis", str(plan_path)]
            first = subprocess.run(command, capture_output=True, text=True)
            second = subprocess.run(command, capture_output=True, text=True)
            self.assertEqual(first.returncode, 0, first.stderr)
            self.assertEqual(first.stdout, second.stdout)
            self.assertEqual(json.loads(first.stdout)["points"][0]["y"], 12.5)


if __name__ == "__main__":
    unittest.main(verbosity=2)
