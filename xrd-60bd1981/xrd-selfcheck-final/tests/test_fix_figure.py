#!/usr/bin/env python3
"""Regression tests for the declared XRD template; all fixtures are synthetic."""
from __future__ import annotations
import json
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from lxml import etree

BUNDLE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BUNDLE / "examples"))
from generate_case import make_case

NS = {"s": "http://www.w3.org/2000/svg"}
DEFECTS = ["name-2", "peak-1-1", "cardtext-1", "sticks-1", "legend-2",
           "handle-2", "color-2", "tick-a-3", "tick-b-2", "font", "dpi"]
EXPECTED = {"name-1", "name-2", "plabel-1-1", "card-1", "sticks-1", "legend-2",
            "leghandle-2", "curve-b2", "xtick-a3", "xtick-b2", "figure.png"}


def run(case, out):
    return subprocess.run([sys.executable, "-X", "utf8", str(BUNDLE / "fix_figure.py"),
                           str(case), str(out)], capture_output=True, text=True, timeout=120)


def parse(path):
    return etree.parse(str(path))


def ids(tree):
    return tree.xpath("//@id")


def curves(tree):
    return {node.get("id"): node.xpath(".//s:path/@d", namespaces=NS)
            for node in tree.xpath("//s:g[starts-with(@id,'curve-')]", namespaces=NS)}


def issues(out):
    return json.loads((out / "issues.json").read_text(encoding="utf-8"))


class XrdRepairTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(prefix="xrd-test-")
        self.root = Path(self.tmp.name)

    def tearDown(self):
        self.tmp.cleanup()

    def case(self, name="case", defects=None, column="single"):
        path = self.root / name
        make_case(path, defects or [], column)
        return path

    def test_clean_case_has_no_false_positives(self):
        case, out = self.case(), self.root / "out"
        proc = run(case, out)
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertEqual(issues(out), [])
        self.assertEqual(ids(parse(case / "figure.svg")), ids(parse(out / "figure.svg")))
        self.assertEqual(curves(parse(case / "figure.svg")), curves(parse(out / "figure.svg")))
        # Matplotlib-style px values are template point units, not 0.75 pt.
        tree = parse(case / "figure.svg")
        for node in tree.xpath("//s:text[@font-size='7']", namespaces=NS):
            node.set("font-size", "7px")
        tree.write(str(case / "figure.svg"), encoding="utf-8", xml_declaration=True)
        px_out = self.root / "px-out"
        self.assertEqual(run(case, px_out).returncode, 0)
        self.assertEqual(issues(px_out), [])

    def test_all_seeded_defects_and_preservation(self):
        case, out = self.case(defects=DEFECTS), self.root / "out"
        proc = run(case, out)
        self.assertEqual(proc.returncode, 0, proc.stderr)
        report = issues(out)
        self.assertEqual({x["element"] for x in report}, EXPECTED)
        self.assertTrue(all(set(x) == {"element", "problem", "fix"} for x in report))
        before, after = parse(case / "figure.svg"), parse(out / "figure.svg")
        self.assertEqual(ids(before), ids(after))
        self.assertEqual(curves(before), curves(after))
        # All correct card lines remain byte-identical; only the seeded wrong line moves.
        old = before.xpath("//*[@id='sticks-1']/s:line/@x1", namespaces=NS)
        new = after.xpath("//*[@id='sticks-1']/s:line/@x1", namespaces=NS)
        self.assertEqual(old[0], new[0]); self.assertNotEqual(old[1], new[1]); self.assertEqual(old[2], new[2])

    def test_exact_idempotence_svg_json_png(self):
        case, out1, out2 = self.case(defects=DEFECTS), self.root / "out1", self.root / "out2"
        self.assertEqual(run(case, out1).returncode, 0)
        replay = self.root / "replay"
        shutil.copytree(case, replay)
        for name in ("figure.svg", "figure.png", "issues.json"):
            shutil.copy2(out1 / name, replay / name)
        self.assertEqual(run(replay, out2).returncode, 0)
        for name in ("figure.svg", "figure.png"):
            self.assertEqual((out1 / name).read_bytes(), (out2 / name).read_bytes(), name)
        self.assertEqual(issues(out2), [])
        out3 = self.root / "out3"
        self.assertEqual(run(case, out3).returncode, 0)
        for name in ("figure.svg", "issues.json", "figure.png"):
            self.assertEqual((out1 / name).read_bytes(), (out3 / name).read_bytes(), name)
        self.assertEqual(issues(out2), [])

    def test_double_column_variation(self):
        case, out = self.case(defects=["name-1", "peak-2-2", "tick-a-6"], column="double"), self.root / "out"
        proc = run(case, out)
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertEqual({x["element"] for x in issues(out)}, {"name-1", "plabel-2-2", "xtick-a6"})
        from PIL import Image
        with Image.open(out / "figure.png") as image:
            self.assertAlmostEqual(image.info["dpi"][0], 300, places=2)
            self.assertEqual(image.width, round(17.1 / 2.54 * 300))

    def test_moved_tick_is_position_not_text_error(self):
        case, out = self.case(), self.root / "out"
        tree = parse(case / "figure.svg")
        node = tree.xpath("//*[@id='xtick-a4']/s:text", namespaces=NS)[0]
        node.set("x", str(float(node.get("x")) + 18))
        tree.write(str(case / "figure.svg"), encoding="utf-8", xml_declaration=True)
        proc = run(case, out)
        self.assertEqual(proc.returncode, 0, proc.stderr)
        report = issues(out)
        self.assertEqual([x["element"] for x in report], ["xtick-a4"])
        self.assertIn("位置", report[0]["problem"])
        result = parse(out / "figure.svg").xpath("//*[@id='xtick-a4']/s:text", namespaces=NS)[0]
        self.assertAlmostEqual(float(result.get("x")), 208.6, places=2)

    def test_swapped_axis_titles(self):
        case, out = self.case(), self.root / "out"
        tree = parse(case / "figure.svg")
        for panel in ("a", "b"):
            x = tree.xpath(f"//*[@id='xlabel-{panel}']/s:text", namespaces=NS)[0]
            y = tree.xpath(f"//*[@id='ylabel-{panel}']/s:text", namespaces=NS)[0]
            x.text, y.text = y.text, x.text
        tree.write(str(case / "figure.svg"), encoding="utf-8", xml_declaration=True)
        proc = run(case, out)
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertEqual({x["element"] for x in issues(out)},
                         {"xlabel-a", "ylabel-a", "xlabel-b", "ylabel-b"})

    def test_card_optional(self):
        case, out = self.case(), self.root / "out"
        data = json.loads((case / "data.json").read_text(encoding="utf-8"))
        del data["samples"][1]["card"]
        (case / "data.json").write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
        tree = parse(case / "figure.svg")
        for node in tree.xpath("//*[@id='card-2' or @id='sticks-2']"):
            node.getparent().remove(node)
        tree.write(str(case / "figure.svg"), encoding="utf-8", xml_declaration=True)
        proc = run(case, out)
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertEqual(issues(out), [])

    def test_malformed_curve_fails_without_outputs(self):
        case, out = self.case(), self.root / "out"
        data = json.loads((case / "data.json").read_text(encoding="utf-8"))
        data["samples"][0]["intensity"].pop()
        (case / "data.json").write_text(json.dumps(data), encoding="utf-8")
        proc = run(case, out)
        self.assertNotEqual(proc.returncode, 0)
        self.assertIn("equal-length", proc.stderr)
        self.assertFalse((out / "figure.svg").exists())

    def test_missing_required_id_fails_closed(self):
        case, out = self.case(), self.root / "out"
        tree = parse(case / "figure.svg")
        node = tree.xpath("//*[@id='legend-2']")[0]
        node.getparent().remove(node)
        tree.write(str(case / "figure.svg"), encoding="utf-8", xml_declaration=True)
        proc = run(case, out)
        self.assertNotEqual(proc.returncode, 0)
        self.assertIn("missing required SVG ids", proc.stderr)

    def test_ambiguous_color_tie_is_not_guessed(self):
        case, out = self.case(), self.root / "out"
        tree = parse(case / "figure.svg")
        # Three blue and three red occurrences: no unique mode, so do not guess.
        for element, attr, color in [("curve-a1", "stroke", "#d62728"),
                                     ("curve-b1", "stroke", "#1f77b4"),
                                     ("leghandle-1", "stroke", "#d62728"),
                                     ("card-1", "fill", "#d62728")]:
            node = tree.xpath(f"//*[@id='{element}']//*[@stroke or @fill]", namespaces=NS)[0]
            node.set(attr, color)
        tree.write(str(case / "figure.svg"), encoding="utf-8", xml_declaration=True)
        proc = run(case, out)
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertFalse({x["element"] for x in issues(out)} &
                         {"curve-a1", "curve-b1", "name-1", "sticks-1", "leghandle-1", "card-1"})


if __name__ == "__main__":
    unittest.main(verbosity=2)
