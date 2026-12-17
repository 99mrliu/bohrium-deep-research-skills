#!/usr/bin/env python3
"""Build editable slides from deck_spec.json using only measured fixed boxes."""
from __future__ import annotations

from pathlib import Path
from typing import Any

from PIL import Image
from pptx import Presentation
from pptx.dml.color import RGBColor
from pptx.enum.shapes import PP_PLACEHOLDER
from pptx.oxml.xmlchemy import OxmlElement
from pptx.util import Inches, Pt

from common import rel
from layout_solver import FontResolver, aspect_fit, box_inside, intersection_area, measure_text
from template_audit import inches, select_layout


def emu_box(box: list[float]) -> tuple[Any, Any, Any, Any]:
    return tuple(Inches(float(value)) for value in box)  # type: ignore[return-value]


def parse_box(value: Any, slide_size: list[float]) -> list[float]:
    if isinstance(value, dict):
        if all(key in value for key in ("x", "y", "w", "h")):
            value = [value["x"], value["y"], value["w"], value["h"]]
        else:
            raise ValueError("Box object needs x, y, w, h in inches")
    if not isinstance(value, (list, tuple)) or len(value) != 4:
        raise ValueError("Box must be [x, y, width, height] in inches")
    box = [float(item) for item in value]
    if box[2] <= 0 or box[3] <= 0 or min(box) < 0:
        raise ValueError("Box coordinates must be nonnegative and dimensions positive")
    return [round(item, 5) for item in box]


def normalized_box(value: Any, slide_size: list[float]) -> list[float]:
    box = parse_box(value, slide_size)
    return [box[0] * slide_size[0], box[1] * slide_size[1], box[2] * slide_size[0], box[3] * slide_size[1]]


def rgb(value: Any) -> RGBColor | None:
    if not value:
        return None
    text = str(value).lstrip("#")
    if len(text) != 6:
        raise ValueError(f"Invalid RGB color: {value}")
    return RGBColor.from_string(text.upper())


def put_text(shape: Any, measurement: dict[str, Any], color: Any = None) -> None:
    frame = shape.text_frame
    frame.clear()
    frame.word_wrap = True
    frame.margin_left = frame.margin_right = Inches(0.06)
    frame.margin_top = frame.margin_bottom = Inches(0.06)
    lines = measurement["text"].split("\n") if measurement["text"] else [""]
    for index, line in enumerate(lines):
        paragraph = frame.paragraphs[0] if index == 0 else frame.add_paragraph()
        # Manual bullet prefixes are part of measured text. Suppress inherited
        # automatic bullet glyphs so placeholders do not render duplicate bullets.
        properties = paragraph._p.get_or_add_pPr()
        for child in list(properties):
            if child.tag.rsplit("}", 1)[-1] in {"buChar", "buAutoNum", "buNone", "buBlip"}:
                properties.remove(child)
        properties.append(OxmlElement("a:buNone"))
        run = paragraph.add_run()
        run.text = line
        run.font.name = measurement["font"]["requested"]
        run.font.size = Pt(measurement["selected_font_size_pt"])
        paragraph.line_spacing = measurement["line_spacing"]
        paragraph.space_before = Pt(0)
        paragraph.space_after = Pt(0)
        font_color = rgb(color)
        if font_color:
            run.font.color.rgb = font_color


def placeholder_box(shape: Any) -> list[float]:
    return [inches(shape.left), inches(shape.top), inches(shape.width), inches(shape.height)]  # type: ignore[list-item]


def find_placeholder(slide: Any, kinds: set[Any], index: int | None = None) -> Any | None:
    for shape in slide.placeholders:
        fmt = shape.placeholder_format
        if index is not None and int(fmt.idx) == index:
            return shape
        if index is None and fmt.type in kinds:
            return shape
    return None


def resolve_asset(raw: str, spec_dir: Path, input_root: Path) -> Path | None:
    candidate = Path(raw)
    choices = [candidate] if candidate.is_absolute() else [spec_dir / candidate, input_root / candidate]
    for choice in choices:
        if choice.is_file():
            return choice.resolve()
    return None


def clear_slides(prs: Presentation) -> int:
    slide_ids = list(prs.slides._sldIdLst)
    for slide_id in slide_ids:
        prs.part.drop_rel(slide_id.rId)
        prs.slides._sldIdLst.remove(slide_id)
    return len(slide_ids)


def build_deck(template: Path, spec: dict[str, Any], spec_path: Path, input_root: Path,
               pptx_path: Path, report_path: Path) -> dict[str, Any]:
    prs = Presentation(str(template))
    slide_size = [inches(prs.slide_width), inches(prs.slide_height)]
    resolver = FontResolver()
    global_safe = parse_box(spec.get("safe_in", [0.2, 0.2, slide_size[0] - 0.4, slide_size[1] - 0.4]), slide_size)
    if not box_inside(global_safe, [0, 0, *slide_size]):
        raise ValueError("Global safe_in box lies outside slide")
    mode = spec.get("template_mode", "replace")
    if mode not in {"replace", "append"}:
        raise ValueError("template_mode must be replace or append")
    removed = clear_slides(prs) if mode == "replace" else 0
    retained_count = len(prs.slides)
    defaults = spec.get("defaults", {})
    report: dict[str, Any] = {
        "status": "measured",
        "method": "Fixed-box deterministic Pillow text metrics; no below-floor shrinking; aspect-fit raster images",
        "slide_size_in": slide_size,
        "global_safe_box_in": global_safe,
        "template_existing_slides_removed": removed,
        "template_existing_slides_retained": retained_count,
        "font_resolver_limitations": resolver.limitations,
        "slides": [{"slide_number": index, "id": f"retained-{index:02d}", "status": "retained_not_layout_solved", "elements": [], "errors": [], "warnings": ["Pre-existing slide retained; its content was not solved by this run"], "safe_box_in": None} for index in range(1, retained_count + 1)],
        "errors": [],
        "warnings": [],
        "limitations": ["Pillow measurements are pre-render estimates; final PDF geometry is audited separately.", "Inherited layout artwork overlap is not treated as a content collision."],
    }
    slide_specs = spec.get("slides")
    if not isinstance(slide_specs, list) or not slide_specs:
        report["errors"].append("deck_spec.json must contain a nonempty slides array")
        report["status"] = "failed"
        report_path.parent.mkdir(parents=True, exist_ok=True)
        import common
        common.write_json(report_path, report)
        raise ValueError(report["errors"][0])
    slide_ids = [str(slide.get("id", f"slide-{index:02d}")) for index, slide in enumerate(slide_specs, start=1)]
    duplicate_slide_ids = sorted({slide_id for slide_id in slide_ids if slide_ids.count(slide_id) > 1})
    if duplicate_slide_ids:
        report["errors"].append(f"Slide ids must be unique for evidence mapping; duplicates: {duplicate_slide_ids}")
        report["status"] = "error"
        report_path.parent.mkdir(parents=True, exist_ok=True)
        import common
        common.write_json(report_path, report)
        raise ValueError(report["errors"][0])

    for spec_index, slide_spec in enumerate(slide_specs, start=1):
        slide_number = retained_count + spec_index
        slide_report: dict[str, Any] = {"slide_number": slide_number, "spec_index": spec_index, "id": str(slide_spec.get("id", f"slide-{spec_index:02d}")), "elements": [], "errors": [], "warnings": []}
        report["slides"].append(slide_report)
        layout, error = select_layout(prs, slide_spec)
        if error:
            slide_report["errors"].append(error)
            report["errors"].append(f"Slide {slide_number}: {error}")
            continue
        slide = prs.slides.add_slide(layout)
        slide_report["layout"] = {"name": layout.name, "partname": str(layout.part.partname)}
        safe = parse_box(slide_spec.get("safe_in", global_safe), slide_size)
        slide_report["safe_box_in"] = safe
        planned: list[tuple[dict[str, Any], Any, dict[str, Any] | None]] = []

        def add_text(text: Any, box: list[float], shape: Any | None, element_id: str, options: dict[str, Any]) -> None:
            if text is None or text == "":
                return
            merged = dict(defaults)
            merged.update(options)
            points = float(merged.get("font_size_pt", 18))
            floor = float(merged.get("font_floor_pt", 12))
            if floor <= 0 or points <= 0 or floor > points:
                raise ValueError(f"{element_id}: require 0 < font_floor_pt <= font_size_pt")
            measurement = measure_text(str(text), box, points, floor, float(merged.get("line_spacing", 1.15)),
                                       str(merged.get("font_family", "Arial")), resolver,
                                       bool(merged.get("autofit", False)), merged.get("font_file"))
            element = {"id": element_id, "kind": "text", "box_in": box, "safe_box_in": safe, "measurement": measurement, "color": merged.get("color")}
            planned.append((element, shape, measurement))
            slide_report["elements"].append(element)
            if measurement["overflow"]:
                message = f"Slide {slide_number} {element_id}: text overflows fixed box by {measurement['overflow_in']} in at floor/selected size; not shrunk further"
                slide_report["errors"].append(message)
                report["errors"].append(message)
            if measurement["font"]["status"] in {"fallback_font_file", "pillow_default_metrics"}:
                message = f"Slide {slide_number} {element_id}: {measurement['font']['status']} for {measurement['font']['requested']}"
                slide_report["warnings"].append(message)
                report["warnings"].append(message)

        title = slide_spec.get("title")
        if title:
            title_shape = find_placeholder(slide, {PP_PLACEHOLDER.TITLE, PP_PLACEHOLDER.CENTER_TITLE})
            title_box = placeholder_box(title_shape) if title_shape is not None else [safe[0], safe[1], safe[2], 0.65]
            add_text(title, title_box, title_shape, "title", {"font_size_pt": 28, "font_floor_pt": 20, **slide_spec.get("title_style", {})})
        bullets = slide_spec.get("bullets")
        body = slide_spec.get("body")
        if body is None and isinstance(bullets, list):
            body = "\n".join(f"• {item}" for item in bullets)
        if body:
            body_shape = find_placeholder(slide, {PP_PLACEHOLDER.BODY, PP_PLACEHOLDER.OBJECT})
            body_box = placeholder_box(body_shape) if body_shape is not None else [safe[0], safe[1] + 0.9, safe[2], max(0.5, safe[3] - 0.9)]
            add_text(body, body_box, body_shape, "body", {"font_size_pt": 18, "font_floor_pt": 12, **slide_spec.get("body_style", {})})

        for shape_index, shape_spec in enumerate(slide_spec.get("shapes", []), start=1):
            kind = shape_spec.get("kind", "text")
            element_id = str(shape_spec.get("id", f"shape-{shape_index}"))
            try:
                if "box_in" in shape_spec:
                    box = parse_box(shape_spec["box_in"], slide_size)
                elif "box_norm" in shape_spec:
                    box = normalized_box(shape_spec["box_norm"], slide_size)
                elif "placeholder" in shape_spec:
                    placeholder = find_placeholder(slide, set(), int(shape_spec["placeholder"]))
                    if placeholder is None:
                        raise ValueError(f"Placeholder index {shape_spec['placeholder']} not present on slide")
                    box = placeholder_box(placeholder)
                else:
                    raise ValueError("Explicit shape needs box_in, box_norm, or placeholder")
                if not box_inside(box, [0, 0, *slide_size]):
                    raise ValueError("Shape box lies outside slide")
                if not box_inside(box, safe):
                    message = f"Slide {slide_number} {element_id}: box lies outside slide safe box"
                    if shape_spec.get("allow_outside_safe", False):
                        slide_report["warnings"].append(message)
                        report["warnings"].append(message)
                    else:
                        raise ValueError(message)
                if kind == "text":
                    shape = None
                    if "placeholder" in shape_spec:
                        shape = find_placeholder(slide, set(), int(shape_spec["placeholder"]))
                    add_text(shape_spec.get("text", ""), box, shape, element_id, shape_spec)
                elif kind == "image":
                    source = resolve_asset(str(shape_spec.get("path", "")), spec_path.parent, input_root)
                    if source is None:
                        raise ValueError(f"Image not found: {shape_spec.get('path')}")
                    with Image.open(source) as image:
                        placed = aspect_fit(image.size, box)
                    element = {"id": element_id, "kind": "image", "box_in": box, "placed_box_in": placed, "safe_box_in": safe,
                               "source": rel(source, input_root), "source_pixels": list(image.size), "fit": "aspect-fit, centered, no crop"}
                    planned.append((element, source, None))
                    slide_report["elements"].append(element)
                else:
                    raise ValueError(f"Unsupported shape kind {kind!r}; use text or image")
            except (ValueError, TypeError, OSError) as exc:
                message = f"Slide {slide_number} {element_id}: {exc}"
                slide_report["errors"].append(message)
                report["errors"].append(message)

        # Validate automatic placeholder boxes and pairwise content intersections.
        element_ids = [element["id"] for element, _, _ in planned]
        duplicate_element_ids = sorted({element_id for element_id in element_ids if element_ids.count(element_id) > 1})
        if duplicate_element_ids:
            message = f"Slide {slide_number}: element ids must be unique; duplicates: {duplicate_element_ids}"
            slide_report["errors"].append(message)
            report["errors"].append(message)
        for element, _, _ in planned:
            if not box_inside(element["box_in"], [0, 0, *slide_size]):
                message = f"Slide {slide_number} {element['id']}: inherited/automatic box outside slide"
                slide_report["errors"].append(message)
                report["errors"].append(message)
            if not box_inside(element["box_in"], safe):
                message = f"Slide {slide_number} {element['id']}: inherited/automatic box outside safe box; adjust slide safe_in deliberately or choose another layout"
                slide_report["errors"].append(message)
                report["errors"].append(message)
        for left_index, (left, _, _) in enumerate(planned):
            for right, _, _ in planned[left_index + 1:]:
                area = intersection_area(left["box_in"], right["box_in"])
                if area > 0.002:
                    message = f"Slide {slide_number}: unapproved content overlap {left['id']} / {right['id']} ({area:.4f} sq in)"
                    slide_report["errors"].append(message)
                    report["errors"].append(message)

        # Create only real editable Office text and picture shapes.
        for element, target, measurement in planned:
            try:
                if element["kind"] == "text":
                    shape = target if target is not None else slide.shapes.add_textbox(*emu_box(element["box_in"]))
                    put_text(shape, measurement, element.get("color"))
                    element["pptx_shape_name"] = shape.name
                else:
                    placed = element["placed_box_in"]
                    picture = slide.shapes.add_picture(str(target), *emu_box(placed))
                    picture.name = f"AspectFit_{element['id']}"
                    element["pptx_shape_name"] = picture.name
            except Exception as exc:
                message = f"Slide {slide_number} {element['id']}: PPTX shape creation failed: {exc}"
                slide_report["errors"].append(message)
                report["errors"].append(message)
        notes = slide_spec.get("notes")
        if notes:
            try:
                slide.notes_slide.notes_text_frame.text = str(notes)
                slide_report["notes_attached"] = True
            except (AttributeError, ValueError) as exc:
                message = f"Slide {slide_number}: notes unavailable: {exc}"
                slide_report["warnings"].append(message)
                report["warnings"].append(message)
        slide_report["evidence"] = slide_spec.get("evidence", [])
        slide_report["status"] = "error" if slide_report["errors"] else "measured"

    report["status"] = "error" if report["errors"] else ("measured_with_warnings" if report["warnings"] else "measured")
    pptx_path.parent.mkdir(parents=True, exist_ok=True)
    prs.save(str(pptx_path))
    import common
    common.write_json(report_path, report)
    return report
