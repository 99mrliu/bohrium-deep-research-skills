#!/usr/bin/env python3
"""Template-inherited PPTX construction and honestly labelled export fallbacks."""
from __future__ import annotations

import json
import shutil
import subprocess
from pathlib import Path
from typing import Any

import fitz
from PIL import Image
from pptx import Presentation
from pptx.enum.shapes import PP_PLACEHOLDER
from pptx.util import Pt


def write_json(path: Path, value: Any) -> None:
    path.write_text(json.dumps(value, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def concise_locators(claim: dict[str, Any]) -> list[str]:
    values = []
    for e in claim.get("evidence", []):
        value = f"{Path(e['source_path']).name} p.{e['page']}"
        if e.get("ref"):
            value += f" {e['ref']}"
        if value not in values:
            values.append(value)
    return values


def remove_template_slides(prs: Presentation) -> int:
    ids = list(prs.slides._sldIdLst)
    for slide_id in ids:
        prs.part.drop_rel(slide_id.rId)
        prs.slides._sldIdLst.remove(slide_id)
    return len(ids)


def choose_layout(prs: Presentation, requested: Any) -> tuple[Any, dict[str, Any]]:
    layouts = list(prs.slide_layouts)
    chosen = None
    requested_value = requested if requested is not None else "Title and Content"
    if isinstance(requested, int) or (isinstance(requested, str) and requested.isdigit()):
        index = int(requested)
        if 0 <= index < len(layouts):
            chosen = layouts[index]
    else:
        chosen = next((layout for layout in layouts if layout.name == str(requested_value)), None)
    fallback = chosen is None
    if chosen is None:
        chosen = next((layout for layout in layouts if layout.name == "Title and Content"), layouts[0])
    return chosen, {
        "requested_layout": requested_value,
        "layout": chosen.name,
        "layout_part": str(chosen.part.partname),
        "master": chosen.slide_master.name,
        "master_part": str(chosen.slide_master.part.partname),
        "fallback_layout_used": fallback,
        "inherited_placeholders": [
            {"name": shape.name, "type": str(shape.placeholder_format.type), "index": shape.placeholder_format.idx}
            for shape in chosen.placeholders
        ],
    }


def set_title(slide: Any, title: str, width: int) -> None:
    if slide.shapes.title is not None:
        slide.shapes.title.text = title
        return
    box = slide.shapes.add_textbox(int(width * 0.06), int(width * 0.025), int(width * 0.88), int(width * 0.065))
    box.text_frame.text = title


def add_contained_picture(slide: Any, image_path: Path, box: tuple[int, int, int, int]) -> dict[str, Any]:
    x, y, width, height = box
    with Image.open(image_path) as im:
        pixel_width, pixel_height = im.size
    if pixel_width <= 0 or pixel_height <= 0:
        raise ValueError(f"invalid image dimensions: {image_path}")
    scale = min(width / pixel_width, height / pixel_height)
    draw_width = int(pixel_width * scale)
    draw_height = int(pixel_height * scale)
    draw_x = int(x + (width - draw_width) / 2)
    draw_y = int(y + (height - draw_height) / 2)
    picture = slide.shapes.add_picture(str(image_path), draw_x, draw_y, width=draw_width, height=draw_height)
    return {
        "asset": image_path.name,
        "source_pixels": [pixel_width, pixel_height],
        "placed_emu": [draw_x, draw_y, draw_width, draw_height],
        "aspect_ratio_source": pixel_width / pixel_height,
        "aspect_ratio_placed": draw_width / draw_height,
        "aspect_preserving": True,
        "crop": [picture.crop_left, picture.crop_right, picture.crop_top, picture.crop_bottom],
    }


def materialize_figure(figure: dict[str, Any], slide_id: str, input_dir: Path, work: Path) -> Path:
    source = input_dir / figure.get("asset_path", figure["source_path"])
    figure_id = str(figure.get("id") or figure.get("assertion_id") or "figure").replace("/", "_")
    target = work / "assets" / f"{slide_id}_{figure_id}.png"
    target.parent.mkdir(parents=True, exist_ok=True)
    if source.suffix.lower() == ".pdf":
        with fitz.open(source) as doc:
            page = doc[int(figure["page"]) - 1]
            rect = page.rect
            if "rect" in figure:
                values = figure["rect"]
                if not isinstance(values, list) or len(values) != 4:
                    raise ValueError("PDF figure rect must be [x0,y0,x1,y1] in PDF points")
                rect = fitz.Rect(*[float(v) for v in values]) & page.rect
                if rect.is_empty:
                    raise ValueError("PDF figure rect does not intersect the cited page")
            pixmap = page.get_pixmap(matrix=fitz.Matrix(2.5, 2.5), clip=rect, alpha=False)
            pixmap.save(target)
    else:
        with Image.open(source) as im:
            if im.mode not in {"RGB", "RGBA"}:
                im = im.convert("RGBA")
            im.save(target)
    return target


def build_deck(spec: dict[str, Any], template_path: Path, input_dir: Path, work: Path, output: Path,
               claims: list[dict[str, Any]], synthetic: bool) -> dict[str, Any]:
    if not template_path.exists() or template_path.suffix.lower() not in {".pptx", ".potx"}:
        raise FileNotFoundError(f"an actual input .pptx/.potx template is required: {template_path.name}")
    prs = Presentation(str(template_path))
    removed = remove_template_slides(prs)
    claim_by_slide: dict[str, list[dict[str, Any]]] = {}
    for claim in claims:
        claim_by_slide.setdefault(claim["slide_id"], []).append(claim)
    layout_records = []
    width, height = prs.slide_width, prs.slide_height
    for slide_no, slide_spec in enumerate(spec["slides"], 1):
        slide_id = str(slide_spec.get("slide_id") or f"s{slide_no:02d}")
        slide_claims = claim_by_slide.get(slide_id, [])
        title_claim = next(c for c in slide_claims if c.get("implicit_title"))
        layout, layout_record = choose_layout(prs, slide_spec.get("layout"))
        slide = prs.slides.add_slide(layout)
        title = title_claim["text"]
        if title_claim["status"] == "unverified":
            title = "[UNVERIFIED] " + title
        set_title(slide, title, width)
        content = [c for c in slide_claims if not c.get("implicit_title") and c["status"] != "excluded"]
        figures = [
            figure for figure in slide_spec.get("figures", [])
            if next((c for c in slide_claims if c["id"] == figure.get("assertion_id")), {}).get("status") != "excluded"
        ]
        body = next((p for p in slide.placeholders if p.placeholder_format.type in {PP_PLACEHOLDER.BODY, PP_PLACEHOLDER.OBJECT}), None)
        body_box = (int(width * 0.06), int(height * 0.18), int(width * (0.48 if figures else 0.88)), int(height * 0.65))
        if body is None:
            body = slide.shapes.add_textbox(*body_box)
        else:
            body.left, body.top, body.width, body.height = body_box
        frame = body.text_frame
        frame.clear()
        frame.word_wrap = True
        for index, claim in enumerate(content):
            paragraph = frame.paragraphs[0] if index == 0 else frame.add_paragraph()
            prefix = "[UNVERIFIED] " if claim["status"] == "unverified" else ""
            paragraph.text = prefix + claim["text"]
            paragraph.level = 0
            paragraph.font.size = Pt(18)
            paragraph.space_after = Pt(8)
        if not content:
            frame.text = "No additional assertions."
        figure_records = []
        for index, figure in enumerate(figures):
            asset = materialize_figure(figure, slide_id, input_dir, work)
            rows = len(figures)
            box_height = int(height * 0.58 / rows)
            box = (int(width * 0.57), int(height * 0.18) + index * box_height, int(width * 0.37), box_height)
            record = add_contained_picture(slide, asset, box)
            record.update({"assertion_id": figure["assertion_id"], "source_path": figure["source_path"], "page": figure["page"], "asset_path": figure.get("asset_path")})
            figure_records.append(record)
        locators = []
        for claim in slide_claims:
            for locator in concise_locators(claim):
                if locator not in locators:
                    locators.append(locator)
        footer_text = "Sources: " + ("; ".join(locators[:3]) + ("; +" + str(len(locators) - 3) + " more" if len(locators) > 3 else "") if locators else "Structural labels only; see evidence ledger")
        footer = slide.shapes.add_textbox(int(width * 0.06), int(height * 0.91), int(width * 0.88), int(height * 0.045))
        footer.text_frame.text = footer_text
        footer.text_frame.paragraphs[0].font.size = Pt(9)
        note_lines = ["SYNTHETIC EXAMPLE — not scientific evidence." if synthetic else "Evidence-bound speaker notes."]
        for claim in content:
            note_lines.append(("[UNVERIFIED] " if claim["status"] == "unverified" else "") + claim["text"])
            note_lines.extend("  Source: " + x for x in concise_locators(claim))
        if slide_spec.get("delivery_note"):
            note_lines.append("Delivery note (not a factual assertion): " + str(slide_spec["delivery_note"]))
        note_lines.append("Full quotes and validation: evidence_ledger.md / claim_evidence_graph.json")
        slide.notes_slide.notes_text_frame.text = "\n".join(note_lines)
        layout_record.update({
            "slide_number": slide_no,
            "slide_id": slide_id,
            "slide_part": str(slide.part.partname),
            "notes_part": str(slide.notes_slide.part.partname),
            "source_locators": locators,
            "figures": figure_records,
        })
        layout_records.append(layout_record)
    prs.save(output / "presentation.pptx")
    report = {
        "synthetic": synthetic,
        "template_source_path": spec["template_path"],
        "template_slides_removed_after_retaining_master_and_layouts": removed,
        "slide_count": len(prs.slides),
        "slide_size_emu": [width, height],
        "slides": layout_records,
    }
    write_json(output / "layout_report.json", report)
    return {"slides_built": len(prs.slides), "template": spec["template_path"], "layout_report": "layout_report.json", "synthetic": synthetic}


def discover_soffice() -> str | None:
    for name in ("soffice", "libreoffice"):
        found = shutil.which(name)
        if found:
            return found
    for path in (Path("/usr/bin/soffice"), Path("/usr/local/bin/soffice"), Path("/Applications/LibreOffice.app/Contents/MacOS/soffice")):
        if path.is_file():
            return str(path)
    return None


def fallback_pdf(spec: dict[str, Any], work: Path, output: Path) -> None:
    doc = fitz.open()
    for slide_no, slide in enumerate(spec["slides"], 1):
        page = doc.new_page(width=960, height=540)
        page.insert_text((35, 25), "CONTENT PREVIEW - NOT A PPTX RENDER", fontsize=10, color=(0.7, 0.1, 0.1))
        title_text = slide.get("title", "Untitled")
        if slide.get("title_verification") == "unverified":
            title_text = "[UNVERIFIED] " + title_text
        page.insert_textbox(fitz.Rect(40, 50, 920, 120), title_text, fontsize=24, fontname="helv" if title_text.isascii() else "china-s")
        y = 135
        assertions = [a for a in slide.get("assertions", []) if not a.get("exclude")]
        figures = slide.get("figures", [])
        text_right = 550 if figures else 920
        for assertion in assertions:
            prefix = "[UNVERIFIED] " if assertion.get("verification") == "unverified" else ""
            assertion_text = prefix + assertion.get("text", "")
            page.insert_textbox(fitz.Rect(45, y, text_right, y + 80), assertion_text, fontsize=14, fontname="helv" if assertion_text.isascii() else "china-s")
            y += 85
        slide_id = str(slide.get("slide_id") or f"s{slide_no:02d}")
        for index, figure in enumerate(figures):
            figure_id = str(figure.get("id") or figure.get("assertion_id") or "figure").replace("/", "_")
            asset = work / "assets" / f"{slide_id}_{figure_id}.png"
            if asset.exists():
                with Image.open(asset) as im:
                    ratio = im.width / im.height
                box = fitz.Rect(585, 135 + index * 180, 915, 295 + index * 180)
                draw = fitz.Rect(box)
                if box.width / box.height > ratio:
                    new_width = box.height * ratio
                    draw.x0 += (box.width - new_width) / 2
                    draw.x1 = draw.x0 + new_width
                else:
                    new_height = box.width / ratio
                    draw.y0 += (box.height - new_height) / 2
                    draw.y1 = draw.y0 + new_height
                page.insert_image(draw, filename=str(asset), keep_proportion=True)
        page.insert_text((40, 515), "Fallback generated from validated spec; not evidence of PPTX layout fidelity.", fontsize=9)
    doc.set_metadata({"title": "Content preview only; not a PPTX render", "subject": "Synthetic" if spec.get("synthetic") else "Honest fallback"})
    doc.save(output / "presentation.pdf", deflate=True)
    doc.close()


def render_deck(pptx_path: Path, spec: dict[str, Any], work: Path, output: Path) -> dict[str, Any]:
    status: dict[str, Any] = {
        "synthetic": bool(spec.get("synthetic")),
        "pptx_slide_count": len(Presentation(str(pptx_path)).slides),
        "backend": None,
        "authoritative_pptx_export": False,
        "pdf_page_count": 0,
        "png_count": 0,
        "page_parity": False,
        "png_page_parity": False,
        "limitations": [],
    }
    soffice = discover_soffice()
    pdf_path = output / "presentation.pdf"
    if soffice:
        profile = work / "libreoffice-profile"
        profile.mkdir(parents=True, exist_ok=True)
        command = [soffice, "--headless", f"-env:UserInstallation={profile.resolve().as_uri()}", "--convert-to", "pdf", "--outdir", str(output), str(pptx_path)]
        try:
            completed = subprocess.run(command, capture_output=True, text=True, timeout=120, check=False)
            status["command_returncode"] = completed.returncode
            status["command_stderr_tail"] = completed.stderr[-1000:]
            if completed.returncode == 0 and pdf_path.exists() and pdf_path.stat().st_size:
                status["backend"] = "LibreOffice"
                status["authoritative_pptx_export"] = True
            else:
                status["limitations"].append("LibreOffice did not return a usable PDF; content-preview fallback used.")
        except Exception as exc:
            status["limitations"].append(f"LibreOffice failed: {type(exc).__name__}: {exc}; content-preview fallback used.")
    else:
        status["limitations"].append("No soffice/libreoffice executable discovered; content-preview fallback used.")
    if not status["authoritative_pptx_export"]:
        fallback_pdf(spec, work, output)
        status["backend"] = "PyMuPDF content-preview fallback (not a PPTX render)"
    with fitz.open(pdf_path) as doc:
        status["pdf_page_count"] = len(doc)
    preview_dir = output / "previews"
    preview_dir.mkdir(parents=True, exist_ok=True)
    for stale in preview_dir.glob("*.png"):
        stale.unlink()
    pdftoppm = shutil.which("pdftoppm")
    if pdftoppm:
        completed = subprocess.run([pdftoppm, "-png", "-r", "110", str(pdf_path), str(preview_dir / "slide")], capture_output=True, text=True, timeout=120, check=False)
        status["png_backend"] = "pdftoppm"
        status["png_returncode"] = completed.returncode
        if completed.returncode != 0:
            status["limitations"].append("pdftoppm failed; PyMuPDF raster fallback used.")
    else:
        status["png_backend"] = "PyMuPDF"
    if not list(preview_dir.glob("*.png")):
        with fitz.open(pdf_path) as doc:
            for index, page in enumerate(doc, 1):
                page.get_pixmap(matrix=fitz.Matrix(1.5, 1.5), alpha=False).save(preview_dir / f"slide-{index}.png")
    status["png_count"] = len(list(preview_dir.glob("*.png")))
    status["page_parity"] = status["pptx_slide_count"] == status["pdf_page_count"]
    status["png_page_parity"] = status["pdf_page_count"] == status["png_count"]
    status["comparison_scope"] = "PPTX -> PDF -> PNG" if status["authoritative_pptx_export"] else "validated spec -> fallback PDF -> PNG; no PPTX visual-parity claim"
    return status
