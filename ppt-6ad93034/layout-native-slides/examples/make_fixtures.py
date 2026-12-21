#!/usr/bin/env python3
"""Generate a synthetic five-page deck, a real template and a text-layer paper PDF."""
import sys
sys.dont_write_bytecode = True
import argparse, json
from pathlib import Path
from pptx import Presentation
from pptx.util import Inches, Pt
from pptx.dml.color import RGBColor
from reportlab.pdfgen import canvas
from reportlab.lib.pagesizes import letter
from PIL import Image, ImageDraw

PAGES = [
    ["Synthetic study: local slide transactions", "Fingerprint guards prevent stale overwrites."],
    ["The baseline was 42 ms under the synthetic condition.", "Observed: 37 ms under the synthetic condition."],
    ["Cohort A: 24 samples; Cohort B: 24 samples.", "The counts are synthetic and are not biological evidence."],
    ["Geometry moved by 0.35 inch while text stayed fixed.", "This is an object-editing fixture."],
    ["Speaker notes can be changed without moving slide objects.", "Rollback compares normalized slide fingerprints."],
]


def paper(path):
    c = canvas.Canvas(str(path), pagesize=letter)
    for i, lines in enumerate(PAGES, 1):
        c.setFont("Helvetica-Bold", 15)
        c.drawString(54, 738, f"Synthetic paper page {i}")
        c.setFont("Helvetica", 12)
        y = 700
        for line in lines:
            c.drawString(54, y, line)
            y -= 26
        c.setFont("Helvetica-Oblique", 9)
        c.drawString(54, 54, "Synthetic example only; not an official case or a scientific result.")
        c.showPage()
    c.save()


def base_template():
    prs = Presentation()
    prs.slide_width = Inches(13.333333)
    prs.slide_height = Inches(7.5)
    return prs


def template(path):
    prs = base_template()
    prs.save(path)


def starting(path, template_path):
    prs = Presentation(str(template_path))
    visible = [
        ("Local transactions", "Five pages; only requested objects change."),
        ("Timing result", "Baseline: 42 ms"),
        ("Cohort counts", "Cohort A: 18 samples\nCohort B: 24 samples"),
        ("Geometry fixture", "Move this box, preserve this text."),
        ("Closing note", "Notes are edited; visible objects stay fixed."),
    ]
    for i, (title, body) in enumerate(visible, 1):
        slide = prs.slides.add_slide(prs.slide_layouts[6])
        bg = slide.shapes.add_shape(1, 0, 0, prs.slide_width, prs.slide_height)
        bg.name = "Background"
        bg.fill.solid()
        bg.fill.fore_color.rgb = RGBColor(246, 248, 251)
        bg.line.fill.background()
        # Send the background behind all subsequently added shapes.
        slide.shapes._spTree.remove(bg._element)
        slide.shapes._spTree.insert(2, bg._element)
        title_shape = slide.shapes.add_textbox(Inches(0.65), Inches(0.45), Inches(11.8), Inches(0.65))
        title_shape.name = "Title"
        title_shape.text = title
        title_shape.text_frame.paragraphs[0].runs[0].font.size = Pt(28)
        title_shape.text_frame.paragraphs[0].runs[0].font.bold = True
        title_shape.text_frame.paragraphs[0].runs[0].font.color.rgb = RGBColor(24, 52, 78)
        box = slide.shapes.add_textbox(Inches(1.0), Inches(1.65), Inches(7.3), Inches(1.45))
        box.name = "Body"
        box.text = body
        for p in box.text_frame.paragraphs:
            for r in p.runs:
                r.font.size = Pt(24)
                r.font.color.rgb = RGBColor(30, 45, 55)
        foot = slide.shapes.add_textbox(Inches(0.7), Inches(6.85), Inches(5), Inches(0.3))
        foot.name = "Footer"
        foot.text = f"Synthetic fixture / {i}"
        foot.text_frame.paragraphs[0].runs[0].font.size = Pt(10)
        slide.notes_slide.notes_text_frame.text = f"Original speaker note for page {i}."
    prs.save(path)


def figure(path):
    im = Image.new("RGB", (640, 320), "white")
    d = ImageDraw.Draw(im)
    d.rectangle((40, 40, 600, 280), outline=(24, 82, 120), width=8)
    d.rectangle((90, 170, 220, 240), fill=(98, 165, 205))
    d.rectangle((280, 105, 410, 240), fill=(35, 110, 155))
    d.text((90, 65), "SYNTHETIC IMAGE - NOT DATA", fill=(20, 40, 60))
    im.save(path)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--root", required=True)
    ap.add_argument("--kind", choices=["edit", "create"], required=True)
    args = ap.parse_args()
    root = Path(args.root)
    root.mkdir(parents=True, exist_ok=True)
    template_path = root / "template.pptx"
    paper_path = root / "paper.pdf"
    template(template_path)
    paper(paper_path)
    figure(root / "figure.png")
    materials = {"template": "template.pptx", "paper": "paper.pdf"}
    if args.kind == "edit":
        starting(root / "starting.pptx", template_path)
        materials["starting_deck"] = "starting.pptx"
    case = {"case_id": f"synthetic-layout-native-{args.kind}", "mode": args.kind, "materials": materials,
            "output_contract": {"fields": ["case_id", "status", "editable_source", "export_artifact", "content_map",
                                               {"name": "compliance_checks", "type": "object"},
                                               {"name": "exceptions", "type": "array"},
                                               {"name": "unmapped_metrics", "type": "object"},
                                               "sources", {"name": "uncertainty", "type": "array"}, "change_log"]}}
    (root / "case.json").write_text(json.dumps(case, indent=2) + "\n", encoding="utf-8")
    task = f"Synthetic {args.kind} task. Use the real template and paper. Preserve every unrequested slide and object.\n"
    if args.kind == "edit":
        task += "Edit only pages 2-5 as declared in operations.json; page 1 is the untouched control.\n"
    else:
        task += "Create two editable slides from the template and include the declared synthetic image.\n"
    (root / "task.md").write_text(task, encoding="utf-8")
    print(root)


if __name__ == "__main__":
    main()
