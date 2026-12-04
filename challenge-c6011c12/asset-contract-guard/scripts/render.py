#!/usr/bin/env python3
"""Render SVG to PNG with an existing local backend; never installs dependencies."""
from __future__ import annotations

import argparse
import shutil
import subprocess
import sys
from pathlib import Path


def render_svg(source: Path, target: Path, width: int = 1600) -> str:
    source = Path(source).resolve()
    target = Path(target).resolve()
    target.parent.mkdir(parents=True, exist_ok=True)
    cairo_error = None
    try:
        import cairosvg  # type: ignore
        cairosvg.svg2png(url=str(source), write_to=str(target), output_width=width)
        return "cairosvg"
    except ImportError:
        pass
    except Exception as exc:
        # A Python package may be present while its native cairo library is absent.
        cairo_error = exc
    if shutil.which("rsvg-convert"):
        subprocess.run(["rsvg-convert", "-w", str(width), "-o", str(target), str(source)], check=True)
        return "rsvg-convert"
    if shutil.which("inkscape"):
        subprocess.run(["inkscape", str(source), "--export-type=png", f"--export-filename={target}", f"--export-width={width}"], check=True)
        return "inkscape"
    if shutil.which("sips"):
        # Native macOS renderer; useful in minimal environments without libcairo.
        subprocess.run(["sips", "-s", "format", "png", "--resampleWidth", str(width), str(source), "--out", str(target)], check=True, stdout=subprocess.DEVNULL)
        return "sips"
    detail = f"; cairosvg error: {cairo_error}" if cairo_error else ""
    raise RuntimeError(f"No working SVG renderer found (cairosvg, rsvg-convert, inkscape, or sips){detail}; SVG is still editable but PNG is not produced")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--width", type=int, default=1600)
    args = parser.parse_args()
    try:
        backend = render_svg(args.input, args.output, args.width)
    except (RuntimeError, OSError, subprocess.CalledProcessError) as exc:
        print(f"RENDER FAILED: {exc}", file=sys.stderr)
        return 2
    print(f"Rendered {args.output} using {backend}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
