#!/usr/bin/env python3
"""Synthetic-only regression tests. No formal-case data or expected scores."""
import copy
import csv
import hashlib
import json
import os
from pathlib import Path
import shutil
import sqlite3
import subprocess
import sys
import tempfile
import unittest
import xml.etree.ElementTree as ET

SKILL = Path(__file__).resolve().parents[1]
EXAMPLE = SKILL / "examples"


def digest(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


class VisualizationRegression(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp_context = tempfile.TemporaryDirectory(prefix="viz-regression-")
        cls.root = Path(cls.tmp_context.name)
        cls.input_dir = cls.root / "input"
        shutil.copytree(EXAMPLE, cls.input_dir, ignore=shutil.ignore_patterns("expected.md", "README.md"))
        cls.out = cls.root / "out"
        cls.env = dict(os.environ, PYTHONDONTWRITEBYTECODE="1", MPLBACKEND="Agg")
        cls.run_result = cls.invoke(cls.input_dir, cls.out)
        (cls.root / "baseline-run.json").write_text(json.dumps(cls.run_result), encoding="utf-8")

    @classmethod
    def tearDownClass(cls):
        cls.tmp_context.cleanup()

    @classmethod
    def invoke(cls, input_dir, out):
        proc = subprocess.run([sys.executable, str(SKILL / "scripts" / "run_case.py"),
                               "--input-dir", str(input_dir), "--work", str(cls.root / (out.name + "-work")),
                               "--out", str(out)], env=cls.env, capture_output=True, text=True, timeout=120)
        return {"returncode": proc.returncode, "stdout": proc.stdout, "stderr": proc.stderr}

    def load(self, out, name):
        return json.loads((out / name).read_text(encoding="utf-8"))

    def verify(self, out, input_dir=None):
        report = out / "mutation-verification.json"
        proc = subprocess.run([sys.executable, str(SKILL / "scripts" / "verify_case.py"),
                               "--input-dir", str(input_dir or self.input_dir), "--out", str(out),
                               "--report", str(report)], env=self.env, capture_output=True, text=True, timeout=60)
        return proc.returncode, self.load(out, report.name)

    def test_01_end_to_end_contract_and_backlinks(self):
        self.assertEqual(self.run_result["returncode"], 0, self.run_result)
        result = self.load(self.out, "result.json")
        self.assertEqual(result["status"], "success")
        self.assertEqual(result["case_id"], "synthetic-visual-provenance-001")
        for key in result["output_contract"]:
            self.assertTrue((self.out / result[key]).is_file(), key)
        for name in ("chart_data.csv", "provenance_links.json", "figure_index.html", "layout_audit.json", "export_audit.json"):
            self.assertTrue((self.out / name).is_file(), name)
        snapshots = list((self.out / "source_snapshot").rglob("synthetic.csv"))
        self.assertEqual(len(snapshots), 1)
        self.assertEqual(digest(snapshots[0]), digest(self.input_dir / "materials" / "synthetic.csv"))
        links = self.load(self.out, "provenance_links.json")
        self.assertGreaterEqual(len(links["figures"]), 4)
        for figure in links["figures"]:
            self.assertTrue((self.out / figure["index_anchor"].split("#", 1)[0]).is_file())
            for key in ("svg", "png", "pdf", "chart_data", "figure_data"):
                self.assertIn(key, figure)
            for mark in figure["marks"]:
                self.assertTrue(mark["source_locator"].startswith("source_snapshot/"))
                self.assertTrue(mark["sha256"])
        html = (self.out / "figure_index.html").read_text(encoding="utf-8")
        self.assertIn("source_snapshot/materials/synthetic.csv", html)
        self.assertIn("chart_data.csv", html)

    def test_02_boxplot_renderer_statistics_are_complete_and_editable(self):
        data = self.load(self.out, "figure_data.json")
        boxes = [m for f in data["figures"] for m in f["marks"] if m["type"] == "boxplot"]
        self.assertGreaterEqual(len(boxes), 2)
        for mark in boxes:
            for group in mark["groups"]:
                for key in ("q1", "median", "q3", "lower_whisker", "upper_whisker", "fliers"):
                    self.assertIn(key, group)
                self.assertEqual(len(group["fliers"]), len(group["flier_row_ids"]))
        with (self.out / "chart_data.csv").open(encoding="utf-8-sig", newline="") as handle:
            rows = list(csv.DictReader(handle))
        self.assertGreaterEqual(sum(r["type"] == "boxplot_stat" for r in rows), 8)
        self.assertGreaterEqual(sum(r["type"] == "scatter_point" for r in rows), 10)

    def test_03_heatmap_svg_text_matches_displayed_values(self):
        data = self.load(self.out, "figure_data.json")
        heat = next(f for f in data["figures"] if any(m["type"] == "heatmap_cell" for m in f["marks"]))
        self.assertEqual(heat["color_scale"]["vmin"], -1.0)
        self.assertEqual(heat["color_scale"]["vmax"], 1.0)
        root = ET.parse(self.out / heat["files"]["svg"]).getroot()
        texts = ["".join(node.itertext()) for node in root.iter() if node.tag.endswith("}text")]
        cells = [m for m in heat["marks"] if m["type"] == "heatmap_cell" and m["pearson_r"] is not None]
        self.assertGreater(len(cells), 1)
        for mark in cells:
            self.assertIn(mark["display_text"], texts)
        self.assertIn("Pearson r (pairwise complete)", texts)
        self.assertIn(heat["color_scale"]["cmap"], heat["encoding"])

    def test_04_layout_and_export_audit(self):
        layout = self.load(self.out, "layout_audit.json")
        self.assertEqual(layout["status"], "passed")
        self.assertEqual(layout["violations"], [])
        self.assertGreaterEqual(layout["figures_checked"], 4)
        self.assertGreaterEqual(layout["minimum_font_pt"], 7.0)
        export = self.load(self.out, "export_audit.json")
        self.assertEqual(export["status"], "passed")
        self.assertEqual(export["errors"], [])
        for figure in export["figures"]:
            self.assertGreaterEqual(figure["png_dpi"], 299.9)
            self.assertGreaterEqual(figure["width_mm"], 89.0 - 0.01)
            self.assertLessEqual(figure["width_mm"], 183.0 + 0.01)
            self.assertEqual(figure["svg_live_text"], True)

    def test_05_mutated_chart_values_fail_independent_verifier(self):
        original = self.load(self.out, "figure_data.json")
        mutations = []
        for kind in ("histogram", "boxplot", "heatmap_cell"):
            changed = copy.deepcopy(original)
            target = next(m for f in changed["figures"] for m in f["marks"] if m["type"] == kind)
            if kind == "histogram":
                target["bins"][0]["count"] += 1
            elif kind == "boxplot":
                target["groups"][0]["q1"] += 100
            else:
                target["pearson_r"] = 0.123456
            out = self.root / ("mutated-" + kind)
            shutil.copytree(self.out, out)
            (out / "figure_data.json").write_text(json.dumps(changed), encoding="utf-8")
            code, report = self.verify(out)
            self.assertNotEqual(code, 0, kind)
            self.assertEqual(report["status"], "failed", kind)
            self.assertTrue(report["errors"], kind)
            mutations.append({"kind": kind, "errors": report["errors"]})
        (self.root / "mutation-results.json").write_text(json.dumps(mutations, ensure_ascii=False, indent=2), encoding="utf-8")

    def test_06_snapshot_tamper_fails_verification(self):
        out = self.root / "tampered-snapshot"
        shutil.copytree(self.out, out)
        snapshot = out / "source_snapshot" / "materials" / "synthetic.csv"
        snapshot.write_text(snapshot.read_text(encoding="utf-8").replace("A,10,3.0,1.0,low", "A,99,3.0,1.0,low", 1), encoding="utf-8")
        code, report = self.verify(out)
        self.assertNotEqual(code, 0)
        self.assertTrue(any("SHA-256" in e for e in report["errors"]), report)

    def test_07_repeated_run_is_byte_deterministic(self):
        out2 = self.root / "repeat"
        run2 = self.invoke(self.input_dir, out2)
        self.assertEqual(run2["returncode"], 0, run2)
        differences = []
        for path in sorted(self.out.rglob("*")):
            if path.is_file() and "work" not in path.relative_to(self.out).parts:
                rel = path.relative_to(self.out)
                other = out2 / rel
                if not other.exists() or digest(path) != digest(other):
                    differences.append(rel.as_posix())
        self.assertEqual(differences, [])

    def test_08_missing_input_is_honest_partial(self):
        empty = self.root / "empty-input"
        empty.mkdir()
        out = self.root / "empty-output"
        run = self.invoke(empty, out)
        self.assertNotEqual(run["returncode"], 0)
        result = self.load(out, "result.json")
        self.assertEqual(result["status"], "unable_to_determine")
        self.assertIs(result["success"], False)
        self.assertTrue(result["uncertainty"])

    def test_09_conflicting_csv_sqlite_snapshot_is_partial(self):
        source = self.root / "conflict-input"
        shutil.copytree(self.input_dir, source)
        with (source / "materials" / "synthetic.csv").open(encoding="utf-8", newline="") as handle:
            records = list(csv.reader(handle))
        con = sqlite3.connect(source / "materials" / "synthetic.sqlite")
        con.execute("CREATE TABLE synthetic (class TEXT, length REAL, width REAL, value TEXT, condition TEXT)")
        con.executemany("INSERT INTO synthetic VALUES (?,?,?,?,?)", records[1:])
        con.execute("UPDATE synthetic SET length=999 WHERE rowid=1")
        con.commit(); con.close()
        out = self.root / "conflict-output"
        run = self.invoke(source, out)
        self.assertNotEqual(run["returncode"], 0)
        result = self.load(out, "result.json")
        self.assertEqual(result["status"], "partial")
        self.assertIs(result["success"], False)
        self.assertTrue(any("快照不一致" in u for u in result["uncertainty"]), result["uncertainty"])
        verification = self.load(out, "verification.json")
        self.assertEqual(verification["status"], "passed")
        self.assertGreaterEqual(len(result["sources"]), 2)


if __name__ == "__main__":
    unittest.main(verbosity=2)
