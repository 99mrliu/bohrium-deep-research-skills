#!/usr/bin/env python3
"""Introspection of real PPTX masters, layouts, placeholders, and relationships."""
from __future__ import annotations

from pathlib import Path
from typing import Any

from pptx import Presentation
from pptx.opc.constants import RELATIONSHIP_TYPE as RT

from common import rel, sha256

EMU = 914400


def inches(value: Any) -> float | None:
    return round(int(value) / EMU, 5) if value is not None else None


def shape_record(shape: Any) -> dict[str, Any]:
    record: dict[str, Any] = {
        "name": shape.name,
        "shape_type": str(shape.shape_type),
        "box_in": [inches(shape.left), inches(shape.top), inches(shape.width), inches(shape.height)],
        "is_placeholder": bool(shape.is_placeholder),
    }
    if shape.is_placeholder:
        fmt = shape.placeholder_format
        record["placeholder"] = {"index": int(fmt.idx), "type": str(fmt.type)}
    return record


def theme_record(master: Any) -> dict[str, Any]:
    result: dict[str, Any] = {"relationship_inspected": True, "found": False}
    try:
        theme = master.part.part_related_by(RT.THEME)
        result.update({"found": True, "partname": str(theme.partname)})
        root = theme._element
        ns = {"a": "http://schemas.openxmlformats.org/drawingml/2006/main"}
        major = root.find(".//a:themeElements/a:fontScheme/a:majorFont/a:latin", ns)
        minor = root.find(".//a:themeElements/a:fontScheme/a:minorFont/a:latin", ns)
        result["fonts"] = {
            "major_latin": major.get("typeface") if major is not None else None,
            "minor_latin": minor.get("typeface") if minor is not None else None,
        }
        colors: dict[str, str] = {}
        scheme = root.find(".//a:themeElements/a:clrScheme", ns)
        if scheme is not None:
            for child in scheme:
                color = next(iter(child), None)
                if color is not None:
                    colors[child.tag.split("}")[-1]] = color.get("val") or color.get("lastClr") or "unknown"
        result["colors"] = colors
        result["theme_name"] = root.get("name")
    except (KeyError, AttributeError, ValueError) as exc:
        result["limitation"] = f"Theme relationship or XML unavailable: {exc}"
    return result


def audit_template(path: Path | None, input_root: Path) -> dict[str, Any]:
    if path is None:
        return {"status": "failed", "errors": ["No .pptx template was declared or discovered."], "template": None}
    result: dict[str, Any] = {
        "status": "measured",
        "template": rel(path, input_root),
        "sha256": sha256(path),
        "measurement_scope": "python-pptx object model and OPC relationships; not a visual certification",
    }
    try:
        prs = Presentation(str(path))
        result["slide_size_in"] = [inches(prs.slide_width), inches(prs.slide_height)]
        masters = []
        for master_index, master in enumerate(prs.slide_masters):
            layouts = []
            for layout_index, layout in enumerate(master.slide_layouts):
                layouts.append({
                    "layout_index_in_master": layout_index,
                    "name": layout.name,
                    "partname": str(layout.part.partname),
                    "shapes": [shape_record(shape) for shape in layout.shapes],
                    "placeholders": [shape_record(shape) for shape in layout.placeholders],
                })
            masters.append({
                "master_index": master_index,
                "partname": str(master.part.partname),
                "shapes": [shape_record(shape) for shape in master.shapes],
                "theme": theme_record(master),
                "layouts": layouts,
            })
        result["masters"] = masters
        slides = []
        for slide_index, slide in enumerate(prs.slides, start=1):
            related = slide.part.part_related_by(RT.SLIDE_LAYOUT)
            declared = slide.slide_layout
            actual_part = str(related.partname)
            slides.append({
                "slide_number": slide_index,
                "slide_layout_property": declared.name,
                "actual_layout_part_from_opc_relationship": actual_part,
                "relationship_matches_property": actual_part == str(declared.part.partname),
                "actual_layout_name": related.name,
                "shapes": [shape_record(shape) for shape in slide.shapes],
            })
        result["existing_slide_layout_relationships"] = slides
        result["all_existing_relationships_match"] = all(item["relationship_matches_property"] for item in slides)
        result["layout_count"] = sum(len(master["layouts"]) for master in masters)
        result["errors"] = []
        return result
    except Exception as exc:
        result.update({"status": "failed", "errors": [f"Template introspection failed: {type(exc).__name__}: {exc}"]})
        return result


def select_layout(prs: Presentation, slide_spec: dict[str, Any]) -> tuple[Any | None, str | None]:
    layouts = [layout for master in prs.slide_masters for layout in master.slide_layouts]
    if "layout_index" in slide_spec:
        try:
            index = int(slide_spec["layout_index"])
            if index < 0 or index >= len(layouts):
                return None, f"layout_index {index} outside 0..{len(layouts)-1}"
            return layouts[index], None
        except (TypeError, ValueError):
            return None, "layout_index must be an integer"
    name = slide_spec.get("layout") or slide_spec.get("layout_name")
    if name:
        matches = [layout for layout in layouts if layout.name == name]
        if not matches:
            return None, f"Unknown layout {name!r}; available: {[layout.name for layout in layouts]}"
        if len(matches) > 1:
            return None, f"Ambiguous layout name {name!r} occurs on {len(matches)} layouts; use flattened layout_index instead"
        return matches[0], None
    if not layouts:
        return None, "Template has no slide layouts"
    return layouts[0], None
