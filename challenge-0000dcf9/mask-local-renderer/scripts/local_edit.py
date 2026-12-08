#!/usr/bin/env python3
"""local_edit.py -- deterministic local raster operators for one edit round.

Every operator receives the base image, a region spec (feathered coverage mask)
and parameters, and paints ONLY inside the declared region. After encoding the
output, the script re-reads it and proves that every pixel with zero coverage
is bit-identical to the base -- protection by construction, verified per run.

Operators (op):
  recolor   hue/saturation transfer to a target colour, keeping shading
  material  procedural material change: metal | matte | grain | hatch
  shape     parametric shape paint (ellipse/rect/diamond) with optional stroke
  asset     alpha-composite a replacement PNG into the region (bilinear fit)
  fill      composite an externally produced image (e.g. generative model
            output) strictly inside the region -- the model never touches the
            protected area

Usage:
  python3 local_edit.py apply --image base.png --out out.png --op recolor \
      --params '{"region": {"include": [{"type":"ellipse","cx":0.25,"cy":0.42,
                "rx":0.13,"ry":0.18}]}, "target_rgb": [146,62,190],
                "feather": 2.0}' --report round_report.json

region specs use units "fraction" (default) or "pixel"; see references/edit-operators.md.
"""

import argparse
import json
import math
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import rasterkit as rk  # noqa: E402


def _cov_bbox(cov, w, h):
    xs, ys = [], []
    for i, c in enumerate(cov):
        if c:
            xs.append(i % w)
            ys.append(i // w)
    if not xs:
        return None
    return [min(xs), min(ys), max(xs), max(ys)]


def _soft_from(img, params, cov):
    """Multiply coverage by soft proximity to from_rgb (optional constraint)."""
    fr = params.get("from_rgb")
    if not fr:
        return cov
    tol = float(params.get("tolerance", 40))
    soft = float(params.get("soft", max(4.0, tol * 0.25)))
    tol2, soft2 = tol * tol, soft * soft
    w = img.w
    out = bytearray(len(cov))
    r0, g0, b0 = fr
    for i, c in enumerate(cov):
        if not c:
            continue
        o = i * 4
        dr, dg, db = img.px[o] - r0, img.px[o + 1] - g0, img.px[o + 2] - b0
        d2 = dr * dr + dg * dg + db * db
        if d2 > tol2 + soft2:
            continue
        weight = 1.0 if d2 <= tol2 else (tol2 + soft2 - d2) / max(1.0, soft2)
        out[i] = int(c * weight + 0.5)
    return out


def op_recolor(img, params):
    spec = params["region"]
    cov = _soft_from(img, params, rk.coverage_mask(img, spec))
    tr, tg, tb = params.get("target_rgb", [128, 128, 128])
    th, ts, _ = rk.rgb_to_hsl(tr, tg, tb)
    keep_l = params.get("keep_luminance", True)
    sat_mode = params.get("saturation", "target")  # target | keep | value
    sat_val = float(params["saturation_value"]) if "saturation_value" in params else None

    def painter(x, y):
        r, g, b, a = img.pixel(x, y)
        h0, s0, l0 = rk.rgb_to_hsl(r, g, b)
        s = ts if sat_mode == "target" else (s0 if sat_mode == "keep" else sat_val)
        l = l0 if keep_l else rk.luminance(tr, tg, tb) / 255.0
        nr, ng, nb = rk.hsl_to_rgb(th, s, l)
        return nr, ng, nb, a
    return cov, painter


def op_material(img, params):
    spec = params["region"]
    cov = rk.coverage_mask(img, spec)
    bbox = _cov_bbox(cov, img.w, img.h) or [0, 0, img.w - 1, img.h - 1]
    x0, y0, x1, y1 = bbox
    kind = params.get("material", "matte")
    strength = float(params.get("strength", 0.5))
    seed = int(params.get("seed", 7))
    rng = rk.mulberry32(seed)
    period = int(params.get("period", 8))
    angle = math.radians(float(params.get("angle", 45)))

    def painter(x, y):
        r, g, b, a = img.pixel(x, y)
        h0, s0, l0 = rk.rgb_to_hsl(r, g, b)
        if kind == "metal":
            t = (y - y0) / max(1.0, (y1 - y0))
            band = math.exp(-(((t - 0.35) / 0.08) ** 2)) * 0.35 * strength
            l1 = min(1.0, max(0.0, l0 * (0.72 + 0.56 * t * strength) + band))
            return rk.hsl_to_rgb(h0, min(1.0, s0 * 1.15), l1) + (a,)
        if kind == "matte":
            return rk.hsl_to_rgb(h0, s0 * (1 - strength),
                                 0.5 + (l0 - 0.5) * (1 - strength * 0.7)) + (a,)
        if kind == "grain":
            d = (rng() - 0.5) * 80.0 * strength
            return rk.hsl_to_rgb(h0, s0, min(1.0, max(0.0, l0 + d / 255.0))) + (a,)
        if kind == "hatch":
            proj = (x * math.cos(angle) + y * math.sin(angle)) % period
            dark = 1.0 - strength * (0.45 if proj < 2.0 else 0.0)
            return rk.hsl_to_rgb(h0, s0, l0 * dark) + (a,)
        raise rk.RasterError("unknown material %r" % kind)
    return cov, painter


def op_shape(img, params):
    spec = params["region"]
    cov = rk.coverage_mask(img, spec)
    fill = tuple(params.get("fill_rgb", [200, 200, 200])) + (255,)
    stroke = params.get("stroke_rgb")
    stroke_w = int(params.get("stroke", 0))
    w, h = img.w, img.h

    def painter(x, y):
        if stroke and stroke_w:
            for dx, dy in ((1, 0), (-1, 0), (0, 1), (0, -1)):
                nx, ny = x + dx, y + dy
                if not (0 <= nx < w and 0 <= ny < h) or cov[ny * w + nx] == 0:
                    return tuple(stroke) + (255,)
        return fill
    return cov, painter


def op_asset(img, params):
    spec = params["region"]
    cov = rk.coverage_mask(img, spec)
    bbox = _cov_bbox(cov, img.w, img.h)
    if bbox is None:
        raise rk.RasterError("empty region: nothing to composite into")
    x0, y0, x1, y1 = bbox
    bw, bh = x1 - x0 + 1, y1 - y0 + 1
    asset = rk.load(params["asset"])
    if params.get("scale") and params["scale"] != 1.0:
        s = float(params["scale"])
        asset = rk.resize_bilinear(asset, max(1, int(asset.w * s)),
                                   max(1, int(asset.h * s)))
    if asset.w >= asset.h:
        tw, thh = bw, max(1, int(round(asset.h * bw / asset.w)))
    else:
        thh, tw = bh, max(1, int(round(asset.w * bh / asset.h)))
    tw, thh = min(tw, bw), min(thh, bh)
    fitted = rk.resize_bilinear(asset, tw, thh)
    dx, dy = params.get("offset", [0, 0])

    def painter(x, y):
        ax, ay = x - x0 - int(dx), y - y0 - int(dy)
        if 0 <= ax < tw and 0 <= ay < thh:
            r, g, b, a = fitted.pixel(ax, ay)
            if a:
                return r, g, b, a
        return None
    return cov, painter


def op_fill(img, params):
    """Composite an external image (e.g. generative candidate) inside region."""
    spec = params["region"]
    cand = rk.load(params["from"])
    if (cand.w, cand.h) != (img.w, img.h):
        cand = rk.resize_bilinear(cand, img.w, img.h)
    cov = rk.coverage_mask(img, spec)

    def painter(x, y):
        return cand.pixel(x, y)
    return cov, painter


OPS = {"recolor": op_recolor, "material": op_material, "shape": op_shape,
       "asset": op_asset, "fill": op_fill}


def apply_op(img, op, params):
    if op not in OPS:
        raise rk.RasterError("unknown op %r; available: %s"
                             % (op, ", ".join(sorted(OPS))))
    cov, painter = OPS[op](img, params)
    out = img.clone()
    rk.blend(out, cov, painter)
    return out, cov


def self_verify(base, out, cov):
    """Outside-coverage pixels must be bit-identical to the base."""
    w = base.w
    changed_outside = 0
    changed_inside = 0
    for i, c in enumerate(cov):
        o = i * 4
        if base.px[o:o + 4] != out.px[o:o + 4]:
            if c:
                changed_inside += 1
            else:
                changed_outside += 1
    return {"outside_changed": changed_outside, "inside_changed": changed_inside,
            "coverage_pixels": sum(1 for c in cov if c)}


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("apply", help="apply one operator")
    p.add_argument("--image", required=True)
    p.add_argument("--out", required=True)
    p.add_argument("--op", required=True)
    p.add_argument("--params", default=None, help="operator params as JSON")
    p.add_argument("--params-file", default=None)
    p.add_argument("--report", default=None)
    args = ap.parse_args(argv)

    raw = args.params
    if args.params_file:
        with open(args.params_file, "r", encoding="utf-8") as fh:
            raw = fh.read()
    if not raw:
        ap.error("--params or --params-file is required")
    params = json.loads(raw)

    base = rk.load(args.image)
    out, cov = apply_op(base, args.op, params)
    rk.save(args.out, out)
    # reload what was actually written and prove protection held
    check = rk.load(args.out)
    metrics = self_verify(base, check, cov)
    bbox = _cov_bbox(cov, base.w, base.h)
    report = {
        "schema": "local-render/round/v1",
        "op": args.op,
        "image": os.path.abspath(args.image),
        "out": os.path.abspath(args.out),
        "region_bbox": bbox,
        "canvas": [base.w, base.h],
        "coverage_fraction": round(metrics["coverage_pixels"]
                                   / float(base.w * base.h), 6),
        "protection": {"outside_changed": metrics["outside_changed"],
                       "pass": metrics["outside_changed"] == 0},
        "inside_changed": metrics["inside_changed"],
    }
    payload = json.dumps(report, ensure_ascii=False)
    if args.report:
        with open(args.report, "w", encoding="utf-8") as fh:
            fh.write(payload + "\n")
    print(payload)
    return 0 if report["protection"]["pass"] else 1


if __name__ == "__main__":
    sys.exit(main())
