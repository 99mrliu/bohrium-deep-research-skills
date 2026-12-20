#!/usr/bin/env python3
"""Fit an image to a target canvas by padding, never cropping or distorting content."""
import argparse
import json
from pathlib import Path
import statistics
import sys


def ratio(text):
    try:
        left, right = text.replace(":", "/").split("/", 1)
        value = float(left) / float(right)
        if value <= 0:
            raise ValueError
        return value
    except (ValueError, ZeroDivisionError):
        raise argparse.ArgumentTypeError("aspect must be positive, for example 3:4 or 16/9")


def background(image):
    rgb = image.convert("RGB")
    width, height = rgb.size
    step = max(1, min(width, height) // 100)
    points = []
    for x in range(0, width, step):
        points.extend((rgb.getpixel((x, 0)), rgb.getpixel((x, height - 1))))
    for y in range(0, height, step):
        points.extend((rgb.getpixel((0, y)), rgb.getpixel((width - 1, y))))
    return tuple(int(statistics.median(channel)) for channel in zip(*points))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input", required=True)
    parser.add_argument("--output", required=True)
    parser.add_argument("--aspect", type=ratio)
    parser.add_argument("--width", type=int)
    parser.add_argument("--height", type=int)
    parser.add_argument("--report", required=True)
    args = parser.parse_args()
    try:
        from PIL import Image
        source = Image.open(args.input)
        source.load()
    except (ImportError, OSError) as exc:
        print(f"cannot open image with Pillow: {exc}", file=sys.stderr)
        return 2
    original = source.size
    if (args.width is None) != (args.height is None):
        print("width and height must be supplied together", file=sys.stderr)
        return 2
    if args.width is not None:
        if args.width < 1 or args.height < 1:
            print("target dimensions must be positive", file=sys.stderr)
            return 2
        canvas_size = (args.width, args.height)
        scale = min(args.width / original[0], args.height / original[1])
        content_size = (max(1, round(original[0] * scale)), max(1, round(original[1] * scale)))
    elif args.aspect:
        if original[0] / original[1] < args.aspect:
            canvas_size = (max(original[0], round(original[1] * args.aspect)), original[1])
        else:
            canvas_size = (original[0], max(original[1], round(original[0] / args.aspect)))
        content_size = original
    else:
        print("supply --aspect or both --width and --height", file=sys.stderr)
        return 2
    if content_size != original:
        source = source.resize(content_size, Image.Resampling.LANCZOS)
    color = background(source)
    canvas = Image.new("RGB", canvas_size, color)
    offset = ((canvas_size[0] - content_size[0]) // 2, (canvas_size[1] - content_size[1]) // 2)
    canvas.paste(source.convert("RGB"), offset)
    output = Path(args.output)
    output.parent.mkdir(parents=True, exist_ok=True)
    canvas.save(output, format="PNG")
    report = {"status": "pass", "input": args.input, "output": str(output),
              "original_size": original, "content_size": content_size, "canvas_size": canvas_size,
              "offset": offset, "background_rgb": color,
              "preserves_all_content": True, "interpolation": "none" if content_size == original else "LANCZOS"}
    Path(args.report).write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(report))
    return 0


if __name__ == "__main__":
    sys.exit(main())
