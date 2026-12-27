#!/usr/bin/env python3
"""Round-two regressions: layout safety and truthful fallback rendering.

The first three tests intentionally fail against the 75.75 deep baseline: its
renderer accepts clipped/overlapping layout, silently drops SVG paths in the
standard-library backend, and ignores rounded-rectangle corners. These are real
rendering failures, not merely missing metadata.
"""
from __future__ import annotations

import copy
import json
import os
import struct
import subprocess
import sys
import tempfile
import unittest
import zlib
from pathlib import Path


SKILL = Path(os.environ.get("C6011C12_SKILL_DIR", Path(__file__).resolve().parents[1])).resolve()
RENDERER = SKILL / "scripts" / "series_renderer.py"
PNG_RENDERER = SKILL / "scripts" / "render_png.py"


def decode_rgb_png(path: Path) -> tuple[int, int, bytes]:
    data = path.read_bytes()
    if data[:8] != b"\x89PNG\r\n\x1a\n":
        raise AssertionError("not a PNG")
    offset, payload, width, height = 8, b"", 0, 0
    while offset < len(data):
        length = struct.unpack(">I", data[offset:offset + 4])[0]
        kind, body = data[offset + 4:offset + 8], data[offset + 8:offset + 8 + length]
        if kind == b"IHDR":
            width, height = struct.unpack(">II", body[:8])
        elif kind == b"IDAT":
            payload += body
        offset += length + 12
    raw = zlib.decompress(payload)
    rows = b"".join(raw[y * (width * 3 + 1) + 1:(y + 1) * (width * 3 + 1)] for y in range(height))
    return width, height, rows


def solid_png(width: int = 320, height: int = 180) -> bytes:
    def chunk(kind: bytes, body: bytes) -> bytes:
        return struct.pack(">I", len(body)) + kind + body + struct.pack(">I", zlib.crc32(kind + body) & 0xFFFFFFFF)
    rows = b"".join(b"\x00" + b"\xf7\xfa\xfc" * width for _ in range(height))
    return (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0))
            + chunk(b"IDAT", zlib.compress(rows)) + chunk(b"IEND", b""))


class LayoutSafetyRegression(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory(prefix="c6011c12-r2-layout-")
        self.root = Path(self.tmp.name)
        self.style = json.loads((SKILL / "examples" / "style_config.json").read_text(encoding="utf-8"))

    def tearDown(self) -> None:
        self.tmp.cleanup()

    def render(self, style: dict) -> subprocess.CompletedProcess[str]:
        style_path = self.root / "style.json"
        style_path.write_text(json.dumps(style), encoding="utf-8")
        return subprocess.run(
            [sys.executable, str(RENDERER), "render", "--style", str(style_path),
             "--spec", str(SKILL / "examples" / "series_spec.json"),
             "--assets", str(SKILL / "examples" / "assets"),
             "--output-dir", str(self.root / "out")],
            text=True, capture_output=True, check=False)

    def test_positive_layout_passes(self) -> None:
        result = self.render(self.style)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)

    def test_legend_node_overlap_is_rejected(self) -> None:
        self.style["legend"]["y"] = 480
        result = self.render(self.style)
        self.assertNotEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertIn("overlap", result.stderr.lower())

    def test_clipped_title_is_rejected(self) -> None:
        self.style["layout"]["title_y"] = 10
        result = self.render(self.style)
        self.assertNotEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertIn("clipp", result.stderr.lower())


class CrossFigureRoleRegression(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory(prefix="c6011c12-r2-role-")
        self.root = Path(self.tmp.name)
        self.inputs = self.root / "input"
        self.out = self.root / "output"
        (self.inputs / "assets").mkdir(parents=True)
        (self.inputs / "source").mkdir(parents=True)
        (self.out / "figures").mkdir(parents=True)
        svg = '''<svg xmlns="http://www.w3.org/2000/svg" width="320" height="180" viewBox="0 0 320 180">
<defs><symbol id="asset-reactor" viewBox="0 0 20 20"><rect width="20" height="20" rx="{radius}" fill="#168C96"/></symbol></defs>
<rect width="320" height="180" fill="#F7FAFC"/>
<text data-role="title" font-family="DejaVu Sans" font-size="20" font-weight="700" fill="#17324D">{title}</text>
<use href="#asset-reactor" data-asset="reactor" x="20" y="40" width="40" height="40"/>
<g data-legend="series-assets"><g data-legend-item="reactor"><text font-family="DejaVu Sans" font-size="11" fill="#17324D">Reactor</text></g></g>
</svg>'''
        for figure_id in ("overview", "detail"):
            text = svg.format(radius=3, title=figure_id)
            (self.inputs / "source" / f"{figure_id}.svg").write_text(text, encoding="utf-8")
            (self.out / "figures" / f"{figure_id}.svg").write_text(text, encoding="utf-8")
            (self.out / "figures" / f"{figure_id}.png").write_bytes(solid_png())
        (self.inputs / "assets" / "reactor.svg").write_text(
            '<svg xmlns="http://www.w3.org/2000/svg" width="20" height="20"><rect width="20" height="20" rx="3" fill="#168C96"/></svg>', encoding="utf-8")
        self.ledger = {
            "case_id": "r2-role-regression", "svg_required": True, "legend_order": ["reactor"],
            "style_contract": {"font_family": "DejaVu Sans", "font_sizes": [11, 20],
                               "palette": ["#F7FAFC", "#17324D", "#168C96"]},
            "assets": [{"asset_id": "reactor", "source": "assets/reactor.svg"}],
            "figures": [{"figure_id": figure_id, "source_figure": f"source/{figure_id}.svg",
                         "output_svg": f"figures/{figure_id}.svg", "output_png": f"figures/{figure_id}.png",
                         "orientation": {"expected": "landscape", "observed": "landscape"},
                         "node_count": {"expected": 1, "observed": 1}, "required_assets": {"reactor": 1},
                         "observed_asset_counts": {"reactor": 1}, "text_checks": [{"text": figure_id, "preserved": True}],
                         "layout_preserved": True, "visual_inspection": {"inspected": True, "passed": True, "notes": "fixture"}}
                        for figure_id in ("overview", "detail")],
        }
        self.case = self.root / "case.json"
        self.case.write_text(json.dumps({"case_id": "r2-role-regression", "output_contract": {}}), encoding="utf-8")
        self.ledger_path = self.root / "ledger.json"

    def tearDown(self) -> None:
        self.tmp.cleanup()

    def audit(self) -> subprocess.CompletedProcess[str]:
        self.ledger_path.write_text(json.dumps(self.ledger), encoding="utf-8")
        return subprocess.run(
            [sys.executable, str(SKILL / "scripts" / "series_guard.py"), "audit", "--case", str(self.case),
             "--ledger", str(self.ledger_path), "--input-root", str(self.inputs), "--output-dir", str(self.out),
             "--report", str(self.out / "report.json")], text=True, capture_output=True, check=False)

    def test_title_role_size_swap_is_rejected(self) -> None:
        path = self.out / "figures" / "detail.svg"
        path.write_text(path.read_text(encoding="utf-8").replace('data-role="title" font-family="DejaVu Sans" font-size="20"',
                        'data-role="title" font-family="DejaVu Sans" font-size="11"'), encoding="utf-8")
        result = self.audit()
        self.assertNotEqual(result.returncode, 0, result.stdout + result.stderr)
        report = json.loads((self.out / "report.json").read_text(encoding="utf-8"))
        self.assertTrue(any("typography_roles" in item["check"] and not item["passed"] for item in report["checks"]), report)

    def test_symbol_geometry_drift_is_rejected(self) -> None:
        path = self.out / "figures" / "detail.svg"
        path.write_text(path.read_text(encoding="utf-8").replace('rx="3"', 'rx="9"'), encoding="utf-8")
        result = self.audit()
        self.assertNotEqual(result.returncode, 0, result.stdout + result.stderr)
        report = json.loads((self.out / "report.json").read_text(encoding="utf-8"))
        self.assertTrue(any("asset_symbols" in item["check"] and not item["passed"] for item in report["checks"]), report)


class FallbackRenderingRegression(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory(prefix="c6011c12-r2-raster-")
        self.root = Path(self.tmp.name)

    def tearDown(self) -> None:
        self.tmp.cleanup()

    def render(self, body: str, width: int = 100, height: int = 100) -> tuple[int, int, bytes]:
        source = self.root / "fixture.svg"
        target = self.root / "fixture.png"
        source.write_text(
            f'<svg xmlns="http://www.w3.org/2000/svg" width="{width}" height="{height}" '
            f'viewBox="0 0 {width} {height}"><rect width="{width}" height="{height}" fill="#FFFFFF"/>{body}</svg>',
            encoding="utf-8")
        result = subprocess.run(
            [sys.executable, str(PNG_RENDERER), str(source), "--output-dir", str(self.root),
             "--backend", "python"], text=True, capture_output=True, check=False)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        return decode_rgb_png(target)

    def test_path_asset_is_actually_rasterized(self) -> None:
        _, _, pixels = self.render(
            '<path d="M 5 50 C 5 5 95 5 95 50" fill="none" stroke="#000000" stroke-width="6"/>')
        self.assertGreater(sum(1 for i in range(0, len(pixels), 3) if pixels[i:i + 3] == b"\x00\x00\x00"), 100)

    def test_rounded_rectangle_corner_stays_background(self) -> None:
        _, _, pixels = self.render(
            '<rect x="10" y="10" width="80" height="80" rx="25" fill="#168C96"/>')
        self.assertEqual(pixels[(12 * 100 + 12) * 3:(12 * 100 + 12) * 3 + 3], b"\xff\xff\xff")
        self.assertEqual(pixels[(50 * 100 + 50) * 3:(50 * 100 + 50) * 3 + 3], b"\x16\x8c\x96")

    def test_arc_is_rejected_instead_of_silently_dropped(self) -> None:
        source = self.root / "arc.svg"
        source.write_text('<svg xmlns="http://www.w3.org/2000/svg" width="100" height="100">'
                          '<path d="M 10 50 A 40 40 0 0 1 90 50" fill="none" stroke="#000000"/></svg>', encoding="utf-8")
        result = subprocess.run([sys.executable, str(PNG_RENDERER), str(source), "--output-dir", str(self.root),
                                 "--backend", "python"], text=True, capture_output=True, check=False)
        self.assertNotEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertIn("unsupported SVG path command", result.stderr)

    def test_missing_concrete_font_is_rejected(self) -> None:
        source = self.root / "font.svg"
        source.write_text('<svg xmlns="http://www.w3.org/2000/svg" width="100" height="100">'
                          '<text x="10" y="50" font-family="DefinitelyMissingC6011Font" font-size="20">X</text></svg>', encoding="utf-8")
        style = self.root / "style.json"
        style.write_text(json.dumps({"typography": {"family": "DefinitelyMissingC6011Font"}}), encoding="utf-8")
        result = subprocess.run([sys.executable, str(PNG_RENDERER), str(source), "--output-dir", str(self.root),
                                 "--backend", "python", "--style", str(style), "--require-font-match"],
                                text=True, capture_output=True, check=False)
        self.assertNotEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertIn("not available", result.stderr)


if __name__ == "__main__":
    unittest.main(verbosity=2)
