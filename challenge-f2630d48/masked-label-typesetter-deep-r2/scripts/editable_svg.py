#!/usr/bin/env python3
"""Write an editable SVG companion from a rendered plan and pre-text raster."""
from __future__ import annotations

import base64
import json
import os
import xml.etree.ElementTree as ET
from pathlib import Path
from typing import Any

from label_layout import parse_color
from raster_common import FontSet, PlanError, load_json, open_raster


SVG_NS = "http://www.w3.org/2000/svg"
XML_NS = "http://www.w3.org/XML/1998/namespace"
ET.register_namespace("", SVG_NS)


def _font_style(font: Any) -> tuple[str, str, str]:
    """Return family, weight, and style from Pillow's local font metadata."""
    try:
        family, style = font.getname()
    except Exception:
        family, style = "sans-serif", "Regular"
    lowered = style.lower()
    weight = "bold" if "bold" in lowered or "semibold" in lowered else "normal"
    font_style = "italic" if "italic" in lowered or "oblique" in lowered else "normal"
    return str(family), weight, font_style


def write_editable_svg(plan_path: str | Path, pretext_path: str | Path, destination: str | Path) -> Path:
    """Create SVG with the exact pre-text raster plus editable text runs.

    The raster preserves all non-target pixels. Text remains real SVG <text>/<tspan>
    nodes with the same baseline positions and fallback-font runs used by Pillow.
    Font substitution on another machine is possible; the metadata records the
    audited local font paths and exact expected strings for later verification.
    """
    plan = load_json(plan_path)
    pretext = open_raster(pretext_path)
    if plan.get("layout_status") != "complete":
        raise PlanError("editable SVG requires a complete rendered plan")
    canvas = plan.get("canvas", {})
    if (canvas.get("width"), canvas.get("height")) != pretext.size:
        raise PlanError("rendered plan and pre-text image dimensions differ")

    import io
    png = io.BytesIO()
    pretext.save(png, format="PNG")
    encoded = base64.b64encode(png.getvalue()).decode("ascii")

    root = ET.Element(f"{{{SVG_NS}}}svg", {
        "width": str(pretext.width),
        "height": str(pretext.height),
        "viewBox": f"0 0 {pretext.width} {pretext.height}",
        "version": "1.1",
    })
    ET.SubElement(root, f"{{{SVG_NS}}}title").text = "Editable scientific figure labels"
    ET.SubElement(root, f"{{{SVG_NS}}}desc").text = (
        "Non-target raster is embedded unchanged. Labels are editable SVG text; "
        "font substitution may alter metrics on systems without the audited fonts."
    )
    metadata = {
        "case_id": plan.get("case_id"),
        "source_sha256": plan.get("source_sha256"),
        "language_mode": plan.get("language_mode"),
        "labels": [
            {
                "id": label.get("id"),
                "expected_text": label.get("layout", {}).get("expected_text"),
                "expected_sha256": label.get("layout", {}).get("expected_sha256"),
                "font_paths": label.get("layout", {}).get("font", {}).get("paths", []),
                "font_indexes": label.get("layout", {}).get("font", {}).get("indexes", []),
                "font_size": label.get("layout", {}).get("font", {}).get("size"),
                "ascent": label.get("layout", {}).get("font", {}).get("ascent"),
                "descent": label.get("layout", {}).get("font", {}).get("descent"),
            }
            for label in plan.get("labels", [])
        ],
    }
    ET.SubElement(root, f"{{{SVG_NS}}}metadata").text = json.dumps(metadata, ensure_ascii=False, sort_keys=True)
    ET.SubElement(root, f"{{{SVG_NS}}}image", {
        "x": "0", "y": "0", "width": str(pretext.width), "height": str(pretext.height),
        "href": f"data:image/png;base64,{encoded}",
    })

    for label in plan.get("labels", []):
        layout = label["layout"]
        font_data = layout["font"]
        fonts = FontSet(
            [Path(path) for path in font_data["paths"]],
            int(font_data["size"]),
            list(font_data["indexes"]),
        )
        font_styles = [_font_style(font) for font in fonts.fonts]
        color = parse_color(layout["text_color"])
        fill = "#" + "".join(f"{channel:02x}" for channel in color[:3])
        plate = layout.get("plate")
        if plate:
            x0, y0, x1, y1 = plate["rect"]
            plate_color = parse_color(plate["color"])
            ET.SubElement(root, f"{{{SVG_NS}}}rect", {
                "x": str(x0), "y": str(y0), "width": str(x1 - x0), "height": str(y1 - y0),
                "fill": "#" + "".join(f"{channel:02x}" for channel in plate_color[:3]),
            })
        for line in layout["lines"]:
            text = ET.SubElement(root, f"{{{SVG_NS}}}text", {
                "x": str(line["x"]),
                "y": str(line["baseline"]),
                "fill": fill,
                "font-size": str(font_data["size"]),
                f"{{{XML_NS}}}space": "preserve",
                "data-label-id": str(label["id"]),
                "data-line-bbox": " ".join(str(value) for value in line["bbox"]),
                "data-expected-sha256": str(layout["expected_sha256"]),
            })
            for font_index, run in fonts.runs(line["text"]):
                family, weight, style = font_styles[font_index]
                fallback_paths = [str(path) for path in fonts.paths[font_index:]]
                families: list[str] = []
                for fallback_index in range(font_index, len(font_styles)):
                    fallback_family = font_styles[fallback_index][0]
                    if fallback_family not in families:
                        families.append(fallback_family)
                families.append("sans-serif")
                span = ET.SubElement(text, f"{{{SVG_NS}}}tspan", {
                    "font-family": ", ".join(families),
                    "font-weight": weight,
                    "font-style": style,
                    "data-font-path": str(fonts.paths[font_index]),
                    "data-font-index": str(font_index),
                    "data-font-fallback-paths": json.dumps(fallback_paths, ensure_ascii=False),
                })
                span.text = run

    target = Path(destination)
    target.parent.mkdir(parents=True, exist_ok=True)
    temporary = target.with_name(target.name + ".tmp")
    ET.ElementTree(root).write(temporary, encoding="utf-8", xml_declaration=True, short_empty_elements=True)
    os.replace(temporary, target)
    return target
