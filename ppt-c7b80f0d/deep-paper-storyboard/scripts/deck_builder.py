#!/usr/bin/env python3
"""Build editable, template-preserving slides from an evidence-gated storyboard."""
import argparse
import hashlib
import json
import math
from pathlib import Path

try:
    import pymupdf
except ImportError:  # PyMuPDF historically exposed the fitz module name.
    import fitz as pymupdf
from PIL import Image
from pptx import Presentation
from pptx.enum.shapes import PP_PLACEHOLDER
from pptx.oxml.xmlchemy import OxmlElement
from pptx.util import Pt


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


def name_shape(shape, name):
    try:
        shape.name = name
    except Exception:
        pass


def set_font(paragraph, size, bold=False):
    paragraph.font.size = Pt(size)
    paragraph.font.bold = bold
    paragraph.font.name = "Aptos"


def set_body(shape, slide, claim, bullets):
    frame = shape.text_frame
    frame.clear()
    frame.word_wrap = True
    # Conservative character budget: never rely on viewer auto-shrink.
    chars_per_line = max(18, int(shape.width / 914400 * 7.2))
    line_count = max(1, math.ceil(len(claim) / chars_per_line)) + sum(
        max(1, math.ceil(len(item.get("text", "")) / chars_per_line)) for item in bullets)
    size = 19 if line_count <= 5 else 17 if line_count <= 8 else 15
    paragraph = frame.paragraphs[0]
    paragraph.text = claim
    set_font(paragraph, size, True)
    if claim:
        paragraph._p.get_or_add_pPr().append(OxmlElement("a:buNone"))
    for item in bullets:
        paragraph = frame.add_paragraph()
        paragraph.text = item.get("text", "")
        paragraph.level = 0
        set_font(paragraph, max(13, size - 2))
        paragraph.space_before = Pt(5)
    name_shape(shape, "editable-claim-and-bullets")


def add_crop(slide, visual, work, index, sources):
    if not visual:
        return None
    if visual.get("asset_id"):
        asset = next((a for source in sources for a in source.get("assets", [])
                      if a.get("asset_id") == visual["asset_id"]), None)
        if asset:
            visual = dict(visual, page=asset["page"], bbox=asset["bbox"])
    source = pymupdf.open(visual["source_path"])
    page = source[visual["page"] - 1]
    clip = pymupdf.Rect(*visual["bbox"])
    target = Path(work) / "assets" / f"crop-{index + 1:03d}.png"
    target.parent.mkdir(parents=True, exist_ok=True)
    page.get_pixmap(matrix=pymupdf.Matrix(2.5, 2.5), clip=clip, alpha=False).save(str(target))
    source.close()
    x, y = int(slide.part.package.presentation_part.presentation.slide_width * 0.56), int(slide.part.package.presentation_part.presentation.slide_height * 0.22)
    w, h = int(slide.part.package.presentation_part.presentation.slide_width * 0.39), int(slide.part.package.presentation_part.presentation.slide_height * 0.55)
    with Image.open(target) as image:
        ratio = min(w / image.width, h / image.height)
        pw, ph = int(image.width * ratio), int(image.height * ratio)
    picture = slide.shapes.add_picture(str(target), x + (w - pw) // 2, y + (h - ph) // 2, width=pw, height=ph)
    name_shape(picture, f"evidence-crop-{visual.get('asset_id', index + 1)}")
    try:
        picture._element.nvPicPr.cNvPr.set("descr", visual.get("relationship", visual.get("label", "Source figure")))
    except Exception:
        pass
    return {"path": str(target), "sha256": hashlib.sha256(target.read_bytes()).hexdigest(),
            "source_bbox": visual["bbox"], "asset_id": visual.get("asset_id")}


def evidence_rows(evidence_ids, records):
    return [{"evidence_id": e, "source_path": records[e]["source_path"],
             "relative_path": records[e]["relative_path"], "page": records[e]["page"],
             "bbox": records[e]["bbox"], "quote": records[e]["quote"]}
            for e in dict.fromkeys(evidence_ids) if e in records]


def build(plan, index, output, work):
    output, work = Path(output), Path(work)
    output.mkdir(parents=True, exist_ok=True)
    work.mkdir(parents=True, exist_ok=True)
    template = plan.get("template_path")
    prs = Presentation(template) if template else Presentation()
    if not template:
        prs.slide_width, prs.slide_height = 12192000, 6858000
    mode = plan.get("mode", "create")
    masters_before = len(prs.slide_masters)
    layouts_before = len(prs.slide_layouts)
    if mode == "create":
        remove_all_slides(prs)
    records = {r["evidence_id"]: r for r in index.get("records", [])}
    mapping, changes, build_rows = [], [], []
    reuse = {}
    for index_number, spec in enumerate(plan.get("slides", [])):
        source_slide = spec.get("source_slide")
        editing = mode in ("edit", "adapt") and isinstance(source_slide, int) and 1 <= source_slide <= len(prs.slides)
        if editing:
            slide = prs.slides[source_slide - 1]
            action = "modified-existing"
        elif mode in ("edit", "adapt"):
            raise ValueError(f"{spec.get('slide_id')}: edit/adapt requires a valid source_slide; refusing to append")
        else:
            slide = prs.slides.add_slide(layout_for(prs, spec.get("layout_name"), index_number == 0))
            action = "added-from-template" if template else "added-default"
        title = slide.shapes.title
        if title is None:
            title = slide.shapes.add_textbox(int(prs.slide_width * .05), int(prs.slide_height * .04),
                                             int(prs.slide_width * .9), int(prs.slide_height * .14))
        title.text = spec.get("title", "")
        title.left, title.top = int(prs.slide_width * .05), int(prs.slide_height * .035)
        title.width, title.height = int(prs.slide_width * .9), int(prs.slide_height * .15)
        for paragraph in title.text_frame.paragraphs:
            set_font(paragraph, 25 if len(spec.get("title", "")) < 65 else 22, True)
        name_shape(title, "editable-title")
        body = text_placeholder(slide)
        body_fallback = body is None
        if body is None:
            body = slide.shapes.add_textbox(int(prs.slide_width * .055), int(prs.slide_height * .23),
                                             int(prs.slide_width * (.47 if spec.get("visual") else .89)),
                                             int(prs.slide_height * .62))
        else:
            body.left, body.top = int(prs.slide_width * .055), int(prs.slide_height * .23)
            body.width = int(prs.slide_width * (.47 if spec.get("visual") else .89))
            body.height = int(prs.slide_height * .62)
        set_body(body, slide, spec.get("claim", ""), spec.get("bullets", []))
        crop = add_crop(slide, spec.get("visual"), work, index_number, index.get("sources", []))
        if spec.get("visual"):
            caption_box = slide.shapes.add_textbox(int(prs.slide_width * .56), int(prs.slide_height * .79),
                                                    int(prs.slide_width * .39), int(prs.slide_height * .075))
            caption_box.text = (spec["visual"].get("label", "Source figure") + " — " +
                                spec["visual"].get("relationship", "original source crop"))
            for paragraph in caption_box.text_frame.paragraphs:
                set_font(paragraph, 9)
            name_shape(caption_box, "editable-figure-caption")
        evidence_ids = list(dict.fromkeys(spec.get("evidence_ids", []) +
                         [e for b in spec.get("bullets", []) for e in b.get("evidence_ids", [])] +
                         ([spec["visual"]["caption_evidence_id"]] if spec.get("visual") else []) +
                         list(spec.get("storyboard", {}).get("source_evidence_ids", []))))
        locators = [f"{records[e]['relative_path']} p.{records[e]['page']} [{e}]"
                    for e in evidence_ids if e in records]
        footer = slide.shapes.add_textbox(int(prs.slide_width * .05), int(prs.slide_height * .885),
                                           int(prs.slide_width * .9), int(prs.slide_height * .09))
        footer.text = "Sources: " + "; ".join(locators) if locators else "Sources: title only; no scientific claim"
        for paragraph in footer.text_frame.paragraphs:
            set_font(paragraph, 8)
        name_shape(footer, "editable-page-sources")
        notes = spec.get("speaker_notes", {})
        note_text = "\n\n".join(x for x in [notes.get("explanation", ""),
                                           "Transition: " + notes.get("transition", "") if notes.get("transition") else "",
                                           "Caveat: " + notes.get("caveat", "") if notes.get("caveat") else "",
                                           "Storyboard: " + spec.get("storyboard", {}).get("narrative_function", ""),
                                           "Evidence: " + "; ".join(locators)] if x)
        try:
            slide.notes_slide.notes_text_frame.text = note_text
        except Exception as exc:
            build_rows.append({"slide_id": spec.get("slide_id"), "notes_warning": str(exc)})
        rows = evidence_rows(evidence_ids, records)
        for row in rows:
            reuse.setdefault(row["evidence_id"], []).append(spec.get("slide_id"))
        mapping.append({"slide_number": index_number + 1, "slide_id": spec.get("slide_id"),
                        "role": spec.get("role"), "title": spec.get("title"),
                        "claim": spec.get("claim"), "strength": spec.get("strength"),
                        "bullets": spec.get("bullets", []), "visual": spec.get("visual"),
                        "crop_artifact": crop, "evidence": rows,
                        "storyboard": spec.get("storyboard", {}), "speaker_notes": notes})
        changes.append({"slide_id": spec.get("slide_id"), "source_slide": source_slide,
                        "action": action, "reason": "Realize evidence-gated storyboard",
                        "changed_fields": ["title", "claim", "bullets", "notes", "sources"]})
        build_rows.append({"slide_id": spec.get("slide_id"), "layout": slide.slide_layout.name,
                           "body_textbox_fallback": body_fallback, "action": action,
                           "editable_text_shapes": sum(1 for shape in slide.shapes if shape.has_text_frame and shape.text.strip())})
    pptx_path = output / "presentation.pptx"
    prs.save(str(pptx_path))
    evidence_map = {"case_id": plan.get("case_id"), "synthetic_example": bool(plan.get("synthetic_example")),
                    "storyboard": plan.get("storyboard", {}), "paper_structure": plan.get("paper_structure", []),
                    "slides": mapping,
                    "evidence_reuse": [{"evidence_id": e, "slide_ids": ids} for e, ids in sorted(reuse.items())]}
    (output / "evidence_map.json").write_text(json.dumps(evidence_map, ensure_ascii=False, indent=2), encoding="utf-8")
    (output / "deck_plan.json").write_text(json.dumps(plan, ensure_ascii=False, indent=2), encoding="utf-8")
    report = {"presentation": str(pptx_path), "slide_count": len(prs.slides), "mode": mode,
              "template_path": template, "template_status": "applied" if template else "absent_default_used",
              "masters_before": masters_before, "masters_after": len(prs.slide_masters),
              "layouts_before": layouts_before, "layouts_after": len(prs.slide_layouts),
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
