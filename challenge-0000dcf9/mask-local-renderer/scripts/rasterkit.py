#!/usr/bin/env python3
"""rasterkit.py -- local raster editing primitives for mask-local-renderer.

A self-contained, standard-library-only toolkit:

  * PNG decode/encode (non-interlaced, colour types 0/2/3/4/6, depth 8/16,
    palette 1/2/4/8). Decode errors are explicit RasterError values, never
    silent guesses.
  * Float coverage masks with feathered edges (analytic SDF for rect/ellipse,
    even-odd scanline + edge distance for polygon, soft threshold for
    colour-range selection).
  * Per-pixel blending, HSL conversion, bilinear resampling, seeded noise.

The renderer's core promise: an operator only writes pixels where mask
coverage > 0, so everything outside the declared edit region is preserved
bit-exactly by construction. Verification is done by the callers, not here.
"""

import math
import struct
import zlib

SIG = b"\x89PNG\r\n\x1a\n"


class RasterError(Exception):
    pass


class Image(object):
    """Simple RGBA8 image: width, height, flat bytearray (4 bytes/pixel)."""

    __slots__ = ("w", "h", "px")

    def __init__(self, w, h, px=None):
        self.w, self.h = w, h
        self.px = bytearray(w * h * 4 if px is None else px)
        if len(self.px) != w * h * 4:
            raise RasterError("buffer size mismatch")

    def pixel(self, x, y):
        i = (y * self.w + x) * 4
        return tuple(self.px[i:i + 4])

    def set_pixel(self, x, y, rgba):
        i = (y * self.w + x) * 4
        self.px[i:i + 4] = bytes(rgba[:4])

    def clone(self):
        return Image(self.w, self.h, bytearray(self.px))


# ---------------------------------------------------------------- PNG I/O --

def load(path):
    with open(path, "rb") as fh:
        blob = fh.read()
    if blob[:8] != SIG:
        raise RasterError("%s: not a PNG" % path)
    i, ihdr, plte, trns, idat = 8, None, [], b"", bytearray()
    while i + 8 <= len(blob):
        ln = struct.unpack(">I", blob[i:i + 4])[0]
        typ = blob[i + 4:i + 8]
        body = blob[i + 8:i + 8 + ln]
        i += 12 + ln
        if typ == b"IHDR":
            ihdr = struct.unpack(">IIBBBBB", body)
        elif typ == b"PLTE":
            plte = [tuple(body[j:j + 3]) for j in range(0, len(body), 3)]
        elif typ == b"tRNS":
            trns = body
        elif typ == b"IDAT":
            idat += body
        elif typ == b"IEND":
            break
    if ihdr is None:
        raise RasterError("%s: no IHDR" % path)
    w, h, depth, ctype, _c, _f, ilace = ihdr
    if ilace:
        raise RasterError("%s: Adam7 interlaced PNG unsupported" % path)
    nch = {0: 1, 2: 3, 3: 1, 4: 2, 6: 4}.get(ctype)
    if nch is None:
        raise RasterError("%s: colour type %d unsupported" % (path, ctype))
    if ctype == 3 and depth not in (1, 2, 4, 8):
        raise RasterError("%s: palette depth %d unsupported" % (path, depth))
    if ctype == 0:
        if depth not in (1, 2, 4, 8, 16):
            raise RasterError("%s: greyscale depth %d unsupported" % (path, depth))
    elif ctype != 3 and depth not in (8, 16):
        raise RasterError("%s: depth %d unsupported" % (path, depth))
    raw = zlib.decompress(bytes(idat))
    bpr = (w * nch * depth + 7) // 8
    unit = 2 if depth == 16 else 1
    if len(raw) < (bpr + 1) * h:
        raise RasterError("%s: truncated IDAT" % path)
    cur = bytearray(bpr)
    prev = bytearray(bpr)
    px = bytearray(w * h * 4)
    for y in range(h):
        ftype = raw[y * (bpr + 1)]
        line = raw[y * (bpr + 1) + 1:(y + 1) * (bpr + 1)]
        if ftype == 0:
            cur = bytearray(line)
        elif ftype == 1:
            cur = bytearray(line)
            for x in range(bpr):
                if x >= nch * unit:
                    cur[x] = (cur[x] + cur[x - nch * unit]) & 255
        elif ftype == 2:
            cur = bytearray(line)
            for x in range(bpr):
                cur[x] = (cur[x] + prev[x]) & 255
        elif ftype == 3:
            cur = bytearray(line)
            for x in range(bpr):
                a = cur[x - nch * unit] if x >= nch * unit else 0
                cur[x] = (cur[x] + ((a + prev[x]) >> 1)) & 255
        elif ftype == 4:
            cur = bytearray(line)
            for x in range(bpr):
                a = cur[x - nch * unit] if x >= nch * unit else 0
                b = prev[x]
                c = prev[x - nch * unit] if x >= nch * unit else 0
                p = a + b - c
                pa, pb, pc = abs(p - a), abs(p - b), abs(p - c)
                pr = a if (pa <= pb and pa <= pc) else (b if pb <= pc else c)
                cur[x] = (cur[x] + pr) & 255
        else:
            raise RasterError("%s: filter %d on row %d" % (path, ftype, y))
        prev = cur
        for x in range(w):
            o = (y * w + x) * 4
            if ctype == 6:
                px[o] = cur[x * 8] if depth == 16 else cur[x * 4]
                px[o + 1] = cur[x * 8 + 2] if depth == 16 else cur[x * 4 + 1]
                px[o + 2] = cur[x * 8 + 4] if depth == 16 else cur[x * 4 + 2]
                px[o + 3] = cur[x * 8 + 6] if depth == 16 else cur[x * 4 + 3]
            elif ctype == 2:
                for k in range(3):
                    px[o + k] = cur[(x * 3 + k) * unit]
                px[o + 3] = 255
            elif ctype == 0:
                if depth < 8:
                    per = 8 // depth
                    sh = 8 - depth * (x % per + 1)
                    g = ((cur[x // per] >> sh) & ((1 << depth) - 1)) * 255 // ((1 << depth) - 1)
                else:
                    g = cur[x * unit]
                px[o:o + 4] = bytes((g, g, g, 255))
            elif ctype == 4:
                g = cur[x * 2 * unit]
                a = cur[(x * 2 + 1) * unit]
                px[o:o + 4] = bytes((g, g, g, a))
            else:  # palette
                if depth == 8:
                    idx = cur[x]
                else:
                    per = 8 // depth
                    sh = 8 - depth * (x % per + 1)
                    idx = (cur[x // per] >> sh) & ((1 << depth) - 1)
                if idx >= len(plte):
                    raise RasterError("%s: palette index %d out of range" % (path, idx))
                r, g, b = plte[idx]
                a = trns[idx] if idx < len(trns) else 255
                px[o:o + 4] = bytes((r, g, b, a))
    return Image(w, h, px)


def save(path, img):
    has_alpha = any(img.px[o + 3] != 255 for o in range(0, len(img.px), 4))
    nch = 4 if has_alpha else 3
    stride = img.w * nch
    raw = bytearray()
    for y in range(img.h):
        raw.append(0)
        row = bytearray()
        base = y * img.w * 4
        if nch == 4:
            row += img.px[base:base + stride]
        else:
            for x in range(img.w):
                o = base + x * 4
                row += img.px[o:o + 3]
        raw += row
    ct = 6 if nch == 4 else 2
    chunks = [struct.pack(">IIBBBBB", img.w, img.h, 8, ct, 0, 0, 0),
              zlib.compress(bytes(raw), 6)]
    with open(path, "wb") as fh:
        fh.write(SIG)
        for typ, body in zip((b"IHDR", b"IDAT"), chunks):
            fh.write(struct.pack(">I", len(body)))
            fh.write(typ)
            fh.write(body)
            fh.write(struct.pack(">I", zlib.crc32(typ + body) & 0xFFFFFFFF))
        fh.write(struct.pack(">I", 0) + b"IEND" + struct.pack(">I", 0))


# ------------------------------------------------------------------ masks --

def _clamp01(v):
    return 0.0 if v < 0.0 else (1.0 if v > 1.0 else v)


def _rect_cov(spec, w, h, units):
    x0, y0 = _u(spec["x"], w, units), _u(spec["y"], h, units)
    x1, y1 = x0 + _u(spec["w"], w, units), y0 + _u(spec["h"], h, units)
    f = spec.get("feather", 0.0)
    ys = range(max(0, int(y0 - f) - 1), min(h, int(y1 + f) + 2))
    xs = range(max(0, int(x0 - f) - 1), min(w, int(x1 + f) + 2))
    for y in ys:
        for x in xs:
            dx = min(x + 0.5 - x0, x1 - x - 0.5)
            dy = min(y + 0.5 - y0, y1 - y - 0.5)
            if f <= 0:
                cov = 1.0 if (dx >= 0 and dy >= 0) else 0.0
            else:
                d = min(dx, dy)
                cov = _clamp01((d + f * 0.5) / f) if d < f * 0.5 else 1.0
                if d < -f * 0.5:
                    cov = 0.0
            if cov > 0:
                yield x, y, cov


def _ellipse_cov(spec, w, h, units):
    cx, cy = _u(spec["cx"], w, units), _u(spec["cy"], h, units)
    rx, ry = _u(spec["rx"], w, units), _u(spec["ry"], h, units)
    f = spec.get("feather", 0.0)
    for y in range(max(0, int(cy - ry - f)), min(h, int(cy + ry + f) + 2)):
        for x in range(max(0, int(cx - rx - f)), min(w, int(cx + rx + f) + 2)):
            q = ((x + 0.5 - cx) / rx) ** 2 + ((y + 0.5 - cy) / ry) ** 2
            if q >= 1.0 and f <= 0:
                continue
            if f <= 0:
                cov = 1.0 if q < 1.0 else 0.0
            else:
                # signed distance approximated in normalised space
                d = (1.0 - math.sqrt(q)) * min(rx, ry)
                cov = _clamp01(0.5 + d / f)
            if cov > 0:
                yield x, y, cov


def _polygon_cov(spec, w, h, units):
    pts = [(_u(p[0], w, units), _u(p[1], h, units)) for p in spec["points"]]
    f = spec.get("feather", 0.0)
    if len(pts) < 3:
        raise RasterError("polygon needs >= 3 points")
    ys = [p[1] for p in pts]
    xs = [p[0] for p in pts]
    for y in range(max(0, int(min(ys) - f)), min(h, int(max(ys) + f) + 2)):
        for x in range(max(0, int(min(xs) - f)), min(w, int(max(xs) + f) + 2)):
            px_, py_ = x + 0.5, y + 0.5
            inside = False
            j = len(pts) - 1
            for i in range(len(pts)):
                xi, yi = pts[i]
                xj, yj = pts[j]
                if (yi > py_) != (yj > py_):
                    xint = xi + (py_ - yi) * (xj - xi) / (yj - yi)
                    if px_ < xint:
                        inside = not inside
                j = i
            if not inside and f <= 0:
                continue
            if f <= 0:
                cov = 1.0 if inside else 0.0
            else:
                d = _dist_to_edges(px_, py_, pts)
                cov = _clamp01(0.5 - d / f) if inside else _clamp01(0.5 - d / f)
            if cov > 0:
                yield x, y, cov


def _dist_to_edges(px_, py_, pts):
    best = float("inf")
    j = len(pts) - 1
    for i in range(len(pts)):
        x1, y1 = pts[j]
        x2, y2 = pts[i]
        dx, dy = x2 - x1, y2 - y1
        if dx == dy == 0:
            d = math.hypot(px_ - x1, py_ - y1)
        else:
            t = ((px_ - x1) * dx + (py_ - y1) * dy) / (dx * dx + dy * dy)
            t = max(0.0, min(1.0, t))
            d = math.hypot(px_ - (x1 + t * dx), py_ - (y1 + t * dy))
        best = min(best, d)
        j = i
    return best


def _color_cov(spec, img, units=None):
    r0, g0, b0 = spec["rgb"]
    tol = float(spec.get("tolerance", 40))
    soft = float(spec.get("soft", max(4.0, tol * 0.25)))
    tol2, soft2 = tol * tol, soft * soft
    for y in range(img.h):
        for x in range(img.w):
            o = (y * img.w + x) * 4
            dr, dg, db = img.px[o] - r0, img.px[o + 1] - g0, img.px[o + 2] - b0
            d2 = dr * dr + dg * dg + db * db
            if d2 > tol2 + soft2:
                continue
            cov = _clamp01((tol2 + soft2 - d2) / max(1.0, soft2)) if d2 > tol2 else 1.0
            if cov > 0:
                yield x, y, cov


def _u(v, size, units):
    return v * size if units == "fraction" else float(v)


def coverage_mask(img, spec):
    """Build a per-pixel coverage byte array (0..255) from a region spec."""
    w, h = img.w, img.h
    units = spec.get("units", "fraction")
    cov = bytearray(w * h)
    for region in spec.get("include", []):
        kind = region["type"]
        gen = {"rect": _rect_cov, "ellipse": _ellipse_cov,
               "polygon": _polygon_cov}.get(kind)
        if gen:
            it = gen(region, w, h, region.get("units", units))
        elif kind == "color":
            it = _color_cov(region, img)
        elif kind == "all":
            it = ((x, y, 1.0) for y in range(h) for x in range(w))
        else:
            raise RasterError("unknown region type %r" % kind)
        for x, y, c in it:
            v = int(c * 255 + 0.5)
            if v > cov[y * w + x]:
                cov[y * w + x] = v
    for region in spec.get("exclude", []):
        kind = region["type"]
        gen = {"rect": _rect_cov, "ellipse": _ellipse_cov,
               "polygon": _polygon_cov}.get(kind)
        if gen:
            it = gen(region, w, h, region.get("units", units))
        elif kind == "color":
            it = _color_cov(region, img)
        elif kind == "all":
            it = ((x, y, 1.0) for y in range(h) for x in range(w))
        else:
            raise RasterError("unknown region type %r" % kind)
        for x, y, c in it:
            v = int(c * 255 + 0.5)
            if v >= cov[y * w + x]:
                cov[y * w + x] = 0
    return cov


def blend(img, cov, painter):
    """painter(x, y) -> (r, g, b, a) or None; blend only where cov > 0."""
    w = img.w
    for i, c in enumerate(cov):
        if not c:
            continue
        a = c / 255.0
        x, y = i % w, i // w
        new = painter(x, y)
        if new is None:
            continue
        o = i * 4
        r, g, b, al = new
        img.px[o] = int(img.px[o] * (1 - a) + r * a + 0.5)
        img.px[o + 1] = int(img.px[o + 1] * (1 - a) + g * a + 0.5)
        img.px[o + 2] = int(img.px[o + 2] * (1 - a) + b * a + 0.5)
        img.px[o + 3] = int(img.px[o + 3] * (1 - a) + al * a + 0.5)


# ------------------------------------------------------------- colour ops --

def rgb_to_hsl(r, g, b):
    r_, g_, b_ = r / 255.0, g / 255.0, b / 255.0
    mx, mn = max(r_, g_, b_), min(r_, g_, b_)
    l = (mx + mn) / 2.0
    if mx == mn:
        return 0.0, 0.0, l
    d = mx - mn
    s = d / (1 - abs(2 * l - 1)) if l not in (0.0, 1.0) else 0.0
    if mx == r_:
        hh = ((g_ - b_) / d) % 6
    elif mx == g_:
        hh = (b_ - r_) / d + 2
    else:
        hh = (r_ - g_) / d + 4
    return hh * 60.0, s, l


def hsl_to_rgb(hh, s, l):
    c = (1 - abs(2 * l - 1)) * s
    hp = (hh % 360.0) / 60.0
    x = c * (1 - abs(hp % 2 - 1))
    if hp < 1:
        r_, g_, b_ = c, x, 0.0
    elif hp < 2:
        r_, g_, b_ = x, c, 0.0
    elif hp < 3:
        r_, g_, b_ = 0.0, c, x
    elif hp < 4:
        r_, g_, b_ = 0.0, x, c
    elif hp < 5:
        r_, g_, b_ = x, 0.0, c
    else:
        r_, g_, b_ = c, 0.0, x
    m = l - c / 2.0
    return (int((r_ + m) * 255 + 0.5), int((g_ + m) * 255 + 0.5),
            int((b_ + m) * 255 + 0.5))


def luminance(r, g, b):
    return 0.2126 * r + 0.7152 * g + 0.0722 * b


def resize_bilinear(img, w, h):
    out = Image(w, h)
    for y in range(h):
        sy = (y + 0.5) * img.h / h - 0.5
        y0 = max(0, min(img.h - 1, int(math.floor(sy))))
        y1 = min(img.h - 1, y0 + 1)
        fy = sy - y0
        for x in range(w):
            sx = (x + 0.5) * img.w / w - 0.5
            x0 = max(0, min(img.w - 1, int(math.floor(sx))))
            x1 = min(img.w - 1, x0 + 1)
            fx = sx - x0
            o = (y * w + x) * 4
            for k in range(4):
                p00 = img.px[(y0 * img.w + x0) * 4 + k]
                p10 = img.px[(y0 * img.w + x1) * 4 + k]
                p01 = img.px[(y1 * img.w + x0) * 4 + k]
                p11 = img.px[(y1 * img.w + x1) * 4 + k]
                out.px[o + k] = int(p00 * (1 - fx) * (1 - fy) + p10 * fx * (1 - fy)
                                    + p01 * (1 - fx) * fy + p11 * fx * fy + 0.5)
    return out


def mulberry32(seed):
    state = seed & 0xFFFFFFFF

    def rand():
        nonlocal state
        state = (state + 0x6D2B79F5) & 0xFFFFFFFF
        t = state
        t = (t ^ (t >> 15)) * (t | 1) & 0xFFFFFFFF
        t = (t ^ (t + ((t ^ (t >> 7)) * (t | 61) & 0xFFFFFFFF))) & 0xFFFFFFFF
        return ((t ^ (t >> 14)) & 0xFFFFFFFF) / 4294967296.0
    return rand
