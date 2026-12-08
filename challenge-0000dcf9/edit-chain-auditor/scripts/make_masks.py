#!/usr/bin/env python3
"""make_masks.py -- rasterise a region specification into a target mask.

The mask is the contract between the human-readable case description and the
pixel audit: white (255) pixels are the declared edit target, black (0) pixels
are protected. Auditing is only as honest as this mask, so the spec is written
by the agent from the case text and reviewed before any generation call.

Spec format (see references/case-contract.md for the full contract):
{
  "units": "pixel" | "fraction",          # default "pixel"; fraction = 0..1 of canvas
  "include": [ <region>, ... ],           # union of regions = target
  "exclude": [ <region>, ... ]            # subtracted afterwards (protected islands)
}
<region> is one of
  {"type":"rect","x":..,"y":..,"w":..,"h":..}
  {"type":"ellipse","cx":..,"cy":..,"rx":..,"ry":..}
  {"type":"polygon","points":[[x,y],...]}
  {"type":"color","rgb":[r,g,b],"tolerance":30}   # pixels near rgb in --base
  {"type":"all"}

Usage:
  python3 make_masks.py --base v0.png --spec regions.json --out mask_round1.png
"""

import argparse
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import png_lite  # noqa: E402


def _scale(value, unit_size, units):
    return value * unit_size if units == "fraction" else float(value)


def _rect_pixels(spec, w, h, units):
    x0 = _scale(spec["x"], w, units)
    y0 = _scale(spec["y"], h, units)
    x1 = x0 + _scale(spec["w"], w, units)
    y1 = y0 + _scale(spec["h"], h, units)
    for y in range(max(0, int(y0)), min(h, int(round(y1)))):
        for x in range(max(0, int(x0)), min(w, int(round(x1)))):
            yield x, y


def _ellipse_pixels(spec, w, h, units):
    cx = _scale(spec["cx"], w, units)
    cy = _scale(spec["cy"], h, units)
    rx = max(_scale(spec["rx"], w, units), 0.5)
    ry = max(_scale(spec["ry"], h, units), 0.5)
    for y in range(max(0, int(cy - ry)), min(h, int(cy + ry) + 1)):
        for x in range(max(0, int(cx - rx)), min(w, int(cx + rx) + 1)):
            if ((x - cx) / rx) ** 2 + ((y - cy) / ry) ** 2 <= 1.0:
                yield x, y


def _polygon_pixels(spec, w, h, units):
    pts = [(_scale(p[0], w, units), _scale(p[1], h, units))
           for p in spec["points"]]
    if len(pts) < 3:
        raise ValueError("polygon needs >= 3 points")
    ys = [p[1] for p in pts]
    for y in range(max(0, int(min(ys))), min(h, int(max(ys)) + 1)):
        yc = y + 0.5
        xs = []
        for i in range(len(pts)):
            x1, y1 = pts[i]
            x2, y2 = pts[(i + 1) % len(pts)]
            if (y1 <= yc < y2) or (y2 <= yc < y1):
                xs.append(x1 + (yc - y1) * (x2 - x1) / (y2 - y1))
        xs.sort()
        for i in range(0, len(xs) - 1, 2):
            for x in range(max(0, int(xs[i])), min(w, int(xs[i + 1] + 0.5))):
                yield x, y


def _color_pixels(spec, base):
    r0, g0, b0 = spec["rgb"]
    tol = float(spec.get("tolerance", 30))
    tol2 = tol * tol
    for y in range(base.h):
        for x in range(base.w):
            r, g, b, _a = base.get(x, y)
            if (r - r0) ** 2 + (g - g0) ** 2 + (b - b0) ** 2 <= tol2:
                yield x, y


def region_pixels(spec, w, h, units, base):
    kind = spec["type"]
    if kind == "rect":
        return _rect_pixels(spec, w, h, units)
    if kind == "ellipse":
        return _ellipse_pixels(spec, w, h, units)
    if kind == "polygon":
        return _polygon_pixels(spec, w, h, units)
    if kind == "color":
        if base is None:
            raise ValueError("color region requires --base image")
        return _color_pixels(spec, base)
    if kind == "all":
        return ((x, y) for y in range(h) for x in range(w))
    raise ValueError("unknown region type: %r" % kind)


def build_mask(spec, w, h, base=None):
    default_units = spec.get("units", "pixel")
    mask = bytearray(w * h)
    for region in spec.get("include", []):
        units = region.get("units", default_units)
        for x, y in region_pixels(region, w, h, units, base):
            mask[y * w + x] = 255
    for region in spec.get("exclude", []):
        units = region.get("units", default_units)
        for x, y in region_pixels(region, w, h, units, base):
            mask[y * w + x] = 0
    return mask


def mask_stats(mask, w, h):
    area = sum(1 for v in mask if v)
    bbox = None
    if area:
        xs = [i % w for i, v in enumerate(mask) if v]
        ys = [i // w for i, v in enumerate(mask) if v]
        bbox = [min(xs), min(ys), max(xs), max(ys)]
    return {"target_pixels": area, "canvas_pixels": w * h,
            "target_fraction": round(area / float(w * h), 6), "bbox": bbox}


def write_mask_png(path, mask, w, h):
    img = png_lite.Raster(w, h)
    for i, v in enumerate(mask):
        img.px[i * 4:i * 4 + 4] = bytes((v, v, v, 255))
    png_lite.write_png(path, img)


def read_mask_png(path, w, h):
    img = png_lite.read_png(path)
    if img.w != w or img.h != h:
        raise ValueError("mask canvas %dx%d != image canvas %dx%d"
                         % (img.w, img.h, w, h))
    return bytearray(255 if img.px[i * 4] >= 128 else 0
                     for i in range(w * h))


def write_overlay_png(path, base, mask):
    """Tint the target area (25% red) and draw its contour in solid red on top
    of the base image, so the declared region can be eyeballed before any
    generation call."""
    img = base.copy()
    w, h = base.w, base.h
    for i, v in enumerate(mask):
        if not v:
            continue
        o = i * 4
        x, y = i % w, i // w
        contour = (x == 0 or not mask[i - 1]) or (x == w - 1 or not mask[i + 1]) \
            or (y == 0 or not mask[i - w]) or (y == h - 1 or not mask[i + w])
        if contour:
            img.px[o:o + 4] = bytes((225, 20, 20, 255))
        else:
            img.px[o] = int(img.px[o] * 0.75 + 255 * 0.25)
            img.px[o + 1] = int(img.px[o + 1] * 0.75)
            img.px[o + 2] = int(img.px[o + 2] * 0.75)
    png_lite.write_png(path, img)


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--base", required=True, help="base image (defines canvas)")
    ap.add_argument("--spec", required=True, help="region spec JSON")
    ap.add_argument("--out", required=True, help="mask PNG to write")
    ap.add_argument("--invert", action="store_true",
                    help="also write <out>.inverted.png (protected area as white)")
    ap.add_argument("--overlay", default=None,
                    help="also write a tinted/contoured overlay of the region on --base")
    args = ap.parse_args(argv)
    base = png_lite.read_png(args.base)
    with open(args.spec, "r", encoding="utf-8") as fh:
        spec = json.load(fh)
    mask = build_mask(spec, base.w, base.h, base)
    write_mask_png(args.out, mask, base.w, base.h)
    if args.invert:
        inv = bytearray(255 - v for v in mask)
        write_mask_png(args.out + ".inverted.png", inv, base.w, base.h)
    if args.overlay:
        write_overlay_png(args.overlay, base, mask)
    stats = mask_stats(mask, base.w, base.h)
    stats.update({"ok": True, "mask": args.out, "canvas": [base.w, base.h]})
    print(json.dumps(stats))
    return 0


if __name__ == "__main__":
    sys.exit(main())
