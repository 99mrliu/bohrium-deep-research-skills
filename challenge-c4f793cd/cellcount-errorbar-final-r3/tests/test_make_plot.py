#!/usr/bin/env python3
"""Regression tests for challenge-c4f793cd; every fixture is synthetic."""
from __future__ import annotations

import csv
import json
import math
import re
import subprocess
import sys
import tempfile
import unittest
import xml.etree.ElementTree as ET
from pathlib import Path

BUNDLE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BUNDLE))
sys.path.insert(0, str(BUNDLE / "examples"))

from cellcount_core import _axis_limits, analyze, build_caption, load_design  # noqa: E402
from generate_case import make_case  # noqa: E402
from scipy.stats import t as student_t  # noqa: E402


def write_csv(path: Path, headers: list[str], rows: list[list[object]], bom: bool = False) -> None:
    with path.open("w", encoding="utf-8-sig" if bom else "utf-8", newline="") as handle:
        writer = csv.writer(handle)
        writer.writerow(headers)
        writer.writerows(rows)


def write_design(path: Path, **overrides: object) -> Path:
    obj = {
        "columns": {"group": "group", "unit": "unit", "technical": "tech", "value": "value"},
        "groups": ["A", "B"], "paired": False, "error_bar": "SEM", "scale": "linear",
        "y_label": "Value (AU)", "unit_name": "mice", "width_cm": 8.3,
    }
    obj.update(overrides)
    path.write_text(json.dumps(obj), encoding="utf-8")
    return path


class CellcountTests(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory(prefix="cellcount-test-")
        self.root = Path(self.tmp.name)

    def tearDown(self) -> None:
        self.tmp.cleanup()

    def cli(self, raw: Path, design: Path, out: Path) -> subprocess.CompletedProcess[str]:
        return subprocess.run([sys.executable, "-X", "utf8", str(BUNDLE / "make_plot.py"),
                               str(raw), str(design), str(out)], capture_output=True, text=True, timeout=120)

    def test_linear_technical_aggregation_and_sem(self) -> None:
        raw, design_path = make_case(self.root / "case", "linear_sem")
        analysis = analyze(raw, load_design(design_path))
        group = analysis.groups[0]
        self.assertEqual(group.n, 3)
        self.assertEqual(group.unit_values, {"C1": 2.0, "C2": 6.0, "C3": 12.0})
        self.assertAlmostEqual(group.center, 20 / 3)
        expected_sd = math.sqrt(((-14 / 3) ** 2 + (-2 / 3) ** 2 + (16 / 3) ** 2) / 2)
        self.assertAlmostEqual(group.scale_error, expected_sd / math.sqrt(3))
        self.assertAlmostEqual(group.lower, group.center - group.scale_error)
        self.assertAlmostEqual(group.upper, group.center + group.scale_error)

    def test_paired_complete_case_exclusion(self) -> None:
        raw, design_path = make_case(self.root / "case", "paired_ci95")
        analysis = analyze(raw, load_design(design_path))
        self.assertTrue(analysis.design.paired)
        self.assertEqual(analysis.paired_units, ("R01", "R02", "R03"))
        self.assertEqual(analysis.excluded_paired_units, ("R04",))
        self.assertEqual([group.n for group in analysis.groups], [3, 3, 3])
        out = self.root / "out"
        proc = self.cli(raw, design_path, out)
        self.assertEqual(proc.returncode, 0, proc.stderr)
        ids = [node.get("id", "") for node in ET.parse(out / "figure.svg").iter()]
        self.assertEqual(sum(value.startswith("pair-") for value in ids), 3)
        self.assertIn("missing any target group were excluded", (out / "caption.txt").read_text())

    def test_paired_endpoints_align_with_jittered_scatter_centers(self) -> None:
        raw, design_path = make_case(self.root / "case", "paired_ci95")
        out = self.root / "out"
        self.assertEqual(self.cli(raw, design_path, out).returncode, 0)
        nodes = {node.get("id"): node for node in ET.parse(out / "figure.svg").iter() if node.get("id")}
        points = {}
        for gid, node in nodes.items():
            match = re.fullmatch(r"pts-g(\d+)-u(\d+)", gid)
            if match:
                use = next(e for e in node.iter() if e.tag.endswith("use"))
                points[(int(match.group(1)), int(match.group(2)))] = float(use.get("x"))
        pair_ids = sorted(gid for gid in nodes if gid.startswith("pair-"))
        self.assertEqual(len(pair_ids), 3)
        for unit_index, gid in enumerate(pair_ids, 1):
            path = next(e for e in nodes[gid].iter() if e.tag.endswith("path"))
            coords = [float(value) for value in re.findall(r"[-+]?(?:\d*\.\d+|\d+)", path.get("d"))]
            for group_index in range(1, 4):
                self.assertAlmostEqual(coords[2 * (group_index - 1)], points[(group_index, unit_index)], places=5)

    def test_error_caps_do_not_reuse_err_prefix(self) -> None:
        raw, design_path = make_case(self.root / "case", "linear_sem")
        out = self.root / "out"
        self.assertEqual(self.cli(raw, design_path, out).returncode, 0)
        ids = [node.get("id", "") for node in ET.parse(out / "figure.svg").iter()]
        self.assertEqual(sum(value.startswith("err") for value in ids), 3)
        self.assertEqual(sum(value.startswith("cap-") for value in ids), 6)

    def test_nonpaired_unit_ids_are_group_local(self) -> None:
        raw, design_path = make_case(self.root / "case", "no_tech")
        analysis = analyze(raw, load_design(design_path))
        self.assertEqual(analysis.groups[0].unit_values, {"1": 40.0, "2": 50.0, "3": 60.0})
        self.assertEqual(analysis.groups[1].unit_values, {"1": 20.0, "2": 30.0, "3": 45.0})
        self.assertEqual(analysis.paired_units, ())

    def test_log_scale_geometric_mean_and_asymmetric_sd(self) -> None:
        raw, design_path = make_case(self.root / "case", "log_sd")
        analysis = analyze(raw, load_design(design_path))
        group = analysis.groups[0]
        self.assertAlmostEqual(group.unit_values["M01"], 0.5)
        self.assertAlmostEqual(group.points[0], math.sqrt(10))
        self.assertAlmostEqual(group.scale_center, 2.5)
        self.assertAlmostEqual(group.scale_error, 2.0)
        self.assertAlmostEqual(group.center, 10 ** 2.5)
        self.assertAlmostEqual(group.lower, math.sqrt(10))
        self.assertAlmostEqual(group.upper, 10 ** 4.5)
        self.assertGreater(group.upper - group.center, group.center - group.lower)

    def test_ci95_uses_student_t(self) -> None:
        raw = self.root / "raw.csv"
        design_path = self.root / "design.json"
        write_csv(raw, ["group", "unit", "value"], [["A", f"U{i}", value] for i, value in enumerate([1, 2, 4, 8], 1)]
                  + [["B", f"V{i}", value] for i, value in enumerate([2, 3, 5, 9], 1)])
        write_design(design_path, columns={"group": "group", "unit": "unit", "technical": None, "value": "value"},
                     error_bar="CI95")
        group = analyze(raw, load_design(design_path)).groups[0]
        values = [1, 2, 4, 8]
        mean = sum(values) / 4
        sd = math.sqrt(sum((value - mean) ** 2 for value in values) / 3)
        self.assertAlmostEqual(group.scale_error, float(student_t.ppf(0.975, 3)) * sd / 2)

    def test_caption_has_one_unambiguous_error_type(self) -> None:
        expected = {"SD": "SD", "SEM": "SEM", "CI95": "95% CI"}
        for kind, label in expected.items():
            with self.subTest(kind=kind):
                raw, design_path = make_case(self.root / kind, "linear_sem")
                design = json.loads(design_path.read_text())
                design["error_bar"] = kind
                design_path.write_text(json.dumps(design), encoding="utf-8")
                caption = build_caption(analyze(raw, load_design(design_path)))
                self.assertIn(label, caption)
                for other in set(expected.values()) - {label}:
                    self.assertNotIn(other, caption)
                self.assertIn("arithmetic mean", caption)
                self.assertIn("technical replicates", caption)
                self.assertIn("mice", caption)

    def test_svg_png_contract_and_gids(self) -> None:
        raw, design_path = make_case(self.root / "case", "linear_sem")
        out = self.root / "out"
        proc = self.cli(raw, design_path, out)
        self.assertEqual(proc.returncode, 0, proc.stderr)
        root = ET.parse(out / "figure.svg").getroot()
        self.assertTrue(root.get("width", "").endswith("cm"))
        self.assertLessEqual(float(root.get("height", "").removesuffix("cm")), 8.0)
        self.assertAlmostEqual(float(root.get("width", "").removesuffix("cm")), 8.3, places=2)
        ids = [node.get("id", "") for node in root.iter()]
        self.assertEqual(sum(value.startswith("pts-") for value in ids), 9)
        self.assertEqual(sum(value.startswith("mean-") for value in ids), 3)
        self.assertEqual(sum(value.startswith("err-g") for value in ids), 3)
        self.assertFalse(any(value.startswith("pair-") for value in ids))
        text = " ".join(node.text or "" for node in root.iter())
        self.assertIn("n = 3", text)
        from PIL import Image
        with Image.open(out / "figure.png") as image:
            self.assertAlmostEqual(image.info["dpi"][0], 600, places=2)
            self.assertLessEqual(abs(image.width - round(8.3 / 2.54 * 600)), 1)

    def test_determinism_all_four_outputs(self) -> None:
        raw, design_path = make_case(self.root / "case", "paired_ci95")
        out1, out2 = self.root / "out1", self.root / "out2"
        self.assertEqual(self.cli(raw, design_path, out1).returncode, 0)
        self.assertEqual(self.cli(raw, design_path, out2).returncode, 0)
        for name in ("figure.svg", "figure.png", "caption.txt", "result.json"):
            self.assertEqual((out1 / name).read_bytes(), (out2 / name).read_bytes(), name)

    def test_result_json_contains_real_derivation_and_contract_fields(self) -> None:
        raw, design_path = make_case(self.root / "case", "log_sd")
        design_obj = json.loads(design_path.read_text())
        design_obj["case_id"] = "synthetic-result-contract"
        design_obj["output_contract"] = {"figure_svg": "path", "groups": "statistics", "caption": "text"}
        design_path.write_text(json.dumps(design_obj), encoding="utf-8")
        out = self.root / "out"
        self.assertEqual(self.cli(raw, design_path, out).returncode, 0)
        result = json.loads((out / "result.json").read_text())
        self.assertEqual(result["case_id"], "synthetic-result-contract")
        self.assertEqual(result["status"], "complete")
        self.assertEqual(result["figure_svg"], "figure.svg")
        self.assertEqual(result["caption"], (out / "caption.txt").read_text().strip())
        self.assertEqual(result["center_measure"], "geometric mean")
        self.assertEqual(result["groups"][0]["n"], 3)
        self.assertAlmostEqual(result["groups"][0]["center"], 10 ** 2.5)
        self.assertAlmostEqual(result["groups"][0]["individuals"][0]["value"], math.sqrt(10))
        self.assertIn("figure.svg", result["artifacts"])
        self.assertEqual(len(result["artifacts"]["figure.svg"]["sha256"]), 64)

    def test_unmapped_contract_field_is_honestly_partial(self) -> None:
        raw, design_path = make_case(self.root / "case", "linear_sem")
        design_obj = json.loads(design_path.read_text())
        design_obj["case_id"] = "synthetic-partial-contract"
        design_obj["output_contract"] = {"figure_png": "path", "unmapped_scientific_claim": "unknown"}
        design_path.write_text(json.dumps(design_obj), encoding="utf-8")
        out = self.root / "out"
        self.assertEqual(self.cli(raw, design_path, out).returncode, 0)
        result = json.loads((out / "result.json").read_text())
        self.assertEqual(result["status"], "partial")
        self.assertIn("unmapped_scientific_claim", result)
        self.assertIsNone(result["unmapped_scientific_claim"])
        self.assertTrue(result["uncertainty"])

    def test_bom_whitespace_missing_and_scientific_notation(self) -> None:
        raw = self.root / "raw.csv"
        design_path = self.root / "design.json"
        write_csv(raw, ["group", "unit", "tech", "value"],
                  [[" A ", "U1", 1, "1e2"], ["A", "U1", 2, "NA"], ["A", "U2", 1, "2e2"],
                   ["B", "U1", 1, "3e2"], ["B", "U2", 1, "4e2"], ["QC", "Q1", 1, "bad"]], bom=True)
        write_design(design_path)
        analysis = analyze(raw, load_design(design_path))
        self.assertEqual(tuple(group.name for group in analysis.groups), ("A", "B"))
        self.assertEqual(analysis.groups[0].unit_values, {"U1": 100.0, "U2": 200.0})

    def test_group_order_is_design_order(self) -> None:
        raw = self.root / "raw.csv"
        design_path = self.root / "design.json"
        write_csv(raw, ["group", "unit", "value"],
                  [["B", "1", 2], ["A", "1", 1], ["B", "2", 3], ["A", "2", 2]])
        write_design(design_path, groups=["A", "B"],
                     columns={"group": "group", "unit": "unit", "technical": None, "value": "value"})
        analysis = analyze(raw, load_design(design_path))
        self.assertEqual(tuple(group.name for group in analysis.groups), ("A", "B"))

    def test_narrow_six_group_labels_are_vertical(self) -> None:
        raw = self.root / "raw.csv"
        design_path = self.root / "design.json"
        groups = [f"Group {index}" for index in range(1, 7)]
        write_csv(raw, ["group", "unit", "value"],
                  [[group, f"U{unit}", unit + index] for index, group in enumerate(groups) for unit in range(1, 4)])
        write_design(design_path, groups=groups, width_cm=5.5,
                     columns={"group": "group", "unit": "unit", "technical": None, "value": "value"})
        out = self.root / "out"
        self.assertEqual(self.cli(raw, design_path, out).returncode, 0)
        svg = (out / "figure.svg").read_text()
        self.assertGreaterEqual(svg.count("rotate(-90"), 6)
        self.assertLessEqual(float(ET.parse(out / "figure.svg").getroot().get("height").removesuffix("cm")), 8.0)

    def test_axis_limits_include_points_and_both_error_ends(self) -> None:
        raw, design_path = make_case(self.root / "case", "log_sd")
        analysis = analyze(raw, load_design(design_path))
        lo, hi = _axis_limits(analysis)
        for group in analysis.groups:
            self.assertLess(lo, min(group.lower, *group.points))
            self.assertGreater(hi, max(group.upper, *group.points))

    def test_nonpositive_log_value_fails_closed(self) -> None:
        raw = self.root / "raw.csv"
        design_path = self.root / "design.json"
        write_csv(raw, ["group", "unit", "value"], [["A", "U1", 0], ["A", "U2", 1],
                                                     ["B", "U1", 2], ["B", "U2", 3]])
        write_design(design_path, scale="log",
                     columns={"group": "group", "unit": "unit", "technical": None, "value": "value"})
        out = self.root / "out"
        proc = self.cli(raw, design_path, out)
        self.assertNotEqual(proc.returncode, 0)
        self.assertIn("positive", proc.stderr)
        self.assertFalse((out / "figure.svg").exists())

    def test_missing_column_fails_closed(self) -> None:
        raw = self.root / "raw.csv"
        design_path = self.root / "design.json"
        write_csv(raw, ["group", "value"], [["A", 1], ["B", 2]])
        write_design(design_path)
        proc = self.cli(raw, design_path, self.root / "out")
        self.assertNotEqual(proc.returncode, 0)
        self.assertIn("missing required columns", proc.stderr)

    def test_single_individual_fails_instead_of_zero_error(self) -> None:
        raw = self.root / "raw.csv"
        design_path = self.root / "design.json"
        write_csv(raw, ["group", "unit", "value"], [["A", "U1", 1], ["A", "U2", 2],
                                                     ["B", "U1", 3]])
        write_design(design_path, columns={"group": "group", "unit": "unit", "technical": None, "value": "value"})
        proc = self.cli(raw, design_path, self.root / "out")
        self.assertNotEqual(proc.returncode, 0)
        self.assertIn("at least two independent", proc.stderr)

    def test_long_labels_and_object_array_contract_reproduction(self) -> None:
        script = BUNDLE / "tests" / "reproduce_r3_failures.py"
        proc = subprocess.run([sys.executable, "-X", "utf8", str(script)],
                              capture_output=True, text=True, timeout=120)
        self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)
        self.assertIn("PASS: all text is inside the canvas", proc.stdout)


if __name__ == "__main__":
    unittest.main(verbosity=2)
