#!/usr/bin/env python3
"""Deterministic text measurement and fixed-box layout checks."""
from __future__ import annotations

import os
from pathlib import Path
import re
import subprocess
from typing import Any

from PIL import ImageFont

DPI = 96
EMU = 914400


def norm_font(value: str) -> str:
    return re.sub(r"[^a-z0-9]", "", value.lower())


class FontResolver:
    def __init__(self) -> None:
        self.files: dict[str, str] = {}
        self.limitations: list[str] = []
        self._discover()
        self.cache: dict[tuple[str, int], Any] = {}

    def _add(self, path: str) -> None:
        candidate = Path(path)
        if candidate.suffix.lower() not in {".ttf", ".otf", ".ttc"} or not candidate.is_file():
            return
        self.files.setdefault(norm_font(candidate.stem), str(candidate))

    def _discover(self) -> None:
        try:
            completed = subprocess.run(["fc-list", "--format", "%{file}\n"], capture_output=True, text=True, timeout=12, check=False)
            if completed.returncode == 0:
                for line in completed.stdout.splitlines():
                    self._add(line.strip())
        except (OSError, subprocess.TimeoutExpired):
            pass
        roots: list[Path] = []
        if os.name == "nt" and os.environ.get("WINDIR"):
            roots.append(Path(os.environ["WINDIR"]) / "Fonts")
        else:
            roots.extend([Path("/usr/share/fonts"), Path("/usr/local/share/fonts"), Path.home() / ".fonts"])
            if os.sys.platform == "darwin":
                roots.extend([Path("/System/Library/Fonts"), Path("/Library/Fonts"), Path.home() / "Library/Fonts"])
        for root in roots:
            if not root.is_dir():
                continue
            for extension in ("*.ttf", "*.otf", "*.ttc"):
                for path in root.rglob(extension):
                    self._add(str(path))
        if not self.files:
            self.limitations.append("No usable system font files discovered; Pillow default bitmap metrics are an approximation.")

    def resolve(self, family: str, explicit: str | None = None) -> dict[str, Any]:
        if explicit:
            path = Path(explicit)
            if path.is_file():
                return {"requested": family, "path": str(path), "status": "explicit_file", "file_stem": path.stem}
        target = norm_font(family)
        path = self.files.get(target)
        if path is None:
            matches = [candidate for key, candidate in self.files.items() if target and (target in key or key in target)]
            path = sorted(matches)[0] if matches else None
        if path:
            return {"requested": family, "path": path, "status": "matched" if norm_font(Path(path).stem) == target else "family_alias_match", "file_stem": Path(path).stem}
        fallback = None
        for preferred in ("Arial", "LiberationSans", "NotoSans", "DejaVuSans", "FreeSans"):
            if self.files.get(norm_font(preferred)):
                fallback = self.files[norm_font(preferred)]
                break
        if fallback is None and self.files:
            fallback = sorted(self.files.values())[0]
        return {
            "requested": family,
            "path": fallback,
            "status": "fallback_font_file" if fallback else "pillow_default_metrics",
            "file_stem": Path(fallback).stem if fallback else None,
            "limitation": "Requested family was not resolved; measurement and renderer may use different fonts.",
        }

    def font(self, record: dict[str, Any], points: float) -> Any:
        pixels = max(1, round(points * DPI / 72))
        key = (record.get("path") or "default", pixels)
        if key not in self.cache:
            try:
                self.cache[key] = ImageFont.truetype(record["path"], pixels) if record.get("path") else ImageFont.load_default()
            except OSError as exc:
                self.cache[key] = ImageFont.load_default()
                record["status"] = "pillow_default_metrics"
                record["limitation"] = f"Font file could not be loaded; Pillow default metrics were used: {type(exc).__name__}: {exc}"
        return self.cache[key]


def text_width(text: str, font: Any) -> float:
    try:
        return float(font.getlength(text))
    except AttributeError:
        return float(font.getbbox(text or " ")[2])


def wrap_paragraph(text: str, font: Any, width_px: float) -> list[str]:
    """Greedy word wrap with deterministic character splitting for CJK/long tokens."""
    if not text:
        return [""]
    output: list[str] = []
    tokens = re.findall(r"\S+\s*|\s+", text)
    line = ""
    for token in tokens:
        candidate = line + token
        if line and text_width(candidate.rstrip(), font) > width_px:
            output.append(line.rstrip())
            line = token.lstrip()
        else:
            line = candidate
        while text_width(line.rstrip(), font) > width_px and len(line) > 1:
            left, right = 1, len(line)
            while left < right:
                middle = (left + right + 1) // 2
                if text_width(line[:middle].rstrip(), font) <= width_px:
                    left = middle
                else:
                    right = middle - 1
            output.append(line[:left].rstrip())
            line = line[left:].lstrip()
    if line or not output:
        output.append(line.rstrip())
    return output


def measure_text(text: str, box_in: list[float], points: float, floor: float, spacing: float,
                 family: str, resolver: FontResolver, autofit: bool = False,
                 font_file: str | None = None, margin_in: float = 0.06) -> dict[str, Any]:
    font_record = resolver.resolve(family, font_file)
    width_px = max(1.0, (box_in[2] - 2 * margin_in) * DPI)
    height_px = max(1.0, (box_in[3] - 2 * margin_in) * DPI)
    candidates = [points]
    if autofit:
        count = int(round((points - floor) * 2))
        candidates = [round(points - index * 0.5, 1) for index in range(max(0, count) + 1)]
        candidates = [size for size in candidates if size >= floor]
        if not candidates or candidates[-1] != floor:
            candidates.append(floor)
    attempts = []
    selected = None
    paragraphs = text.split("\n") if text else [""]
    for size in candidates:
        font = resolver.font(font_record, size)
        line_height = size * DPI / 72 * spacing
        lines: list[str] = []
        for paragraph in paragraphs:
            lines.extend(wrap_paragraph(paragraph, font, width_px))
        needed = len(lines) * line_height
        attempt = {"font_size_pt": size, "wrapped_line_count": len(lines), "required_height_in": round(needed / DPI + 2 * margin_in, 4)}
        attempts.append(attempt)
        if needed <= height_px + 0.01:
            selected = (size, lines, needed, line_height)
            break
    if selected is None:
        size = candidates[-1]
        font = resolver.font(font_record, size)
        line_height = size * DPI / 72 * spacing
        lines = []
        for paragraph in paragraphs:
            lines.extend(wrap_paragraph(paragraph, font, width_px))
        needed = len(lines) * line_height
        selected = (size, lines, needed, line_height)
    size, lines, needed, line_height = selected
    overflow = needed > height_px + 0.01
    return {
        "text": text,
        "box_in": box_in,
        "font": font_record,
        "requested_font_size_pt": points,
        "font_floor_pt": floor,
        "selected_font_size_pt": size,
        "line_spacing": spacing,
        "wrapped_line_count": len(lines),
        "required_height_in": round(needed / DPI + 2 * margin_in, 4),
        "available_height_in": box_in[3],
        "overflow": overflow,
        "overflow_in": round(max(0.0, needed / DPI + 2 * margin_in - box_in[3]), 4),
        "measurement_method": "Pillow ImageFont glyph metrics at 96 dpi with greedy wrapping; renderer line breaking can differ",
        "autofit": autofit,
        "attempts": attempts,
    }


def intersection_area(a: list[float], b: list[float]) -> float:
    width = max(0.0, min(a[0] + a[2], b[0] + b[2]) - max(a[0], b[0]))
    height = max(0.0, min(a[1] + a[3], b[1] + b[3]) - max(a[1], b[1]))
    return width * height


def box_inside(box: list[float], container: list[float], tolerance: float = 0.01) -> bool:
    return (box[0] >= container[0] - tolerance and box[1] >= container[1] - tolerance and
            box[0] + box[2] <= container[0] + container[2] + tolerance and
            box[1] + box[3] <= container[1] + container[3] + tolerance)


def aspect_fit(image_size: tuple[int, int], box: list[float]) -> list[float]:
    source_width, source_height = image_size
    if source_width <= 0 or source_height <= 0:
        raise ValueError("Image has invalid dimensions")
    scale = min(box[2] / source_width, box[3] / source_height)
    width, height = source_width * scale, source_height * scale
    return [round(box[0] + (box[2] - width) / 2, 5), round(box[1] + (box[3] - height) / 2, 5), round(width, 5), round(height, 5)]
