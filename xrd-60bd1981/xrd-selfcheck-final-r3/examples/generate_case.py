#!/usr/bin/env python3
"""Generate SYNTHETIC XRD fixtures only; never fetch or invent official data."""
from __future__ import annotations
import argparse
import json
import math
from pathlib import Path
from PIL import Image, ImageDraw, ImageFont


def gaussian(x, center, height, width):
    return height * math.exp(-0.5 * ((x - center) / width) ** 2)


def make_case(out: Path, defects: list[str] | None = None, column: str = "single") -> None:
    defects = set(defects or [])
    out.mkdir(parents=True, exist_ok=True)
    width_cm = 8.3 if column == "single" else 17.1
    width = 331.0 if column == "single" else 680.0
    height = 280.0
    samples = []
    for i, (name, peaks, color) in enumerate([
        ("Vac", [30.52, 51.06], "#1f77b4"),
        ("Co₉S₈", [31.42, 50.28], "#d62728"),
    ], 1):
        xs = [20 + k * 0.05 for k in range(1001)]
        ys = []
        for x in xs:
            y = 0.012 + sum(gaussian(x, p, h, 0.22) for p, h in zip(peaks, [0.82, 0.45]))
            if i == 2:
                y *= 0.78
            ys.append(round(y, 6))
        card = {"name": f"PDF#71-{2193+i}", "two_theta": [21.5, 30.58, 51.18] if i == 1 else [28.4, 31.48, 50.42],
                "intensity": [12.0, 100.0, 42.0]}
        samples.append({"name": name, "two_theta": xs, "intensity": ys, "peaks": peaks, "card": card})
    data = {"column": column, "width_cm": width_cm,
            "panels": {"a": {"x_range": [20, 70]}, "b": {"x_range": [28.5, 32.5]}}, "samples": samples}
    (out / "data.json").write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")

    # ViewBox units are points, matching common matplotlib SVG output.
    ax_a, ax_b = (52.0, width - 18.0), (52.0, width - 18.0)
    top_a, top_b, base_a, base_b = 30.0, 165.0, 140.0, 245.0
    def mapx(x, lo, hi, left, right):
        return left + (x - lo) / (hi - lo) * (right - left)
    def path_for(sample, lo, hi, left, right, base, scale):
        pts = []
        for x, y in zip(sample["two_theta"], sample["intensity"]):
            if lo - 1e-9 <= x <= hi + 1e-9:
                pts.append(f"{mapx(x,lo,hi,left,right):.3f},{base-y*scale:.3f}")
        return "M " + " L ".join(pts)
    colors = ["#1f77b4", "#d62728"]
    svg = [f'<svg xmlns="http://www.w3.org/2000/svg" width="{width_cm}cm" height="5.15cm" viewBox="0 0 {width} {height}">',
           '<rect id="background" x="0" y="0" width="100%" height="100%" fill="white"/>']
    # Axes are deliberately unlabelled by id; xtick positions provide calibration evidence.
    for left, right, top, base in [(ax_a[0], ax_a[1], top_a, base_a), (ax_b[0], ax_b[1], top_b, base_b)]:
        svg.append(f'<path d="M {left},{top} L {left},{base} L {right},{base}" fill="none" stroke="#000000" stroke-width="0.7"/>')
    for i, sample in enumerate(samples, 1):
        c = colors[i-1]
        for panel, lo, hi, left, right, base, scale in [
            ("a", 20, 70, *ax_a, base_a, 100), ("b", 28.5, 32.5, *ax_b, base_b, 70)]:
            curve_color = "#00aa00" if f"color-{i}" in defects and panel == "b" else c
            svg.append(f'<g id="curve-{panel}{i}"><path d="{path_for(sample,lo,hi,left,right,base,scale)}" fill="none" stroke="{curve_color}" stroke-width="1.0"/></g>')
        wrong_name = "Vacuum" if f"name-{i}" in defects else sample["name"]
        svg.append(f'<g id="name-{i}"><text x="{ax_a[1]}" y="{top_a+7+(i-1)*9}" text-anchor="end" font-family="Arial" font-size="7" fill="{c}">{wrong_name}</text></g>')
        for j, peak in enumerate(sample["peaks"], 1):
            shown = f"{peak+0.7:.1f}" if f"peak-{i}-{j}" in defects else f"{peak:.1f}"
            local_peak_y = max(y for x, y in zip(sample["two_theta"], sample["intensity"]) if abs(x-peak) <= .4)
            label_y = base_a-local_peak_y*100-1.6
            svg.append(f'<g id="plabel-{i}-{j}"><text x="{mapx(peak,20,70,*ax_a):.3f}" y="{label_y:.3f}" text-anchor="middle" font-family="Arial" font-size="7">{shown}</text></g>')
        shown_card = "PDF#00-0000" if f"cardtext-{i}" in defects else sample["card"]["name"]
        svg.append(f'<g id="card-{i}"><text x="{ax_a[1]-2}" y="{base_a-3-(i-1)*9}" text-anchor="end" font-family="Arial" font-size="6.5" fill="{c}">{shown_card}</text></g>')
        line_xs = []
        for j, pos in enumerate(sample["card"]["two_theta"], 1):
            value = pos + 0.8 if f"sticks-{i}" in defects and j == 2 else pos
            line_xs.append(mapx(value,20,70,*ax_a))
        lines = " ".join(f'<line x1="{x:.3f}" y1="{top_a}" x2="{x:.3f}" y2="{base_a}" />' for x in line_xs)
        svg.append(f'<g id="sticks-{i}" stroke="{c}" stroke-width="0.45" opacity="0.55">{lines}</g>')
        shown_legend = "Vaccuum" if f"legend-{i}" in defects else sample["name"]
        handle_color = "#00aa00" if f"handle-{i}" in defects else c
        svg.append(f'<g id="legend-{i}"><text x="{width-65}" y="{top_b+12+(i-1)*11}" font-family="Arial" font-size="7">{shown_legend}</text></g>')
        svg.append(f'<g id="leghandle-{i}"><line x1="{width-82}" y1="{top_b+9+(i-1)*11}" x2="{width-68}" y2="{top_b+9+(i-1)*11}" stroke="{handle_color}" stroke-width="1.2"/></g>')
    for panel, lo, hi, left, right, top, base in [("a",20,70,*ax_a,top_a,base_a),("b",28.5,32.5,*ax_b,top_b,base_b)]:
        ticks = [20,30,40,50,60,70] if panel == "a" else [28.5,29.5,30.5,31.5,32.5]
        for k, value in enumerate(ticks, 1):
            shown = value + (5 if f"tick-{panel}-{k}" in defects else 0)
            svg.append(f'<g id="xtick-{panel}{k}"><text x="{mapx(value,lo,hi,left,right):.3f}" y="{base+11}" text-anchor="middle" font-family="Arial" font-size="7">{shown:g}</text></g>')
        svg.append(f'<g id="xlabel-{panel}"><text x="{(left+right)/2}" y="{base+20}" text-anchor="middle" font-family="Arial" font-size="7">2θ (°)</text></g>')
        svg.append(f'<g id="ylabel-{panel}"><text x="12" y="{(top+base)/2}" text-anchor="middle" font-family="Arial" font-size="7" transform="rotate(-90 12 {(top+base)/2})">Intensity (a.u.)</text></g>')
        panel_y = 18 if panel == "a" else 153
        svg.append(f'<g id="panel-{panel}"><text x="14" y="{panel_y}" font-family="Arial" font-size="8">({panel})</text></g>')
    if "font" in defects:
        font_fixed = False
        patched = []
        for line in svg:
            if not font_fixed and 'font-size="7"' in line:
                line = line.replace('font-size="7"', 'font-size="4"', 1)
                font_fixed = True
            patched.append(line)
        svg = patched
    svg.append("</svg>")
    (out / "figure.svg").write_text("\n".join(svg), encoding="utf-8")
    # Low-DPI original intentionally differs from a fresh 300-dpi export.
    px = round(width_cm / 2.54 * (72 if "dpi" in defects else 300))
    image = Image.new("RGB", (px, round(height * px / width)), "white")
    draw = ImageDraw.Draw(image)
    # Schematic preview; the real renderer is exercised after repair.
    for i, color in enumerate(colors, 1):
        pts = [(mapx(x,20,70,*ax_a)*px/width, (base_a-y*100)*px/width)
               for x,y in zip(samples[i-1]["two_theta"], samples[i-1]["intensity"])]
        draw.line(pts, fill=color, width=max(1,round(px/width)))
    image.save(out / "figure.png", dpi=(300,300))


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("output", type=Path)
    parser.add_argument("--defects", nargs="*", default=[])
    parser.add_argument("--column", choices=["single","double"], default="single")
    args = parser.parse_args()
    make_case(args.output, args.defects, args.column)
    print(f"SYNTHETIC fixture written: {args.output}")

if __name__ == "__main__":
    main()
