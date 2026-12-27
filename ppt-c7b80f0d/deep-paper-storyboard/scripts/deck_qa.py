#!/usr/bin/env python3
"""Fail-closed structural and rendered-artifact QA for editable slide decks."""
import argparse
import hashlib
import json
from pathlib import Path

import pymupdf
from PIL import Image, ImageStat
from pptx import Presentation


def sha256(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def inspect_pptx(pptx_path, plan, evidence_map_path):
    errors, warnings, rows = [], [], []
    prs = Presentation(str(pptx_path))
    expected = plan.get("slides", [])
    if len(prs.slides) != len(expected):
        errors.append({"code": "slide_count", "detail": f"PPTX has {len(prs.slides)} slides; plan has {len(expected)}"})
    evidence_map = json.loads(Path(evidence_map_path).read_text(encoding="utf-8"))
    mapped = {row["slide_id"]: row for row in evidence_map.get("slides", [])}
    for number, (slide, spec) in enumerate(zip(prs.slides, expected), 1):
        sid = spec.get("slide_id")
        texts = [shape.text.strip() for shape in slide.shapes if shape.has_text_frame and shape.text.strip()]
        pictures = [shape for shape in slide.shapes if shape.shape_type == 13]
        editable = len(texts)
        if editable < 1:
            errors.append({"slide_id": sid, "code": "image_only_slide", "detail": "No editable text shapes"})
        required_text = [spec.get("title", ""), spec.get("claim", "")]
        required_text += [b.get("text", "") for b in spec.get("bullets", [])]
        all_text = "\n".join(texts)
        for value in required_text:
            if value and value not in all_text:
                errors.append({"slide_id": sid, "code": "editable_text_missing", "detail": f"Planned text is not editable: {value[:80]!r}"})
        if spec.get("role") != "title" and not mapped.get(sid, {}).get("evidence"):
            errors.append({"slide_id": sid, "code": "page_provenance_missing", "detail": "No evidence rows for content page"})
        if not any(text.startswith("Sources:") for text in texts):
            errors.append({"slide_id": sid, "code": "visible_source_footer_missing", "detail": "Page lacks an editable source footer"})
        if spec.get("visual") and not pictures:
            errors.append({"slide_id": sid, "code": "visual_missing", "detail": "Planned source crop is absent"})
        if spec.get("role") != "title":
            note = slide.notes_slide.notes_text_frame.text.strip()
            if len(note) < 40 or "Evidence:" not in note:
                errors.append({"slide_id": sid, "code": "speaker_notes_missing", "detail": "Notes lack explanation or provenance"})
        for shape in slide.shapes:
            # A 0.75 pt tolerance accommodates EMU rounding, not layout overflow.
            tol = 9525
            if shape.left < -tol or shape.top < -tol or shape.left + shape.width > prs.slide_width + tol or shape.top + shape.height > prs.slide_height + tol:
                errors.append({"slide_id": sid, "code": "offslide_shape", "detail": f"{shape.name} extends beyond the canvas"})
            if shape.has_text_frame:
                for paragraph in shape.text_frame.paragraphs:
                    for run in paragraph.runs:
                        if run.font.size is not None and run.font.size.pt < 8:
                            errors.append({"slide_id": sid, "code": "font_too_small", "detail": f"{run.font.size.pt} pt text"})
        crop = mapped.get(sid, {}).get("crop_artifact")
        if crop and crop.get("sha256") != sha256(crop["path"]):
            errors.append({"slide_id": sid, "code": "crop_hash_mismatch", "detail": "Rendered evidence crop changed after build"})
        rows.append({"slide_number": number, "slide_id": sid, "editable_text_shapes": editable,
                     "picture_shapes": len(pictures), "notes_characters": len(slide.notes_slide.notes_text_frame.text.strip())})
    return {"status": "pass" if not errors else "fail", "pptx_sha256": sha256(pptx_path),
            "slide_count": len(prs.slides), "masters": len(prs.slide_masters),
            "slides": rows, "warnings": warnings, "error_count": len(errors), "errors": errors}


def audit_render(record, output):
    output = Path(output)
    errors, pages = [], []
    pdf_path = output / "presentation.pdf"
    if not pdf_path.is_file():
        return {"status": "fail", "errors": [{"code": "pdf_missing", "detail": str(pdf_path)}]}
    with pymupdf.open(str(pdf_path)) as doc:
        for number, page in enumerate(doc, 1):
            text = page.get_text().strip()
            if len(text) < 10:
                errors.append({"slide_id": f"s{number:02d}", "code": "blank_rendered_page", "detail": "Rendered page has almost no extractable text"})
            pages.append({"page": number, "text_characters": len(text), "fonts": sorted({f[3] for f in page.get_fonts(full=True)})})
        if len(doc) != record.get("expected_slide_count"):
            errors.append({"code": "page_count", "detail": "PDF page count differs from storyboard"})
    for path in record.get("preview_pages", []):
        with Image.open(path) as image:
            stat = ImageStat.Stat(image.convert("L"))
            if max(stat.stddev) < 1.0:
                errors.append({"code": "blank_preview", "detail": f"Blank PNG: {path}"})
    return {"status": "pass" if not errors else "fail", "pdf_sha256": sha256(pdf_path),
            "preview_sha256": [{"path": p, "sha256": sha256(p)} for p in record.get("preview_pages", [])],
            "pages": pages, "error_count": len(errors), "errors": errors}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--pptx", required=True)
    parser.add_argument("--plan", required=True)
    parser.add_argument("--evidence-map", required=True)
    parser.add_argument("--render-record", required=True)
    parser.add_argument("--output", required=True)
    args = parser.parse_args()
    load = lambda p: json.loads(Path(p).read_text(encoding="utf-8"))
    report = inspect_pptx(args.pptx, load(args.plan), load(args.evidence_map))
    rendered = audit_render(load(args.render_record), Path(args.pptx).parent)
    report["render_qa"] = rendered
    report["status"] = "pass" if report["status"] == rendered["status"] == "pass" else "fail"
    output = Path(args.output)
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps(report, ensure_ascii=False, indent=2))
    return 0 if report["status"] == "pass" else 1


if __name__ == "__main__":
    raise SystemExit(main())
