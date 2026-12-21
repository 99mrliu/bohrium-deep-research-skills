#!/usr/bin/env python3
"""Composite only authorized masks, then draw exact text with Pillow metrics."""
from __future__ import annotations

import argparse
from pathlib import Path
from typing import Any

from PIL import Image, ImageDraw

from label_layout import parse_color, prepare_background
from raster_common import FontSet, PlanError, dump_json, load_json, open_raster, resolve_path


def render_text_layer(label: dict[str, Any], size: tuple[int, int]) -> Image.Image:
    """Render before mask clipping so an independent audit can detect clipped ink."""
    layer = Image.new("RGBA", size, (0, 0, 0, 0))
    layout = label["layout"]
    font_data = layout["font"]
    fonts = FontSet([Path(path) for path in font_data["paths"]], int(font_data["size"]), list(font_data["indexes"]))
    color = parse_color(layout["text_color"])
    draw = ImageDraw.Draw(layer)
    for line in layout["lines"]:
        cursor = float(line["x"])
        baseline = float(line["baseline"])
        for font_index, run in fonts.runs(line["text"]):
            font = fonts.fonts[font_index]
            draw.text((cursor, baseline), run, font=font, fill=color, anchor="ls")
            cursor += float(font.getlength(run))
    return layer


def composite(plan: dict[str, Any], plan_path: str | Path) -> tuple[Image.Image, Image.Image, Image.Image, dict[str, Image.Image]]:
    if plan.get("layout_status") != "complete":
        raise PlanError("run label_layout.py first; renderable plan is incomplete")
    source = open_raster(resolve_path(plan_path, plan["source_image"]))
    base, masks = prepare_background(plan, plan_path, source)
    # Plates are also clipped to their own authorized mask, despite layout's conservative checks.
    for label in plan["labels"]:
        plate = label["layout"].get("plate")
        if not plate:
            continue
        plate_layer = Image.new(source.mode, source.size, (0, 0, 0, 0) if source.mode == "RGBA" else (0, 0, 0))
        draw = ImageDraw.Draw(plate_layer)
        rect = plate["rect"]
        draw.rectangle((rect[0], rect[1], rect[2] - 1, rect[3] - 1), fill=parse_color(plate["color"]))
        base = Image.composite(plate_layer, base, masks[label["id"]])
    prepared = base.copy()
    rgba = base.convert("RGBA")
    for label in plan["labels"]:
        text_layer = render_text_layer(label, source.size)
        clipped = Image.composite(text_layer, Image.new("RGBA", source.size, (0, 0, 0, 0)), masks[label["id"]])
        rgba.alpha_composite(clipped)
    final = rgba.convert(source.mode)
    return final, prepared, source, masks


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("plan", help="renderable plan from label_layout.py")
    parser.add_argument("--output", required=True, help="corrected PNG")
    parser.add_argument("--pretext-output", required=True, help="background after reconstruction/plates, before text")
    args = parser.parse_args()
    try:
        final, prepared, _, _ = composite(load_json(args.plan), args.plan)
        Path(args.output).parent.mkdir(parents=True, exist_ok=True)
        Path(args.pretext_output).parent.mkdir(parents=True, exist_ok=True)
        final.save(args.output, format="PNG")
        prepared.save(args.pretext_output, format="PNG")
    except (PlanError, OSError) as error:
        print(f"COMPOSITION ERROR: {error}")
        return 2
    print(f"Composited authorized labels: {args.output}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
