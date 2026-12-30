"""R3 synthetic regressions for outline compatibility and result contracts."""
from __future__ import annotations

import json
import os
import subprocess
import sys
import tempfile
import unittest
from unittest import mock
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
EXPORT = ROOT / "export_artwork.py"


def requirement(**changes):
    cfg = {
        "journal": "SYNTHETIC R3",
        "file_name": "Figure.pdf",
        "format": "PDF",
        "width_mm": 89,
        "max_height_mm": 240,
        "dpi": 300,
        "color_mode": "RGB",
        "compression": None,
        "transparency_allowed": False,
        "fonts": "embed",
        "min_line_width_pt": 0.5,
        "max_file_size_mb": 20,
    }
    cfg.update(changes)
    return cfg


class R3RegressionTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)

    def tearDown(self):
        self.temp.cleanup()

    def run_export(self, cfg, source, name="run"):
        folder = self.root / name
        folder.mkdir()
        script = folder / "make_figure.py"
        script.write_text(source, encoding="utf-8")
        req = folder / "requirements.json"
        req.write_text(json.dumps(cfg), encoding="utf-8")
        proc = subprocess.run(
            [sys.executable, "-X", "utf8", str(EXPORT), str(req), str(script), str(folder)],
            capture_output=True,
            text=True,
            timeout=120,
            env={**os.environ, "PYTHONDONTWRITEBYTECODE": "1"},
        )
        report = json.loads((folder / "preflight.json").read_text(encoding="utf-8"))
        result = json.loads((folder / "result.json").read_text(encoding="utf-8"))
        return proc, report, result, folder

    def test_outline_supports_current_and_legacy_layout_records(self):
        source = """import matplotlib.pyplot as plt
def make_figure():
    fig, ax = plt.subplots(figsize=(4, 3))
    ax.plot([1, 2, 3], [2, 1, 3], label='series')
    ax.set_xlabel('time')
    ax.set_ylabel(r'value $\\mu$', rotation=90)
    ax.set_title('First line\\nSecond line')
    ax.legend()
    return fig
"""
        for fmt, suffix in (("PDF", ".pdf"), ("EPS", ".eps")):
            with self.subTest(format=fmt):
                proc, report, _, folder = self.run_export(
                    requirement(format=fmt, file_name="Figure" + suffix, fonts="outline"),
                    source,
                    name="outline-" + fmt,
                )
                self.assertEqual(proc.returncode, 0, proc.stderr)
                self.assertTrue(report["all_pass"], report)
                self.assertTrue((folder / ("Figure" + suffix)).is_file())
                self.assertEqual(report["checks"]["fonts"]["measured"], "outlined, no fonts/text")

    def test_outline_retains_in_view_ticks_with_padded_text_anchors(self):
        sys.path.insert(0, str(ROOT))
        import matplotlib.pyplot as plt
        from matplotlib.textpath import TextPath as RealTextPath
        from artwork_core import outline_text

        fig, ax = plt.subplots(figsize=(4, 3))
        ax.plot([1, 2, 3], [1, 2, 3])
        ax.set_xticks([0.5, 1, 2, 3, 3.5])
        ax.set_yticks([0.5, 1, 2, 3, 3.5])
        ax.set_xlim(1, 3)
        ax.set_ylim(1, 3)
        fig.canvas.draw()
        expected = []
        excluded = []
        for axis, lower, upper in ((ax.xaxis, 1, 3), (ax.yaxis, 1, 3)):
            for tick in axis.get_major_ticks():
                label = tick.label1.get_text()
                if not label:
                    continue
                if lower <= tick.get_loc() <= upper:
                    expected.append(label)
                else:
                    excluded.append(label)
        self.assertTrue(expected)
        self.assertTrue(excluded)
        seen = []

        def recording_text_path(*args, **kwargs):
            seen.append(args[1])
            return RealTextPath(*args, **kwargs)

        try:
            with mock.patch("matplotlib.textpath.TextPath", side_effect=recording_text_path):
                outline_text(fig)
            for label in expected:
                self.assertIn(label, seen, "in-view tick label was omitted from outlining")
            for label in excluded:
                self.assertNotIn(label, seen, "out-of-view tick label must not be outlined")
        finally:
            plt.close(fig)

    def test_failed_validation_preserves_case_and_all_contract_fields(self):
        cfg = requirement(
            case_id="synthetic-r3-invalid",
            output_contract={
                "required": ["case_id", "status", "figure_file", "future_field"],
                "properties": {
                    "case_id": {"type": "string"},
                    "status": {"type": "string"},
                    "figure_file": {"type": ["string", "null"]},
                    "future_field": {"type": ["string", "null"]},
                },
            },
        )
        del cfg["format"]
        proc, report, result, _ = self.run_export(cfg, "def make_figure():\n    pass\n")
        self.assertEqual(proc.returncode, 1)
        self.assertFalse(report["all_pass"])
        self.assertEqual(result["case_id"], "synthetic-r3-invalid")
        self.assertEqual(result["status"], "failed")
        self.assertEqual(result["figure_file"], "Figure.pdf")
        self.assertIn("future_field", result)
        self.assertIsNone(result["future_field"])

    def test_required_fields_contract_is_expanded(self):
        cfg = requirement(
            case_id="synthetic-r3-required-fields",
            output_contract={
                "required_fields": ["case_id", "status", "figure_file", "preflight_file", "all_pass"]
            },
        )
        source = """import matplotlib.pyplot as plt
def make_figure():
    fig, ax = plt.subplots(figsize=(4, 3))
    ax.plot([1, 2], [1, 2])
    ax.set_xlabel('x')
    return fig
"""
        proc, report, result, _ = self.run_export(cfg, source)
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertTrue(report["all_pass"])
        self.assertEqual(result, {
            "case_id": "synthetic-r3-required-fields",
            "status": "complete",
            "figure_file": "Figure.pdf",
            "preflight_file": "preflight.json",
            "all_pass": True,
        })


if __name__ == "__main__":
    unittest.main()
