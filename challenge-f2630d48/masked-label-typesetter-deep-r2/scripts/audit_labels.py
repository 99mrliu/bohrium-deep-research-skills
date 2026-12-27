#!/usr/bin/env python3
"""Audit exact draw strings, layout constraints, contrast, and strict pixel preservation."""
from __future__ import annotations

import argparse
from pathlib import Path
from typing import Any

from PIL import Image, ImageChops

from label_layout import _protected_rects
from mask_compose import render_text_layer
from raster_common import (
    FontSet,
    PlanError,
    as_rect,
    codepoints,
    contrast_ratio,
    dump_json,
    load_json,
    load_mask,
    minimum_contrast,
    open_raster,
    rect_intersection,
    rect_within,
    resolve_path,
    selected_text,
    sha256_file,
    text_sha256,
    union_masks,
)


def reconstruct_draw_text(layout: dict[str, Any]) -> str:
    paragraphs: list[str] = []
    for indexes in layout["paragraph_line_indexes"]:
        pieces: list[str] = []
        for position, index in enumerate(indexes):
            line = layout["lines"][index]
            pieces.append(line["text"])
            if position + 1 < len(indexes):
                if line["break"] is None:
                    raise PlanError("soft line break lacks its exact whitespace separator")
                pieces.append(line["break"])
        paragraphs.append("".join(pieces))
    return "\n".join(paragraphs)


def pixel_preservation(source: Image.Image, final: Image.Image, union: Image.Image) -> dict[str, Any]:
    if source.size != final.size or source.mode != final.mode:
        return {
            "passed": False,
            "reason": "source/final size or mode differs",
            "source_size": list(source.size), "final_size": list(final.size),
            "source_mode": source.mode, "final_mode": final.mode,
        }
    source_pixels = source.getdata()
    final_pixels = final.getdata()
    mask_pixels = union.getdata()
    outside_changed = 0
    inside_changed = 0
    outside_total = 0
    max_channel_difference = 0
    examples: list[dict[str, Any]] = []
    for index, (before, after, authorized) in enumerate(zip(source_pixels, final_pixels, mask_pixels)):
        before_tuple = tuple(before) if isinstance(before, tuple) else (before,)
        after_tuple = tuple(after) if isinstance(after, tuple) else (after,)
        changed = before_tuple != after_tuple
        if authorized:
            inside_changed += int(changed)
        else:
            outside_total += 1
            if changed:
                outside_changed += 1
                difference = max(abs(a - b) for a, b in zip(before_tuple, after_tuple))
                max_channel_difference = max(max_channel_difference, difference)
                if len(examples) < 20:
                    examples.append({"xy": [index % source.width, index // source.width], "before": list(before_tuple), "after": list(after_tuple)})
    return {
        "passed": outside_changed == 0,
        "comparison": "exact decoded RGB/RGBA pixel equality outside the union of authorized binary masks",
        "canvas": {"width": source.width, "height": source.height, "mode": source.mode},
        "outside_mask_pixels": outside_total,
        "outside_changed_pixels": outside_changed,
        "inside_mask_changed_pixels": inside_changed,
        "max_outside_channel_difference": max_channel_difference,
        "outside_difference_examples": examples,
        "mask_union_sha256": __import__("hashlib").sha256(union.tobytes()).hexdigest(),
    }


def audit(plan: dict[str, Any], plan_path: str | Path, corrected_path: str | Path, pretext_path: str | Path) -> tuple[dict[str, Any], dict[str, Any]]:
    source_path = resolve_path(plan_path, plan["source_image"])
    source = open_raster(source_path)
    final = open_raster(corrected_path)
    pretext = open_raster(pretext_path)
    masks = {label["id"]: load_mask(label, plan_path, source.size) for label in plan["labels"]}
    union = union_masks(masks.values(), source.size)
    pixel_report = pixel_preservation(source, final, union)
    pixel_report.update({
        "source_image": str(source_path), "corrected_image": str(Path(corrected_path).resolve()),
        "source_sha256": sha256_file(source_path), "corrected_sha256": sha256_file(corrected_path),
        "authorized_masks": {
            label["id"]: (str(resolve_path(plan_path, label["mask"])) if "mask" in label else {"mask_rect": label["mask_rect"]})
            for label in plan["labels"]
        },
    })
    protected = _protected_rects(plan)
    previous_labels: list[tuple[str, tuple[int, int, int, int]]] = []
    previous_ink: list[tuple[str, Image.Image]] = []
    label_reports: list[dict[str, Any]] = []
    for label in plan["labels"]:
        layout = label["layout"]
        expected, mode, languages = selected_text(label, plan.get("language_mode", "bilingual"))
        reconstructed = reconstruct_draw_text(layout)
        text_rect = as_rect(layout["text_rect"], "laid out text rect")
        bounds = as_rect(label["bounds"], "label bounds")
        unclipped = render_text_layer(label, source.size)
        alpha = unclipped.getchannel("A")
        ink_bbox = alpha.getbbox()
        outside_ink = ImageChops.darker(alpha, ImageChops.invert(masks[label["id"]]))
        outside_ink_bbox = outside_ink.getbbox()
        font_data = layout["font"]
        fonts = FontSet([Path(path) for path in font_data["paths"]], int(font_data["size"]), list(font_data["indexes"]))
        missing = fonts.missing(reconstructed)
        plate = layout.get("plate")
        collision_rect = as_rect(plate["rect"]) if plate else text_rect
        protected_hits = [name for name, obstacle in protected if rect_intersection(collision_rect, obstacle)]
        label_hits = [name for name, obstacle in previous_labels if rect_intersection(collision_rect, obstacle)]
        actual_protected_hits = [
            name for name, obstacle in protected if alpha.crop(obstacle).getbbox() is not None
        ]
        actual_label_hits = [
            name for name, earlier_ink in previous_ink
            if ImageChops.darker(alpha, earlier_ink).getbbox() is not None
        ]
        if plate:
            contrast = contrast_ratio(plate["color"], layout["text_color"])
            contrast_region = as_rect(plate["rect"], "plate rect")
        else:
            # Use the same actual-ink region as layout. Sampling the larger
            # advance box here could reject a valid layout because of background
            # pixels that no glyph can touch.
            contrast_region = ink_bbox if ink_bbox is not None else text_rect
            contrast = minimum_contrast(pretext, contrast_region, layout["text_color"])
        checks = {
            "exact_unicode_and_soft_break_reconstruction": reconstructed == expected,
            "sha256_matches_input": text_sha256(reconstructed) == text_sha256(expected),
            "codepoints_match_input": codepoints(reconstructed) == codepoints(expected),
            "language_mode": mode == layout["language_mode"] and languages == layout["languages"],
            "minimum_font_size": int(layout["font_size"]) >= int(layout["min_font_size"]),
            "all_glyphs_present": not missing,
            "text_block_within_target_bounds": rect_within(text_rect, bounds),
            "actual_ink_within_target_bounds": ink_bbox is not None and rect_within(ink_bbox, bounds),
            "no_ink_outside_authorized_mask": outside_ink_bbox is None,
            "no_label_label_collision": not label_hits,
            "no_label_protected_object_collision": not protected_hits,
            "no_actual_ink_label_collision": not actual_label_hits,
            "no_actual_ink_protected_object_collision": not actual_protected_hits,
            "minimum_contrast": contrast + 1e-9 >= float(layout["contrast_required"]),
        }
        report = {
            "label_id": label["id"], "passed": all(checks.values()), "checks": checks,
            "expected_text": expected, "deterministically_drawn_text_reconstructed": reconstructed,
            "expected_sha256": text_sha256(expected), "expected_codepoints": codepoints(expected),
            "language_mode": mode, "languages": languages,
            "font_size": layout["font_size"], "minimum_font_size": layout["min_font_size"],
            "text_rect": list(text_rect), "actual_ink_bbox": list(ink_bbox) if ink_bbox else None,
            "missing_glyphs": [f"U+{ord(char):04X}" for char in sorted(set(missing))],
            "label_collision_ids": label_hits, "protected_collision_ids": protected_hits,
            "actual_ink_label_collision_ids": actual_label_hits,
            "actual_ink_protected_collision_ids": actual_protected_hits,
            "contrast_ratio": round(contrast, 6), "minimum_required_contrast": layout["contrast_required"],
            "contrast_basis": layout["contrast_basis"],
            "contrast_region": list(contrast_region),
            "outside_authorized_ink_bbox": list(outside_ink_bbox) if outside_ink_bbox else None,
        }
        label_reports.append(report)
        previous_labels.append((f"label:{label['id']}", collision_rect))
        previous_ink.append((f"label:{label['id']}", alpha))
    labels_passed = all(report["passed"] for report in label_reports)
    audit_report = {
        "schema_version": "1.0",
        "case_id": plan.get("case_id"),
        "status": "complete" if labels_passed and pixel_report["passed"] else "failed",
        "passed": labels_passed and pixel_report["passed"],
        "verification_method": "Exact input strings are reconstructed from deterministic Pillow draw records and soft-break separators; this is not an OCR claim.",
        "labels_checked": len(label_reports), "labels_passed": sum(report["passed"] for report in label_reports),
        "labels": label_reports,
        "pixel_preservation_passed": pixel_report["passed"],
        "source_sha256": sha256_file(source_path), "corrected_sha256": sha256_file(corrected_path),
    }
    return audit_report, pixel_report


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("plan", help="renderable plan")
    parser.add_argument("corrected_image")
    parser.add_argument("pretext_image")
    parser.add_argument("--label-output", required=True)
    parser.add_argument("--pixel-output", required=True)
    args = parser.parse_args()
    try:
        labels, pixels = audit(load_json(args.plan), args.plan, args.corrected_image, args.pretext_image)
        dump_json(args.label_output, labels)
        dump_json(args.pixel_output, pixels)
    except (PlanError, OSError) as error:
        print(f"AUDIT ERROR: {error}")
        return 2
    print(f"Label audit: {labels['status']}; pixel preservation: {pixels['passed']}")
    return 0 if labels["passed"] else 3


if __name__ == "__main__":
    raise SystemExit(main())
