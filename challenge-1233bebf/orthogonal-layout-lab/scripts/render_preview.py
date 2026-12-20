#!/usr/bin/env python3
"""Render SVG to PNG and verify the real PNG header and dimensions."""
import argparse
import json
from pathlib import Path
import shutil
import struct
import subprocess
import sys


def png_size(path):
    data = path.read_bytes()
    if not data.startswith(b"\x89PNG\r\n\x1a\n") or len(data) < 24:
        raise ValueError("renderer did not produce a valid PNG")
    return struct.unpack(">II", data[16:24])


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--svg", required=True)
    parser.add_argument("--png", required=True)
    parser.add_argument("--report", required=True)
    args = parser.parse_args()
    svg, png = Path(args.svg), Path(args.png)
    report = {"status": "fail", "backend": None, "errors": []}
    try:
        if not svg.is_file():
            raise FileNotFoundError(str(svg))
        png.parent.mkdir(parents=True, exist_ok=True)
        try:
            import cairosvg
            cairosvg.svg2png(url=str(svg), write_to=str(png))
            report["backend"] = "cairosvg"
        except (ImportError, OSError) as cairo_error:
            report["errors"].append(f"cairosvg unavailable: {cairo_error}")
            if shutil.which("rsvg-convert"):
                subprocess.run(["rsvg-convert", "-o", str(png), str(svg)], check=True,
                               capture_output=True, text=True, timeout=90)
                report["backend"] = "rsvg-convert"
            elif shutil.which("inkscape"):
                subprocess.run(["inkscape", str(svg), "--export-type=png", f"--export-filename={png}"],
                               check=True, capture_output=True, text=True, timeout=90)
                report["backend"] = "inkscape"
            elif shutil.which("qlmanage"):
                import re
                import xml.etree.ElementTree as ET
                root = ET.parse(svg).getroot()
                numeric = lambda value: float(re.sub(r"[^0-9.]", "", value))
                source_width = numeric(root.attrib["width"])
                source_height = numeric(root.attrib["height"])
                side = max(source_width, source_height)
                offset_x = (side - source_width) / 2
                offset_y = (side - source_height) / 2
                original = svg.read_text(encoding="utf-8")
                nested = original.replace("<svg ", f'<svg x="{offset_x}" y="{offset_y}" ', 1)
                wrapper = png.parent / (svg.stem + ".quicklook.svg")
                wrapper.write_text(f'<svg xmlns="http://www.w3.org/2000/svg" width="{side}" height="{side}" viewBox="0 0 {side} {side}">' + nested + "</svg>", encoding="utf-8")
                subprocess.run(["qlmanage", "-t", "-s", "1600", "-o", str(png.parent), str(wrapper)],
                               check=True, capture_output=True, text=True, timeout=90)
                thumbnail = png.parent / (wrapper.name + ".png")
                if not thumbnail.is_file():
                    raise RuntimeError("qlmanage did not emit the expected SVG thumbnail")
                if thumbnail.resolve() != png.resolve():
                    shutil.move(str(thumbnail), str(png))
                try:
                    from PIL import Image
                    with Image.open(png) as canvas_image:
                        scale = canvas_image.width / side
                        crop = tuple(round(v * scale) for v in (offset_x, offset_y, offset_x + source_width, offset_y + source_height))
                        canvas_image.crop(crop).save(png)
                except ImportError:
                    report["errors"].append("Pillow unavailable: Quick Look output retains a square letterbox")
                wrapper.unlink(missing_ok=True)
                report["backend"] = "qlmanage-thumbnail"
            else:
                raise RuntimeError("no SVG-to-PNG backend: provide cairosvg with libcairo, rsvg-convert, inkscape, or qlmanage")
        width, height = png_size(png)
        report.update(status="pass", width=width, height=height, bytes=png.stat().st_size)
    except (OSError, ValueError, RuntimeError, subprocess.SubprocessError) as exc:
        report["errors"].append(str(exc))
    Path(args.report).parent.mkdir(parents=True, exist_ok=True)
    Path(args.report).write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(report, ensure_ascii=False))
    return 0 if report["status"] == "pass" else 1


if __name__ == "__main__":
    sys.exit(main())
