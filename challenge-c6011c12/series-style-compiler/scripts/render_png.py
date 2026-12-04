#!/usr/bin/env python3
"""Render real PNG previews with an available local backend; never emit placeholders."""
from __future__ import annotations

import argparse
import importlib.util
import json
import math
import os
import re
import shutil
import struct
import subprocess
import sys
import tempfile
import xml.etree.ElementTree as ET
from pathlib import Path


def inspect_png(path: Path) -> dict[str, int]:
    data = path.read_bytes()
    if len(data) < 33 or data[:8] != b"\x89PNG\r\n\x1a\n" or data[12:16] != b"IHDR":
        raise ValueError(f"backend did not create a valid PNG: {path}")
    width, height = struct.unpack(">II", data[16:24])
    if width < 1 or height < 1:
        raise ValueError(f"PNG has invalid dimensions: {path}")
    return {"width": width, "height": height, "bytes": len(data)}


def chrome_executable() -> str | None:
    candidates = [
        os.environ.get("CHROME_BIN"), shutil.which("google-chrome"),
        shutil.which("chromium"), shutil.which("chrome"),
        "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome",
        "/Applications/Chromium.app/Contents/MacOS/Chromium",
    ]
    return next((path for path in candidates if path and Path(path).is_file()), None)


def backend_available(name: str) -> bool:
    if name == "cairosvg":
        return importlib.util.find_spec("cairosvg") is not None
    if name == "chrome":
        return chrome_executable() is not None
    return shutil.which(name) is not None


def choose_backend(requested: str) -> str | None:
    if requested != "auto":
        return requested if backend_available(requested) else None
    # Prefer vector-native CLI renderers. Chrome precedes optional CairoSVG because
    # a Python CairoSVG module can exist even when its native cairo library cannot.
    for name in ("rsvg-convert", "inkscape", "chrome", "sips", "cairosvg"):
        if backend_available(name):
            return name
    return None


def svg_size(svg: Path) -> tuple[int, int]:
    root = ET.parse(svg).getroot()
    dimensions = []
    for attr in ("width", "height"):
        match = re.fullmatch(r"([0-9]+(?:\.[0-9]+)?)(?:px)?", root.get(attr, ""))
        dimensions.append(float(match.group(1)) if match else None)
    if not all(dimensions):
        view_box = root.get("viewBox", "").replace(",", " ").split()
        if len(view_box) != 4:
            raise ValueError(f"{svg}: numeric width/height or viewBox is required by this backend")
        dimensions = [float(view_box[2]), float(view_box[3])]
    if min(dimensions) <= 0:
        raise ValueError(f"{svg}: invalid canvas dimensions")
    return math.ceil(dimensions[0]), math.ceil(dimensions[1])


def render_one(svg: Path, png: Path, backend: str, scale: float) -> None:
    png.parent.mkdir(parents=True, exist_ok=True)
    if backend == "cairosvg":
        import cairosvg  # Optional local dependency; never installed by this script.
        cairosvg.svg2png(url=str(svg), write_to=str(png), scale=scale)
    elif backend == "rsvg-convert":
        subprocess.run(
            ["rsvg-convert", "--zoom", str(scale), "--output", str(png), str(svg)],
            check=True, capture_output=True, text=True,
        )
    elif backend == "inkscape":
        subprocess.run(
            [str(shutil.which("inkscape")), str(svg), "--export-type=png",
             f"--export-filename={png}", f"--export-scale={scale}"],
            check=True, capture_output=True, text=True,
        )
    elif backend == "sips":
        width, height = svg_size(svg)
        subprocess.run(
            [str(shutil.which("sips")), "-s", "format", "png", "-z",
             str(round(height * scale)), str(round(width * scale)), str(svg), "--out", str(png)],
            check=True, capture_output=True, text=True,
        )
    elif backend == "chrome":
        width, height = svg_size(svg)
        executable = chrome_executable()
        if executable is None:
            raise ValueError("Chrome executable not found")
        # The profile is isolated and removed; no global browser profile is touched.
        with tempfile.TemporaryDirectory(prefix=".ssc-chrome-", dir=png.parent) as profile:
            command = [
                executable, "--headless", "--disable-gpu", "--hide-scrollbars",
                "--disable-background-networking", "--no-first-run", "--disable-extensions",
                f"--force-device-scale-factor={scale}", f"--window-size={width},{height}",
                f"--user-data-dir={profile}", f"--screenshot={png}", svg.as_uri(),
            ]
            if hasattr(os, "geteuid") and os.geteuid() == 0:
                command.insert(1, "--no-sandbox")
            subprocess.run(command, check=True, capture_output=True, text=True, timeout=90)
    else:
        raise ValueError(f"unsupported backend {backend}")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("svg", nargs="+", help="compiled SVG files")
    parser.add_argument("--output-dir", required=True, help="directory for same-stem PNG files")
    parser.add_argument("--backend", choices=["auto", "cairosvg", "rsvg-convert", "inkscape", "chrome", "sips", "none"], default="auto")
    parser.add_argument("--scale", type=float, default=2.0)
    parser.add_argument("--allow-missing", action="store_true", help="write a partial report and return zero if rendering is unavailable/fails")
    args = parser.parse_args(argv)
    output_dir = Path(args.output_dir).resolve()
    output_dir.mkdir(parents=True, exist_ok=True)
    report_path = output_dir / "render_report.json"
    if args.scale <= 0:
        print("ERROR: --scale must be positive", file=sys.stderr)
        return 2
    backend = None if args.backend == "none" else choose_backend(args.backend)
    records, errors = [], []
    if backend is None:
        errors.append("no requested/local SVG-to-PNG backend available; no PNG placeholders were written")
    else:
        for name in args.svg:
            svg = Path(name).resolve()
            png = output_dir / (svg.stem + ".png")
            try:
                render_one(svg, png, backend, args.scale)
                records.append({"svg": str(svg), "png": str(png), **inspect_png(png), "status": "rendered"})
            except Exception as exc:  # Convert backend-specific failures into an honest report.
                if png.exists():
                    png.unlink()
                errors.append(f"{svg}: {exc}")
    status = "complete" if not errors and len(records) == len(args.svg) else "partial"
    report = {"schema_version": "png-render-report/v1", "backend": backend,
              "requested_backend": args.backend, "scale": args.scale,
              "status": status, "previews": records, "errors": errors,
              "placeholder_png_written": False}
    report_path.write_text(json.dumps(report, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    print(json.dumps({"status": status, "backend": backend, "rendered": len(records), "errors": errors}, ensure_ascii=False))
    if status != "complete" and not args.allow_missing:
        return 3
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
