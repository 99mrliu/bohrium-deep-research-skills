#!/usr/bin/env python3
"""Fit exact Unicode labels into authorized raster bounds without token splitting."""
from __future__ import annotations

import argparse
import itertools
import math
import re
from pathlib import Path
from typing import Any

from PIL import Image, ImageDraw

from raster_common import (
    FontSet,
    PlanError,
    as_rect,
    codepoints,
    contrast_ratio,
    discover_fonts,
    dump_json,
    expand_rect,
    load_json,
    load_mask,
    minimum_contrast,
    open_raster,
    rect_intersection,
    rect_within,
    resolve_path,
    selected_text,
    text_sha256,
    union_masks,
    validate_text,
)


CLOSING = set("，。；：！？、）》】〕〉」』”’.,;:!?)]}")
OPENING = set("（《【〔〈「『“‘([{")
CJK_RANGES = (
    (0x3400, 0x4DBF), (0x4E00, 0x9FFF), (0xF900, 0xFAFF),
    (0x3040, 0x30FF), (0xAC00, 0xD7AF),
)


def is_cjk(char: str) -> bool:
    cp = ord(char)
    return any(start <= cp <= end for start, end in CJK_RANGES)


def atomic_tokens(paragraph: str) -> list[tuple[str, str]]:
    """Whitespace is separate; non-CJK runs are indivisible scientific tokens."""
    output: list[tuple[str, str]] = []
    for match in re.finditer(r"\s+|\S+", paragraph):
        chunk = match.group(0)
        if chunk.isspace():
            output.append(("space", chunk))
            continue
        current = ""
        for char in chunk:
            if is_cjk(char):
                if current:
                    output.append(("text", current))
                    current = ""
                output.append(("text", char))
            else:
                current += char
        if current:
            output.append(("text", current))
    return output


def wrap_paragraph(paragraph: str, fonts: FontSet, max_width: int) -> list[dict[str, Any]]:
    """Greedy wrap; `break` stores exact whitespace replaced by a soft newline."""
    if paragraph == "":
        return [{"text": "", "break": None}]
    lines: list[dict[str, Any]] = []
    line = ""
    pending_space = ""
    for kind, token in atomic_tokens(paragraph):
        if kind == "space":
            pending_space += token
            continue
        candidate = line + pending_space + token
        if fonts.width(candidate) <= max_width:
            line = candidate
            pending_space = ""
            continue
        if not line:
            raise PlanError(f"indivisible scientific/token unit {token!r} exceeds {max_width}px at font size {fonts.size}")
        lines.append({"text": line, "break": pending_space})
        line = token
        pending_space = ""
        if fonts.width(line) > max_width:
            raise PlanError(f"indivisible scientific/token unit {token!r} exceeds {max_width}px at font size {fonts.size}")
    if line:
        lines.append({"text": line, "break": None})
    # Keep punctuation with its semantic partner. Opening punctuation moves to
    # the next line; closing punctuation pulls one indivisible preceding token,
    # retaining any intervening whitespace inside the reconstructed draw string.
    # Tokens are never split, and any whitespace moved with a token remains in
    # the exact reconstruction via the soft-break record.
    index = 1
    while index < len(lines):
        previous, current = lines[index - 1], lines[index]
        if previous["text"] and previous["text"][-1] in OPENING:
            previous_tokens = [value for kind, value in atomic_tokens(previous["text"]) if kind == "text"]
            token = previous_tokens[-1]
            prefix = previous["text"][:-len(token)]
            trailing_space = prefix[len(prefix.rstrip()):]
            separator = previous["break"] or ""
            if prefix.rstrip():
                previous["text"] = prefix.rstrip()
                previous["break"] = trailing_space
                current["text"] = token + separator + current["text"]
            else:
                current["text"] = token + separator + current["text"]
                del lines[index - 1]
                index = max(1, index - 1)
                continue
        elif current["text"] and current["text"][0] in CLOSING:
            previous_tokens = [value for kind, value in atomic_tokens(previous["text"]) if kind == "text"]
            if previous_tokens:
                token = previous_tokens[-1]
                prefix = previous["text"][:-len(token)]
                separator = previous["break"] or ""
                if prefix:
                    previous["text"] = prefix
                    previous["break"] = ""
                    current["text"] = token + separator + current["text"]
                else:
                    current["text"] = token + separator + current["text"]
                    del lines[index - 1]
                    index = max(1, index - 1)
                    continue
        index += 1
    if any(fonts.width(line["text"]) > max_width for line in lines):
        raise PlanError(f"punctuation-safe wrap exceeds {max_width}px at font size {fonts.size}")
    if any(line["text"] and line["text"][0] in CLOSING for line in lines[1:]):
        raise PlanError("wrap would start a line with closing punctuation")
    if any(line["text"] and line["text"][-1] in OPENING for line in lines[:-1]):
        raise PlanError("wrap would end a line with opening punctuation")
    reconstructed = "".join(line["text"] + (line["break"] or "") for line in lines)
    if reconstructed != paragraph:
        raise PlanError("internal exact-text wrap mismatch")
    return lines


def parse_color(value: Any, default: tuple[int, int, int, int] | None = None) -> tuple[int, int, int, int]:
    if value is None and default is not None:
        return default
    if not isinstance(value, (list, tuple)) or len(value) not in (3, 4):
        raise PlanError("colors must be [R,G,B] or [R,G,B,A]")
    channels = list(value) + ([255] if len(value) == 3 else [])
    if any(isinstance(v, bool) or not isinstance(v, int) or not 0 <= v <= 255 for v in channels):
        raise PlanError("color channels must be integers in [0,255]")
    return tuple(channels)  # type: ignore[return-value]


def prepare_background(plan: dict[str, Any], plan_path: str | Path, source: Image.Image) -> tuple[Image.Image, dict[str, Image.Image]]:
    base = source.copy()
    masks: dict[str, Image.Image] = {}
    occupied = Image.new("L", source.size, 0)
    from PIL import ImageChops
    for label in plan.get("labels", []):
        label_id = label.get("id")
        if not isinstance(label_id, str) or not label_id:
            raise PlanError("every label needs a non-empty string id")
        if label_id in masks:
            raise PlanError(f"duplicate label id: {label_id}")
        mask = load_mask(label, plan_path, source.size)
        if ImageChops.darker(mask, occupied).getbbox() is not None:
            raise PlanError(f"authorized masks overlap at label {label_id!r}")
        occupied = union_masks([occupied, mask], source.size)
        masks[label_id] = mask
        background = label.get("background", {"strategy": "model"})
        strategy = background.get("strategy") if isinstance(background, dict) else None
        if strategy == "original":
            continue
        if strategy == "solid":
            color = parse_color(background.get("color"))
            patch = Image.new(source.mode, source.size, color)
        elif strategy == "model":
            reconstruction_value = background.get("reconstructed_image", plan.get("reconstructed_image"))
            if not reconstruction_value:
                raise PlanError(
                    f"label {label_id!r}: model reconstruction is required but no reconstructed_image exists; "
                    "call the provided image edit tool first or emit an honest partial"
                )
            reconstruction_path = resolve_path(plan_path, reconstruction_value)
            reconstruction = open_raster(reconstruction_path)
            if reconstruction.size != source.size or reconstruction.mode != source.mode:
                raise PlanError("reconstructed image must have exactly the source size and color mode")
            patch = reconstruction
        else:
            raise PlanError(f"label {label_id!r}: background.strategy must be original, solid, or model")
        base = Image.composite(patch, base, mask)
    return base, masks


def _protected_rects(plan: dict[str, Any]) -> list[tuple[str, tuple[int, int, int, int]]]:
    output = []
    for index, item in enumerate(plan.get("protected_objects", [])):
        if not isinstance(item, dict) or item.get("allow_label_overlap", False):
            continue
        output.append((str(item.get("id", f"protected_{index}")), as_rect(item.get("bbox"), "protected object bbox")))
    return output


def _collision(rect: tuple[int, int, int, int], obstacles: list[tuple[str, tuple[int, int, int, int]]]) -> list[str]:
    return [name for name, obstacle in obstacles if rect_intersection(rect, obstacle)]


def _union_rect(a: tuple[int, int, int, int], b: tuple[int, int, int, int] | None) -> tuple[int, int, int, int]:
    if b is None:
        return a
    return min(a[0], b[0]), min(a[1], b[1]), max(a[2], b[2]), max(a[3], b[3])


def _positions(
    inner: tuple[int, int, int, int], width: int, height: int, align: str, valign: str,
    obstacles: list[tuple[str, tuple[int, int, int, int]]],
) -> list[tuple[int, int]]:
    x0, y0, x1, y1 = inner
    max_x, max_y = x1 - width, y1 - height
    xs = [x0 + (max_x - x0) * fraction // 4 for fraction in range(5)]
    ys = [y0 + (max_y - y0) * fraction // 4 for fraction in range(5)]
    preferred_x = {"left": x0, "center": x0 + (max_x - x0) // 2, "right": max_x}.get(align)
    preferred_y = {"top": y0, "center": y0 + (max_y - y0) // 2, "bottom": max_y}.get(valign)
    if preferred_x is None or preferred_y is None:
        raise PlanError("align must be left/center/right and valign top/center/bottom")
    pairs = [(preferred_x, preferred_y)]
    pairs.extend(itertools.product(xs, ys))
    # Preserve the historical grid order, then add obstacle-edge candidates. This
    # only changes placement when every prior candidate was invalid.
    for _, obstacle in obstacles:
        ox0, oy0, ox1, oy1 = obstacle
        pairs.extend(itertools.product((ox0 - width, ox0, ox1 - width, ox1), (oy0 - height, oy0, oy1 - height, oy1)))
    unique: list[tuple[int, int]] = []
    for x, y in pairs:
        point = (int(x), int(y))
        if x0 <= point[0] <= max_x and y0 <= point[1] <= max_y and point not in unique:
            unique.append(point)
    return unique


def _lines_ink_bbox(lines: list[dict[str, Any]], fonts: FontSet) -> tuple[int, int, int, int] | None:
    """Measure actual rendered alpha, including italic/overhang pixels."""
    if not any(line["text"] for line in lines):
        return None
    margin = max(8, fonts.size * 2)
    width = max(1, int(math.ceil(max((line["x"] + line["width"] for line in lines), default=0))))
    height = max(1, int(math.ceil(max((line["y"] + line["height"] for line in lines), default=0))))
    layer = Image.new("L", (width + 2 * margin, height + 2 * margin), 0)
    draw = ImageDraw.Draw(layer)
    for line in lines:
        cursor = margin + float(line["x"])
        baseline = margin + float(line["baseline"])
        for font_index, run in fonts.runs(line["text"]):
            font = fonts.fonts[font_index]
            draw.text((cursor, baseline), run, font=font, fill=255, anchor="ls")
            cursor += float(font.getlength(run))
    bbox = layer.getbbox()
    if bbox is None:
        return None
    return bbox[0] - margin, bbox[1] - margin, bbox[2] - margin, bbox[3] - margin


def _translate_rect(rect: tuple[int, int, int, int], x: int, y: int) -> tuple[int, int, int, int]:
    return rect[0] + x, rect[1] + y, rect[2] + x, rect[3] + y


def _font_set(plan: dict[str, Any], label: dict[str, Any], plan_path: str | Path, size: int) -> FontSet:
    label_values = label.get("font_paths", [])
    plan_values = plan.get("font_paths", [])
    if not isinstance(label_values, list) or not isinstance(plan_values, list):
        raise PlanError("font_paths must be a list of local font paths")
    explicit_values = [str(value) for value in label_values] + [str(value) for value in plan_values]
    explicit = [str(resolve_path(plan_path, value)) for value in explicit_values]
    paths = discover_fonts(explicit)
    raw_indexes = label.get("font_indexes", plan.get("font_indexes"))
    if raw_indexes is not None and not isinstance(raw_indexes, list):
        raise PlanError("font_indexes must be a list of nonnegative integers")
    indexes = list(raw_indexes) if raw_indexes is not None else None
    return FontSet(paths, size, indexes)


def fit_label(
    plan: dict[str, Any], plan_path: str | Path, label: dict[str, Any], background: Image.Image,
    mask: Image.Image, obstacles: list[tuple[str, tuple[int, int, int, int]]], source_size: tuple[int, int],
) -> dict[str, Any]:
    text, mode, languages = selected_text(label, plan.get("language_mode", "bilingual"))
    bounds = as_rect(label.get("bounds"), f"label {label['id']} bounds")
    if not rect_within(bounds, (0, 0, source_size[0], source_size[1])):
        raise PlanError(f"label {label['id']!r}: target bounds exceed canvas")
    padding = int(label.get("padding", plan.get("padding", 4)))
    if padding < 0:
        raise PlanError("padding cannot be negative")
    inner = (bounds[0] + padding, bounds[1] + padding, bounds[2] - padding, bounds[3] - padding)
    if inner[2] <= inner[0] or inner[3] <= inner[1]:
        raise PlanError(f"label {label['id']!r}: padding removes all target space")
    min_size = int(label.get("min_font_size", plan.get("min_font_size", 12)))
    max_size = int(label.get("max_font_size", plan.get("max_font_size", 32)))
    if min_size < 1 or max_size < min_size:
        raise PlanError(f"label {label['id']!r}: invalid font size interval")
    line_spacing = float(label.get("line_spacing", plan.get("line_spacing", 1.15)))
    if not 1.0 <= line_spacing <= 2.5:
        raise PlanError("line_spacing must be between 1.0 and 2.5")
    required_contrast = float(label.get("min_contrast", plan.get("min_contrast", 4.5)))
    plate_rule = label.get("plate", {"allow": False})
    allow_plate = bool(plate_rule.get("allow", False)) if isinstance(plate_rule, dict) else bool(plate_rule)
    errors: list[str] = []
    paragraphs = text.split("\n")
    for size in range(max_size, min_size - 1, -1):
        try:
            fonts = _font_set(plan, label, plan_path, size)
            missing = fonts.missing(text)
            if missing:
                raise PlanError("missing glyphs: " + ", ".join(f"U+{ord(c):04X}" for c in sorted(set(missing))))
            wrapped = [wrap_paragraph(paragraph, fonts, inner[2] - inner[0]) for paragraph in paragraphs]
        except PlanError as error:
            errors.append(f"size {size}: {error}")
            continue
        base_height = fonts.ascent + fonts.descent
        line_step = max(base_height, int(math.ceil(base_height * line_spacing)))
        separator_after: set[int] = set()
        if mode == "bilingual":
            first_language_count = len(label["text"][languages[0]].split("\n"))
            separator_after.add(first_language_count - 1)
        line_records: list[dict[str, Any]] = []
        paragraph_line_indexes: list[list[int]] = []
        widths: list[int] = []
        y_offset = 0
        for paragraph_index, lines in enumerate(wrapped):
            indexes: list[int] = []
            for line in lines:
                width = int(math.ceil(fonts.width(line["text"]))) if line["text"] else 0
                widths.append(width)
                indexes.append(len(line_records))
                line_records.append({**line, "width": width, "top_offset": y_offset})
                y_offset += line_step
            paragraph_line_indexes.append(indexes)
            if paragraph_index in separator_after:
                y_offset += max(2, int(round(size * 0.35)))
        block_width = max(widths, default=0)
        block_height = base_height if len(line_records) == 1 else y_offset - line_step + base_height
        if block_width > inner[2] - inner[0] or block_height > inner[3] - inner[1]:
            errors.append(f"size {size}: text block exceeds target bounds")
            continue
        relative_lines: list[dict[str, Any]] = []
        for record, line_width in zip(line_records, widths):
            align = label.get("align", "center")
            if align == "left":
                line_x = 0
            elif align == "right":
                line_x = block_width - line_width
            else:
                line_x = (block_width - line_width) // 2
            line_y = record["top_offset"]
            relative_lines.append({
                "text": record["text"], "break": record["break"],
                "x": line_x, "y": line_y, "baseline": line_y + fonts.ascent,
                "width": line_width, "height": base_height,
                "bbox": [line_x, line_y, line_x + line_width, line_y + base_height],
            })
        relative_ink = _lines_ink_bbox(relative_lines, fonts)
        for x, y in _positions(
            inner, block_width, block_height, label.get("align", "center"), label.get("valign", "center"), obstacles,
        ):
            text_rect = (x, y, x + block_width, y + block_height)
            ink_bbox = _translate_rect(relative_ink, x, y) if relative_ink is not None else None
            plate_rect = expand_rect(_union_rect(text_rect, ink_bbox), int(plate_rule.get("padding", 2)) if isinstance(plate_rule, dict) else 2)
            collision_rect = plate_rect if allow_plate else text_rect
            hits = _collision(collision_rect, obstacles)
            ink_hits = _collision(ink_bbox, obstacles) if ink_bbox is not None else []
            if hits or ink_hits:
                continue
            authorized_rect = plate_rect if allow_plate else text_rect
            if not rect_within(authorized_rect, bounds) or not rect_within(authorized_rect, (0, 0, *source_size)):
                continue
            if ink_bbox is not None and (
                not rect_within(ink_bbox, bounds) or not rect_within(ink_bbox, (0, 0, *source_size))
                or mask.crop(ink_bbox).getextrema()[0] != 255
            ):
                continue
            if mask.crop(authorized_rect).getextrema()[0] != 255:
                continue
            explicit_color = label.get("color", plan.get("color"))
            colors = [parse_color(explicit_color)] if explicit_color else [(0, 0, 0, 255), (255, 255, 255, 255)]
            if any(color[3] != 255 for color in colors):
                raise PlanError("text color must be opaque for a valid contrast audit")
            contrast_rect = ink_bbox if ink_bbox is not None else text_rect
            ranked = sorted(colors, key=lambda color: minimum_contrast(background, contrast_rect, color), reverse=True)
            chosen = ranked[0]
            contrast = minimum_contrast(background, contrast_rect, chosen)
            plate: dict[str, Any] | None = None
            if contrast < required_contrast:
                if not allow_plate:
                    continue
                plate_color = parse_color(plate_rule.get("color")) if isinstance(plate_rule, dict) and plate_rule.get("color") else ((255, 255, 255, 255) if sum(chosen[:3]) < 384 else (0, 0, 0, 255))
                if plate_color[3] != 255:
                    raise PlanError("plate color must be opaque for a valid contrast audit")
                chosen = (0, 0, 0, 255) if sum(plate_color[:3]) > 384 else (255, 255, 255, 255)
                contrast = contrast_ratio(plate_color, chosen)
                if contrast < required_contrast:
                    continue
                plate = {"rect": list(plate_rect), "color": list(plate_color)}
            positioned_lines = []
            for relative in relative_lines:
                line_x, line_y = x + relative["x"], y + relative["y"]
                positioned_lines.append({
                    **relative,
                    "x": line_x, "y": line_y, "baseline": line_y + fonts.ascent,
                    "bbox": [line_x, line_y, line_x + relative["width"], line_y + base_height],
                })
            return {
                "expected_text": text,
                "expected_sha256": text_sha256(text),
                "expected_codepoints": codepoints(text),
                "language_mode": mode,
                "languages": languages,
                "font": fonts.serialize(),
                "font_size": size,
                "min_font_size": min_size,
                "line_step": line_step,
                "paragraph_line_indexes": paragraph_line_indexes,
                "lines": positioned_lines,
                "text_rect": list(text_rect),
                "actual_ink_bbox": list(ink_bbox) if ink_bbox is not None else None,
                "text_color": list(chosen),
                "plate": plate,
                "contrast_required": required_contrast,
                "contrast_reported": round(contrast, 6),
                "contrast_basis": "opaque_plate" if plate else "minimum_pretext_background_pixel",
                "bounds": list(bounds),
                "fit_attempt_errors": errors[-8:],
            }
        errors.append(f"size {size}: no collision-free, fully authorized, contrasting position")
    raise PlanError(f"label {label['id']!r} cannot be laid out without violating constraints: " + " | ".join(errors[-10:]))


def layout_plan(plan: dict[str, Any], plan_path: str | Path) -> tuple[dict[str, Any], Image.Image, dict[str, Image.Image]]:
    if plan.get("schema_version") != "1.0":
        raise PlanError("plan schema_version must be '1.0'")
    source_path = resolve_path(plan_path, plan.get("source_image", ""))
    source = open_raster(source_path)
    labels = plan.get("labels")
    if not isinstance(labels, list) or not labels:
        raise PlanError("plan.labels must be a non-empty list")
    background, masks = prepare_background(plan, plan_path, source)
    protected = _protected_rects(plan)
    placed: list[tuple[str, tuple[int, int, int, int]]] = []
    output = dict(plan)
    output["source_image"] = str(source_path)
    if output.get("reconstructed_image"):
        output["reconstructed_image"] = str(resolve_path(plan_path, output["reconstructed_image"]))
    output["canvas"] = {"width": source.width, "height": source.height, "mode": source.mode}
    output["labels"] = []
    gap = int(plan.get("label_gap", 2))
    for label in labels:
        fitted = fit_label(plan, plan_path, label, background, masks[label["id"]], protected + placed, source.size)
        normalized_label = {**label, "layout": fitted}
        if normalized_label.get("mask"):
            normalized_label["mask"] = str(resolve_path(plan_path, normalized_label["mask"]))
        background_rule = normalized_label.get("background")
        if isinstance(background_rule, dict) and background_rule.get("reconstructed_image"):
            normalized_label["background"] = {**background_rule, "reconstructed_image": str(resolve_path(plan_path, background_rule["reconstructed_image"]))}
        output["labels"].append(normalized_label)
        collision_rect = fitted["plate"]["rect"] if fitted.get("plate") else fitted["text_rect"]
        placed.append((f"label:{label['id']}", expand_rect(collision_rect, gap)))
    output["layout_status"] = "complete"
    return output, background, masks


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("plan")
    parser.add_argument("--output", required=True, help="renderable plan JSON")
    parser.add_argument("--background-output", help="optional pre-text RGB/RGBA PNG for contrast audits")
    args = parser.parse_args()
    try:
        rendered, background, _ = layout_plan(load_json(args.plan), args.plan)
        dump_json(args.output, rendered)
        if args.background_output:
            background.save(args.background_output, format="PNG")
    except (PlanError, OSError) as error:
        print(f"LAYOUT ERROR: {error}")
        return 2
    print(f"Laid out {len(rendered['labels'])} label(s): {args.output}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
