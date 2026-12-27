#!/usr/bin/env python3
"""Shared, dependency-free (except Pillow) raster plan utilities."""
from __future__ import annotations

import hashlib
import json
import math
import os
from functools import lru_cache
from pathlib import Path
from typing import Any, Iterable

from PIL import Image, ImageFont


class PlanError(ValueError):
    """An input or layout cannot be fulfilled without violating the plan."""


def _unique_object(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    out: dict[str, Any] = {}
    for key, value in pairs:
        if key in out:
            raise PlanError(f"duplicate JSON key: {key!r}")
        out[key] = value
    return out


def load_json(path: str | Path) -> Any:
    with Path(path).open("r", encoding="utf-8") as handle:
        return json.load(handle, object_pairs_hook=_unique_object)


def dump_json(path: str | Path, value: Any) -> None:
    target = Path(path)
    target.parent.mkdir(parents=True, exist_ok=True)
    temporary = target.with_name(target.name + ".tmp")
    with temporary.open("w", encoding="utf-8", newline="\n") as handle:
        json.dump(value, handle, ensure_ascii=False, indent=2, allow_nan=False)
        handle.write("\n")
    os.replace(temporary, target)


def sha256_file(path: str | Path) -> str:
    digest = hashlib.sha256()
    with Path(path).open("rb") as handle:
        for block in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def text_sha256(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def codepoints(text: str) -> list[str]:
    return [f"U+{ord(char):04X}" for char in text]


def resolve_path(plan_path: str | Path, value: str | Path) -> Path:
    path = Path(value).expanduser()
    if not path.is_absolute():
        path = Path(plan_path).resolve().parent / path
    return path.resolve()


def as_rect(value: Any, name: str = "rectangle") -> tuple[int, int, int, int]:
    if not isinstance(value, (list, tuple)) or len(value) != 4:
        raise PlanError(f"{name} must be [x0, y0, x1, y1]")
    if any(isinstance(v, bool) or not isinstance(v, (int, float)) for v in value):
        raise PlanError(f"{name} coordinates must be finite numbers")
    if any(not math.isfinite(float(v)) for v in value):
        raise PlanError(f"{name} coordinates must be finite")
    x0, y0, x1, y1 = (int(round(float(v))) for v in value)
    if x1 <= x0 or y1 <= y0:
        raise PlanError(f"{name} is empty")
    return x0, y0, x1, y1


def rect_intersection(a: Iterable[int], b: Iterable[int]) -> tuple[int, int, int, int] | None:
    ax0, ay0, ax1, ay1 = a
    bx0, by0, bx1, by1 = b
    x0, y0 = max(ax0, bx0), max(ay0, by0)
    x1, y1 = min(ax1, bx1), min(ay1, by1)
    return (x0, y0, x1, y1) if x1 > x0 and y1 > y0 else None


def rect_within(inner: Iterable[int], outer: Iterable[int]) -> bool:
    ix0, iy0, ix1, iy1 = inner
    ox0, oy0, ox1, oy1 = outer
    return ix0 >= ox0 and iy0 >= oy0 and ix1 <= ox1 and iy1 <= oy1


def expand_rect(rect: Iterable[int], amount: int) -> tuple[int, int, int, int]:
    x0, y0, x1, y1 = rect
    return x0 - amount, y0 - amount, x1 + amount, y1 + amount


def open_raster(path: str | Path) -> Image.Image:
    with Image.open(path) as image:
        image.load()
        if image.mode not in ("RGB", "RGBA"):
            raise PlanError(f"{path}: only RGB and RGBA source images are supported")
        return image.copy()


def validate_text(value: Any, field: str) -> str:
    if not isinstance(value, str) or not value:
        raise PlanError(f"{field} must be a non-empty string")
    if "\x00" in value or "\r" in value:
        raise PlanError(f"{field} contains unsupported NUL or carriage return")
    if any(0xD800 <= ord(char) <= 0xDFFF for char in value):
        raise PlanError(f"{field} contains an unpaired surrogate")
    for paragraph in value.split("\n"):
        if paragraph and paragraph[-1].isspace():
            raise PlanError(f"{field}: trailing whitespace is ambiguous; put it in the exact text only if supported")
        if paragraph and paragraph[0].isspace():
            raise PlanError(f"{field}: leading whitespace is ambiguous; use alignment instead")
    return value


def selected_text(label: dict[str, Any], default_mode: str) -> tuple[str, str, list[str]]:
    mode = label.get("language_mode", default_mode)
    if mode not in ("zh", "en", "bilingual"):
        raise PlanError(f"label {label.get('id')!r}: invalid language_mode {mode!r}")
    texts = label.get("text")
    if not isinstance(texts, dict):
        raise PlanError(f"label {label.get('id')!r}: text must be an object with zh/en strings")
    order = label.get("language_order", ["zh", "en"])
    if mode == "bilingual":
        if order not in (["zh", "en"], ["en", "zh"]):
            raise PlanError("language_order must be ['zh', 'en'] or ['en', 'zh']")
        selected = order
    else:
        selected = [mode]
    parts = [validate_text(texts.get(language), f"label {label.get('id')!r} text.{language}") for language in selected]
    return "\n".join(parts), mode, selected


def load_mask(label: dict[str, Any], plan_path: str | Path, size: tuple[int, int]) -> Image.Image:
    """Return a binary L mask; rectangles use half-open coordinates."""
    if "mask" in label and "mask_rect" in label:
        raise PlanError(f"label {label.get('id')!r}: use only one of mask or mask_rect")
    if "mask" in label:
        mask_path = resolve_path(plan_path, label["mask"])
        with Image.open(mask_path) as source:
            source.load()
            mask = source.convert("L")
        if mask.size != size:
            raise PlanError(f"label {label.get('id')!r}: mask size differs from source")
    elif "mask_rect" in label:
        rect = as_rect(label["mask_rect"], "mask_rect")
        if not rect_within(rect, (0, 0, size[0], size[1])):
            raise PlanError(f"label {label.get('id')!r}: mask_rect exceeds canvas")
        mask = Image.new("L", size, 0)
        from PIL import ImageDraw
        ImageDraw.Draw(mask).rectangle((rect[0], rect[1], rect[2] - 1, rect[3] - 1), fill=255)
    else:
        raise PlanError(f"label {label.get('id')!r}: authorized mask is required")
    extrema = mask.getextrema()
    if extrema[0] not in (0, 255) or extrema[1] not in (0, 255):
        raise PlanError(f"label {label.get('id')!r}: mask must contain only 0 and 255")
    # Convert palette-like or malformed grayscale masks to strict binary only when already binary.
    mask = mask.point(lambda value: 255 if value else 0, mode="L")
    if mask.getbbox() is None:
        raise PlanError(f"label {label.get('id')!r}: mask is empty")
    return mask


def union_masks(masks: Iterable[Image.Image], size: tuple[int, int]) -> Image.Image:
    from PIL import ImageChops
    union = Image.new("L", size, 0)
    for mask in masks:
        union = ImageChops.lighter(union, mask)
    return union


# ---- Minimal SFNT cmap reader: prevents silent .notdef/tofu without fontTools. ----

def _u16(data: bytes, offset: int) -> int:
    return int.from_bytes(data[offset:offset + 2], "big")


def _u32(data: bytes, offset: int) -> int:
    return int.from_bytes(data[offset:offset + 4], "big")


@lru_cache(maxsize=32)
def font_cmap(path: str | Path, index: int = 0) -> set[int]:
    data = Path(path).read_bytes()
    if len(data) < 12:
        raise PlanError(f"invalid font: {path}")
    offset = 0
    if data[:4] == b"ttcf":
        count = _u32(data, 8)
        if index < 0 or index >= count:
            raise PlanError(f"font collection index {index} out of range: {path}")
        offset = _u32(data, 12 + 4 * index)
    elif index != 0:
        raise PlanError(f"font index is nonzero but file is not a collection: {path}")
    num_tables = _u16(data, offset + 4)
    cmap_offset = None
    for record in range(num_tables):
        at = offset + 12 + 16 * record
        if data[at:at + 4] == b"cmap":
            cmap_offset = _u32(data, at + 8)
            break
    if cmap_offset is None:
        raise PlanError(f"font has no cmap table: {path}")
    count = _u16(data, cmap_offset + 2)
    choices: list[tuple[int, int, int]] = []
    for record in range(count):
        at = cmap_offset + 4 + 8 * record
        platform, encoding = _u16(data, at), _u16(data, at + 2)
        subtable = cmap_offset + _u32(data, at + 4)
        fmt = _u16(data, subtable)
        priority = 0
        if fmt == 12:
            priority = 4
        elif fmt == 4 and ((platform == 3 and encoding in (1, 10)) or platform == 0):
            priority = 3
        elif fmt in (0, 6):
            priority = 1
        if priority:
            choices.append((priority, fmt, subtable))
    if not choices:
        raise PlanError(f"font has no supported Unicode cmap: {path}")
    _, fmt, at = max(choices)
    codepoints_out: set[int] = set()
    if fmt == 12:
        groups = _u32(data, at + 12)
        for group in range(groups):
            pos = at + 16 + group * 12
            start, end, glyph = _u32(data, pos), _u32(data, pos + 4), _u32(data, pos + 8)
            if end < start or end > 0x10FFFF:
                raise PlanError(f"malformed format-12 cmap: {path}")
            for cp in range(start, end + 1):
                if glyph + cp - start:
                    codepoints_out.add(cp)
    elif fmt == 4:
        seg_count = _u16(data, at + 6) // 2
        ends = at + 14
        starts = ends + 2 * seg_count + 2
        deltas = starts + 2 * seg_count
        ranges = deltas + 2 * seg_count
        for segment in range(seg_count):
            end = _u16(data, ends + 2 * segment)
            start = _u16(data, starts + 2 * segment)
            delta = _u16(data, deltas + 2 * segment)
            range_offset = _u16(data, ranges + 2 * segment)
            for cp in range(start, min(end, 0xFFFF) + 1):
                if cp == 0xFFFF:
                    continue
                if range_offset == 0:
                    glyph = (cp + delta) & 0xFFFF
                else:
                    glyph_at = ranges + 2 * segment + range_offset + 2 * (cp - start)
                    if glyph_at + 2 > len(data):
                        continue
                    glyph = _u16(data, glyph_at)
                    if glyph:
                        glyph = (glyph + delta) & 0xFFFF
                if glyph:
                    codepoints_out.add(cp)
    elif fmt == 6:
        first, count6 = _u16(data, at + 6), _u16(data, at + 8)
        for cp in range(first, first + count6):
            if _u16(data, at + 10 + 2 * (cp - first)):
                codepoints_out.add(cp)
    else:  # format 0
        for cp, glyph in enumerate(data[at + 6:at + 262]):
            if glyph:
                codepoints_out.add(cp)
    return codepoints_out


def discover_fonts(explicit: Iterable[str | Path] = ()) -> list[Path]:
    """Resolve fonts without silently weakening an explicit font requirement.

    An explicit non-empty list is authoritative and exclusive: every entry must
    exist, and no system fallback is appended. With no explicit list, environment
    overrides are also authoritative when set, followed by common system fonts.
    """
    explicit_values = [str(value) for value in explicit if str(value)]
    if explicit_values:
        candidates = [Path(value).expanduser() for value in explicit_values]
        missing = [str(path) for path in candidates if not path.is_file()]
        if missing:
            raise PlanError("explicit font path(s) not found: " + ", ".join(missing))
    else:
        candidates = []
        for variable in ("MASKED_LABEL_FONT", "MASKED_LABEL_FONT_CJK", "MASKED_LABEL_FONT_LATIN"):
            value = os.environ.get(variable)
            if value:
                path = Path(value).expanduser()
                if not path.is_file():
                    raise PlanError(f"{variable} points to a missing font: {path}")
                candidates.append(path)
        candidates.extend(Path(p) for p in (
            "/System/Library/Fonts/PingFang.ttc",
            "/System/Library/Fonts/Supplemental/Arial Unicode.ttf",
            "/System/Library/Fonts/Supplemental/Songti.ttc",
            "/System/Library/Fonts/Supplemental/Arial.ttf",
            "/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc",
            "/usr/share/fonts/opentype/noto/NotoSansCJKsc-Regular.otf",
            "/usr/share/fonts/truetype/noto/NotoSansCJK-Regular.ttc",
            "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
            "C:/Windows/Fonts/msyh.ttc",
            "C:/Windows/Fonts/arial.ttf",
        ))
    output: list[Path] = []
    seen: set[str] = set()
    for path in candidates:
        key = str(path)
        if key not in seen and path.is_file():
            output.append(path.resolve())
            seen.add(key)
    return output


class FontSet:
    """Size-specific fallback fonts with cmap-checked, baseline-aligned runs."""

    def __init__(self, paths: list[Path], size: int, indexes: list[int] | None = None):
        if not paths:
            raise PlanError("no usable font found; provide font_paths in the plan")
        if indexes is not None:
            if len(indexes) != len(paths):
                raise PlanError("font_indexes must have exactly one entry per resolved font path")
            if any(isinstance(index, bool) or not isinstance(index, int) or index < 0 for index in indexes):
                raise PlanError("font_indexes entries must be nonnegative integers")
        self.size = size
        self.paths = paths
        self.indexes = indexes or [0] * len(paths)
        self.fonts = [ImageFont.truetype(str(path), size=size, index=self.indexes[i]) for i, path in enumerate(paths)]
        self.cmaps = [font_cmap(path, self.indexes[i]) for i, path in enumerate(paths)]
        metrics = [font.getmetrics() for font in self.fonts]
        self.ascent = max(metric[0] for metric in metrics)
        self.descent = max(metric[1] for metric in metrics)

    def font_for(self, char: str) -> int:
        cp = ord(char)
        for index, cmap in enumerate(self.cmaps):
            if cp in cmap:
                return index
        raise PlanError(f"no provided font contains U+{cp:04X} ({char!r})")

    def runs(self, text: str) -> list[tuple[int, str]]:
        if not text:
            return []
        output: list[tuple[int, str]] = []
        start = 0
        current = self.font_for(text[0])
        for at in range(1, len(text)):
            selected = self.font_for(text[at])
            if selected != current:
                output.append((current, text[start:at]))
                start, current = at, selected
        output.append((current, text[start:]))
        return output

    def width(self, text: str) -> float:
        return sum(float(self.fonts[index].getlength(run)) for index, run in self.runs(text))

    def missing(self, text: str) -> list[str]:
        return [char for char in text if char != "\n" and all(ord(char) not in cmap for cmap in self.cmaps)]

    def serialize(self) -> dict[str, Any]:
        return {
            "paths": [str(path) for path in self.paths],
            "indexes": self.indexes,
            "size": self.size,
            "ascent": self.ascent,
            "descent": self.descent,
        }


def relative_luminance(rgb: Iterable[int]) -> float:
    channels = []
    for value in list(rgb)[:3]:
        srgb = value / 255.0
        channels.append(srgb / 12.92 if srgb <= 0.04045 else ((srgb + 0.055) / 1.055) ** 2.4)
    return 0.2126 * channels[0] + 0.7152 * channels[1] + 0.0722 * channels[2]


def contrast_ratio(rgb_a: Iterable[int], rgb_b: Iterable[int]) -> float:
    a, b = relative_luminance(rgb_a), relative_luminance(rgb_b)
    lighter, darker = max(a, b), min(a, b)
    return (lighter + 0.05) / (darker + 0.05)


def minimum_contrast(image: Image.Image, rect: tuple[int, int, int, int], color: tuple[int, int, int, int]) -> float:
    crop = image.convert("RGB").crop(rect)
    if crop.width == 0 or crop.height == 0:
        return 0.0
    return min(contrast_ratio(color, pixel) for pixel in crop.getdata())
