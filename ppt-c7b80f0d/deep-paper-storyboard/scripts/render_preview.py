#!/usr/bin/env python3
"""Export a PPTX with LibreOffice or honestly render a plan-direct fallback."""
import argparse
import hashlib
import json
import os
import shutil
import subprocess
import tempfile
from pathlib import Path

import pymupdf
from PIL import Image, ImageDraw


def find_soffice():
    candidates = [os.environ.get("SOFFICE"), shutil.which("soffice"), shutil.which("libreoffice"),
                  "/Applications/LibreOffice.app/Contents/MacOS/soffice", "/usr/bin/soffice"]
    return next((p for p in candidates if p and Path(p).is_file()), None)


def rasterize(pdf_path, output):
    preview = output / "preview"
    preview.mkdir(parents=True, exist_ok=True)
    for stale in preview.glob("slide-*.png"):
        stale.unlink()
    paths = []
    doc = pymupdf.open(str(pdf_path))
    for index, page in enumerate(doc):
        target = preview / f"slide-{index + 1:03d}.png"
        page.get_pixmap(matrix=pymupdf.Matrix(1.5, 1.5), alpha=False).save(str(target))
        paths.append(str(target))
    doc.close()
    if paths:
        thumbs = []
        for path in paths:
            image = Image.open(path).convert("RGB")
            image.thumbnail((400, 225))
            thumbs.append(image.copy())
        cols = min(3, len(thumbs))
        rows = (len(thumbs) + cols - 1) // cols
        sheet = Image.new("RGB", (cols * 420, rows * 255), "#d9dde3")
        draw = ImageDraw.Draw(sheet)
        for index, image in enumerate(thumbs):
            x, y = (index % cols) * 420 + 10, (index // cols) * 255 + 22
            sheet.paste(image, (x, y))
            draw.text((x, y - 16), f"Slide {index + 1}", fill="black")
        sheet.save(output / "contact_sheet.png")
    return paths


def direct_pdf(plan, pdf_path):
    doc = pymupdf.open()
    for slide in plan.get("slides", []):
        page = doc.new_page(width=960, height=540)
        page.draw_rect(page.rect, color=(0.7, 0.72, 0.75), fill=(1, 1, 1))
        page.insert_textbox(pymupdf.Rect(48, 28, 912, 90), slide.get("title", ""), fontsize=24,
                            fontname="helv", color=(0.06, 0.12, 0.22))
        page.insert_textbox(pymupdf.Rect(48, 105, 912, 158), slide.get("claim", ""), fontsize=16,
                            fontname="helv", color=(0.08, 0.25, 0.38))
        body = "\n".join("• " + b.get("text", "") for b in slide.get("bullets", []))
        page.insert_textbox(pymupdf.Rect(55, 172, 905, 445), body, fontsize=14,
                            fontname="helv", lineheight=1.35, color=(0.1, 0.1, 0.1))
        refs = ", ".join(slide.get("evidence_ids", []))
        page.insert_textbox(pymupdf.Rect(48, 490, 912, 522), refs, fontsize=8,
                            fontname="helv", color=(0.3, 0.3, 0.3))
    doc.save(str(pdf_path))
    doc.close()


def render(plan, output, work):
    output, work = Path(output), Path(work)
    pptx_path = output / "presentation.pptx"
    pdf_path = output / "presentation.pdf"
    # A stale PDF must never be accepted as this PPTX's fresh export.
    if pdf_path.exists():
        pdf_path.unlink()
    pptx_sha = hashlib.sha256(pptx_path.read_bytes()).hexdigest()
    soffice = find_soffice()
    record = {"renderer": None, "office_export_verified": False, "pptx": str(pptx_path),
              "pptx_sha256": pptx_sha, "pdf": None, "preview_pages": [], "warnings": []}
    if soffice:
        profile = work / "libreoffice-profile"
        profile.mkdir(parents=True, exist_ok=True)
        command = [soffice, "--headless", f"-env:UserInstallation={profile.as_uri()}",
                   "--convert-to", "pdf", "--outdir", str(output), str(pptx_path)]
        try:
            proc = subprocess.run(command, capture_output=True, text=True, timeout=150)
            record["command"] = command
            record["returncode"] = proc.returncode
            record["stdout"] = proc.stdout[-4000:]
            record["stderr"] = proc.stderr[-4000:]
            if proc.returncode == 0 and pdf_path.is_file():
                record.update(renderer="libreoffice", office_export_verified=True)
            else:
                record["warnings"].append("LibreOffice did not produce the expected PDF")
        except Exception as exc:
            record["warnings"].append(f"LibreOffice export failed: {exc}")
    else:
        record["warnings"].append("No LibreOffice executable found")
    if not record["office_export_verified"]:
        direct_pdf(plan, pdf_path)
        record["renderer"] = "plan-direct-fallback"
        record["warnings"].append("PDF/PNG were drawn from deck_plan.json, not exported from PPTX")
    record["pdf"] = str(pdf_path)
    record["preview_pages"] = rasterize(pdf_path, output)
    record["contact_sheet"] = str(output / "contact_sheet.png") if record["preview_pages"] else None
    rendered = pymupdf.open(str(pdf_path))
    record["pdf_page_count"] = len(rendered)
    record["expected_slide_count"] = len(plan.get("slides", []))
    record["page_count_parity"] = len(rendered) == record["expected_slide_count"]
    record["pdf_fonts"] = sorted({font[3] for page in rendered for font in page.get_fonts(full=True)})
    record["pdf_sha256"] = hashlib.sha256(pdf_path.read_bytes()).hexdigest()
    record["preview_sha256"] = [hashlib.sha256(Path(p).read_bytes()).hexdigest() for p in record["preview_pages"]]
    record["pptx_unchanged_during_render"] = hashlib.sha256(pptx_path.read_bytes()).hexdigest() == pptx_sha
    rendered.close()
    (output / "render_record.json").write_text(json.dumps(record, ensure_ascii=False, indent=2), encoding="utf-8")
    return record


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--plan", required=True)
    parser.add_argument("--output", required=True)
    parser.add_argument("--work", required=True)
    args = parser.parse_args()
    plan = json.loads(Path(args.plan).read_text(encoding="utf-8"))
    record = render(plan, args.output, args.work)
    print(json.dumps(record, ensure_ascii=False, indent=2))
    return 0 if record["preview_pages"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
