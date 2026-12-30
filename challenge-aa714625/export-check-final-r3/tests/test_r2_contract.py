"""R2 regressions for the runtime delivery contract missing in round one."""
from __future__ import annotations

import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
EXPORT = ROOT / "export_artwork.py"


def requirement(**changes):
    cfg = {
        "journal": "SYNTHETIC", "file_name": "Figure.pdf", "format": "PDF",
        "width_mm": 89, "max_height_mm": 240, "dpi": 300,
        "color_mode": "RGB", "compression": None, "transparency_allowed": False,
        "fonts": "embed", "min_line_width_pt": 0.5, "max_file_size_mb": 20,
    }
    cfg.update(changes)
    return cfg


class R2ContractTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)

    def tearDown(self):
        self.temp.cleanup()

    def run_export(self, cfg, source):
        folder = self.root / "out"
        folder.mkdir()
        script = folder / "make_figure.py"
        script.write_text(source, encoding="utf-8")
        req = folder / "requirements.json"
        req.write_text(json.dumps(cfg), encoding="utf-8")
        result = subprocess.run(
            [sys.executable, "-X", "utf8", str(EXPORT), str(req), str(script), str(folder)],
            capture_output=True, text=True, timeout=120,
            env={**os.environ, "PYTHONDONTWRITEBYTECODE": "1"},
        )
        report = json.loads((folder / "preflight.json").read_text(encoding="utf-8"))
        return result, report, folder

    def test_result_json_preserves_case_and_dynamic_contract(self):
        cfg = requirement(
            case_id="synthetic-r2-case",
            output_contract={
                "required": ["case_id", "figure_file", "preflight_file", "status"],
                "properties": {
                    "figure_file": {"type": "string"},
                    "preflight_file": {"type": "string"},
                    "status": {"type": "string", "enum": ["complete", "partial", "failed"]},
                },
            },
        )
        source = """import matplotlib.pyplot as plt
def make_figure():
    fig, ax = plt.subplots(figsize=(4, 3))
    ax.plot([1, 2, 3], [2, 1, 3], lw=0.2, alpha=0.4)
    ax.set_xlabel('time')
    return fig
"""
        result, report, folder = self.run_export(cfg, source)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertTrue(report["all_pass"])
        result_path = folder / "result.json"
        self.assertTrue(result_path.is_file(), "successful export omitted result.json")
        payload = json.loads(result_path.read_text(encoding="utf-8"))
        self.assertEqual(payload["case_id"], "synthetic-r2-case")
        self.assertEqual(payload["figure_file"], "Figure.pdf")
        self.assertEqual(payload["preflight_file"], "preflight.json")
        self.assertEqual(payload["status"], "complete")

    def test_unknown_contract_field_is_null_and_forces_partial(self):
        sys.path.insert(0, str(ROOT))
        from result_contract import build_result

        cfg = requirement(case_id="unknown-field-case", output_contract={
            "required": ["case_id", "future_metric", "status"],
        })
        report = {"all_pass": True, "checks": {"format": {"pass": True}}}
        payload = build_result(self.root / "requirements.json", cfg, report,
                               output_dir=self.root)
        self.assertEqual(payload["case_id"], "unknown-field-case")
        self.assertIsNone(payload["future_metric"])
        self.assertEqual(payload["status"], "partial")

    def test_eps_embedded_bitmap_reports_effective_dpi(self):
        cfg = requirement(format="EPS", file_name="Figure.eps", fonts="embed")
        source = """import numpy as np
import matplotlib.pyplot as plt
def make_figure():
    fig, ax = plt.subplots(figsize=(3, 3))
    ax.imshow(np.arange(810000).reshape(900, 900), interpolation='none')
    ax.set_xlabel('x')
    return fig
"""
        result, report, _ = self.run_export(cfg, source)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertTrue(report["all_pass"], report)
        self.assertIn("dpi", report["checks"], "EPS bitmap omitted required effective-dpi check")
        self.assertGreaterEqual(report["checks"]["dpi"]["measured"], 299.5)

    def test_uint8_rgba_image_is_composited_not_clipped_to_white(self):
        sys.path.insert(0, str(ROOT))
        import numpy as np
        import matplotlib.pyplot as plt
        from artwork_core import flatten_alpha

        fig, ax = plt.subplots()
        try:
            image = ax.imshow(np.array([[[255, 0, 0, 64]]], dtype=np.uint8))
            flatten_alpha(fig, preserve=False)
            actual = np.asarray(image.get_array())
            np.testing.assert_allclose(actual[0, 0], [1.0, 1.0 - 64.0 / 255.0,
                                                     1.0 - 64.0 / 255.0], atol=1e-6)
            self.assertIsNone(image.get_alpha())
        finally:
            plt.close(fig)

    def test_colormap_alpha_is_composited_even_without_artist_alpha(self):
        sys.path.insert(0, str(ROOT))
        import numpy as np
        import matplotlib.pyplot as plt
        from matplotlib.colors import ListedColormap
        from artwork_core import flatten_alpha

        fig, ax = plt.subplots()
        try:
            image = ax.imshow(np.array([[0.0, 1.0]]),
                              cmap=ListedColormap([(1.0, 0.0, 0.0, 0.25)]))
            flatten_alpha(fig, preserve=False)
            actual = np.asarray(image.get_array())
            np.testing.assert_allclose(actual[0, 0], [1.0, 0.75, 0.75], atol=1e-6)
            self.assertEqual(actual.shape[-1], 3)
        finally:
            plt.close(fig)


if __name__ == "__main__":
    unittest.main()
