#!/usr/bin/env python3
"""Generate a minimal, deterministic, wholly SYNTHETIC input case and deck spec."""
from __future__ import annotations

import argparse
from copy import deepcopy
import json
from pathlib import Path

from PIL import Image, ImageDraw
from pptx import Presentation
from pptx.dml.color import RGBColor
from pptx.enum.shapes import MSO_SHAPE
from pptx.util import Inches
import pymupdf


def generate(root: Path) -> None:
    input_dir = root / "input"
    materials = input_dir / "materials"
    materials.mkdir(parents=True, exist_ok=True)
    source_pdf = materials / "synthetic-source.pdf"
    document = pymupdf.open()
    for page_number, lines in enumerate([
        ["SYNTHETIC SOURCE — NOT REAL RESEARCH", "Synthetic research question: Can a fixed layout box expose deliberate overflow?", "The synthetic method places editable text inside measured boxes.", "Synthetic limitation: this example does not test scientific correctness."],
        ["SYNTHETIC SOURCE — PAGE 2", "Synthetic result: two of two synthetic checks were observed.", "The synthetic figure contains two equal bars labelled A and B.", "All names, claims, and numbers in this example are synthetic."],
    ], start=1):
        page = document.new_page(width=640, height=480)
        y = 54
        for line in lines:
            page.insert_text((48, y), line, fontsize=13 if y == 54 else 11, fontname="helv", color=(0.1, 0.15, 0.25))
            y += 44
        if page_number == 2:
            page.draw_rect(pymupdf.Rect(90, 270, 150, 390), color=(0.1, 0.3, 0.7), fill=(0.3, 0.55, 0.85))
            page.draw_rect(pymupdf.Rect(220, 270, 280, 390), color=(0.6, 0.25, 0.1), fill=(0.9, 0.55, 0.25))
            page.insert_text((110, 415), "A", fontsize=12)
            page.insert_text((240, 415), "B", fontsize=12)
    document.set_metadata({"title": "SYNTHETIC source", "author": "SYNTHETIC generator", "subject": "Not research; Skill smoke test only"})
    document.save(str(source_pdf))
    document.close()

    chart = Image.new("RGB", (900, 540), "white")
    draw = ImageDraw.Draw(chart)
    draw.rectangle((0, 0, 899, 539), outline="#26364a", width=4)
    draw.text((40, 30), "SYNTHETIC FIGURE — EQUAL BARS", fill="#26364a")
    draw.rectangle((180, 150, 340, 440), fill="#4b8dc9")
    draw.rectangle((550, 150, 710, 440), fill="#e58b45")
    draw.text((245, 465), "A", fill="#26364a")
    draw.text((615, 465), "B", fill="#26364a")
    chart.save(materials / "synthetic-chart.png")

    prs = Presentation()
    prs.slide_width = Inches(13.333333)
    prs.slide_height = Inches(7.5)
    content = prs.slide_layouts[1]
    content.name = "Synthetic Content"
    blank = prs.slide_layouts[6]
    blank.name = "Synthetic Blank"
    existing = prs.slides.add_slide(content)
    existing.shapes.title.text = "SYNTHETIC template relationship probe"
    # python-pptx cannot directly add layout shapes; clone real editable shape XML
    # from a slide into each layout's shape tree so new slides inherit the artwork.
    accent = existing.shapes.add_shape(MSO_SHAPE.RECTANGLE, Inches(0), Inches(0), Inches(13.333333), Inches(0.12))
    accent.fill.solid()
    accent.fill.fore_color.rgb = RGBColor(30, 91, 140)
    accent.line.fill.background()
    content.shapes._spTree.insert_element_before(deepcopy(accent.element), "p:extLst")
    band = existing.shapes.add_shape(MSO_SHAPE.RECTANGLE, Inches(0), Inches(7.32), Inches(13.333333), Inches(0.18))
    band.fill.solid()
    band.fill.fore_color.rgb = RGBColor(232, 139, 66)
    band.line.fill.background()
    blank.shapes._spTree.insert_element_before(deepcopy(band.element), "p:extLst")
    template_path = materials / "synthetic-template.pptx"
    prs.save(str(template_path))

    case = {
        "case_id": "SYNTHETIC-RENDER-001",
        "template": "materials/synthetic-template.pptx",
        "output_contract": {"fields": ["editable_presentation", {"name": "evidence_mapping", "type": "object"}, {"name": "render_record", "type": "object"}, {"name": "slide_previews", "type": "array"}]},
        "synthetic": True,
    }
    (input_dir / "case.json").write_text(json.dumps(case, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    (input_dir / "task.md").write_text("# SYNTHETIC example only\n\nBuild three slides from the synthetic source and custom template. No statement is real research.\n", encoding="utf-8")
    spec = {
        "spec_version": 1,
        "template_mode": "replace",
        "safe_in": [0.35, 0.3, 12.633333, 6.8],
        "defaults": {"font_family": "Arial", "font_size_pt": 18, "font_floor_pt": 12, "line_spacing": 1.12, "autofit": False},
        "slides": [
            {"id": "synthetic-question", "layout": "Synthetic Content", "title": "SYNTHETIC: Fixed-box question", "bullets": ["The source and all claims are synthetic.", "Editable text uses measured boxes.", "Overflow is reported, not hidden by tiny fonts."], "notes": "Synthetic talk track: explain that this is only a rendering smoke test.", "evidence": [{"source": "materials/synthetic-source.pdf", "page": 1, "quote": "The synthetic method places editable text inside measured boxes."}]},
            {"id": "synthetic-figure", "layout": "Synthetic Blank", "title": "SYNTHETIC: Aspect-fit figure", "shapes": [{"id": "chart", "kind": "image", "path": "materials/synthetic-chart.png", "box_in": [0.65, 1.35, 7.6, 5.25]}, {"id": "caption", "kind": "text", "box_in": [8.55, 1.35, 4.05, 5.25], "text": "SYNTHETIC RESULT\nTwo equal bars labelled A and B.\n\nThe picture keeps its source aspect ratio and stays inside its fixed container.", "font_size_pt": 20, "font_floor_pt": 14, "line_spacing": 1.15}], "notes": "Synthetic talk track: compare A and B without treating them as data.", "evidence": [{"source": "materials/synthetic-source.pdf", "page": 2, "quote": "The synthetic figure contains two equal bars labelled A and B."}]},
            {"id": "synthetic-limit", "layout": "Synthetic Content", "title": "SYNTHETIC: Limits and audit", "bullets": ["PPTX and PDF page counts are compared.", "Expected text is searched in extracted PDF text.", "Scientific validity is outside this synthetic test."], "notes": "Synthetic talk track: close with the limits of automated rendering checks.", "evidence": [{"source": "materials/synthetic-source.pdf", "page": 1, "quote": "Synthetic limitation: this example does not test scientific correctness."}]},
        ],
    }
    (root / "synthetic_deck_spec.json").write_text(json.dumps(spec, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, required=True, help="Caller-owned runtime directory; never the Skill bundle")
    args = parser.parse_args()
    generate(args.root.resolve())
    print(f"SYNTHETIC inputs written under {args.root.resolve()}")


if __name__ == "__main__":
    main()
