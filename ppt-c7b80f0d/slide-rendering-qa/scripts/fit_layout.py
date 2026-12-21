#!/usr/bin/env python3
"""Measure text against real placeholder geometry; never shrink below legibility floors."""
import argparse
import copy
import json
import math
import os
import re
import subprocess
from pathlib import Path

from PIL import Image, ImageFont

TITLE_TYPES = {"TITLE", "CENTER_TITLE"}
BODY_TYPES = {"BODY", "OBJECT", "SUBTITLE"}


def find_font(family):
    family = family or "DejaVu Sans"
    try:
        proc = subprocess.run(["fc-match", "-f", "%{file}", family], capture_output=True, text=True, timeout=10)
        if proc.returncode == 0 and proc.stdout.strip() and Path(proc.stdout.strip()).is_file():
            return proc.stdout.strip()
    except (OSError, subprocess.SubprocessError):
        pass
    normalized = family.lower().replace(" ", "")
    candidates = ["/System/Library/Fonts/Supplemental/Arial.ttf", "/System/Library/Fonts/Supplemental/Helvetica.ttf",
                  "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf", "/usr/share/fonts/truetype/liberation2/LiberationSans-Regular.ttf"]
    for path in candidates:
        if Path(path).is_file() and (normalized in Path(path).stem.lower().replace(" ", "") or len(candidates) == 1):
            return path
    for path in candidates:
        if Path(path).is_file():
            return path
    return None


def pieces(text):
    return re.findall(r"[\u3400-\u9fff]|[^\s\u3400-\u9fff]+", text or "")


def line_count(text, font, width_px):
    if not text:
        return 1
    lines = 1
    current = ""
    for token in pieces(text):
        separator = " " if current and current[-1].isascii() and token[0].isascii() else ""
        candidate = current + separator + token
        if font.getlength(candidate) <= width_px:
            current = candidate
        elif not current:
            return math.inf
        else:
            lines += 1
            current = token
            if font.getlength(current) > width_px:
                return math.inf
    return lines


def fit_size(text, width_pt, height_pt, start, minimum, font_path, spacing=1.25):
    size = float(start)
    while size >= minimum - 1e-6:
        font = ImageFont.truetype(font_path, max(1, round(size * 4)))
        lines = line_count(text, font, width_pt * 4)
        needed = lines * size * spacing
        if needed <= height_pt:
            return size, lines, needed
        size -= 0.5
    return None, math.inf, math.inf


def placeholder(layout, idx=None, types=None, exclude=None):
    candidates = [p for p in layout.get("placeholders", []) if (types is None or p["type"] in types) and p["idx"] != exclude]
    if idx is not None:
        return next((p for p in candidates if p["idx"] == idx), None)
    return candidates[0] if candidates else None


def fit(plan, template_report):
    resolved = copy.deepcopy(plan)
    errors, warnings = [], []
    layouts = {l["name"]: l for l in template_report.get("layouts", [])}
    font_cache = {}
    for pos, slide in enumerate(resolved.get("slides", [])):
        sid = slide.get("slide_id", f"s{pos + 1:02d}")
        layout = layouts.get(slide.get("layout_name"))
        if not layout:
            errors.append({"slide_id": sid, "code": "unknown_layout", "detail": str(slide.get("layout_name"))})
            continue
        title_ph = placeholder(layout, types=TITLE_TYPES)
        visual = slide.get("visual")
        visual_idx = visual.get("placeholder_idx") if visual else None
        body_ph = placeholder(layout, slide.get("body_placeholder_idx"), BODY_TYPES, exclude=visual_idx)
        if not title_ph or not body_ph:
            if slide.get("allow_textbox_fallback"):
                warnings.append({"slide_id": sid, "code": "textbox_fallback", "detail": "Template placeholder unavailable"})
                title_ph = title_ph or {"x_pt": 40, "y_pt": 25, "width_pt": template_report["slide_width_pt"] - 80, "height_pt": 70}
                body_ph = body_ph or {"x_pt": 45, "y_pt": 120, "width_pt": template_report["slide_width_pt"] - 90,
                                      "height_pt": template_report["slide_height_pt"] - 180}
            else:
                errors.append({"slide_id": sid, "code": "missing_placeholder", "detail": "Set a valid layout/placeholder or explicitly allow fallback"})
                continue
        for role, ph in (("title", title_ph), ("body", body_ph)):
            if ph["x_pt"] < -1 or ph["y_pt"] < -1 or ph["x_pt"] + ph["width_pt"] > template_report["slide_width_pt"] + 1 or ph["y_pt"] + ph["height_pt"] > template_report["slide_height_pt"] + 1:
                errors.append({"slide_id": sid, "code": "placeholder_out_of_bounds", "detail": role})
        family = slide.get("font_family") or "DejaVu Sans"
        if family not in font_cache:
            font_cache[family] = find_font(family)
        font_path = font_cache[family]
        if font_path and family.lower().replace(" ", "") not in Path(font_path).stem.lower().replace(" ", ""):
            warnings.append({"slide_id": sid, "code": "measurement_font_substitute", "requested": family, "measured_with": font_path})
        if not font_path:
            warnings.append({"slide_id": sid, "code": "font_unmeasurable", "detail": family})
            resolved["slides"][pos]["resolved_fonts"] = {"title": slide.get("title_font_pt", 28),
                "claim": slide.get("claim_font_pt", 20), "body": slide.get("body_font_pt", 18), "measurement": "unverified"}
            continue
        title_size, title_lines, title_height = fit_size(slide.get("title", ""), title_ph["width_pt"] - 12,
            title_ph["height_pt"] - 8, slide.get("title_font_pt", 28), 22, font_path)
        if title_size is None:
            errors.append({"slide_id": sid, "code": "title_overflow", "detail": "Shorten title; 22 pt minimum reached"})
            continue
        body_requested = float(slide.get("body_font_pt", 18))
        floor = float(plan.get("min_body_font_pt", 16))
        chosen = None
        size = body_requested
        while size >= floor - 1e-6:
            claim_size = max(size + 2, min(float(slide.get("claim_font_pt", 20)), 22))
            claim_font = ImageFont.truetype(font_path, round(claim_size * 4))
            body_font = ImageFont.truetype(font_path, round(size * 4))
            width = (body_ph["width_pt"] - 16) * 4
            claim_lines = line_count(slide.get("claim", ""), claim_font, width)
            bullet_lines = [line_count("• " + text, body_font, width) for text in slide.get("bullets", [])]
            all_lines = [claim_lines] + bullet_lines
            if any(math.isinf(v) for v in all_lines):
                size -= 0.5
                continue
            needed = claim_lines * claim_size * 1.25 + sum(v * size * 1.25 + 6 for v in bullet_lines)
            if needed <= body_ph["height_pt"] - 12:
                chosen = (size, claim_size, claim_lines, bullet_lines, needed)
                break
            size -= 0.5
        if not chosen:
            errors.append({"slide_id": sid, "code": "body_overflow", "detail": f"Content exceeds body placeholder at {floor} pt floor; shorten or split slide"})
            continue
        body_size, claim_size, claim_lines, bullet_lines, needed = chosen
        slide["resolved_fonts"] = {"family": family, "font_file": font_path, "title": title_size,
            "claim": claim_size, "body": body_size, "measurement": "pillow_actual_font"}
        slide["fit_metrics"] = {"title_lines": title_lines, "claim_lines": claim_lines,
            "bullet_lines": bullet_lines, "body_height_needed_pt": needed,
            "body_height_available_pt": body_ph["height_pt"]}
        if visual:
            visual_ph = placeholder(layout, visual.get("placeholder_idx"), BODY_TYPES)
            if not visual_ph:
                errors.append({"slide_id": sid, "code": "missing_visual_placeholder", "detail": str(visual.get("placeholder_idx"))})
            elif not Path(visual.get("path", "")).is_file():
                errors.append({"slide_id": sid, "code": "missing_visual", "detail": str(visual.get("path"))})
            else:
                with Image.open(visual["path"]) as image:
                    iw, ih = image.size
                scale = min(visual_ph["width_pt"] / iw, visual_ph["height_pt"] / ih)
                visual["resolved_box_pt"] = [visual_ph["x_pt"] + (visual_ph["width_pt"] - iw * scale) / 2,
                    visual_ph["y_pt"] + (visual_ph["height_pt"] - ih * scale) / 2, iw * scale, ih * scale]
                visual["aspect_ratio_preserved"] = True
                bx0, by0 = body_ph["x_pt"], body_ph["y_pt"]
                bx1, by1 = bx0 + body_ph["width_pt"], by0 + body_ph["height_pt"]
                vx0, vy0 = visual_ph["x_pt"], visual_ph["y_pt"]
                vx1, vy1 = vx0 + visual_ph["width_pt"], vy0 + visual_ph["height_pt"]
                overlap = max(0, min(bx1, vx1) - max(bx0, vx0)) * max(0, min(by1, vy1) - max(by0, vy0))
                if overlap > 0.05 * min(body_ph["width_pt"] * body_ph["height_pt"], visual_ph["width_pt"] * visual_ph["height_pt"]):
                    errors.append({"slide_id": sid, "code": "body_visual_overlap", "detail": overlap})
        slide["resolved_placeholders"] = {"title": title_ph, "body": body_ph}
    report = {"status": "fail" if errors else ("degraded" if warnings else "pass"),
              "errors": errors, "warnings": warnings, "slide_count": len(resolved.get("slides", []))}
    return resolved, report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--plan", required=True)
    parser.add_argument("--template-report", required=True)
    parser.add_argument("--output", required=True)
    parser.add_argument("--report", required=True)
    args = parser.parse_args()
    plan = json.loads(Path(args.plan).read_text(encoding="utf-8"))
    template = json.loads(Path(args.template_report).read_text(encoding="utf-8"))
    resolved, report = fit(plan, template)
    Path(args.output).write_text(json.dumps(resolved, ensure_ascii=False, indent=2), encoding="utf-8")
    Path(args.report).write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps(report, ensure_ascii=False, indent=2))
    return 1 if report["status"] == "fail" else 0


if __name__ == "__main__":
    raise SystemExit(main())
