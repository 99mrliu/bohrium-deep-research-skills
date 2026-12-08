#!/usr/bin/env python3
"""png_lite.py -- dependency-free PNG I/O and tiny raster drawing helpers.

Used by the edit-chain-auditor skill for hashing-time inspection, pixel audits,
diff heatmaps and before/after comparison sheets. Pure standard library so the
audit pipeline also runs in minimal sandbox images (no Pillow, no numpy).

Supported input: non-interlaced PNG, colour types 0/2/3/4/6, bit depth 8 or 16
(16-bit is reduced to the high byte; palette 1/2/4/8 bit). Anything else raises
PNGError with an explicit message -- the caller must report the limitation
honestly instead of guessing pixel values.

All images are handled as Raster objects: width, height and a flat bytearray
of RGBA bytes (4 bytes per pixel, row major).
"""

import struct
import zlib

PNG_SIGNATURE = b"\x89PNG\r\n\x1a\n"


class PNGError(Exception):
    """Raised when a PNG cannot be decoded/encoded within documented limits."""


class Raster(object):
    def __init__(self, width, height, pixels=None):
        self.w = int(width)
        self.h = int(height)
        self.px = pixels if pixels is not None else bytearray(self.w * self.h * 4)
        if len(self.px) != self.w * self.h * 4:
            raise ValueError("pixel buffer size mismatch")

    def get(self, x, y):
        i = (y * self.w + x) * 4
        return tuple(self.px[i:i + 4])

    def put(self, x, y, rgba):
        if 0 <= x < self.w and 0 <= y < self.h:
            i = (y * self.w + x) * 4
            self.px[i:i + 4] = bytes(rgba[:4])

    def copy(self):
        return Raster(self.w, self.h, bytearray(self.px))


def _paeth(a, b, c):
    p = a + b - c
    pa, pb, pc = abs(p - a), abs(p - b), abs(p - c)
    if pa <= pb and pa <= pc:
        return a
    if pb <= pc:
        return b
    return c


def read_png(path):
    """Decode a PNG file into a Raster (RGBA8). See module docstring for limits."""
    with open(path, "rb") as fh:
        data = fh.read()
    if data[:8] != PNG_SIGNATURE:
        raise PNGError("%s: not a PNG file" % path)
    pos = 8
    header = None
    palette = []
    trns = b""
    idat = bytearray()
    while pos + 8 <= len(data):
        (length,) = struct.unpack(">I", data[pos:pos + 4])
        ctype = data[pos + 4:pos + 8]
        body = data[pos + 8:pos + 8 + length]
        pos += 12 + length
        if ctype == b"IHDR":
            header = struct.unpack(">IIBBBBB", body)
        elif ctype == b"PLTE":
            palette = [tuple(body[i:i + 3]) for i in range(0, len(body), 3)]
        elif ctype == b"tRNS":
            trns = body
        elif ctype == b"IDAT":
            idat.extend(body)
        elif ctype == b"IEND":
            break
    if header is None:
        raise PNGError("%s: missing IHDR" % path)
    w, h, depth, colour, comp, filt, interlace = header
    if comp != 0 or filt != 0:
        raise PNGError("%s: unsupported compression/filter method" % path)
    if interlace != 0:
        raise PNGError("%s: interlaced (Adam7) PNG is not supported; "
                       "re-export non-interlaced first" % path)
    channels = {0: 1, 2: 3, 3: 1, 4: 2, 6: 4}.get(colour)
    if channels is None:
        raise PNGError("%s: unknown colour type %d" % (path, colour))
    if colour == 3:
        if depth not in (1, 2, 4, 8):
            raise PNGError("%s: unsupported palette bit depth %d" % (path, depth))
    elif colour == 0:
        if depth not in (1, 2, 4, 8, 16):
            raise PNGError("%s: unsupported greyscale bit depth %d" % (path, depth))
    elif depth not in (8, 16):
        raise PNGError("%s: unsupported bit depth %d for colour type %d"
                       % (path, depth, colour))
    raw = zlib.decompress(bytes(idat))
    bits_pp = channels * depth
    stride = (w * bits_pp + 7) // 8
    bpp = max(1, bits_pp // 8)
    expected = (stride + 1) * h
    if len(raw) < expected:
        raise PNGError("%s: truncated image data" % path)
    # --- unfilter scanlines -------------------------------------------------
    out = bytearray(stride * h)
    for y in range(h):
        ftype = raw[y * (stride + 1)]
        line = raw[y * (stride + 1) + 1:(y + 1) * (stride + 1)]
        base = y * stride
        prev = base - stride
        if ftype == 0:
            out[base:base + stride] = line
        elif ftype == 1:
            for x in range(stride):
                left = out[base + x - bpp] if x >= bpp else 0
                out[base + x] = (line[x] + left) & 255
        elif ftype == 2:
            for x in range(stride):
                up = out[prev + x] if y else 0
                out[base + x] = (line[x] + up) & 255
        elif ftype == 3:
            for x in range(stride):
                left = out[base + x - bpp] if x >= bpp else 0
                up = out[prev + x] if y else 0
                out[base + x] = (line[x] + ((left + up) >> 1)) & 255
        elif ftype == 4:
            for x in range(stride):
                left = out[base + x - bpp] if x >= bpp else 0
                up = out[prev + x] if y else 0
                ul = out[prev + x - bpp] if (y and x >= bpp) else 0
                out[base + x] = (line[x] + _paeth(left, up, ul)) & 255
        else:
            raise PNGError("%s: bad filter type %d on row %d" % (path, ftype, y))
    # --- expand to RGBA8 ----------------------------------------------------
    px = bytearray(w * h * 4)
    step = 2 if depth == 16 else 1

    def sample(row, index):
        return row[index * step]

    for y in range(h):
        row = out[y * stride:(y + 1) * stride]
        for x in range(w):
            o = (y * w + x) * 4
            if colour == 3:
                if depth == 8:
                    idx = row[x]
                else:
                    per_byte = 8 // depth
                    byte = row[x // per_byte]
                    shift = 8 - depth * (x % per_byte + 1)
                    idx = (byte >> shift) & ((1 << depth) - 1)
                if idx >= len(palette):
                    raise PNGError("%s: palette index out of range" % path)
                r, g, b = palette[idx]
                a = trns[idx] if idx < len(trns) else 255
            elif colour == 0:
                # greyscale; colour-key (tRNS) transparency is not applied --
                # scientific figures are effectively opaque in audits
                if depth < 8:
                    per_byte = 8 // depth
                    byte = row[x // per_byte]
                    shift = 8 - depth * (x % per_byte + 1)
                    idx = (byte >> shift) & ((1 << depth) - 1)
                    v = idx * 255 // ((1 << depth) - 1)
                else:
                    v = sample(row, x)
                r = g = b = v
                a = 255
            elif colour == 4:
                v = sample(row, x * 2)
                r = g = b = v
                a = sample(row, x * 2 + 1)
            elif colour == 2:
                r, g, b = (sample(row, x * 3 + k) for k in range(3))
                a = 255
            else:  # colour == 6
                r, g, b, a = (sample(row, x * 4 + k) for k in range(4))
            px[o:o + 4] = bytes((r, g, b, a))
    return Raster(w, h, px)


def write_png(path, raster):
    """Encode a Raster as non-interlaced RGBA8 PNG (filter 0)."""
    raw = bytearray()
    stride = raster.w * 4
    for y in range(raster.h):
        raw.append(0)
        raw.extend(raster.px[y * stride:(y + 1) * stride])
    ihdr = struct.pack(">IIBBBBB", raster.w, raster.h, 8, 6, 0, 0, 0)
    with open(path, "wb") as fh:
        fh.write(PNG_SIGNATURE)
        for ctype, body in ((b"IHDR", ihdr),
                            (b"IDAT", zlib.compress(bytes(raw), 6)),
                            (b"IEND", b"")):
            fh.write(struct.pack(">I", len(body)))
            fh.write(ctype)
            fh.write(body)
            fh.write(struct.pack(">I", zlib.crc32(ctype + body) & 0xFFFFFFFF))


def solid(width, height, rgba):
    img = Raster(width, height)
    img.px = bytearray(bytes(rgba) * (width * height))
    return img


def fill_rect(img, x0, y0, x1, y1, rgba):
    for y in range(max(0, y0), min(img.h, y1)):
        for x in range(max(0, x0), min(img.w, x1)):
            img.put(x, y, rgba)


def fill_circle(img, cx, cy, radius, rgba):
    r2 = radius * radius
    for y in range(max(0, cy - radius), min(img.h, cy + radius + 1)):
        for x in range(max(0, cx - radius), min(img.w, cx + radius + 1)):
            if (x - cx) ** 2 + (y - cy) ** 2 <= r2:
                img.put(x, y, rgba)


def draw_line(img, x0, y0, x1, y1, rgba, width=1):
    dx, dy = abs(x1 - x0), abs(y1 - y0)
    steps = max(dx, dy, 1)
    half = max(0, width // 2)
    for i in range(steps + 1):
        x = int(round(x0 + (x1 - x0) * i / steps))
        y = int(round(y0 + (y1 - y0) * i / steps))
        if width <= 1:
            img.put(x, y, rgba)
        else:
            fill_rect(img, x - half, y - half, x + half + 1, y + half + 1, rgba)


def draw_arrow(img, x0, y0, x1, y1, rgba, width=3, head=12):
    draw_line(img, x0, y0, x1, y1, rgba, width)
    import math
    ang = math.atan2(y1 - y0, x1 - x0)
    for sign in (1, -1):
        hx = int(round(x1 - head * math.cos(ang) + sign * head * 0.5 * math.sin(ang)))
        hy = int(round(y1 - head * math.sin(ang) - sign * head * 0.5 * math.cos(ang)))
        draw_line(img, x1, y1, hx, hy, rgba, width)


# --- minimal 5x7 bitmap font (uppercase, digits, a few symbols) -------------
_FONT = {
    "A": ["01110", "10001", "10001", "11111", "10001", "10001", "10001"],
    "B": ["11110", "10001", "10001", "11110", "10001", "10001", "11110"],
    "C": ["01111", "10000", "10000", "10000", "10000", "10000", "01111"],
    "D": ["11110", "10001", "10001", "10001", "10001", "10001", "11110"],
    "E": ["11111", "10000", "10000", "11110", "10000", "10000", "11111"],
    "F": ["11111", "10000", "10000", "11110", "10000", "10000", "10000"],
    "G": ["01111", "10000", "10000", "10011", "10001", "10001", "01111"],
    "H": ["10001", "10001", "10001", "11111", "10001", "10001", "10001"],
    "I": ["11111", "00100", "00100", "00100", "00100", "00100", "11111"],
    "J": ["00111", "00010", "00010", "00010", "00010", "10010", "01100"],
    "K": ["10001", "10010", "10100", "11000", "10100", "10010", "10001"],
    "L": ["10000", "10000", "10000", "10000", "10000", "10000", "11111"],
    "M": ["10001", "11011", "10101", "10101", "10001", "10001", "10001"],
    "N": ["10001", "11001", "10101", "10011", "10001", "10001", "10001"],
    "O": ["01110", "10001", "10001", "10001", "10001", "10001", "01110"],
    "P": ["11110", "10001", "10001", "11110", "10000", "10000", "10000"],
    "Q": ["01110", "10001", "10001", "10001", "10101", "10010", "01101"],
    "R": ["11110", "10001", "10001", "11110", "10100", "10010", "10001"],
    "S": ["01111", "10000", "10000", "01110", "00001", "00001", "11110"],
    "T": ["11111", "00100", "00100", "00100", "00100", "00100", "00100"],
    "U": ["10001", "10001", "10001", "10001", "10001", "10001", "01110"],
    "V": ["10001", "10001", "10001", "10001", "10001", "01010", "00100"],
    "W": ["10001", "10001", "10001", "10101", "10101", "11011", "10001"],
    "X": ["10001", "10001", "01010", "00100", "01010", "10001", "10001"],
    "Y": ["10001", "10001", "01010", "00100", "00100", "00100", "00100"],
    "Z": ["11111", "00001", "00010", "00100", "01000", "10000", "11111"],
    "0": ["01110", "10001", "10011", "10101", "11001", "10001", "01110"],
    "1": ["00100", "01100", "00100", "00100", "00100", "00100", "01110"],
    "2": ["01110", "10001", "00001", "00010", "00100", "01000", "11111"],
    "3": ["11110", "00001", "00001", "01110", "00001", "00001", "11110"],
    "4": ["00010", "00110", "01010", "10010", "11111", "00010", "00010"],
    "5": ["11111", "10000", "10000", "11110", "00001", "00001", "11110"],
    "6": ["01110", "10000", "10000", "11110", "10001", "10001", "01110"],
    "7": ["11111", "00001", "00010", "00100", "01000", "01000", "01000"],
    "8": ["01110", "10001", "10001", "01110", "10001", "10001", "01110"],
    "9": ["01110", "10001", "10001", "01111", "00001", "00001", "01110"],
    "-": ["00000", "00000", "00000", "11111", "00000", "00000", "00000"],
    ":": ["00000", "00100", "00100", "00000", "00100", "00100", "00000"],
    ".": ["00000", "00000", "00000", "00000", "00000", "00100", "00100"],
    "/": ["00001", "00001", "00010", "00100", "01000", "10000", "10000"],
    " ": ["00000"] * 7,
}


def text_width(text, scale=1):
    return len(text) * 6 * scale


def draw_text(img, x, y, text, rgba=(20, 20, 20, 255), scale=1):
    for ch in text.upper():
        glyph = _FONT.get(ch, _FONT[" "])
        for gy, row in enumerate(glyph):
            for gx, bit in enumerate(row):
                if bit == "1":
                    fill_rect(img, x + gx * scale, y + gy * scale,
                              x + (gx + 1) * scale, y + (gy + 1) * scale, rgba)
        x += 6 * scale


def paste(dst, src, ox, oy):
    for y in range(src.h):
        for x in range(src.w):
            dst.put(ox + x, oy + y, src.get(x, y))
