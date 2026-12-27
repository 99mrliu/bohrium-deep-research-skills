#!/usr/bin/env python3
"""Render generated series SVGs to deterministic PNG previews.

CairoSVG is used when installed. A small standard-library fallback renders the
subset emitted by ``series_renderer.py`` so the bundled example remains runnable
without third-party packages. The fallback is a preview renderer, not a general
SVG implementation.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import math
import re
import struct
import sys
import xml.etree.ElementTree as ET
import zlib
from pathlib import Path
from typing import Any

from typography import resolve_font


SVG_NS = "http://www.w3.org/2000/svg"
Q = lambda tag: f"{{{SVG_NS}}}{tag}"


def local(tag: str) -> str:
    return tag.rsplit("}", 1)[-1]


def color(value: str | None, default: tuple[int, int, int] = (0, 0, 0)) -> tuple[int, int, int]:
    value = (value or "").strip()
    named = {"black": (0, 0, 0), "white": (255, 255, 255), "red": (255, 0, 0),
             "green": (0, 128, 0), "blue": (0, 0, 255), "gray": (128, 128, 128),
             "grey": (128, 128, 128), "transparent": default}
    if value.lower() in named:
        return named[value.lower()]
    if value.startswith("#"):
        digits = value[1:]
        if len(digits) == 3:
            digits = "".join(ch * 2 for ch in digits)
        if len(digits) >= 6:
            return tuple(int(digits[i:i + 2], 16) for i in (0, 2, 4))  # type: ignore[return-value]
    match = re.fullmatch(r"rgb\(\s*(\d+)\s*,\s*(\d+)\s*,\s*(\d+)\s*\)", value)
    if match:
        return tuple(int(x) for x in match.groups())  # type: ignore[return-value]
    return default


FONT = {
    "A": ["01110", "10001", "10001", "11111", "10001", "10001", "10001"],
    "B": ["11110", "10001", "10001", "11110", "10001", "10001", "11110"],
    "C": ["01111", "10000", "10000", "10000", "10000", "10000", "01111"],
    "D": ["11110", "10001", "10001", "10001", "10001", "10001", "11110"],
    "E": ["11111", "10000", "10000", "11110", "10000", "10000", "11111"],
    "F": ["11111", "10000", "10000", "11110", "10000", "10000", "10000"],
    "G": ["01111", "10000", "10000", "10111", "10001", "10001", "01111"],
    "H": ["10001", "10001", "10001", "11111", "10001", "10001", "10001"],
    "I": ["11111", "00100", "00100", "00100", "00100", "00100", "11111"],
    "J": ["00111", "00010", "00010", "00010", "10010", "10010", "01100"],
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
    "W": ["10001", "10001", "10001", "10101", "10101", "10101", "01010"],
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
    ".": ["00000", "00000", "00000", "00000", "00000", "00110", "00110"],
    ",": ["00000", "00000", "00000", "00000", "00110", "00110", "00100"],
    ":": ["00000", "00110", "00110", "00000", "00110", "00110", "00000"],
    ";": ["00000", "00110", "00110", "00000", "00110", "00110", "00100"],
    "-": ["00000", "00000", "00000", "11111", "00000", "00000", "00000"],
    "+": ["00000", "00100", "00100", "11111", "00100", "00100", "00000"],
    "/": ["00001", "00010", "00010", "00100", "01000", "01000", "10000"],
    "(": ["00010", "00100", "01000", "01000", "01000", "00100", "00010"],
    ")": ["01000", "00100", "00010", "00010", "00010", "00100", "01000"],
    "[": ["01110", "01000", "01000", "01000", "01000", "01000", "01110"],
    "]": ["01110", "00010", "00010", "00010", "00010", "00010", "01110"],
    "!": ["00100", "00100", "00100", "00100", "00100", "00000", "00100"],
    "?": ["01110", "10001", "00001", "00010", "00100", "00000", "00100"],
    "'": ["00100", "00100", "00000", "00000", "00000", "00000", "00000"],
    " ": ["00000"] * 7,
    "a": ["00000", "00000", "01110", "00001", "01111", "10001", "01111"],
    "b": ["10000", "10000", "10110", "11001", "10001", "10001", "11110"],
    "c": ["00000", "00000", "01111", "10000", "10000", "10000", "01111"],
    "d": ["00001", "00001", "01101", "10011", "10001", "10001", "01111"],
    "e": ["00000", "00000", "01110", "10001", "11111", "10000", "01111"],
    "f": ["00110", "01001", "01000", "11100", "01000", "01000", "01000"],
    "g": ["00000", "01111", "10001", "10001", "01111", "00001", "01110"],
    "h": ["10000", "10000", "10110", "11001", "10001", "10001", "10001"],
    "i": ["00100", "00000", "01100", "00100", "00100", "00100", "01110"],
    "j": ["00010", "00000", "00110", "00010", "00010", "10010", "01100"],
    "k": ["10000", "10000", "10010", "10100", "11000", "10100", "10010"],
    "l": ["01100", "00100", "00100", "00100", "00100", "00100", "01110"],
    "m": ["00000", "00000", "11010", "10101", "10101", "10101", "10101"],
    "n": ["00000", "00000", "10110", "11001", "10001", "10001", "10001"],
    "o": ["00000", "00000", "01110", "10001", "10001", "10001", "01110"],
    "p": ["00000", "11110", "10001", "10001", "11110", "10000", "10000"],
    "q": ["00000", "01111", "10001", "10001", "01111", "00001", "00001"],
    "r": ["00000", "00000", "10110", "11001", "10000", "10000", "10000"],
    "s": ["00000", "00000", "01111", "10000", "01110", "00001", "11110"],
    "t": ["01000", "01000", "11100", "01000", "01000", "01001", "00110"],
    "u": ["00000", "00000", "10001", "10001", "10001", "10011", "01101"],
    "v": ["00000", "00000", "10001", "10001", "10001", "01010", "00100"],
    "w": ["00000", "00000", "10001", "10001", "10101", "10101", "01010"],
    "x": ["00000", "00000", "10001", "01010", "00100", "01010", "10001"],
    "y": ["00000", "10001", "10001", "10001", "01111", "00001", "01110"],
    "z": ["00000", "00000", "11111", "00010", "00100", "01000", "11111"],
}


class Raster:
    def __init__(self, width: int, height: int, background: tuple[int, int, int]):
        self.width, self.height = width, height
        self.pixels = bytearray(bytes(background) * (width * height))
        self.font_records: list[dict[str, Any]] = []

    def pixel(self, x: int, y: int, rgb: tuple[int, int, int]) -> None:
        if 0 <= x < self.width and 0 <= y < self.height:
            offset = (y * self.width + x) * 3
            self.pixels[offset:offset + 3] = bytes(rgb)

    def rect(self, x: float, y: float, w: float, h: float, rgb: tuple[int, int, int]) -> None:
        x0, y0 = max(0, math.floor(x)), max(0, math.floor(y))
        x1, y1 = min(self.width, math.ceil(x + w)), min(self.height, math.ceil(y + h))
        row = bytes(rgb) * max(0, x1 - x0)
        for yy in range(y0, y1):
            offset = (yy * self.width + x0) * 3
            self.pixels[offset:offset + len(row)] = row

    def ellipse(self, cx: float, cy: float, rx: float, ry: float, rgb: tuple[int, int, int]) -> None:
        if rx <= 0 or ry <= 0:
            return
        for yy in range(max(0, math.floor(cy - ry)), min(self.height, math.ceil(cy + ry)) + 1):
            for xx in range(max(0, math.floor(cx - rx)), min(self.width, math.ceil(cx + rx)) + 1):
                if ((xx + 0.5 - cx) / rx) ** 2 + ((yy + 0.5 - cy) / ry) ** 2 <= 1:
                    self.pixel(xx, yy, rgb)

    def line(self, x1: float, y1: float, x2: float, y2: float, width: float, rgb: tuple[int, int, int]) -> None:
        distance = math.hypot(x2 - x1, y2 - y1)
        steps = max(1, int(distance * 2))
        radius = max(0.5, width / 2)
        for index in range(steps + 1):
            t = index / steps
            self.ellipse(x1 + (x2 - x1) * t, y1 + (y2 - y1) * t, radius, radius, rgb)

    def polygon(self, points: list[tuple[float, float]], rgb: tuple[int, int, int]) -> None:
        if not points:
            return
        min_y = max(0, math.floor(min(y for _, y in points)))
        max_y = min(self.height - 1, math.ceil(max(y for _, y in points)))
        for yy in range(min_y, max_y + 1):
            intersections: list[float] = []
            for (x1, y1), (x2, y2) in zip(points, points[1:] + points[:1]):
                if (y1 <= yy + 0.5 < y2) or (y2 <= yy + 0.5 < y1):
                    intersections.append(x1 + (yy + 0.5 - y1) * (x2 - x1) / (y2 - y1))
            intersections.sort()
            for left, right in zip(intersections[::2], intersections[1::2]):
                self.rect(left, yy, right - left, 1, rgb)

    def text(self, x: float, y: float, value: str, size: float, rgb: tuple[int, int, int], anchor: str,
             font_path: str | None = None, requested_family: str = "", resolved_family: str = "") -> None:
        if font_path:
            try:
                from PIL import Image, ImageDraw, ImageFont  # type: ignore
            except ImportError:
                font_path = None
            else:
                font = ImageFont.truetype(font_path, max(1, round(size)))
                bbox = font.getbbox(value)
                image = Image.new("RGBA", (max(1, math.ceil(font.getlength(value)) + 6), bbox[3] - bbox[1] + 6))
                ImageDraw.Draw(image).text((3 - bbox[0], 3 - bbox[1]), value, font=font, fill=rgb + (255,))
                if anchor == "middle":
                    x -= image.width / 2
                elif anchor == "end":
                    x -= image.width
                left, top = round(x), round(y - size * 0.82)
                data = image.tobytes()
                for yy in range(image.height):
                    for xx in range(image.width):
                        offset = (yy * image.width + xx) * 4
                        alpha = data[offset + 3]
                        if not alpha:
                            continue
                        px, py = left + xx, top + yy
                        if 0 <= px < self.width and 0 <= py < self.height:
                            target = (py * self.width + px) * 3
                            for channel in range(3):
                                self.pixels[target + channel] = round(
                                    (data[offset + channel] * alpha + self.pixels[target + channel] * (255 - alpha)) / 255)
                self.font_records.append({"requested_family": requested_family, "resolved_family": resolved_family,
                                          "font_file": font_path, "size": size, "renderer": "pillow-truetype"})
                return
        self.font_records.append({"requested_family": requested_family, "resolved_family": resolved_family,
                                  "font_file": None, "size": size, "renderer": "bitmap-preview"})
        scale = max(1.0, size / 10.0)
        char_w, gap = 6 * scale, scale
        total = len(value) * char_w - gap
        if anchor == "middle":
            x -= total / 2
        elif anchor == "end":
            x -= total
        top = y - size * 0.78
        for char in value:
            char = {"—": "-", "–": "-"}.get(char, char)
            glyph = FONT.get(char, FONT["?"])
            for row, bits in enumerate(glyph):
                for col, bit in enumerate(bits):
                    if bit == "1":
                        self.rect(x + col * scale, top + row * scale, scale, scale, rgb)
            x += char_w + gap

    def png(self) -> bytes:
        def chunk(kind: bytes, payload: bytes) -> bytes:
            return (struct.pack(">I", len(payload)) + kind + payload
                    + struct.pack(">I", zlib.crc32(kind + payload) & 0xFFFFFFFF))
        rows = b"".join(b"\x00" + self.pixels[y * self.width * 3:(y + 1) * self.width * 3]
                        for y in range(self.height))
        return (b"\x89PNG\r\n\x1a\n"
                + chunk(b"IHDR", struct.pack(">IIBBBBB", self.width, self.height, 8, 2, 0, 0, 0))
                + chunk(b"IDAT", zlib.compress(rows, 9)) + chunk(b"IEND", b""))


def style_of(element: ET.Element, inherited: dict[str, str]) -> dict[str, str]:
    result = dict(inherited)
    for key in ("fill", "stroke", "stroke-width", "font-size", "font-family", "font-weight", "text-anchor"):
        if element.get(key):
            result[key] = element.get(key)  # type: ignore[assignment]
    for declaration in (element.get("style") or "").split(";"):
        if ":" in declaration:
            key, value = declaration.split(":", 1)
            result[key.strip()] = value.strip()
    return result


def rounded_rect_points(x: float, y: float, width: float, height: float, radius: float) -> list[tuple[float, float]]:
    radius = max(0.0, min(radius, width / 2, height / 2))
    points: list[tuple[float, float]] = []
    corners = [(x + width - radius, y + radius, -90),
               (x + width - radius, y + height - radius, 0),
               (x + radius, y + height - radius, 90),
               (x + radius, y + radius, 180)]
    for cx, cy, start in corners:
        for step in range(9):
            angle = math.radians(start + 90 * step / 8)
            points.append((cx + radius * math.cos(angle), cy + radius * math.sin(angle)))
    return points


def flatten_path(value: str, ox: float, oy: float, sx: float, sy: float) -> list[list[tuple[float, float]]]:
    """Flatten the common SVG path commands into deterministic polylines.

    Arc commands are rejected rather than silently omitted. Callers must use
    CairoSVG or convert arcs to cubic segments when the fallback is selected.
    """
    tokens = re.findall(r"[AaCcHhLlMmQqSsTtVvZz]|[-+]?(?:\d*\.\d+|\d+\.?)(?:[eE][-+]?\d+)?", value)
    if not tokens:
        return []
    index, command = 0, ""
    current = (0.0, 0.0)
    start = current
    last_control: tuple[float, float] | None = None
    previous_command = ""
    paths: list[list[tuple[float, float]]] = []
    path: list[tuple[float, float]] = []

    def point(x: float, y: float) -> tuple[float, float]:
        return ox + x * sx, oy + y * sy

    def take() -> float:
        nonlocal index
        if index >= len(tokens) or re.fullmatch(r"[A-Za-z]", tokens[index]):
            raise ValueError(f"path is missing coordinates near {tokens[index - 1] if index else 'start'}")
        result = float(tokens[index])
        index += 1
        return result

    def emit(target: tuple[float, float]) -> None:
        nonlocal current
        if not path:
            path.append(point(*current))
        current = target
        path.append(point(*target))

    while index < len(tokens):
        if re.fullmatch(r"[A-Za-z]", tokens[index]):
            command = tokens[index]
            index += 1
        elif not command:
            raise ValueError("path must start with a command")
        relative = command.islower()
        base = current
        if command in "Mm":
            x, y = take(), take()
            target = (base[0] + x, base[1] + y) if relative else (x, y)
            if path:
                paths.append(path)
            path = []
            current = start = target
            last_control, previous_command = None, command
            continue
        if command in "Zz":
            if path:
                path.append(point(*start))
                paths.append(path)
            current = start
            path, last_control, previous_command = [], None, command
            command = ""
            continue
        if command in "Ll":
            x, y = take(), take()
            emit((base[0] + x, base[1] + y) if relative else (x, y))
        elif command in "Hh":
            x = take()
            emit((base[0] + x if relative else x, base[1]))
        elif command in "Vv":
            y = take()
            emit((base[0], base[1] + y if relative else y))
        elif command in "Cc":
            coords = [take() for _ in range(6)]
            if relative:
                coords = [coords[0] + base[0], coords[1] + base[1], coords[2] + base[0],
                          coords[3] + base[1], coords[4] + base[0], coords[5] + base[1]]
            c1, c2, target = (coords[0], coords[1]), (coords[2], coords[3]), (coords[4], coords[5])
            p0 = current
            for step in range(1, 25):
                t = step / 24
                u = 1 - t
                emit((u ** 3 * p0[0] + 3 * u * u * t * c1[0] + 3 * u * t * t * c2[0] + t ** 3 * target[0],
                      u ** 3 * p0[1] + 3 * u * u * t * c1[1] + 3 * u * t * t * c2[1] + t ** 3 * target[1]))
            last_control = c2
        elif command in "Ss":
            coords = [take() for _ in range(4)]
            if relative:
                coords = [coords[0] + base[0], coords[1] + base[1], coords[2] + base[0], coords[3] + base[1]]
            c1 = (2 * base[0] - last_control[0], 2 * base[1] - last_control[1]) if last_control is not None and previous_command.lower() in {"c", "s"} else base
            c2, target = (coords[0], coords[1]), (coords[2], coords[3])
            p0 = current
            for step in range(1, 25):
                t, u = step / 24, 1 - step / 24
                emit((u ** 3 * p0[0] + 3 * u * u * t * c1[0] + 3 * u * t * t * c2[0] + t ** 3 * target[0],
                      u ** 3 * p0[1] + 3 * u * u * t * c1[1] + 3 * u * t * t * c2[1] + t ** 3 * target[1]))
            last_control = c2
        elif command in "Qq":
            coords = [take() for _ in range(4)]
            if relative:
                coords = [coords[0] + base[0], coords[1] + base[1], coords[2] + base[0], coords[3] + base[1]]
            control, target = (coords[0], coords[1]), (coords[2], coords[3])
            p0 = current
            for step in range(1, 25):
                t, u = step / 24, 1 - step / 24
                emit((u * u * p0[0] + 2 * u * t * control[0] + t * t * target[0],
                      u * u * p0[1] + 2 * u * t * control[1] + t * t * target[1]))
            last_control = control
        elif command in "Tt":
            x, y = take(), take()
            target = (base[0] + x, base[1] + y) if relative else (x, y)
            control = base
            if previous_command.lower() in {"q", "t"} and last_control is not None:
                control = (2 * base[0] - last_control[0], 2 * base[1] - last_control[1])
            p0 = current
            for step in range(1, 25):
                t, u = step / 24, 1 - step / 24
                emit((u * u * p0[0] + 2 * u * t * control[0] + t * t * target[0],
                      u * u * p0[1] + 2 * u * t * control[1] + t * t * target[1]))
            last_control = control
        else:
            raise ValueError(f"unsupported SVG path command {command!r}; use CairoSVG or convert arcs to cubic curves")
        previous_command = command
    if path:
        paths.append(path)
    return paths


def css_classes(root: ET.Element) -> dict[str, dict[str, str]]:
    classes: dict[str, dict[str, str]] = {}
    for node in root.iter():
        if local(node.tag) != "style":
            continue
        for selector, body in re.findall(r"\.([\w-]+)\s*\{([^}]*)\}", node.text or ""):
            declarations = {key.strip(): value.strip() for key, value in
                            (item.split(":", 1) for item in body.split(";") if ":" in item)}
            classes.setdefault(selector, {}).update(declarations)
    return classes


def assert_fallback_supported(root: ET.Element) -> None:
    unsupported = {"linearGradient", "radialGradient", "filter", "clipPath", "mask", "pattern", "foreignObject"}
    for element in root.iter():
        if local(element.tag) in unsupported or element.get("transform"):
            raise ValueError(f"SVG feature {local(element.tag)}/transform requires CairoSVG; refusing an unfaithful fallback")


def num(value: str | None, default: float = 0.0) -> float:
    try:
        return float(re.sub(r"px$", "", value or ""))
    except ValueError:
        return default


def inspect_svg_fonts(source: Path) -> list[dict[str, Any]]:
    """Resolve every text face used by an SVG, including symbol descendants."""
    root = ET.parse(source).getroot()
    classes = css_classes(root)
    css_vars: dict[str, str] = {}
    for node in root.iter():
        if local(node.tag) == "style":
            css_vars.update({key: value.strip() for key, value in
                             re.findall(r"(--[\w-]+)\s*:\s*([^;}]+)", node.text or "")})
    requirements: dict[tuple[str, str], dict[str, Any]] = {}

    def walk(element: ET.Element, inherited: dict[str, str]) -> None:
        tag = local(element.tag)
        if tag in {"style", "title", "desc"}:
            return
        style = style_of(element, inherited)
        for class_name in element.get("class", "").split():
            style.update(classes.get(class_name, {}))
        for key, value in list(style.items()):
            style[key] = re.sub(r"var\((--[\w-]+)\)", lambda match: css_vars.get(match.group(1), match.group(0)), value)
        if tag == "text":
            family = style.get("font-family", "sans-serif").split(",")[0].strip(" '\"")
            weight = style.get("font-weight", "400")
            key = (family, weight)
            record = requirements.setdefault(key, {"family": family, "weight": weight, "text": ""})
            record["text"] += "".join(element.itertext())
        for child in list(element):
            walk(child, style)

    walk(root, {})
    return [resolve_font(record["family"], record["weight"], record["text"])
            for record in requirements.values()]


def fallback_render(source: Path, target: Path) -> tuple[int, int, list[dict[str, Any]], list[str]]:
    root = ET.parse(source).getroot()
    width, height = int(num(root.get("width"))), int(num(root.get("height")))
    background = color(next((el.get("fill") for el in root if local(el.tag) == "rect"), "#FFFFFF"), (255, 255, 255))
    raster = Raster(width, height, background)
    ids = {el.get("id"): el for el in root.iter() if el.get("id")}
    classes = css_classes(root)
    assert_fallback_supported(root)
    font_cache: dict[tuple[str, str], dict[str, Any]] = {}
    css_vars: dict[str, str] = {}
    for node in root.iter():
        if local(node.tag) == "style":
            css_vars.update({key: value.strip() for key, value in
                             re.findall(r"(--[\w-]+)\s*:\s*([^;}]+)", node.text or "")})

    def draw(element: ET.Element, inherited: dict[str, str], ox: float = 0, oy: float = 0,
             sx: float = 1, sy: float = 1) -> None:
        tag = local(element.tag)
        if tag in {"defs", "style", "title", "desc", "marker", "clipPath", "mask", "pattern"}:
            return
        style = style_of(element, inherited)
        for class_name in element.get("class", "").split():
            style.update(classes.get(class_name, {}))
        for key, value in list(style.items()):
            style[key] = re.sub(r"var\((--[\w-]+)\)", lambda match: css_vars.get(match.group(1), match.group(0)), value)
        fill = color(style.get("fill"), (0, 0, 0))
        stroke = color(style.get("stroke"), (0, 0, 0))
        stroke_width = num(style.get("stroke-width"), 1) * (sx + sy) / 2
        if tag == "rect":
            x, y = ox + num(element.get("x")) * sx, oy + num(element.get("y")) * sy
            w, h = num(element.get("width")) * sx, num(element.get("height")) * sy
            rx = num(element.get("rx")) * sx
            ry = num(element.get("ry", element.get("rx"))) * sy
            points = rounded_rect_points(x, y, w, h, min(rx, ry)) if rx > 0 and ry > 0 else []
            if style.get("fill", "none").lower() != "none":
                if points:
                    raster.polygon(points, fill)
                else:
                    raster.rect(x, y, w, h, fill)
            if style.get("stroke", "none").lower() != "none":
                outline = points or [(x, y), (x + w, y), (x + w, y + h), (x, y + h)]
                for (x1, y1), (x2, y2) in zip(outline, outline[1:] + outline[:1]):
                    raster.line(x1, y1, x2, y2, stroke_width, stroke)
        elif tag in {"circle", "ellipse"}:
            cx = ox + num(element.get("cx")) * sx
            cy = oy + num(element.get("cy")) * sy
            rx = num(element.get("r", element.get("rx"))) * sx
            ry = num(element.get("r", element.get("ry"))) * sy
            if style.get("fill", "none").lower() != "none":
                raster.ellipse(cx, cy, rx, ry, fill)
            if style.get("stroke", "none").lower() != "none":
                raster.ellipse(cx, cy, rx + stroke_width / 2, ry + stroke_width / 2, stroke)
                raster.ellipse(cx, cy, max(0, rx - stroke_width / 2), max(0, ry - stroke_width / 2), fill)
        elif tag == "line":
            x1, y1 = ox + num(element.get("x1")) * sx, oy + num(element.get("y1")) * sy
            x2, y2 = ox + num(element.get("x2")) * sx, oy + num(element.get("y2")) * sy
            raster.line(x1, y1, x2, y2, stroke_width, stroke)
            if element.get("marker-end"):
                angle = math.atan2(y2 - y1, x2 - x1)
                length = stroke_width * 3
                raster.polygon([(x2, y2),
                                (x2 - length * math.cos(angle - 0.45), y2 - length * math.sin(angle - 0.45)),
                                (x2 - length * math.cos(angle + 0.45), y2 - length * math.sin(angle + 0.45))], stroke)
        elif tag == "polygon":
            values = [float(x) for x in re.findall(r"[-+]?(?:\d*\.\d+|\d+)", element.get("points", ""))]
            points = [(ox + values[i] * sx, oy + values[i + 1] * sy) for i in range(0, len(values) - 1, 2)]
            if style.get("fill", "none").lower() != "none":
                raster.polygon(points, fill)
            if style.get("stroke", "none").lower() != "none":
                for (x1, y1), (x2, y2) in zip(points, points[1:] + points[:1]):
                    raster.line(x1, y1, x2, y2, stroke_width, stroke)
        elif tag == "path":
            paths = flatten_path(element.get("d", ""), ox, oy, sx, sy)
            if style.get("fill", "none").lower() != "none":
                for subpath in paths:
                    raster.polygon(subpath, fill)
            if style.get("stroke", "none").lower() != "none":
                for subpath in paths:
                    for (x1, y1), (x2, y2) in zip(subpath, subpath[1:]):
                        raster.line(x1, y1, x2, y2, stroke_width, stroke)
        elif tag == "text":
            family = style.get("font-family", "sans-serif").split(",")[0].strip(" '\"")
            weight = style.get("font-weight", "400")
            key = (family, weight)
            if key not in font_cache:
                font_cache[key] = resolve_font(family, weight)
            raster.text(ox + num(element.get("x")) * sx, oy + num(element.get("y")) * sy,
                        "".join(element.itertext()), num(style.get("font-size"), 16) * sy,
                        fill, style.get("text-anchor", "start"), font_cache[key].get("font_file"),
                        family, font_cache[key].get("resolved_family") or "")
        elif tag == "use":
            href = element.get("href") or ""
            symbol = ids.get(href[1:]) if href.startswith("#") else None
            if symbol is not None:
                view_box = [float(x) for x in symbol.get("viewBox", "0 0 100 100").replace(",", " ").split()]
                usx = num(element.get("width"), view_box[2]) / view_box[2]
                usy = num(element.get("height"), view_box[3]) / view_box[3]
                ux = ox + num(element.get("x")) * sx
                uy = oy + num(element.get("y")) * sy
                for child in list(symbol):
                    draw(child, style, ux, uy, sx * usx, sy * usy)
            return
        for child in list(element):
            draw(child, style, ox, oy, sx, sy)

    draw(root, {})
    target.write_bytes(raster.png())
    fonts = list(font_cache.values())
    renderers = sorted({record["renderer"] for record in raster.font_records})
    return width, height, fonts, renderers


def render_one(source: Path, target: Path, backend: str) -> dict[str, Any]:
    font_resolution = inspect_svg_fonts(source)
    if backend in {"auto", "cairosvg"}:
        try:
            import cairosvg  # type: ignore
        except ImportError:
            if backend == "cairosvg":
                raise ValueError("CairoSVG backend requested but not installed")
        else:
            cairosvg.svg2png(url=str(source), write_to=str(target))
            root = ET.parse(source).getroot()
            return {"source": str(source), "output": str(target), "backend": "cairosvg",
                    "width": int(num(root.get("width"))), "height": int(num(root.get("height"))),
                    "font_resolution": font_resolution,
                    "font_evidence_scope": "fontconfig selection and glyph coverage; Cairo performs rasterization",
                    "sha256": hashlib.sha256(target.read_bytes()).hexdigest()}
    width, height, fonts, text_renderers = fallback_render(source, target)
    return {"source": str(source), "output": str(target), "backend": "python-stdlib",
            "width": width, "height": height, "sha256": hashlib.sha256(target.read_bytes()).hexdigest(),
            "font_resolution": font_resolution or fonts,
            "fallback_font_resolution": fonts,
            "text_renderers": text_renderers}


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("svgs", type=Path, nargs="+")
    parser.add_argument("--output-dir", type=Path, required=True)
    parser.add_argument("--backend", choices=("auto", "cairosvg", "python"), default="auto")
    parser.add_argument("--report", type=Path)
    parser.add_argument("--style", type=Path, help="optional style_config.json for actual font-resolution evidence")
    parser.add_argument("--require-font-match", action="store_true", help="fail if fontconfig cannot confirm the declared family")
    args = parser.parse_args(argv)
    try:
        args.output_dir.mkdir(parents=True, exist_ok=True)
        font_contract = None
        if args.style:
            style = json.loads(args.style.read_text(encoding="utf-8"))
            family = style["typography"]["family"]
            font_contract = resolve_font(family)
            if args.require_font_match and not font_contract["matched"]:
                raise ValueError(f"declared font {family!r} is not available; resolved={font_contract['resolved_family']!r}")
        if args.require_font_match:
            for source in args.svgs:
                for requirement in inspect_svg_fonts(source):
                    if not requirement.get("matched"):
                        raise ValueError(
                            f"rendered font {requirement.get('requested_family')!r} is not available; "
                            f"resolved={requirement.get('resolved_family')!r}")
                    if not requirement.get("glyphs_match"):
                        raise ValueError(
                            f"rendered font {requirement.get('requested_family')!r} has missing glyphs: "
                            f"{requirement.get('missing_glyphs')}")
        records = [render_one(path, args.output_dir / f"{path.stem}.png", args.backend) for path in args.svgs]
        report = {"status": "complete", "backend": args.backend, "files": records, "font_contract": font_contract}
        if args.report:
            args.report.parent.mkdir(parents=True, exist_ok=True)
            args.report.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        print(json.dumps({"status": "complete", "files": len(records), "backend": args.backend}))
        return 0
    except (ValueError, OSError, ET.ParseError) as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
