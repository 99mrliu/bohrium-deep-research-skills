#!/usr/bin/env python3
"""Realize a fitted plan using native PPTX placeholders and editable notes."""
import argparse
import json
from pathlib import Path

from pptx import Presentation
from pptx.oxml.xmlchemy import OxmlElement
from pptx.util import Pt


def remove_examples(prs):
    for slide_id in list(prs.slides._sldIdLst):
        prs.part.drop_rel(slide_id.rId)
        prs.slides._sldIdLst.remove(slide_id)


def by_idx(slide, idx):
    return next((p for p in slide.placeholders if p.placeholder_format.idx == idx), None)


def fallback_body(slide):
    for shape in slide.placeholders:
        kind = getattr(shape.placeholder_format.type, "name", "")
        if kind in ("BODY", "OBJECT", "SUBTITLE"):
            return shape
    return slide.shapes.add_textbox(500000, 1400000, 10000000, 4200000)


def style_paragraph(paragraph, size, family, bold=False):
    paragraph.font.size = Pt(size)
    paragraph.font.name = family
    paragraph.font.bold = bold


def build(plan, output):
    output = Path(output)
    output.mkdir(parents=True, exist_ok=True)
    template = plan.get("template_path")
    prs = Presentation(template) if template else Presentation()
    if plan.get("mode", "create") == "create":
        remove_examples(prs)
    layouts = {layout.name: layout for layout in prs.slide_layouts}
    changes, mapping, fallbacks = [], [], []
    for number, spec in enumerate(plan.get("slides", []), 1):
        source_slide = spec.get("source_slide")
        if plan.get("mode") in ("edit", "adapt") and isinstance(source_slide, int) and 1 <= source_slide <= len(prs.slides):
            slide = prs.slides[source_slide - 1]
            action = "modified-in-place"
        else:
            layout = layouts.get(spec.get("layout_name"))
            if layout is None:
                raise ValueError(f"Unknown layout {spec.get('layout_name')} for {spec.get('slide_id')}")
            slide = prs.slides.add_slide(layout)
            action = "added-from-native-layout"
        title = slide.shapes.title
        if title is None:
            title = slide.shapes.add_textbox(450000, 250000, 11000000, 750000)
            fallbacks.append({"slide_id": spec["slide_id"], "kind": "title_textbox"})
        title.text = spec.get("title", "")
        fonts = spec.get("resolved_fonts", {})
        family = fonts.get("family", spec.get("font_family", "Arial"))
        for paragraph in title.text_frame.paragraphs:
            style_paragraph(paragraph, fonts.get("title", spec.get("title_font_pt", 28)), family, True)
        ph_idx = spec.get("resolved_placeholders", {}).get("body", {}).get("idx", spec.get("body_placeholder_idx"))
        body = by_idx(slide, ph_idx) if ph_idx is not None else fallback_body(slide)
        if body is None:
            body = fallback_body(slide)
            fallbacks.append({"slide_id": spec["slide_id"], "kind": "body_textbox"})
        frame = body.text_frame
        frame.clear()
        frame.word_wrap = True
        claim = frame.paragraphs[0]
        claim.text = spec.get("claim", "")
        style_paragraph(claim, fonts.get("claim", spec.get("claim_font_pt", 20)), family, True)
        if claim.text:
            claim._p.get_or_add_pPr().append(OxmlElement("a:buNone"))
        for text in spec.get("bullets", []):
            paragraph = frame.add_paragraph()
            paragraph.text = text
            paragraph.space_before = Pt(6)
            style_paragraph(paragraph, fonts.get("body", spec.get("body_font_pt", 18)), family)
        visual = spec.get("visual")
        if visual:
            x, y, width, height = visual["resolved_box_pt"]
            slide.shapes.add_picture(visual["path"], int(x * 12700), int(y * 12700), int(width * 12700), int(height * 12700))
        footer = slide.shapes.add_textbox(int(prs.slide_width * .05), int(prs.slide_height * .91),
                                          int(prs.slide_width * .9), int(prs.slide_height * .055))
        footer.text = " | ".join(spec.get("evidence", []))
        for paragraph in footer.text_frame.paragraphs:
            style_paragraph(paragraph, 8, family)
        slide.notes_slide.notes_text_frame.text = spec.get("notes", "") + "\n\nEvidence: " + "; ".join(spec.get("evidence", []))
        changes.append({"slide_id": spec["slide_id"], "source_slide": source_slide, "action": action,
                        "layout": slide.slide_layout.name, "reason": "Apply fitted content within native template geometry"})
        mapping.append({"slide_id": spec["slide_id"], "slide_number": number,
                        "title": spec.get("title"), "claim": spec.get("claim"),
                        "bullets": spec.get("bullets"), "evidence": spec.get("evidence"),
                        "visual": visual, "notes": spec.get("notes")})
    path = output / "presentation.pptx"
    prs.save(str(path))
    (output / "evidence_map.json").write_text(json.dumps({"case_id": plan.get("case_id"),
        "synthetic_example": bool(plan.get("synthetic_example")), "slides": mapping}, ensure_ascii=False, indent=2), encoding="utf-8")
    (output / "change_log.json").write_text(json.dumps({"case_id": plan.get("case_id"), "changes": changes,
        "textbox_fallbacks": fallbacks}, ensure_ascii=False, indent=2), encoding="utf-8")
    return {"pptx": str(path), "slide_count": len(prs.slides), "changes": changes, "textbox_fallbacks": fallbacks}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--plan", required=True)
    parser.add_argument("--output", required=True)
    args = parser.parse_args()
    plan = json.loads(Path(args.plan).read_text(encoding="utf-8"))
    print(json.dumps(build(plan, args.output), ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
