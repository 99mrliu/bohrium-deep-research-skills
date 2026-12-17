#!/usr/bin/env python3
"""Post-render geometry, text, font, blank-page, and raster-difference audits."""
from __future__ import annotations

import difflib
import json
import math
from pathlib import Path
import re
from typing import Any

from PIL import Image, ImageChops, ImageDraw, ImageOps, ImageStat
import pymupdf
from pptx import Presentation

from common import rel, write_json


def normalized(text: str) -> str:
    return "".join(char.lower() for char in text if char.isalnum())


def png_metrics(path: Path) -> dict[str, Any]:
    with Image.open(path) as image:
        gray = image.convert("L")
        stat = ImageStat.Stat(gray)
        histogram = gray.histogram()
        total = gray.width * gray.height
        nonwhite = sum(histogram[:250]) / max(1, total)
        return {"pixel_size": list(gray.size), "gray_stddev": round(stat.stddev[0], 4), "nonwhite_pixel_ratio": round(nonwhite, 6)}


def point_box(box: list[float], page: Any, slide_size: list[float]) -> list[float]:
    sx, sy = slide_size[0] / page.rect.width, slide_size[1] / page.rect.height
    return [box[0] * sx, box[1] * sy, (box[2] - box[0]) * sx, (box[3] - box[1]) * sy]


def inside(box: list[float], container: list[float], tolerance: float = 0.03) -> bool:
    return box[0] >= container[0] - tolerance and box[1] >= container[1] - tolerance and box[0] + box[2] <= container[0] + container[2] + tolerance and box[1] + box[3] <= container[1] + container[3] + tolerance


def raster_diff(pdf_page: Any, png_path: Path, diff_path: Path) -> dict[str, Any]:
    with Image.open(png_path) as poppler_source:
        poppler = poppler_source.convert("RGB")
    pixmap = pdf_page.get_pixmap(matrix=pymupdf.Matrix(poppler.width / pdf_page.rect.width, poppler.height / pdf_page.rect.height), alpha=False)
    mupdf = Image.frombytes("RGB", (pixmap.width, pixmap.height), pixmap.samples)
    if mupdf.size != poppler.size:
        mupdf = mupdf.resize(poppler.size, Image.Resampling.LANCZOS)
    difference = ImageChops.difference(poppler, mupdf)
    stat = ImageStat.Stat(difference)
    gray = difference.convert("L")
    changed = sum(gray.histogram()[9:]) / max(1, gray.width * gray.height)
    diff_path.parent.mkdir(parents=True, exist_ok=True)
    ImageOps.autocontrast(gray).save(diff_path)
    return {
        "method": "Poppler PNG versus independent PyMuPDF raster of the same exported PDF; this is not a PPTX-pixel gold reference",
        "mean_absolute_channel_difference_0_255": round(sum(stat.mean) / 3, 5),
        "changed_pixel_ratio_threshold_8": round(changed, 7),
        "diff_path": diff_path.name,
    }


def contact_sheet(pngs: list[Path], path: Path) -> None:
    thumb_width, thumb_height, label_height = 480, 270, 28
    columns = 2 if len(pngs) > 1 else 1
    rows = max(1, math.ceil(len(pngs) / columns))
    sheet = Image.new("RGB", (columns * thumb_width, rows * (thumb_height + label_height)), "#d9dde3")
    draw = ImageDraw.Draw(sheet)
    for index, png in enumerate(pngs):
        with Image.open(png) as source:
            thumb = source.convert("RGB")
            thumb.thumbnail((thumb_width - 12, thumb_height - 12), Image.Resampling.LANCZOS)
        x = (index % columns) * thumb_width + (thumb_width - thumb.width) // 2
        y = (index // columns) * (thumb_height + label_height) + 6
        sheet.paste(thumb, (x, y))
        draw.text((x, y + thumb.height + 3), f"Slide {index + 1}", fill="black")
    sheet.save(path)


def audit_render(pptx_path: Path, pdf_path: Path, pngs: list[Path], layout_report: dict[str, Any],
                 output: Path, png_method: str) -> dict[str, Any]:
    for directory, pattern in ((output / "diagnostics", "slide-*.json"), (output / "diffs", "slide-*-diff.png")):
        if directory.is_dir():
            for stale in directory.glob(pattern):
                stale.unlink()
    prs = Presentation(str(pptx_path))
    document = pymupdf.open(str(pdf_path))
    slide_size = [prs.slide_width / 914400, prs.slide_height / 914400]
    audit: dict[str, Any] = {
        "status": "measured",
        "measurement_scope": "Exported PDF and PNG geometry/text/raster checks; not a scientific correctness or visual-quality score",
        "pptx_slide_count": len(prs.slides),
        "pdf_page_count": len(document),
        "png_page_count": len(pngs),
        "png_method": png_method,
        "page_parity": len(prs.slides) == len(document) == len(pngs),
        "pages": [],
        "errors": [],
        "warnings": [],
        "limitations": [
            "Text coverage compares normalized expected spec text to extracted PDF text; it does not prove semantic fidelity.",
            "PDF text/image boxes are renderer output, while safe boxes originate in deck_spec/layout_report.",
            "Font differences are substitution candidates, not proof of the exact system font-resolution decision.",
            "Raster diffs compare two PDF rasterizers, not PowerPoint itself; no PowerPoint gold rendering is available."
        ],
        "font_inventory": {"pptx_requested": [], "pdf_rendered": [], "substitution_candidates": []},
    }
    if not audit["page_parity"]:
        audit["errors"].append("PPTX slide, PDF page, and PNG counts differ")
    requested_fonts = sorted({element["measurement"]["font"]["requested"] for slide in layout_report.get("slides", []) for element in slide.get("elements", []) if element.get("kind") == "text"})
    actual_fonts: set[str] = set()
    for page_index, page in enumerate(document):
        number = page_index + 1
        page_report: dict[str, Any] = {"slide_number": number, "errors": [], "warnings": []}
        page_slide_size = [0, 0, *slide_size]
        text_dict = page.get_text("dict")
        spans = []
        text_boxes = []
        for block in text_dict.get("blocks", []):
            if block.get("type") != 0:
                continue
            for line in block.get("lines", []):
                for span in line.get("spans", []):
                    text = span.get("text", "")
                    if not text.strip():
                        continue
                    actual_fonts.add(span.get("font", "unknown"))
                    box = point_box(span["bbox"], page, slide_size)
                    record = {"text": text, "font": span.get("font"), "size_pt_renderer": span.get("size"), "box_in": box}
                    spans.append(record)
                    text_boxes.append(box)
                    if not inside(box, page_slide_size):
                        page_report["errors"].append(f"Rendered text span outside slide: {text[:60]!r}")
        slide_layout = layout_report.get("slides", [])[page_index] if page_index < len(layout_report.get("slides", [])) else {}
        expected_images = {element["id"]: element.get("placed_box_in", element["box_in"]) for element in slide_layout.get("elements", []) if element.get("kind") == "image"}
        image_boxes = []
        image_records = []
        for image in page.get_images(full=True):
            xref = image[0]
            for rectangle in page.get_image_rects(xref):
                box = point_box(list(rectangle), page, slide_size)
                image_boxes.append(box)
                # Match content images to planned aspect-fit boxes. Unmatched images can
                # be inherited full-bleed template artwork and are audited separately.
                best_id, best_iou = None, 0.0
                for element_id, expected_box in expected_images.items():
                    ix = max(0.0, min(box[0] + box[2], expected_box[0] + expected_box[2]) - max(box[0], expected_box[0]))
                    iy = max(0.0, min(box[1] + box[3], expected_box[1] + expected_box[3]) - max(box[1], expected_box[1]))
                    intersection = ix * iy
                    union = box[2] * box[3] + expected_box[2] * expected_box[3] - intersection
                    iou = intersection / max(union, 1e-9)
                    if iou > best_iou:
                        best_id, best_iou = element_id, iou
                matched = best_id if best_iou >= 0.2 else None
                image_records.append({"xref": xref, "box_in": box, "matched_element_id": matched, "match_iou": round(best_iou, 4), "role": "spec_content" if matched else "unmatched_template_or_renderer_artwork"})
                if matched and not inside(box, page_slide_size):
                    page_report["errors"].append(f"Rendered content image outside slide: {matched}")
                elif not matched and not inside(box, page_slide_size):
                    page_report["warnings"].append(f"Inherited/unmatched artwork extends beyond slide or has renderer bleed: xref {xref}")
        matched_ids = {record["matched_element_id"] for record in image_records if record["matched_element_id"]}
        for missing_image in sorted(set(expected_images) - matched_ids):
            page_report["errors"].append(f"Expected content image not matched in rendered PDF: {missing_image}")
        safe = slide_layout.get("safe_box_in")
        safe_text_violations = [span["text"][:80] for span, box in zip(spans, text_boxes) if safe and not inside(box, safe)]
        safe_image_violations = [record["matched_element_id"] for record in image_records if record["matched_element_id"] and safe and not inside(record["box_in"], safe)]
        if safe_text_violations:
            page_report["warnings"].append({"safe_box_text_outliers": safe_text_violations, "reason": "PDF glyph boxes can slightly exceed nominal Office text boxes; inspect PNG/diff"})
        if safe_image_violations:
            page_report["errors"].append({"safe_box_content_image_outliers": safe_image_violations})
        page_text = page.get_text("text")
        normalized_page = normalized(page_text)
        expected = []
        text_elements = [element for element in slide_layout.get("elements", []) if element.get("kind") == "text"]
        for element in text_elements:
            wanted = normalized(element["measurement"]["text"])
            exact = bool(wanted) and wanted in normalized_page
            matcher = difflib.SequenceMatcher(None, wanted, normalized_page)
            longest = matcher.find_longest_match().size if wanted else 0
            expected.append({"element_id": element["id"], "normalized_expected_characters": len(wanted), "exact_normalized_containment": exact,
                             "longest_contiguous_match_ratio": round(longest / max(1, len(wanted)), 4)})
        fixed_box_outliers = []
        for span, box in zip(spans, text_boxes):
            best_element, best_coverage = None, 0.0
            span_area = max(box[2] * box[3], 1e-9)
            for element in text_elements:
                expected_box = element["box_in"]
                ix = max(0.0, min(box[0] + box[2], expected_box[0] + expected_box[2]) - max(box[0], expected_box[0]))
                iy = max(0.0, min(box[1] + box[3], expected_box[1] + expected_box[3]) - max(box[1], expected_box[1]))
                coverage = ix * iy / span_area
                if coverage > best_coverage:
                    best_element, best_coverage = element, coverage
            span_text = normalized(span["text"])
            if best_coverage < 0.2 and len(span_text) >= 4:
                textual = [element for element in text_elements if span_text in normalized(element["measurement"]["text"])]
                if len(textual) == 1:
                    best_element = textual[0]
            span["matched_spec_element_id"] = best_element["id"] if best_element else None
            if best_element and not inside(box, best_element["box_in"], tolerance=0.12):
                fixed_box_outliers.append({"element_id": best_element["id"], "text": span["text"][:80], "box_in": box, "fixed_box_in": best_element["box_in"]})
        if fixed_box_outliers:
            page_report["errors"].append({"rendered_text_outside_fixed_content_box": fixed_box_outliers})
        missing = [item["element_id"] for item in expected if not item["exact_normalized_containment"]]
        if missing:
            page_report["errors"].append({"expected_text_not_found_as_normalized_contiguous_strings": missing})
        png = pngs[page_index] if page_index < len(pngs) else None
        pixel = png_metrics(png) if png else {"limitation": "No page PNG available"}
        blank = len(normalized_page) < 3 and not image_boxes and pixel.get("nonwhite_pixel_ratio", 0) < 0.001
        near_blank = len(normalized_page) < 8 and not image_boxes and pixel.get("nonwhite_pixel_ratio", 0) < 0.003
        if blank:
            page_report["errors"].append("Blank page detected")
        elif near_blank:
            page_report["warnings"].append("Near-blank page candidate; inspect contact sheet")
        page_report.update({
            "text_span_count": len(spans), "text_spans": spans, "image_box_count": len(image_boxes), "image_boxes_in": image_boxes, "image_role_matching": image_records,
            "safe_box_in": safe, "expected_text_coverage": expected, "extracted_text_characters": len(page_text),
            "pixel_metrics": pixel, "blank": blank, "near_blank_candidate": near_blank,
        })
        if png and "pdftoppm" in png_method:
            page_report["render_diff"] = raster_diff(page, png, output / "diffs" / f"slide-{number:02d}-diff.png")
        elif png:
            page_report["render_diff"] = {"status": "unavailable", "reason": "PNG already uses the PyMuPDF fallback; comparing it with another PyMuPDF raster would not be independent"}
        audit["pages"].append(page_report)
        audit["errors"].extend(f"Slide {number}: {json.dumps(error, ensure_ascii=False)}" for error in page_report["errors"])
        audit["warnings"].extend(f"Slide {number}: {json.dumps(warning, ensure_ascii=False)}" for warning in page_report["warnings"])
        write_json(output / "diagnostics" / f"slide-{number:02d}.json", page_report)
    audit["font_inventory"]["pptx_requested"] = requested_fonts
    audit["font_inventory"]["pdf_rendered"] = sorted(actual_fonts)
    for requested in requested_fonts:
        target = re.sub(r"[^a-z0-9]", "", requested.lower())
        if not any(target in re.sub(r"[^a-z0-9]", "", actual.lower()) for actual in actual_fonts):
            audit["font_inventory"]["substitution_candidates"].append({"requested": requested, "status": "requested family name absent from PDF font inventory; possible substitution or font naming difference"})
    if audit["errors"]:
        audit["status"] = "error"
    elif audit["warnings"] or audit["font_inventory"]["substitution_candidates"]:
        audit["status"] = "measured_with_warnings"
    if pngs:
        contact_sheet(pngs, output / "contact_sheet.png")
    document.close()
    write_json(output / "render_audit.json", audit)
    return audit
