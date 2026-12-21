#!/usr/bin/env python3
"""Editable PPTX realization and honest Office/PDF/PNG rendering."""
from __future__ import annotations

import importlib
import hashlib
import json
import os
import shutil
import subprocess
from pathlib import Path
from typing import Any

from ledger_lib import norm, sha256

NAVY = "16324F"
TEAL = "0B7A75"
PALE = "EAF2F4"
MID = "526777"
WHITE = "FFFFFF"
AMBER = "A34800"


def rgb(value: str):
    from pptx.dml.color import RGBColor
    return RGBColor.from_string(value)


def discover_tools() -> dict[str, Any]:
    candidates = [
        os.environ.get("SOFFICE", ""),
        "/Applications/LibreOffice.app/Contents/MacOS/soffice",
        shutil.which("soffice") or "",
        shutil.which("libreoffice") or "",
    ]
    soffice = next((path for path in candidates if path and Path(path).is_file() and os.access(path, os.X_OK)), None)
    packages: dict[str, str] = {}
    for name in ("pptx", "pymupdf", "PIL", "reportlab"):
        try:
            module = importlib.import_module(name)
            packages[name] = str(getattr(module, "__version__", "installed"))
        except Exception as exc:
            packages[name] = f"unavailable: {exc}"
    return {"python": os.sys.version.split()[0], "packages": packages,
            "soffice": soffice, "pdftoppm": shutil.which("pdftoppm")}


def remove_template_slides(prs: Any) -> None:
    # Keep masters, layouts, theme and media; remove only presentation slide references.
    slide_ids = list(prs.slides._sldIdLst)
    for slide_id in slide_ids:
        # Drop the relationship as well as the ID, otherwise python-pptx can write
        # duplicate slide part names when new slides reuse the old part numbers.
        prs.part.drop_rel(slide_id.rId)
        prs.slides._sldIdLst.remove(slide_id)


def choose_layout(prs: Any, structural: bool) -> Any:
    layouts = list(prs.slide_layouts)
    if not layouts:
        raise ValueError("Template has no slide layouts; supply a real PPTX template")
    if structural:
        for layout in layouts:
            if "title" in layout.name.lower():
                return layout
    for layout in layouts:
        if any(term in layout.name.lower() for term in ("title and content", "content", "正文")):
            return layout
    for layout in layouts:
        if getattr(layout, "placeholders", None):
            return layout
    return layouts[0]


def add_textbox(slide: Any, left: int, top: int, width: int, height: int, text: str,
                size: int, color: str = NAVY, bold: bool = False) -> Any:
    from pptx.util import Pt
    box = slide.shapes.add_textbox(left, top, width, height)
    frame = box.text_frame
    frame.clear()
    frame.word_wrap = True
    frame.margin_left = frame.margin_right = Pt(4)
    frame.margin_top = frame.margin_bottom = Pt(3)
    paragraph = frame.paragraphs[0]
    paragraph.text = text
    paragraph.font.name = "Arial"
    paragraph.font.size = Pt(size)
    paragraph.font.bold = bold
    paragraph.font.color.rgb = rgb(color)
    return box


def add_rect(slide: Any, left: int, top: int, width: int, height: int, fill: str,
             line: str | None = None, radius: bool = False) -> Any:
    from pptx.enum.shapes import MSO_SHAPE
    kind = MSO_SHAPE.ROUNDED_RECTANGLE if radius else MSO_SHAPE.RECTANGLE
    shape = slide.shapes.add_shape(kind, left, top, width, height)
    shape.fill.solid()
    shape.fill.fore_color.rgb = rgb(fill)
    shape.line.color.rgb = rgb(line or fill)
    return shape


def display_statement(claim: dict[str, Any]) -> str:
    statement = norm(claim.get("statement"))
    if claim.get("disposition") == "unverified":
        statement = "[UNVERIFIED] " + statement + " — Reason: " + norm(claim.get("unverified_reason"))
    return statement


def render_visual_assets(ledger: dict[str, Any], input_dir: Path, work: Path, dpi: int = 240) -> dict[str, dict[str, Any]]:
    """Render only Agent-declared contiguous source-PDF rectangles; never infer a crop."""
    import pymupdf

    visual_dir = work / "visuals"
    assets: dict[str, dict[str, Any]] = {}
    plans = [plan for plan in ledger.get("slides", []) if plan.get("visuals")]
    if not plans:
        return assets
    visual_dir.mkdir(parents=True, exist_ok=True)
    for plan in plans:
        for visual in plan["visuals"]:
            pdf_path = Path(visual["source_path"])
            if not pdf_path.is_absolute():
                pdf_path = input_dir / pdf_path
            pdf_path = pdf_path.resolve()
            rect = pymupdf.Rect(*visual["rect_pt"])
            with pymupdf.open(pdf_path) as document:
                page = document[visual["page"] - 1]
                if not page.rect.contains(rect):
                    raise ValueError(f"Visual {visual['visual_id']} rectangle {list(rect)} is outside {list(page.rect)}")
                pixmap = page.get_pixmap(matrix=pymupdf.Matrix(dpi / 72, dpi / 72), clip=rect, alpha=False)
                png_path = visual_dir / f"{visual['visual_id']}.png"
                pixmap.save(png_path)
            assets[visual["visual_id"]] = {
                **visual,
                "coordinate_system": "PDF page points; top-left origin; PyMuPDF",
                "render_dpi": dpi,
                "png_path": str(png_path),
                "png_sha256": sha256(png_path),
                "png_bytes": png_path.stat().st_size,
                "pixel_size": [pixmap.width, pixmap.height],
                "source_pdf_sha256": sha256(pdf_path),
            }
    return assets


def insert_box(shape: Any) -> dict[str, float]:
    return {key: round(getattr(shape, attr) / 12700, 3)
            for key, attr in (("x", "left"), ("y", "top"), ("width", "width"), ("height", "height"))}


def build_deck(ledger: dict[str, Any], template: Path, destination: Path,
               input_dir: Path, work: Path) -> dict[str, Any]:
    from pptx import Presentation
    from pptx.util import Inches, Pt

    prs = Presentation(str(template))
    remove_template_slides(prs)
    visual_assets = render_visual_assets(ledger, input_dir, work)
    claims = {claim["claim_id"]: claim for claim in ledger["claims"]}
    width, height = prs.slide_width, prs.slide_height
    slide_records: list[dict[str, Any]] = []
    visual_records: list[dict[str, Any]] = []
    for index, plan in enumerate(ledger["slides"]):
        structural = plan.get("structural", False) is True
        visuals = plan.get("visuals", [])
        slide = prs.slides.add_slide(choose_layout(prs, structural))
        if structural:
            title = norm(plan.get("title") or "Research presentation")
            subtitle = norm(plan.get("subtitle") or "Claims, scope and evidence")
        else:
            title_claim = claims[plan["title_claim_id"]]
            title = display_statement(title_claim)
            subtitle = ""
        title_shape = slide.shapes.title
        if title_shape is None:
            title_shape = add_textbox(slide, int(width * .07), int(height * .10), int(width * .86), int(height * .18), title, 25, NAVY, True)
        else:
            title_shape.left, title_shape.top = int(width * .07), int(height * .105)
            title_shape.width, title_shape.height = int(width * .86), int(height * .20 if not structural else .22)
            title_shape.text_frame.clear()
            title_shape.text_frame.word_wrap = True
            p = title_shape.text_frame.paragraphs[0]
            p.text = title
            p.font.name, p.font.size, p.font.bold = "Arial", Pt(25 if not structural else 34), True
            p.font.color.rgb = rgb(NAVY)
        add_rect(slide, 0, 0, width, int(height * .035), TEAL)
        add_rect(slide, int(width * .07), int(height * .075), int(width * .08), int(height * .012), TEAL)
        add_textbox(slide, int(width * .80), int(height * .915), int(width * .13), int(height * .04),
                    f"{index + 1:02d}  /  {len(ledger['slides']):02d}", 9, MID)

        if structural:
            add_rect(slide, int(width * .07), int(height * .42), int(width * .86), int(height * .20), PALE, PALE, True)
            add_textbox(slide, int(width * .11), int(height * .46), int(width * .78), int(height * .12), subtitle, 22, TEAL)
            add_textbox(slide, int(width * .07), int(height * .78), int(width * .86), int(height * .08),
                        "Template layouts retained • editable text • source map attached", 12, MID)
            slide_records.append({"slide": index + 1, "title": title, "body_claims": [], "notes_chars": 0})
        else:
            body_ids = [cid for cid in plan.get("claim_ids", []) if cid != plan.get("title_claim_id")]
            body_claims = [claims[cid] for cid in body_ids]
            role = norm(plan.get("role") or body_claims[0].get("role") if body_claims else plan.get("role") or "evidence").replace("_", " ")
            add_textbox(slide, int(width * .07), int(height * .315), int(width * .22), int(height * .055), role.upper(), 10, TEAL, True)
            card_width = .40 if visuals else .86
            inner_width = .345 if visuals else .79
            if body_claims:
                card_top = int(height * .385)
                card_height = int(height * (.39 if len(body_claims) <= 2 else .43))
                add_rect(slide, int(width * .07), card_top, int(width * card_width), card_height, PALE, PALE, True)
                box = slide.shapes.add_textbox(int(width * .105), card_top + int(height * .025),
                                               int(width * inner_width), card_height - int(height * .04))
                frame = box.text_frame
                frame.clear()
                frame.word_wrap = True
                frame.margin_left = frame.margin_right = Pt(3)
                for paragraph_index, claim in enumerate(body_claims):
                    p = frame.paragraphs[0] if paragraph_index == 0 else frame.add_paragraph()
                    p.text = display_statement(claim)
                    p.font.name = "Arial"
                    p.font.size = Pt((16 if visuals else 18) if len(body_claims) <= 2 else 15)
                    p.font.color.rgb = rgb(AMBER if claim.get("disposition") == "unverified" else NAVY)
                    p.space_after = Pt(10)
                    p.level = 0
            else:
                add_rect(slide, int(width * .07), int(height * .39), int(width * card_width), int(height * .27), PALE, PALE, True)
                add_textbox(slide, int(width * .11), int(height * .43), int(width * (.34 if visuals else .78)), int(height * .16),
                            "See speaker notes for the supporting claim and exact source locator.", 18, MID)

            if visuals:
                region_left, region_width = int(width * .51), int(width * .42)
                region_top, region_bottom = int(height * .335), int(height * .815)
                caption_height, gap = int(height * .05), int(height * .015)
                slot_height = (region_bottom - region_top - gap * (len(visuals) - 1)) // len(visuals)
                for visual_index, visual in enumerate(visuals):
                    asset = visual_assets[visual["visual_id"]]
                    slot_top = region_top + visual_index * (slot_height + gap)
                    image_box_height = slot_height - caption_height
                    pixel_width, pixel_height = asset["pixel_size"]
                    aspect = pixel_width / pixel_height
                    if region_width / image_box_height > aspect:
                        picture_height = image_box_height
                        picture_width = int(picture_height * aspect)
                    else:
                        picture_width = region_width
                        picture_height = int(picture_width / aspect)
                    picture_left = region_left + (region_width - picture_width) // 2
                    picture_top = slot_top + (image_box_height - picture_height) // 2
                    picture = slide.shapes.add_picture(asset["png_path"], picture_left, picture_top,
                                                       width=picture_width, height=picture_height)
                    picture.name = f"Source visual {visual['visual_id']}"
                    picture._element.nvPicPr.cNvPr.set(
                        "descr", f"Faithful crop of {visual['figure_ref']} from {visual['source_path']} page {visual['page']}")
                    caption_ref = "Figure " + asset["figure_ref"].split(" ", 1)[1]
                    caption = f"{caption_ref} • {Path(visual['source_path']).name} • p.{visual['page']}"
                    add_textbox(slide, region_left, slot_top + image_box_height, region_width, caption_height,
                                caption, 10, MID)
                    visual_records.append({
                        **asset, "slide": index + 1, "picture_shape_name": picture.name,
                        "actual_insert_box_pt": insert_box(picture),
                        "picture_crop_offsets": {side: float(getattr(picture, f"crop_{side}"))
                                                 for side in ("left", "right", "top", "bottom")},
                        "caption": caption,
                    })

            note_ids = list(dict.fromkeys([plan["title_claim_id"]] + plan.get("claim_ids", []) + plan.get("notes_claim_ids", [])))
            note_claims = [claims[cid] for cid in note_ids]
            notes_lines = ["CLAIM-LOCKED SPEAKER NOTES"]
            for claim in note_claims:
                notes_lines.append(f"{claim['claim_id']} [{claim['strength']}; {claim['disposition']}] {display_statement(claim)}")
                for evidence in claim.get("evidence", []):
                    notes_lines.append(f"  Source: {evidence['source_path']}, p.{evidence['page']}: “{norm(evidence['quote'])}”")
                if claim.get("limitation_links"):
                    notes_lines.append("  Limitation links: " + ", ".join(claim["limitation_links"]))
            if norm(plan.get("transition")):
                notes_lines.append("Non-factual transition: " + norm(plan["transition"]))
            notes_text = "\n".join(notes_lines)
            notes_frame = slide.notes_slide.notes_text_frame
            notes_frame.text = notes_text
            locators = [f"{ev['source_path']} p.{ev['page']}" for claim in note_claims for ev in claim.get("evidence", [])]
            footer = "Sources: " + "; ".join(dict.fromkeys(locators))
            add_textbox(slide, int(width * .07), int(height * .855), int(width * .79), int(height * .08), footer, 9, MID)
            add_textbox(slide, int(width * .88), int(height * .855), int(width * .05), int(height * .05),
                        str(len(note_claims)) + "C", 9, TEAL, True)
            slide_records.append({"slide": index + 1, "title": title, "body_claims": body_ids,
                                  "notes_chars": len(notes_text), "source_footer": footer,
                                  "visual_ids": [v["visual_id"] for v in visuals]})
    destination.parent.mkdir(parents=True, exist_ok=True)
    prs.save(str(destination))
    return {"slide_count": len(prs.slides), "template": str(template), "slides": slide_records,
            "visuals": visual_records, "visual_count": len(visual_records),
            "pptx_sha256": sha256(destination)}


def inspect_pptx(path: Path) -> dict[str, Any]:
    from pptx import Presentation
    from pptx.enum.shapes import MSO_SHAPE_TYPE
    prs = Presentation(str(path))
    slides = []
    for index, slide in enumerate(prs.slides, 1):
        texts = [shape.text for shape in slide.shapes if getattr(shape, "has_text_frame", False) and shape.text.strip()]
        notes = slide.notes_slide.notes_text_frame.text if slide.has_notes_slide else ""
        pictures = []
        for shape in slide.shapes:
            if shape.shape_type != MSO_SHAPE_TYPE.PICTURE:
                continue
            pictures.append({
                "name": shape.name, "actual_insert_box_pt": insert_box(shape),
                "crop_offsets": {side: float(getattr(shape, f"crop_{side}"))
                                 for side in ("left", "right", "top", "bottom")},
                "image_sha256": hashlib.sha256(shape.image.blob).hexdigest(),
            })
        slides.append({"slide": index, "editable_text_shapes": len(texts),
                       "editable_text_chars": sum(len(text) for text in texts), "notes_chars": len(notes),
                       "shape_count": len(slide.shapes), "picture_shapes": len(pictures), "pictures": pictures})
    return {"slides": slides, "slide_count": len(prs.slides),
            "editable_text_shapes": sum(s["editable_text_shapes"] for s in slides),
            "shape_count": sum(s["shape_count"] for s in slides),
            "picture_shapes": sum(s["picture_shapes"] for s in slides),
            "slides_with_notes": sum(s["notes_chars"] > 0 for s in slides)}


def render_deck(pptx: Path, output: Path, work: Path, tools: dict[str, Any]) -> dict[str, Any]:
    report: dict[str, Any] = {"pptx_preserved": str(pptx), "pdf": None, "pngs": [],
                              "status": "partial", "errors": []}
    soffice = tools.get("soffice")
    if not soffice:
        report["errors"].append("LibreOffice/soffice not found; PPTX retained, PDF/PNG not fabricated")
        return report
    export_dir = work / "office_export"
    profile = work / "office_profile"
    export_dir.mkdir(parents=True, exist_ok=True)
    profile.mkdir(parents=True, exist_ok=True)
    command = [soffice, "--headless", f"-env:UserInstallation={profile.resolve().as_uri()}",
               "--convert-to", "pdf", "--outdir", str(export_dir), str(pptx)]
    try:
        process = subprocess.run(command, capture_output=True, text=True, timeout=150)
        report["office_returncode"] = process.returncode
        report["office_stdout"] = process.stdout.strip()
        report["office_stderr"] = process.stderr.strip()
        generated = export_dir / (pptx.stem + ".pdf")
        if process.returncode != 0 or not generated.exists():
            report["errors"].append(f"LibreOffice export failed; inspect render_report.json office_stderr (returncode={process.returncode})")
            return report
        pdf = output / "presentation.pdf"
        shutil.copy2(generated, pdf)
        report["pdf"] = str(pdf)
    except (subprocess.TimeoutExpired, OSError) as exc:
        report["errors"].append(f"LibreOffice export error: {exc}")
        return report

    rendered = output / "rendered"
    rendered.mkdir(parents=True, exist_ok=True)
    for stale in rendered.glob("slide-*.png"):
        stale.unlink()
    pdftoppm = tools.get("pdftoppm")
    try:
        if pdftoppm:
            process = subprocess.run([pdftoppm, "-png", "-r", "120", str(pdf), str(rendered / "slide")],
                                     capture_output=True, text=True, timeout=120)
            if process.returncode != 0:
                raise RuntimeError(process.stderr.strip())
            report["rasterizer"] = "pdftoppm@120dpi"
        else:
            import pymupdf
            document = pymupdf.open(pdf)
            for index, page in enumerate(document, 1):
                page.get_pixmap(matrix=pymupdf.Matrix(1.5, 1.5), alpha=False).save(rendered / f"slide-{index}.png")
            report["rasterizer"] = "PyMuPDF fallback"
            report["errors"].append("pdftoppm not found; real PDF rasterized with PyMuPDF fallback")
        report["pngs"] = [str(path) for path in sorted(rendered.glob("slide-*.png"), key=lambda p: int(p.stem.split("-")[-1]))]
        import pymupdf
        with pymupdf.open(pdf) as document:
            report["pdf_page_count"] = len(document)
        report["status"] = "success" if report["pngs"] else "partial"
        if not report["pngs"]:
            report["errors"].append("PDF exported but no PNG pages were produced")
    except Exception as exc:
        report["errors"].append(f"PNG rasterization failed: {exc}; PPTX/PDF retained")
    return report
