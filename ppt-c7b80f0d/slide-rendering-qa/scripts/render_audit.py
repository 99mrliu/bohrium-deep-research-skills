#!/usr/bin/env python3
"""Audit two independent Office exports: text, geometry, pixels, fonts and template identity."""
import argparse
import hashlib
import json
import math
import shutil
import subprocess
import unicodedata
import zipfile
from pathlib import Path

import pymupdf
from PIL import Image, ImageChops, ImageDraw, ImageStat
from pptx import Presentation
from template_survey import find_soffice


def normalize(text):
    return "".join((unicodedata.normalize("NFKC", text or "")).split()).lower()


def hashes(path, prefixes=("ppt/theme/", "ppt/slideMasters/")):
    result = {}
    if path and Path(path).is_file():
        with zipfile.ZipFile(path) as archive:
            for name in sorted(archive.namelist()):
                if name.startswith(prefixes) and name.endswith(".xml"):
                    result[name] = hashlib.sha256(archive.read(name)).hexdigest()
    return result


def export(pptx, destination, work, label, soffice):
    destination.mkdir(parents=True, exist_ok=True)
    profile = work / f"profile-{label}"
    profile.mkdir(parents=True, exist_ok=True)
    command = [soffice, "--headless", f"-env:UserInstallation={profile.as_uri()}", "--convert-to", "pdf",
               "--outdir", str(destination), str(pptx)]
    proc = subprocess.run(command, capture_output=True, text=True, timeout=180)
    pdf = destination / (Path(pptx).stem + ".pdf")
    if proc.returncode != 0 or not pdf.is_file():
        raise RuntimeError(f"LibreOffice export {label} failed: {proc.stdout} {proc.stderr}")
    return pdf, {"command": command, "returncode": proc.returncode, "stdout": proc.stdout, "stderr": proc.stderr}


def raster(doc, directory, prefix="slide"):
    directory.mkdir(parents=True, exist_ok=True)
    paths = []
    for number, page in enumerate(doc, 1):
        path = directory / f"{prefix}-{number:03d}.png"
        page.get_pixmap(matrix=pymupdf.Matrix(1.5, 1.5), alpha=False).save(str(path))
        paths.append(path)
    return paths


def pixel_metrics(first, second):
    a, b = Image.open(first).convert("RGB"), Image.open(second).convert("RGB")
    if a.size != b.size:
        return {"status": "fail", "reason": "raster dimensions differ"}
    diff = ImageChops.difference(a, b)
    stat = ImageStat.Stat(diff)
    rms = math.sqrt(sum(v * v for v in stat.rms) / 3)
    gray = diff.convert("L")
    changed = sum(gray.histogram()[1:]) / (a.width * a.height)
    return {"status": "pass" if rms == 0 and changed == 0 else ("warning" if rms <= 1 and changed <= .001 else "fail"),
            "rgb_rms": rms, "changed_pixel_fraction": changed}


def image_density(path):
    image = Image.open(path).convert("L")
    hist = image.histogram()
    nonwhite = sum(hist[:250]) / (image.width * image.height)
    return nonwhite, ImageStat.Stat(image).stddev[0]


def contact_sheet(paths, output):
    if not paths:
        return
    images = []
    for path in paths:
        image = Image.open(path).convert("RGB")
        image.thumbnail((400, 225))
        images.append(image.copy())
    cols = min(3, len(images))
    rows = (len(images) + cols - 1) // cols
    sheet = Image.new("RGB", (cols * 420, rows * 255), "#d9dde3")
    draw = ImageDraw.Draw(sheet)
    for i, image in enumerate(images):
        x, y = (i % cols) * 420 + 10, (i // cols) * 255 + 22
        sheet.paste(image, (x, y))
        draw.text((x, y - 16), f"Slide {i + 1}", fill="black")
    sheet.save(output)


def audit(plan, output, work):
    output, work = Path(output), Path(work)
    pptx_path = output / "presentation.pptx"
    soffice = find_soffice()
    if not soffice:
        report = {"overall": "fail", "renderer": None, "errors": [{"code": "renderer_unavailable"}],
                  "visual_review": "not_possible_without_real_export"}
        (output / "render_qa.json").write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
        return report
    try:
        pdf_a, command_a = export(pptx_path, work / "export-a", work, "a", soffice)
        pdf_b, command_b = export(pptx_path, work / "export-b", work, "b", soffice)
    except Exception as exc:
        report = {"overall": "fail", "renderer": "libreoffice", "office_export_verified": False,
                  "errors": [{"code": "office_export_failed", "detail": str(exc)}], "visual_review": "blocked"}
        (output / "render_qa.json").write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
        return report
    shutil.copy2(pdf_a, output / "presentation.pdf")
    doc_a, doc_b = pymupdf.open(str(pdf_a)), pymupdf.open(str(pdf_b))
    prs = Presentation(str(pptx_path))
    preview = raster(doc_a, output / "preview")
    second = raster(doc_b, work / "raster-b")
    errors, warnings = [], []
    gates = {}
    gates["page_parity"] = "pass" if len(prs.slides) == len(doc_a) == len(doc_b) == len(preview) else "fail"
    if gates["page_parity"] == "fail":
        errors.append({"code": "page_count", "detail": [len(prs.slides), len(doc_a), len(doc_b), len(preview)]})
    per_slide = []
    for index, spec in enumerate(plan.get("slides", [])):
        row = {"slide_id": spec.get("slide_id"), "missing_text": [], "out_of_bounds": [], "overlap_warnings": []}
        if index >= len(doc_a):
            errors.append({"code": "missing_pdf_page", "slide_id": spec.get("slide_id")})
            continue
        page = doc_a[index]
        actual_text = normalize(page.get_text())
        for field in ("title", "claim"):
            expected = spec.get(field, "")
            if expected and normalize(expected) not in actual_text:
                row["missing_text"].append(field)
        for bullet_index, bullet in enumerate(spec.get("bullets", [])):
            if normalize(bullet) not in actual_text:
                row["missing_text"].append(f"bullets[{bullet_index}]")
        for block in page.get_text("dict")["blocks"]:
            for line in block.get("lines", []):
                for span in line.get("spans", []):
                    x0, y0, x1, y1 = span["bbox"]
                    if x0 < -1 or y0 < -1 or x1 > page.rect.width + 1 or y1 > page.rect.height + 1:
                        row["out_of_bounds"].append({"text": span.get("text"), "bbox": span["bbox"]})
        blocks = [b for b in page.get_text("blocks") if len(b) >= 7 and b[6] == 0 and b[4].strip()]
        for i, a in enumerate(blocks):
            ra = pymupdf.Rect(a[:4])
            for b in blocks[i + 1:]:
                rb = pymupdf.Rect(b[:4])
                intersection = ra & rb
                if not intersection.is_empty and intersection.get_area() > .3 * min(ra.get_area(), rb.get_area()):
                    row["overlap_warnings"].append([a[4].strip()[:60], b[4].strip()[:60]])
        nonwhite, stddev = image_density(preview[index])
        row.update(nonwhite_fraction=nonwhite, luminance_stddev=stddev)
        if nonwhite < .001:
            errors.append({"code": "blank_page", "slide_id": spec.get("slide_id")})
        if nonwhite > .65:
            warnings.append({"code": "dense_page", "slide_id": spec.get("slide_id"), "nonwhite_fraction": nonwhite})
        if row["missing_text"] or row["out_of_bounds"]:
            errors.append({"code": "text_integrity", "slide_id": spec.get("slide_id"), "detail": row})
        if row["overlap_warnings"]:
            warnings.append({"code": "text_overlap", "slide_id": spec.get("slide_id"), "detail": row["overlap_warnings"]})
        if index < len(second):
            row["repeat_render"] = pixel_metrics(preview[index], second[index])
            if row["repeat_render"]["status"] == "fail":
                errors.append({"code": "repeat_render", "slide_id": spec.get("slide_id")})
            elif row["repeat_render"]["status"] == "warning":
                warnings.append({"code": "repeat_render", "slide_id": spec.get("slide_id"), "detail": row["repeat_render"]})
        per_slide.append(row)
    gates["text_survival"] = "fail" if any(r["missing_text"] for r in per_slide) else "pass"
    gates["geometry"] = "fail" if any(r["out_of_bounds"] for r in per_slide) else "pass"
    gates["repeat_render"] = "fail" if any(r.get("repeat_render", {}).get("status") == "fail" for r in per_slide) else (
        "warning" if any(r.get("repeat_render", {}).get("status") == "warning" for r in per_slide) else "pass")
    original_hashes = hashes(plan.get("template_path"))
    output_hashes = hashes(pptx_path)
    changed = [name for name, value in original_hashes.items() if output_hashes.get(name) != value]
    fidelity = {"status": "pass" if not changed else "fail", "changed_parts": changed,
                "input_parts": original_hashes, "output_parts": output_hashes}
    if not plan.get("template_path"):
        fidelity["status"] = "not_applicable_no_template"
    gates["template_identity"] = "fail" if changed else "pass"
    if changed:
        errors.append({"code": "template_parts_changed", "detail": changed})
    editable = []
    for number, slide in enumerate(prs.slides, 1):
        text_shapes = sum(1 for shape in slide.shapes if getattr(shape, "has_text_frame", False) and shape.text.strip())
        notes_length = len(slide.notes_slide.notes_text_frame.text.strip())
        editable.append({"slide": number, "text_shapes": text_shapes, "notes_length": notes_length})
        if text_shapes == 0 or notes_length == 0:
            errors.append({"code": "editability", "slide": number, "text_shapes": text_shapes, "notes_length": notes_length})
    gates["editability"] = "pass" if all(r["text_shapes"] and r["notes_length"] for r in editable) else "fail"
    fonts = sorted({font[3] for page in doc_a for font in page.get_fonts(full=True)})
    requested = sorted({s.get("resolved_fonts", {}).get("family", s.get("font_family", "")) for s in plan.get("slides", [])})
    for family in requested:
        if family and not any(normalize(family) in normalize(font) for font in fonts):
            warnings.append({"code": "font_not_identified_in_pdf", "requested": family, "actual_fonts": fonts})
    contact = output / "contact_sheet.png"
    contact_sheet(preview, contact)
    report = {"overall": "fail" if errors else ("degraded" if warnings else "pass"), "renderer": "libreoffice",
              "office_export_verified": True, "exports": [command_a, command_b], "pdf": str(output / "presentation.pdf"),
              "preview_pages": [str(p) for p in preview], "contact_sheet": str(contact), "pdf_fonts": fonts,
              "requested_fonts": requested, "gates": gates, "slides": per_slide, "editable": editable,
              "errors": errors, "warnings": warnings, "visual_review": "pending"}
    (output / "render_qa.json").write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    (output / "template_fidelity.json").write_text(json.dumps(fidelity, ensure_ascii=False, indent=2), encoding="utf-8")
    doc_a.close(); doc_b.close()
    return report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--plan", required=True)
    parser.add_argument("--output", required=True)
    parser.add_argument("--work", required=True)
    args = parser.parse_args()
    plan = json.loads(Path(args.plan).read_text(encoding="utf-8"))
    report = audit(plan, args.output, args.work)
    print(json.dumps(report, ensure_ascii=False, indent=2))
    return 1 if report["overall"] == "fail" else 0


if __name__ == "__main__":
    raise SystemExit(main())
