#!/usr/bin/env python3
"""Export SVGs through an actually available backend and verify PNG signatures."""
from __future__ import annotations

import argparse
import importlib.util
import json
import shutil
import struct
import subprocess
import sys
import xml.etree.ElementTree as ET
from pathlib import Path


def png_size(path: Path) -> list[int] | None:
    try:
        header = path.read_bytes()[:24]
    except OSError:
        return None
    if len(header) == 24 and header[:8] == b"\x89PNG\r\n\x1a\n" and header[12:16] == b"IHDR":
        return list(struct.unpack(">II", header[16:24]))
    return None


def svg_aspect(path: Path) -> float | None:
    try:
        root = ET.parse(path).getroot()
        parts = root.attrib.get("viewBox", "").replace(",", " ").split()
        if len(parts) == 4:
            return float(parts[2]) / float(parts[3])
        return float(root.attrib["width"].rstrip("px")) / float(root.attrib["height"].rstrip("px"))
    except (OSError, KeyError, ValueError, ZeroDivisionError, ET.ParseError):
        return None


def export(svg: Path, png: Path, width: int) -> tuple[str, str | None]:
    png.parent.mkdir(parents=True, exist_ok=True)
    if importlib.util.find_spec("cairosvg"):
        try:
            import cairosvg
            cairosvg.svg2png(url=str(svg), write_to=str(png), output_width=width)
            return "cairosvg", None
        except Exception as exc:  # backend errors are reported, then other backends are tried
            cairo_error = f"cairosvg: {exc}"
        else:
            cairo_error = None
    else:
        cairo_error = None
    rsvg = shutil.which("rsvg-convert")
    if rsvg:
        process = subprocess.run([rsvg, "-w", str(width), "-o", str(png), str(svg)],
                                 text=True, capture_output=True, check=False)
        if process.returncode == 0:
            return "rsvg-convert", None
    else:
        process = None
    inkscape = shutil.which("inkscape")
    if inkscape:
        ink = subprocess.run([inkscape, str(svg), "--export-type=png", f"--export-filename={png}",
                              f"--export-width={width}"], text=True, capture_output=True, check=False)
        if ink.returncode == 0:
            return "inkscape", None
    magick = shutil.which("magick") or shutil.which("convert")
    if magick:
        converted = subprocess.run([magick, "-background", "white", "-density", "144", str(svg),
                                    "-resize", f"{width}x", str(png)], text=True, capture_output=True, check=False)
        if converted.returncode == 0:
            return "imagemagick", None
    if importlib.util.find_spec("fitz"):
        try:
            import fitz
            with fitz.open(svg) as document:
                page = document[0]
                factor = width / page.rect.width
                pixmap = page.get_pixmap(matrix=fitz.Matrix(factor, factor), alpha=False)
                pixmap.save(png)
            return "pymupdf", None
        except Exception as exc:
            fitz_error = f"pymupdf: {exc}"
    else:
        fitz_error = None
    # qlmanage thumbnails can have the wrong aspect ratio and clipped artwork; do not use them.
    detail = cairo_error or fitz_error or "no working cairosvg, rsvg-convert, inkscape, ImageMagick or PyMuPDF backend"
    if process is not None and process.stderr:
        detail += f"; rsvg-convert: {process.stderr.strip()}"
    return "unavailable", detail


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input-dir", type=Path, required=True)
    parser.add_argument("--report", type=Path, required=True)
    parser.add_argument("--width", type=int, default=1600)
    args = parser.parse_args()
    svgs = sorted(args.input_dir.glob("figures/*.svg")) + sorted(args.input_dir.glob("style_board.svg"))
    records = []
    for svg in svgs:
        png = svg.with_suffix(".png")
        png.unlink(missing_ok=True)
        backend, error = export(svg, png, args.width)
        size = png_size(png)
        expected_aspect = svg_aspect(svg)
        actual_aspect = size[0] / size[1] if size else None
        aspect_ok = (expected_aspect is not None and actual_aspect is not None
                     and abs(actual_aspect - expected_aspect) / expected_aspect < 0.002)
        passed = bool(size) and aspect_ok
        aspect_error = None if aspect_ok else f"aspect mismatch: SVG={expected_aspect}, PNG={actual_aspect}"
        records.append({"svg": str(svg), "png": str(png), "backend": backend,
                        "status": "pass" if passed else "fail", "png_size": size,
                        "expected_aspect": expected_aspect, "actual_aspect": actual_aspect,
                        "error": None if passed else (error or aspect_error or "invalid PNG")})
    report = {"status": "pass" if records and all(record["status"] == "pass" for record in records) else "fail",
              "exports": records}
    args.report.parent.mkdir(parents=True, exist_ok=True)
    args.report.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({"status": report["status"], "exports": len(records)}, ensure_ascii=False))
    return 0 if report["status"] == "pass" else 2


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except OSError as exc:
        print(f"error: {exc}", file=sys.stderr)
        raise SystemExit(2)
