#!/usr/bin/env python3
"""Build an editable evidence-linked deck while retaining the supplied template."""
import argparse
import json
from pathlib import Path

import pymupdf
from pptx import Presentation
from pptx.enum.shapes import PP_PLACEHOLDER
from pptx.util import Pt
from pptx.oxml.xmlchemy import OxmlElement


def remove_all_slides(prs):
    for slide_id in list(prs.slides._sldIdLst):
        prs.part.drop_rel(slide_id.rId)
        prs.slides._sldIdLst.remove(slide_id)


def layout_for(prs, requested, first):
    if requested:
        for layout in prs.slide_layouts:
            if layout.name == requested:
                return layout
    desired = ("title",) if first else ("title and content", "title and body", "content")
    for needle in desired:
        for layout in prs.slide_layouts:
            if needle in layout.name.lower():
                return layout
    return prs.slide_layouts[min(1 if not first else 0, len(prs.slide_layouts) - 1)]


def text_placeholder(slide):
    for shape in slide.placeholders:
        if shape.placeholder_format.type in (PP_PLACEHOLDER.BODY, PP_PLACEHOLDER.OBJECT, PP_PLACEHOLDER.SUBTITLE):
            return shape
    return None


def set_body(shape, slide, claim, bullets):
    frame = shape.text_frame
    frame.clear()
    frame.word_wrap = True
    paragraph = frame.paragraphs[0]
    paragraph.text = claim
    paragraph.font.size = Pt(20)
    paragraph.font.bold = True
    if claim:
        paragraph._p.get_or_add_pPr().append(OxmlElement("a:buNone"))
    for item in bullets:
        paragraph = frame.add_paragraph()
        paragraph.text = item.get("text", "")
        paragraph.level = 0
        paragraph.font.size = Pt(18)
        paragraph.space_before = Pt(7)


def add_crop(slide, visual, work, index):
    if not visual:
        return None
    source = pymupdf.open(visual["source_path"])
    page = source[visual["page"] - 1]
    clip = pymupdf.Rect(*visual["bbox"])
    target = Path(work) / "assets" / f"crop-{index + 1:03d}.png"
    target.parent.mkdir(parents=True, exist_ok=True)
    page.get_pixmap(matrix=pymupdf.Matrix(2, 2), clip=clip, alpha=False).save(str(target))
    source.close()
    x, y = int(prs_width(slide) * 0.61), int(prs_height(slide) * 0.24)
    w, h = int(prs_width(slide) * 0.34), int(prs_height(slide) * 0.54)
    from PIL import Image
    with Image.open(target) as image:
        ratio = min(w / image.width, h / image.height)
        pw, ph = int(image.width * ratio), int(image.height * ratio)
    slide.shapes.add_picture(str(target), x + (w - pw) // 2, y + (h - ph) // 2, width=pw, height=ph)
    return str(target)


def prs_width(slide):
    return slide.part.package.presentation_part.presentation.slide_width


def prs_height(slide):
    return slide.part.package.presentation_part.presentation.slide_height


def build(plan, index, output, work):
    output, work = Path(output), Path(work)
    output.mkdir(parents=True, exist_ok=True)
    work.mkdir(parents=True, exist_ok=True)
    template = plan.get("template_path")
    prs = Presentation(template) if template else Presentation()
    if not template:
        prs.slide_width = 12192000
        prs.slide_height = 6858000
    mode = plan.get("mode", "create")
    if mode == "create":
        remove_all_slides(prs)
    records = {r["evidence_id"]: r for r in index.get("records", [])}
    mapping, changes, build_rows = [], [], []
    mapped_sources = []
    for index_number, spec in enumerate(plan.get("slides", [])):
        source_slide = spec.get("source_slide")
        if mode in ("edit", "adapt") and isinstance(source_slide, int) and 1 <= source_slide <= len(prs.slides):
            if source_slide in mapped_sources or (mapped_sources and source_slide <= mapped_sources[-1]):
                raise ValueError("edit/adapt source_slide values must be unique and preserve source order")
            mapped_sources.append(source_slide)
            slide = prs.slides[source_slide - 1]
            action = "modified-existing"
        else:
            if mode in ("edit", "adapt"):
                raise ValueError(f"edit/adapt slide {spec.get('slide_id')} has no valid source_slide mapping")
            slide = prs.slides.add_slide(layout_for(prs, spec.get("layout_name"), index_number == 0))
            action = "added-from-template" if template else "added-default"
        title = slide.shapes.title
        if title is None:
            title = slide.shapes.add_textbox(int(prs.slide_width * .05), int(prs.slide_height * .04),
                                             int(prs.slide_width * .9), int(prs.slide_height * .14))
        title.text = spec.get("title", "")
        for paragraph in title.text_frame.paragraphs:
            paragraph.font.size = Pt(25)
        body = text_placeholder(slide)
        body_fallback = body is None
        if body is None:
            body = slide.shapes.add_textbox(int(prs.slide_width * .055), int(prs.slide_height * .24),
                                            int(prs.slide_width * (.51 if spec.get("visual") else .89)),
                                            int(prs.slide_height * .57))
        else:
            body.left, body.top = int(prs.slide_width * .055), int(prs.slide_height * .24)
            body.width = int(prs.slide_width * (.51 if spec.get("visual") else .89))
            body.height = int(prs.slide_height * .57)
        set_body(body, spec, spec.get("claim", ""), spec.get("bullets", []))
        crop = add_crop(slide, spec.get("visual"), work, index_number)
        if spec.get("visual"):
            caption_box = slide.shapes.add_textbox(int(prs.slide_width * .61), int(prs.slide_height * .80),
                                                   int(prs.slide_width * .34), int(prs.slide_height * .06))
            caption_box.text = spec["visual"].get("label", "Source figure") + " — original source crop"
            for paragraph in caption_box.text_frame.paragraphs:
                paragraph.font.size = Pt(9)
        evidence_ids = list(dict.fromkeys(spec.get("evidence_ids", []) +
                         [e for b in spec.get("bullets", []) for e in b.get("evidence_ids", [])] +
                         ([spec["visual"]["caption_evidence_id"]] if spec.get("visual") else [])))
        locators = [f"{Path(records[e]['relative_path']).name} p.{records[e]['page']} [{e}]"
                    for e in evidence_ids if e in records]
        footer = slide.shapes.add_textbox(int(prs.slide_width * .055), int(prs.slide_height * .89),
                                          int(prs.slide_width * .89), int(prs.slide_height * .07))
        footer.text = "Sources: " + "; ".join(locators)
        for paragraph in footer.text_frame.paragraphs:
            paragraph.font.size = Pt(8)
        notes = spec.get("speaker_notes", {})
        note_text = "\n\n".join(x for x in [notes.get("explanation", ""),
                                           "Transition: " + notes.get("transition", "") if notes.get("transition") else "",
                                           "Caveat: " + notes.get("caveat", "") if notes.get("caveat") else "",
                                           "Evidence: " + "; ".join(locators)] if x)
        try:
            slide.notes_slide.notes_text_frame.text = note_text
        except Exception as exc:
            build_rows.append({"slide_id": spec.get("slide_id"), "notes_warning": str(exc)})
        evidence_rows = [{"evidence_id": e, "source_path": records[e]["source_path"],
                          "page": records[e]["page"], "bbox": records[e]["bbox"],
                          "quote": records[e]["quote"]} for e in evidence_ids if e in records]
        mapping.append({"slide_number": index_number + 1, "slide_id": spec.get("slide_id"),
                        "role": spec.get("role"), "title": spec.get("title"),
                        "claim": spec.get("claim"), "strength": spec.get("strength"),
                        "bullets": spec.get("bullets", []), "visual": spec.get("visual"),
                        "crop_artifact": crop, "evidence": evidence_rows,
                        "speaker_notes": notes})
        changes.append({"slide_id": spec.get("slide_id"), "source_slide": source_slide,
                        "action": action, "reason": "Realize evidence-gated deck_plan.json"})
        build_rows.append({"slide_id": spec.get("slide_id"), "layout": slide.slide_layout.name,
                           "body_textbox_fallback": body_fallback, "action": action})
    pptx_path = output / "presentation.pptx"
    prs.save(str(pptx_path))
    storyboard = {"narrative_order": [spec.get("role") for spec in plan.get("slides", [])],
                  "mainline": plan.get("mainline", []),
                  "slides": [{"slide_number": row["slide_number"], "slide_id": row["slide_id"],
                              "role": row["role"], "title": row["title"],
                              "evidence_ids": list(dict.fromkeys([item["evidence_id"] for item in row["evidence"]] +
                                  [e for bullet in row["bullets"] for e in bullet.get("evidence_ids", [])] +
                                  ([row["visual"]["caption_evidence_id"]] if row.get("visual") else [])))}
                             for row in mapping]}
    (output / "evidence_map.json").write_text(json.dumps({"case_id": plan.get("case_id"),
               "synthetic_example": bool(plan.get("synthetic_example")), "storyboard": storyboard,
               "slides": mapping},
               ensure_ascii=False, indent=2), encoding="utf-8")
    (output / "deck_plan.json").write_text(json.dumps(plan, ensure_ascii=False, indent=2), encoding="utf-8")
    report = {"presentation": str(pptx_path), "slide_count": len(prs.slides),
              "template_path": template, "template_status": "applied" if template else "absent_default_used",
              "slides": build_rows}
    (work / "build_report.json").write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    return report, changes


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--plan", required=True)
    parser.add_argument("--index", required=True)
    parser.add_argument("--output", required=True)
    parser.add_argument("--work", required=True)
    args = parser.parse_args()
    plan = json.loads(Path(args.plan).read_text(encoding="utf-8"))
    index = json.loads(Path(args.index).read_text(encoding="utf-8"))
    report, _ = build(plan, index, args.output, args.work)
    print(json.dumps(report, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
