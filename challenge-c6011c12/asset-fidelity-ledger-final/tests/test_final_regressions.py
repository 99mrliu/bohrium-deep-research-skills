#!/usr/bin/env python3
"""Final-round failure reproductions for typography and reuse safety.

These tests fail against the 77.75 deep-r2 baseline: it accepts missing glyphs,
accepts overlapping same-row node labels, and reuses approved SVG bytes after the
canonical asset registry has changed.
"""
from __future__ import annotations

import hashlib
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path


SKILL = Path(__file__).resolve().parents[1]
RENDERER = SKILL / "scripts" / "series_renderer.py"
PNG_RENDERER = SKILL / "scripts" / "render_png.py"


class FinalTypographyRegression(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory(prefix="c6011c12-final-type-")
        self.root = Path(self.tmp.name)

    def tearDown(self) -> None:
        self.tmp.cleanup()

    def render_text(self, value: str) -> subprocess.CompletedProcess[str]:
        source = self.root / "glyph.svg"
        source.write_text(
            '<svg xmlns="http://www.w3.org/2000/svg" width="360" height="100" viewBox="0 0 360 100">'
            '<rect width="360" height="100" fill="#FFFFFF"/>'
            f'<text x="20" y="55" font-family="sans-serif" font-size="24">{value}</text></svg>',
            encoding="utf-8")
        style = self.root / "style.json"
        style.write_text(json.dumps({"typography": {"family": "sans-serif"}}), encoding="utf-8")
        report = self.root / "render_report.json"
        return subprocess.run(
            [sys.executable, str(PNG_RENDERER), str(source), "--output-dir", str(self.root),
             "--backend", "python", "--style", str(style), "--require-font-match", "--report", str(report)],
            text=True, capture_output=True, check=False)

    def test_missing_glyph_is_rejected_instead_of_rendered_as_tofu(self) -> None:
        result = self.render_text("A\ue000B")
        self.assertNotEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertIn("missing glyphs", result.stderr.lower())
        self.assertFalse((self.root / "glyph.png").exists(), "font preflight must fail before writing a misleading PNG")

    def test_supported_text_records_resolved_font_file_sha256(self) -> None:
        result = self.render_text("Supported ASCII 123")
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        report = json.loads((self.root / "render_report.json").read_text(encoding="utf-8"))
        contract = report["font_contract"]
        self.assertEqual(contract.get("missing_glyphs"), [])
        font_file = Path(contract["font_file"])
        self.assertTrue(font_file.is_file())
        self.assertEqual(contract.get("font_sha256"), hashlib.sha256(font_file.read_bytes()).hexdigest())


class FinalLayoutRegression(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory(prefix="c6011c12-final-layout-")
        self.root = Path(self.tmp.name)
        self.style = json.loads((SKILL / "examples" / "style_config.json").read_text(encoding="utf-8"))

    def tearDown(self) -> None:
        self.tmp.cleanup()

    def render(self) -> subprocess.CompletedProcess[str]:
        style_path = self.root / "style.json"
        style_path.write_text(json.dumps(self.style), encoding="utf-8")
        return subprocess.run(
            [sys.executable, str(RENDERER), "render", "--style", str(style_path),
             "--spec", str(SKILL / "examples" / "series_spec.json"),
             "--assets", str(SKILL / "examples" / "assets"), "--output-dir", str(self.root / "out")],
            text=True, capture_output=True, check=False)

    def test_adjacent_node_label_collision_is_rejected(self) -> None:
        self.style["layout"].update({"node_width": 150, "node_height": 170, "node_x": [280, 440, 600]})
        self.style["legend"]["labels"] = {"reactor": "WWWWWW", "sensor": "WWWWWW", "cell": "WWWWWW"}
        result = self.render()
        self.assertNotEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertIn("node labels", result.stderr.lower())
        self.assertIn("overlap", result.stderr.lower())


class FinalIncrementalRegression(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory(prefix="c6011c12-final-incremental-")
        self.root = Path(self.tmp.name)
        self.assets = self.root / "assets"
        self.assets.mkdir()
        for source in (SKILL / "examples" / "assets").glob("*.svg"):
            (self.assets / source.name).write_bytes(source.read_bytes())

    def tearDown(self) -> None:
        self.tmp.cleanup()

    def render(self, out: Path, approved: Path | None = None) -> subprocess.CompletedProcess[str]:
        command = [sys.executable, str(RENDERER), "render", "--style", str(SKILL / "examples" / "style_config.json"),
                   "--spec", str(SKILL / "examples" / "series_spec.json"), "--assets", str(self.assets),
                   "--output-dir", str(out)]
        if approved is not None:
            command += ["--approved-dir", str(approved)]
        return subprocess.run(command, text=True, capture_output=True, check=False)

    def test_changed_asset_registry_invalidates_approved_panel_reuse(self) -> None:
        approved = self.root / "approved"
        first = self.render(approved)
        self.assertEqual(first.returncode, 0, first.stdout + first.stderr)
        reactor = self.assets / "reactor.svg"
        reactor.write_text(reactor.read_text(encoding="utf-8").replace("#168C96", "#125566"), encoding="utf-8")
        final = self.root / "final"
        second = self.render(final, approved)
        self.assertEqual(second.returncode, 0, second.stdout + second.stderr)
        report = json.loads((final / "incremental_report.json").read_text(encoding="utf-8"))
        self.assertEqual(report["unchanged_panels_reused_byte_identically"], [])
        self.assertEqual(report["panels_compiled_from_current_spec"], ["overview", "detail", "replication_added"])
        self.assertIn("#125566", (final / "figures" / "overview.svg").read_text(encoding="utf-8"))

    def test_output_nested_in_approved_directory_is_rejected(self) -> None:
        approved = self.root / "approved"
        first = self.render(approved)
        self.assertEqual(first.returncode, 0, first.stdout + first.stderr)
        result = self.render(approved / "nested", approved)
        self.assertNotEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertIn("approved", result.stderr.lower())


if __name__ == "__main__":
    unittest.main(verbosity=2)
