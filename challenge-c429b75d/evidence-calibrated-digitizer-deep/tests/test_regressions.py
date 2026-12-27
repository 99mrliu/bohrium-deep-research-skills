#!/usr/bin/env python3
"""Regression tests for calibration, extraction, contracts and deterministic output."""
from __future__ import annotations

import importlib.util
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

import numpy as np
from PIL import Image

SKILL = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(SKILL / "scripts"))

from audit_output import audit  # noqa: E402
from chart_model import AxisMap, detect_frame, parse_axis, parse_series  # noqa: E402
from contract import result_document  # noqa: E402
from digitize import execute  # noqa: E402
from pixel_recovery import color_support  # noqa: E402

# Import the fixture generator without executing its CLI.
spec = importlib.util.spec_from_file_location("fixtures", SKILL / "examples" / "make_fixtures.py")
fixtures = importlib.util.module_from_spec(spec)
assert spec.loader is not None
spec.loader.exec_module(fixtures)


class DigitizerRegression(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temp = tempfile.TemporaryDirectory()
        cls.root = Path(cls.temp.name)
        for name in ("linear_lines", "log_lines", "normalized_lines", "negative_bars", "jpeg_lines",
                     "nonuniform_log_ticks", "same_color_lines"):
            fixtures.build_case(cls.root / "fixtures", name)

    @classmethod
    def tearDownClass(cls):
        cls.temp.cleanup()

    def run_case(self, name: str, suffix: str = "") -> Path:
        case = self.root / "fixtures" / name
        image = case / ("chart.jpg" if (case / "chart.jpg").exists() else "chart.png")
        output = self.root / ("out-" + name + suffix)
        code = execute(image, case / "meta.json", output)
        self.assertEqual(code, 0, (name, (output / "result.json").read_text()))
        return output

    def test_axis_metadata_variants(self):
        meta = {"axes": {"x": {"ticks": [{"value": 0, "label": "A"}, {"value": 1, "label": "B"}], "limits": [0, 1]},
                         "y": {"scale": "log", "ticks": ["1", "10", "100"]}},
                "series": [{"name": "s", "color": "tab:blue", "type": "line"}]}
        x, y = parse_axis(meta, "x"), parse_axis(meta, "y")
        self.assertEqual(x["tick_labels"], ["A", "B"])
        self.assertEqual(y["scale"], "log")
        self.assertEqual(parse_series(meta)[0]["color"], "#1f77b4")

    def test_frame_and_nonuniform_log_calibration(self):
        case = self.root / "fixtures" / "nonuniform_log_ticks"
        rgb = np.asarray(Image.open(case / "chart.png").convert("RGB"))
        meta = json.loads((case / "meta.json").read_text())
        frame, confidence, _ = detect_frame(rgb, meta)
        self.assertGreater(confidence, 0.8)
        self.assertLess(max(abs(a - b) for a, b in zip(frame, fixtures.FRAME)), 2.0)
        y_axis = parse_axis(meta, "y")
        mapping = AxisMap(y_axis, (frame[3], frame[1]))
        for value in (1, 2, 5, 10, 100, 1000):
            expected = frame[3] - (np.log10(value) / 3.0) * (frame[3] - frame[1])
            self.assertLess(abs(mapping.pixel_at(value) - expected), 1.0)

    def test_linear_error_bars_detected_without_marker_false_positives(self):
        linear = self.run_case("linear_lines")
        uncertainty = json.loads((linear / "uncertainty.json").read_text())
        self.assertEqual(uncertainty["summary"]["error_bar_stems"], 5)
        truth = json.loads((self.root / "fixtures" / "linear_lines" / "truth.json").read_text())
        expected = sorted(truth["series"][0]["error_bars"], key=lambda item: item["x"])
        observed = sorted(uncertainty["series"][0]["error_bars"], key=lambda item: item["x"])
        self.assertEqual(len(observed), len(expected))
        for got, want in zip(observed, expected):
            self.assertLess(abs(got["x"] - want["x"]), 0.03)
            self.assertLess(abs(got["y_lower"] - want["y_lower"]), 0.08)
            self.assertLess(abs(got["y_upper"] - want["y_upper"]), 0.08)
        jpeg = self.run_case("jpeg_lines")
        jpeg_uncertainty = json.loads((jpeg / "uncertainty.json").read_text())
        self.assertEqual(jpeg_uncertainty["summary"]["error_bar_stems"], 0)

    def test_all_chart_families_and_svg_audit(self):
        for name in ("linear_lines", "log_lines", "normalized_lines", "negative_bars", "jpeg_lines",
                     "nonuniform_log_ticks", "same_color_lines"):
            output = self.run_case(name)
            report = audit(output)
            self.assertEqual(report["status"], "passed", (name, report["errors"]))
            self.assertTrue(report["checks"]["no_embedded_raster"])
            self.assertTrue(report["checks"]["contains_live_text"])

    def test_negative_and_positive_bars_use_value_edge(self):
        output = self.run_case("negative_bars")
        rows = [line.split(",") for line in (output / "data.csv").read_text().splitlines()[1:]]
        values = sorted(float(row[2]) for row in rows)
        self.assertEqual(len(values), 4)
        for got, want in zip(values, [-25.0, -12.0, 42.0, 65.0]):
            self.assertLess(abs(got - want), 0.5)

    def test_same_color_paths_are_separate(self):
        output = self.run_case("same_color_lines")
        manifest = json.loads((output / "svg_manifest.json").read_text())
        self.assertEqual(len(manifest["series"]), 2)
        self.assertTrue(all(entry["data_rows"] > 100 for entry in manifest["series"]))

    def test_dynamic_contract_and_unknown_required_field(self):
        good = result_document({"case_id": "c", "output_contract": {"fields": [
            {"name": "case_id", "type": "string"}, {"name": "data_csv", "type": "string"},
            {"name": "figure_svg", "type": "string"}]}}, "complete")
        self.assertEqual(good["status"], "complete")
        partial = result_document({"case_id": "c", "output_contract": {"mystery_required": "string"}}, "complete")
        self.assertEqual(partial["status"], "partial")
        self.assertIsNone(partial["mystery_required"])

    def test_adapter_resolves_nested_explicit_paths(self):
        case_dir = self.root / "fixtures" / "log_lines"
        work, out = self.root / "work", self.root / "adapter-out"
        command = [sys.executable, str(SKILL / "scripts" / "run_case.py"), "--case", str(case_dir / "case.json"),
                   "--input-dir", str(case_dir), "--work", str(work), "--out", str(out)]
        completed = subprocess.run(command, capture_output=True, text=True, check=False)
        self.assertEqual(completed.returncode, 0, completed.stderr)
        result = json.loads((out / "result.json").read_text())
        self.assertEqual(result["case_id"], "synthetic-log_lines")
        self.assertEqual(result["status"], "complete")
        self.assertTrue((work / "input_provenance.json").exists())

    def test_missing_input_writes_failed_checkpoint(self):
        out = self.root / "failed"
        completed = subprocess.run([sys.executable, str(SKILL / "scripts" / "digitize.py"),
                                    str(self.root / "missing.png"), str(self.root / "missing.json"), str(out)],
                                   capture_output=True, text=True, check=False)
        self.assertEqual(completed.returncode, 3)
        self.assertEqual(json.loads((out / "result.json").read_text())["status"], "failed")

    def test_deterministic_artifacts(self):
        first = self.run_case("log_lines", "-a")
        second = self.run_case("log_lines", "-b")
        for name in ("data.csv", "figure.svg", "calibration.json", "uncertainty.json", "recovery_qc.json",
                     "svg_manifest.json", "style.json", "result.json"):
            self.assertEqual((first / name).read_bytes(), (second / name).read_bytes(), name)


if __name__ == "__main__":
    unittest.main(verbosity=2)
