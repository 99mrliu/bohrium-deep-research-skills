"""Synthetic acceptance and adversarial tests; no private cases are used."""
from __future__ import annotations

import hashlib
import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
EXPORT = ROOT / "export_artwork.py"
HAZARD = ROOT / "examples" / "fig_hazards.py"


def requirement(**changes):
    cfg = {"journal": "SYNTHETIC", "file_name": "Figure.pdf", "format": "PDF",
           "width_mm": 89, "max_height_mm": 240, "dpi": 300,
           "color_mode": "RGB", "compression": None, "transparency_allowed": False,
           "fonts": "embed", "min_line_width_pt": 0.5, "max_file_size_mb": 20}
    cfg.update(changes)
    return cfg


class ExportTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)

    def tearDown(self):
        self.temp.cleanup()

    def run_export(self, cfg, script=HAZARD, name="run"):
        folder = self.root / name
        folder.mkdir(parents=True, exist_ok=True)
        req = folder / "requirements.json"
        req.write_text(json.dumps(cfg), encoding="utf-8")
        result = subprocess.run([sys.executable, "-X", "utf8", str(EXPORT), str(req), str(script), str(folder)],
                                capture_output=True, text=True, timeout=120,
                                env={**os.environ, "PYTHONDONTWRITEBYTECODE": "1"})
        report_path = folder / "preflight.json"
        report = json.loads(report_path.read_text()) if report_path.exists() else None
        return result, report, folder

    def test_tiff_rgb_lzw_real_600dpi(self):
        result, report, _ = self.run_export(requirement(format="TIFF", file_name="A.tif", width_mm=85,
                                                        dpi=600, compression="LZW", fonts=None,
                                                        min_line_width_pt=None))
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertTrue(report["all_pass"])
        self.assertEqual(report["checks"]["color_mode"]["measured"], "RGB")
        self.assertEqual(report["checks"]["compression"]["measured"], "LZW")
        self.assertGreaterEqual(report["measurement"]["pixels"][0], 2000)

    def test_tiff_cmyk_uncompressed(self):
        result, report, _ = self.run_export(requirement(format="TIFF", file_name="A.tiff", dpi=300,
                                                        color_mode="CMYK", fonts=None,
                                                        min_line_width_pt=None))
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(report["checks"]["color_mode"]["measured"], "CMYK")
        self.assertNotIn("compression", report["checks"])

    def test_tiff_grayscale(self):
        result, report, _ = self.run_export(requirement(format="TIFF", file_name="gray.tif", dpi=450,
                                                        color_mode="Grayscale", fonts=None,
                                                        min_line_width_pt=None))
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(report["checks"]["color_mode"]["measured"], "Grayscale")

    def test_pdf_embed_alpha_flatten_and_min_width(self):
        script = self.root / "simple.py"
        script.write_text("""import matplotlib.pyplot as plt\ndef make_figure():\n    f,a=plt.subplots(figsize=(6,4))\n    a.plot([1,2,3],[2,1,3],lw=.2,alpha=.4,label='series')\n    a.fill_between([1,2,3],[1,2,1],[2,3,2],alpha=.2)\n    a.set_xlabel('x'); a.set_ylabel('y'); a.legend()\n    return f\n""", encoding="utf-8")
        result, report, folder = self.run_export(requirement(), script=script)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertTrue(report["all_pass"])
        self.assertEqual(report["checks"]["fonts"]["measured"], "embedded TrueType")
        self.assertGreaterEqual(report["checks"]["min_line_width_pt"]["measured"], .5)
        self.assertEqual(report["checks"]["transparency"]["measured"], "none")
        self.assertTrue((folder / "Figure.pdf").read_bytes().startswith(b"%PDF-"))

    def test_pdf_outline_has_no_font_or_text(self):
        script = self.root / "outline.py"
        script.write_text("""import matplotlib.pyplot as plt\ndef make_figure():\n    f,a=plt.subplots(figsize=(4,3))\n    a.plot([1,2],[2,3],label='line'); a.set_xlabel('time'); a.legend()\n    return f\n""", encoding="utf-8")
        result, report, _ = self.run_export(requirement(fonts="outline"), script=script)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(report["measurement"]["fonts"]["font_count"], 0)
        self.assertFalse(report["measurement"]["fonts"]["has_text"])

    def test_outline_geometry_stays_on_canvas(self):
        sys.path.insert(0, str(ROOT))
        import artwork_core as core
        fig = core.load_figure(HAZARD)
        try:
            core.prepare_figure(fig, requirement(format="EPS", file_name="F.eps", fonts="outline", width_mm=85))
            fig.canvas.draw()
            for patch in fig.artists:
                extent = patch.get_window_extent(fig.canvas.get_renderer())
                self.assertGreaterEqual(extent.x0, fig.bbox.x0 - 1)
                self.assertGreaterEqual(extent.y0, fig.bbox.y0 - 1)
                self.assertLessEqual(extent.x1, fig.bbox.x1 + 1)
                self.assertLessEqual(extent.y1, fig.bbox.y1 + 1)
        finally:
            import matplotlib.pyplot as plt
            plt.close(fig)

    def test_eps_embed_and_outline(self):
        for mode in ("embed", "outline"):
            with self.subTest(mode=mode):
                result, report, _ = self.run_export(requirement(format="EPS", file_name="F.eps", fonts=mode), name="eps-" + mode)
                # The hazard fixture intentionally contains a 16x12 heatmap;
                # EPS must now report its real effective DPI instead of passing silently.
                self.assertEqual(result.returncode, 2, result.stderr)
                self.assertFalse(report["all_pass"])
                self.assertFalse(report["checks"]["dpi"]["pass"])
                self.assertLess(report["checks"]["dpi"]["measured"], 300)
                if mode == "embed":
                    self.assertTrue(report["measurement"]["text_operators"])
                else:
                    self.assertFalse(report["measurement"]["text_operators"])

    def test_low_resolution_bitmap_is_honestly_rejected(self):
        result, report, _ = self.run_export(requirement())
        self.assertEqual(result.returncode, 2)
        self.assertFalse(report["all_pass"])
        self.assertFalse(report["checks"]["dpi"]["pass"])
        self.assertLess(report["checks"]["dpi"]["measured"], 300)
        self.assertEqual(report["checks"]["transparency"]["measured"], "none")

    def test_low_resolution_bitmap_can_pass_when_native_pixels_suffice(self):
        script = self.root / "highres.py"
        script.write_text("""import numpy as np\nimport matplotlib.pyplot as plt\ndef make_figure():\n    f,a=plt.subplots(figsize=(3,3))\n    a.imshow(np.arange(1000000).reshape(1000,1000), interpolation='bilinear')\n    a.set_xlabel('x'); a.set_ylabel('y')\n    return f\n""", encoding="utf-8")
        result, report, _ = self.run_export(requirement(), script=script)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertGreaterEqual(report["checks"]["dpi"]["measured"], 299.5)

    def test_alpha_formula_is_white_composite_not_alpha_drop(self):
        sys.path.insert(0, str(ROOT))
        from artwork_core import rgba_on_white
        result = rgba_on_white((1.0, 0.0, 0.0, .25))
        self.assertEqual(result, (1.0, .75, .75, 1.0))

    def test_line_artist_alpha_is_composited_before_removal(self):
        sys.path.insert(0, str(ROOT))
        import artwork_core as core
        import matplotlib.pyplot as plt
        fig, ax = plt.subplots()
        line, = ax.plot([1, 2], [1, 2], color="red", alpha=.25)
        try:
            core.flatten_alpha(fig, preserve=False)
            self.assertEqual(tuple(line.get_color()), (1.0, .75, .75, 1.0))
            self.assertIsNone(line.get_alpha())
        finally:
            plt.close(fig)

    def test_determinism_and_idempotence(self):
        for fmt, suffix in (("TIFF", ".tif"), ("PDF", ".pdf"), ("EPS", ".eps")):
            with self.subTest(format=fmt):
                cfg = requirement(format=fmt, file_name="F" + suffix, dpi=300,
                                  fonts=None if fmt == "TIFF" else "outline",
                                  min_line_width_pt=None if fmt == "TIFF" else .5)
                _, report1, folder1 = self.run_export(cfg, name=fmt + "1")
                _, report2, folder2 = self.run_export(cfg, name=fmt + "2")
                one, two = folder1 / cfg["file_name"], folder2 / cfg["file_name"]
                self.assertEqual(one.read_bytes(), two.read_bytes())
                self.assertEqual(report1["measurement"]["file_sha256"], report2["measurement"]["file_sha256"])

    def test_file_size_limit_is_measured_not_assumed(self):
        result, report, _ = self.run_export(requirement(max_file_size_mb=0.00001))
        self.assertEqual(result.returncode, 2)
        self.assertFalse(report["checks"]["file_size_mb"]["pass"])

    def test_malformed_requirement_rejected(self):
        cfg = requirement()
        del cfg["format"]
        result, report, _ = self.run_export(cfg)
        self.assertEqual(result.returncode, 1)
        self.assertFalse(report["all_pass"])


if __name__ == "__main__":
    unittest.main()
