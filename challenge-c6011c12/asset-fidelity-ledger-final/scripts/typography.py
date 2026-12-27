#!/usr/bin/env python3
"""Shared fontconfig resolution, glyph coverage and deterministic text metrics."""
from __future__ import annotations

import hashlib
import re
import shutil
import subprocess
from pathlib import Path
from typing import Any


GENERIC_FAMILIES = {"sans-serif", "serif", "monospace", "system-ui", "sans", "cursive", "fantasy"}


def _charset_ranges(value: str) -> list[tuple[int, int]]:
    ranges: list[tuple[int, int]] = []
    for token in value.split():
        match = re.fullmatch(r"([0-9a-fA-F]+)(?:-([0-9a-fA-F]+))?", token)
        if match:
            start = int(match.group(1), 16)
            ranges.append((start, int(match.group(2), 16) if match.group(2) else start))
    return ranges


def _missing_glyphs(text: str, charset: str) -> list[str] | None:
    ranges = _charset_ranges(charset)
    if not ranges:
        return None
    missing: list[str] = []
    for char in sorted(set(text), key=ord):
        if char.isspace():
            continue
        point = ord(char)
        if not any(start <= point <= end for start, end in ranges):
            missing.append(f"U+{point:04X} {char}")
    return missing


def resolve_font(family: str, weight: str = "400", text: str = "") -> dict[str, Any]:
    """Resolve one concrete font file and verify coverage for every requested glyph."""
    generic = family.strip().lower() in GENERIC_FAMILIES
    result: dict[str, Any] = {
        "requested_family": family,
        "requested_weight": weight,
        "resolved_family": None,
        "font_file": None,
        "font_sha256": None,
        "matched": False,
        "family_match": False,
        "generic_alias": generic,
        "fontconfig_available": False,
        "glyph_coverage_verified": False,
        "missing_glyphs": None,
        "glyphs_match": False,
    }
    executable = shutil.which("fc-match")
    if not executable:
        return result
    result["fontconfig_available"] = True
    style = "Bold" if weight in {"600", "700", "800", "900", "bold"} else "Regular"
    try:
        completed = subprocess.run(
            [executable, "-f", "%{family}\n%{file}\n", f"{family}:style={style}"],
            text=True, capture_output=True, check=False, timeout=5)
    except (OSError, subprocess.SubprocessError):
        return result
    if completed.returncode != 0:
        return result
    lines = completed.stdout.splitlines()
    if len(lines) < 2 or not lines[1].strip():
        return result
    font_file = Path(lines[1].strip())
    result["resolved_family"], result["font_file"] = lines[0].strip(), str(font_file)
    families = [item.strip().casefold() for item in lines[0].split(",")]
    result["family_match"] = generic or family.strip().casefold() in families
    result["matched"] = result["family_match"]
    if font_file.is_file():
        result["font_sha256"] = hashlib.sha256(font_file.read_bytes()).hexdigest()
        query = shutil.which("fc-query")
        if query:
            try:
                charset_result = subprocess.run(
                    [query, "-f", "%{charset}\n", str(font_file)],
                    text=True, capture_output=True, check=False, timeout=5)
            except (OSError, subprocess.SubprocessError):
                charset_result = None
            if charset_result is not None and charset_result.returncode == 0:
                missing = _missing_glyphs(text, charset_result.stdout)
                if missing is not None:
                    result["glyph_coverage_verified"] = True
                    result["missing_glyphs"] = missing
                    result["glyphs_match"] = not missing
    return result


def measure_text(value: str, size: float, family: str, weight: str = "400") -> dict[str, Any]:
    """Measure text with the resolved TrueType face, or use a safe glyph envelope."""
    font = resolve_font(family, weight, value)
    result: dict[str, Any] = {
        "text": value,
        "size": size,
        "method": "conservative_glyph_envelope",
        "width": len(value) * size,
        "font_file": font.get("font_file"),
        "font_sha256": font.get("font_sha256"),
        "missing_glyphs": font.get("missing_glyphs"),
    }
    if font.get("missing_glyphs"):
        raise ValueError(f"font {family!r} is missing glyphs: {', '.join(font['missing_glyphs'])}")
    if font.get("font_file"):
        try:
            from PIL import ImageFont  # type: ignore
        except ImportError:
            pass
        else:
            face = ImageFont.truetype(font["font_file"], max(1, round(size)))
            result["width"] = float(face.getlength(value))
            result["method"] = "pillow-truetype-advance"
    return result
