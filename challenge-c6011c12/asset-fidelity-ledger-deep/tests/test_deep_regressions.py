#!/usr/bin/env python3
"""Failure reproductions for the deep series-style audit.

These tests intentionally fail against the restored 72.50 baseline: its audit checks
orientation and agent-declared counts, but does not inspect SVG typography, palette,
legend order, or whether an ``svg`` is only an embedded raster image.
"""
from __future__ import annotations

import json
import hashlib
import struct
import subprocess
import sys
import tempfile
import unittest
import zlib
from pathlib import Path


SKILL = Path(__file__).resolve().parents[1]
GUARD = SKILL / "scripts" / "series_guard.py"


def png_bytes(width: int = 320, height: int = 180) -> bytes:
    def chunk(kind: bytes, payload: bytes) -> bytes:
        return (struct.pack(">I", len(payload)) + kind + payload
                + struct.pack(">I", zlib.crc32(kind + payload) & 0xFFFFFFFF))
    raw = b"".join(b"\x00" + b"\xf7\xfa\xfc" * width for _ in range(height))
    return (b"\x89PNG\r\n\x1a\n"
            + chunk(b"IHDR", struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0))
            + chunk(b"IDAT", zlib.compress(raw)) + chunk(b"IEND", b""))


SVG = """<svg xmlns="http://www.w3.org/2000/svg" width="320" height="180" viewBox="0 0 320 180">
<rect width="320" height="180" fill="#F7FAFC"/>
<text x="160" y="30" text-anchor="middle" font-family="DejaVu Sans" font-size="20" font-weight="700" fill="#17324D">{title}</text>
<rect x="35" y="70" width="70" height="50" rx="8" fill="#168C96" stroke="#17324D" stroke-width="2.5"/>
<rect x="125" y="70" width="70" height="50" rx="8" fill="#D9822B" stroke="#17324D" stroke-width="2.5"/>
<rect x="215" y="70" width="70" height="50" rx="8" fill="#67A05B" stroke="#17324D" stroke-width="2.5"/>
<text x="70" y="145" text-anchor="middle" font-family="DejaVu Sans" font-size="13" fill="#17324D">Reactor</text>
<text x="160" y="145" text-anchor="middle" font-family="DejaVu Sans" font-size="13" fill="#17324D">Sensor</text>
<text x="250" y="145" text-anchor="middle" font-family="DejaVu Sans" font-size="13" fill="#17324D">Cell</text>
{legend}
</svg>"""


def legend(order: list[str]) -> str:
    labels = "".join(
        f'<g data-legend-item="{key}"><rect x="{20 + i * 90}" y="160" width="10" height="10" fill="{color}"/>'
        f'<text x="{35 + i * 90}" y="169" font-family="DejaVu Sans" font-size="11" fill="#17324D">{key}</text></g>'
        for i, (key, color) in enumerate((x, {"Reactor": "#168C96", "Sensor": "#D9822B", "Cell": "#67A05B"}[x]) for x in order)
    )
    return f'<g data-legend="series-assets">{labels}</g>'


class DeepStyleRegression(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory(prefix="c6011c12-deep-test-")
        self.root = Path(self.tmp.name)
        self.inputs = self.root / "input"
        self.out = self.root / "output"
        (self.inputs / "assets").mkdir(parents=True)
        (self.inputs / "source").mkdir(parents=True)
        (self.out / "figures").mkdir(parents=True)
        for name, color in (("reactor", "#168C96"), ("sensor", "#D9822B"), ("cell", "#67A05B")):
            (self.inputs / "assets" / f"{name}.svg").write_text(
                f'<svg xmlns="http://www.w3.org/2000/svg" width="20" height="20"><rect width="20" height="20" fill="{color}"/></svg>',
                encoding="utf-8")
        for figure_id, title in (("overview", "Overview"), ("detail", "Detail")):
            (self.inputs / "source" / f"{figure_id}.svg").write_text(
                SVG.format(title=title, legend=legend(["Reactor", "Sensor", "Cell"])), encoding="utf-8")
            (self.out / "figures" / f"{figure_id}.svg").write_text(
                SVG.format(title=title, legend=legend(["Reactor", "Sensor", "Cell"])), encoding="utf-8")
            (self.out / "figures" / f"{figure_id}.png").write_bytes(png_bytes())
        self.ledger = {
            "case_id": "deep-style-regression",
            "svg_required": True,
            "require_object_editable_svg": True,
            "legend_order": ["Reactor", "Sensor", "Cell"],
            "style_contract": {
                "font_family": "DejaVu Sans",
                "palette": ["#F7FAFC", "#17324D", "#168C96", "#D9822B", "#67A05B"],
                "stroke_widths": [2.5],
            },
            "assets": [
                {"asset_id": name, "source": f"assets/{name}.svg", "role": f"synthetic {name}"}
                for name in ("reactor", "sensor", "cell")
            ],
            "figures": [
                {
                    "figure_id": figure_id,
                    "source_figure": f"source/{figure_id}.svg",
                    "output_png": f"figures/{figure_id}.png",
                    "output_svg": f"figures/{figure_id}.svg",
                    "orientation": {"expected": "landscape", "observed": "landscape"},
                    "node_count": {"expected": 3, "observed": 3},
                    "required_assets": {"reactor": 1, "sensor": 1, "cell": 1},
                    "observed_asset_counts": {"reactor": 1, "sensor": 1, "cell": 1},
                    "text_checks": [{"text": title, "preserved": True}],
                    "layout_preserved": True,
                    "visual_inspection": {"inspected": True, "passed": True, "notes": "synthetic regression fixture"},
                }
                for figure_id, title in (("overview", "Overview"), ("detail", "Detail"))
            ],
        }
        self.ledger_path = self.root / "ledger.json"
        self.case_path = self.root / "case.json"
        self.case_path.write_text(json.dumps({"case_id": "deep-style-regression", "output_contract": {}}), encoding="utf-8")

    def tearDown(self) -> None:
        self.tmp.cleanup()

    def audit(self) -> subprocess.CompletedProcess[str]:
        self.ledger_path.write_text(json.dumps(self.ledger, ensure_ascii=False, indent=2), encoding="utf-8")
        return subprocess.run(
            [sys.executable, str(GUARD), "audit", "--case", str(self.case_path),
             "--ledger", str(self.ledger_path), "--input-root", str(self.inputs),
             "--output-dir", str(self.out), "--report", str(self.out / "report.json")],
            text=True, capture_output=True, check=False)

    def mutate_detail(self, old: str, new: str) -> None:
        path = self.out / "figures" / "detail.svg"
        path.write_text(path.read_text(encoding="utf-8").replace(old, new), encoding="utf-8")

    def assert_rejected(self, result: subprocess.CompletedProcess[str], expected: str) -> None:
        self.assertNotEqual(result.returncode, 0, result.stdout + result.stderr)
        report = json.loads((self.out / "report.json").read_text(encoding="utf-8"))
        self.assertEqual(report["status"], "fail")
        self.assertTrue(any(expected in item["check"] for item in report["checks"] if not item["passed"]), report)

    def test_positive_control_passes(self) -> None:
        result = self.audit()
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)

    def test_cross_figure_font_drift_is_rejected(self) -> None:
        self.mutate_detail('font-family="DejaVu Sans" font-size="20"', 'font-family="Comic Sans MS" font-size="20"')
        self.assert_rejected(self.audit(), "style_font")

    def test_cross_figure_palette_drift_is_rejected(self) -> None:
        self.mutate_detail('fill="#168C96"', 'fill="#FF00FF"')
        self.assert_rejected(self.audit(), "style_palette")

    def test_embedded_raster_is_not_object_editable_svg(self) -> None:
        self.mutate_detail("</svg>", '<image href="figures/overview.png" width="320" height="180"/></svg>')
        self.assert_rejected(self.audit(), "svg_object_editable")

    def test_legend_order_drift_is_rejected(self) -> None:
        path = self.out / "figures" / "detail.svg"
        text = path.read_text(encoding="utf-8")
        start = text.index('<g data-legend="series-assets">')
        end = text.index("</svg>", start)
        path.write_text(text[:start] + legend(["Cell", "Sensor", "Reactor"]) + text[end:], encoding="utf-8")
        self.assert_rejected(self.audit(), "style_legend_order")


class DeepRendererRegression(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory(prefix="c6011c12-render-test-")
        self.root = Path(self.tmp.name)
        self.examples = SKILL / "examples"

    def tearDown(self) -> None:
        self.tmp.cleanup()

    def run_renderer(self, spec: Path, out: Path, approved: Path | None = None) -> subprocess.CompletedProcess[str]:
        command = [sys.executable, str(SKILL / "scripts" / "series_renderer.py"), "render",
                   "--style", str(self.examples / "style_config.json"), "--spec", str(spec),
                   "--assets", str(self.examples / "assets"), "--output-dir", str(out)]
        if approved:
            command += ["--approved-dir", str(approved)]
        return subprocess.run(command, text=True, capture_output=True, check=False)

    def test_incremental_addition_reuses_approved_panels_byte_identically(self) -> None:
        full_spec = json.loads((self.examples / "series_spec.json").read_text(encoding="utf-8"))
        prior_spec = dict(full_spec)
        prior_spec["panels"] = full_spec["panels"][:2]
        prior_path = self.root / "prior.json"
        prior_path.write_text(json.dumps(prior_spec), encoding="utf-8")
        approved = self.root / "approved"
        final = self.root / "final"
        first = self.run_renderer(prior_path, approved)
        self.assertEqual(first.returncode, 0, first.stdout + first.stderr)
        before = {p.name: hashlib.sha256(p.read_bytes()).hexdigest() for p in (approved / "figures").glob("*.svg")}
        second = self.run_renderer(self.examples / "series_spec.json", final, approved)
        self.assertEqual(second.returncode, 0, second.stdout + second.stderr)
        for name, digest in before.items():
            self.assertEqual(hashlib.sha256((final / "figures" / name).read_bytes()).hexdigest(), digest)
        report = json.loads((final / "incremental_report.json").read_text(encoding="utf-8"))
        self.assertEqual(report["unchanged_panels_reused_byte_identically"], ["overview", "detail"])
        self.assertEqual(report["panels_compiled_from_current_spec"], ["replication_added"])
        for path in (final / "figures").glob("*.svg"):
            text = path.read_text(encoding="utf-8")
            self.assertNotIn("<image", text)
            self.assertIn('data-style-sha256="c57fbddd76a9221d37cd6d65f38d2df917845f118ffaccbe0ee2c016c4b74039"', text)
            self.assertIn('href="#asset-reactor"', text)

    def test_svg_and_png_rendering_are_deterministic(self) -> None:
        first, second = self.root / "first", self.root / "second"
        for out in (first, second):
            result = self.run_renderer(self.examples / "series_spec.json", out)
            self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
            rendered = subprocess.run(
                [sys.executable, str(SKILL / "scripts" / "render_png.py"),
                 *map(str, sorted((out / "figures").glob("*.svg"))),
                 "--output-dir", str(out / "figures"), "--backend", "python"],
                text=True, capture_output=True, check=False)
            self.assertEqual(rendered.returncode, 0, rendered.stdout + rendered.stderr)
        for relative in ("style_tokens.json", "style.css", "asset_registry.json", "series_manifest.json",
                         "component_library.svg", "figures/overview.svg", "figures/detail.svg",
                         "figures/replication_added.svg", "figures/overview.png", "figures/detail.png",
                         "figures/replication_added.png"):
            self.assertEqual((first / relative).read_bytes(), (second / relative).read_bytes(), relative)


if __name__ == "__main__":
    unittest.main(verbosity=2)
