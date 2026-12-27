#!/usr/bin/env python3
"""Create original synthetic chart fixtures and private numerical truth.

Only Pillow and NumPy are used.  Images are deliberately generated outside the
submission tree by the caller; this module contains no binary resources.
"""
from __future__ import annotations

import argparse
import csv
import json
import math
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFont


SCALE = 3
FRAME = (90.0, 50.0, 850.0, 430.0)
CANVAS = (900, 500)


def font(size: int = 13):
    return ImageFont.load_default(size=size)


def px(value: float) -> int:
    return int(round(value * SCALE))


def map_point(x: float, y: float, xlim: tuple[float, float], ylim: tuple[float, float], log_y: bool) -> tuple[float, float]:
    left, top, right, bottom = FRAME
    xp = left + (x - xlim[0]) / (xlim[1] - xlim[0]) * (right - left)
    if log_y:
        fraction = (math.log10(y) - math.log10(ylim[0])) / (math.log10(ylim[1]) - math.log10(ylim[0]))
    else:
        fraction = (y - ylim[0]) / (ylim[1] - ylim[0])
    yp = bottom - fraction * (bottom - top)
    return xp, yp


def draw_dashed(draw: ImageDraw.ImageDraw, points: list[tuple[float, float]], color: str, style: str, width: int) -> None:
    if style == "-":
        draw.line([(px(x), px(y)) for x, y in points], fill=color, width=width, joint="curve")
        return
    if style == "--":
        on, off = 13, 8
    elif style == ":":
        on, off = 3, 7
    else:
        on, off = 9, 5
    index = 0
    while index < len(points) - 1:
        end = min(len(points), index + on)
        draw.line([(px(x), px(y)) for x, y in points[index:end]], fill=color, width=width, joint="curve")
        index = end + off


def draw_chart(path: Path, meta: dict, truth: list[dict], image_format: str = "PNG", quality: int = 95) -> None:
    xlim = (float(meta["x_axis"]["min"]), float(meta["x_axis"]["max"]))
    ylim = (float(meta["y_axis"]["min"]), float(meta["y_axis"]["max"]))
    log_y = meta["y_axis"]["scale"] == "log"
    image = Image.new("RGB", (CANVAS[0] * SCALE, CANVAS[1] * SCALE), "white")
    draw = ImageDraw.Draw(image)
    left, top, right, bottom = FRAME
    grid = meta.get("grid", True)
    for tick in meta["x_axis"]["ticks"]:
        x, _ = map_point(float(tick), ylim[0], xlim, ylim, log_y)
        if grid:
            draw.line([(px(x), px(top)), (px(x), px(bottom))], fill="#e6e6e6", width=SCALE)
        draw.line([(px(x), px(bottom)), (px(x), px(bottom + 7))], fill="#333333", width=2 * SCALE)
        draw.text((px(x), px(bottom + 11)), str(tick), fill="#222222", font=font(12), anchor="ma")
    for tick in meta["y_axis"]["ticks"]:
        _, y = map_point(xlim[0], float(tick), xlim, ylim, log_y)
        if grid:
            draw.line([(px(left), px(y)), (px(right), px(y))], fill="#e6e6e6", width=SCALE)
        draw.line([(px(left - 7), px(y)), (px(left), px(y))], fill="#333333", width=2 * SCALE)
        draw.text((px(left - 10), px(y)), str(tick), fill="#222222", font=font(12), anchor="rm")
    draw.rectangle((px(left), px(top), px(right), px(bottom)), outline="#333333", width=2 * SCALE)
    draw.text((px((left + right) / 2), px(bottom + 34)), meta["x_axis"]["label"], fill="#222222", font=font(14), anchor="ma")
    draw.text((px(18), px((top + bottom) / 2)), meta["y_axis"]["label"], fill="#222222", font=font(14), anchor="mm")

    by_name = {item["name"]: item for item in meta["series"]}
    for row in truth:
        spec = by_name[row["series"]]
        if spec["type"] == "bar":
            continue
        points = [map_point(float(x), float(y), xlim, ylim, log_y) for x, y in row["points"]]
        draw_dashed(draw, points, spec["color"], spec.get("linestyle", "-"), 2 * SCALE)
        if spec.get("marker") in ("o", "circle"):
            radius = 2.5 * SCALE
            for x, y in points[::24]:
                draw.ellipse((px(x) - radius, px(y) - radius, px(x) + radius, px(y) + radius), fill=spec["color"])

    # Error bars are drawn after curves so caps remain visibly recoverable.
    for row in truth:
        spec = by_name[row["series"]]
        for item in row.get("error_bars", []):
            x = float(item["x"])
            x_pixel, low = map_point(x, float(item["y_lower"]), xlim, ylim, log_y)
            _, high = map_point(x, float(item["y_upper"]), xlim, ylim, log_y)
            draw.line([(px(x_pixel), px(low)), (px(x_pixel), px(high))], fill=spec["color"], width=2 * SCALE)
            cap = 5 * SCALE
            draw.line([(px(x_pixel) - cap, px(low)), (px(x_pixel) + cap, px(low))], fill=spec["color"], width=2 * SCALE)
            draw.line([(px(x_pixel) - cap, px(high)), (px(x_pixel) + cap, px(high))], fill=spec["color"], width=2 * SCALE)

    bar_specs = [item for item in meta["series"] if item["type"] == "bar"]
    for spec in bar_specs:
        row = next(item for item in truth if item["series"] == spec["name"])
        baseline = float(spec.get("baseline", 0.0))
        for item in row["points"]:
            if isinstance(item, dict):
                x, y = float(item["x"]), float(item["y"])
                half = float(item.get("half_width_px", 13.0))
            else:
                x, y = float(item[0]), float(item[1])
                half = 13.0
            center, value_y = map_point(x, y, xlim, ylim, log_y)
            _, base_y = map_point(x, baseline, xlim, ylim, log_y)
            draw.rectangle((px(center - half), px(min(value_y, base_y)), px(center + half), px(max(value_y, base_y))), fill=spec["color"])

    legend = meta.get("legend", {})
    if legend.get("show", True):
        loc = str(legend.get("loc", "upper right"))
        line_height = 25
        box_w, box_h = 210, 18 + line_height * len(meta["series"])
        lx = left + 14 if "left" in loc else right - box_w - 14
        ly = top + 14 if "upper" in loc else bottom - box_h - 14
        draw.rectangle((px(lx), px(ly), px(lx + box_w), px(ly + box_h)), fill="white", outline="#dddddd", width=SCALE)
        for index, spec in enumerate(meta["series"]):
            y = ly + 20 + index * line_height
            if spec["type"] == "bar":
                draw.rectangle((px(lx + 10), px(y - 7), px(lx + 42), px(y + 3)), fill=spec["color"])
            else:
                draw_dashed(draw, [(lx + 10, y - 2), (lx + 42, y - 2)], spec["color"], spec.get("linestyle", "-"), 2 * SCALE)
            draw.text((px(lx + 50), px(y - 8)), spec["name"], fill="#222222", font=font(12), anchor="la")

    image = image.resize(CANVAS, Image.Resampling.LANCZOS)
    path.parent.mkdir(parents=True, exist_ok=True)
    if image_format == "JPEG":
        image.save(path, format="JPEG", quality=quality, subsampling=0)
    else:
        image.save(path, format="PNG")


def line_truth(name: str, x: np.ndarray, y: np.ndarray, errors: list[dict] | None = None) -> dict:
    return {"series": name, "points": [[float(a), float(b)] for a, b in zip(x, y)], "error_bars": errors or []}


def build_case(root: Path, name: str) -> dict:
    case_dir = root / name
    case_dir.mkdir(parents=True, exist_ok=True)
    x = np.linspace(0.0, 10.0, 241)
    if name == "linear_lines":
        meta = {"x_axis": {"label": "Time (h)", "scale": "linear", "min": 0, "max": 10, "ticks": [0, 2, 4, 6, 8, 10]},
                "y_axis": {"label": "Response", "scale": "linear", "min": 0, "max": 10, "ticks": [0, 2, 4, 6, 8, 10]},
                "legend": {"loc": "lower left"}, "series": [
                    {"name": "signal", "color": "#0072B2", "type": "line", "linestyle": "-"},
                    {"name": "reference", "color": "#D55E00", "type": "line", "linestyle": "--"}]}
        signal = 5 + 2.7 * np.sin(0.9 * x) + 0.12 * x
        reference = 5 - 2.2 * np.cos(0.75 * x)
        errors = [{"x": float(x[i]), "y_lower": float(signal[i] - 0.45), "y_upper": float(signal[i] + 0.55)} for i in (35, 80, 125, 170, 205)]
        truth = [line_truth("signal", x, signal, errors), line_truth("reference", x, reference)]
        image_format = "PNG"
    elif name == "log_lines":
        meta = {"x_axis": {"label": "Dose", "scale": "linear", "min": 0, "max": 10, "ticks": [0, 2, 4, 6, 8, 10]},
                "y_axis": {"label": "Response (a.u.)", "scale": "log", "min": 1, "max": 1000, "ticks": [1, 10, 100, 1000]},
                "legend": {"loc": "upper left"}, "series": [
                    {"name": "growth", "color": "#009E73", "type": "line", "linestyle": "-"},
                    {"name": "decay", "color": "#CC79A7", "type": "line", "linestyle": ":"}]}
        truth = [line_truth("growth", x, 2 * np.power(100.0, x / 10.0) * (1 + 0.08 * np.sin(x))),
                 line_truth("decay", x, 700 * np.power(0.003, x / 10.0))]
        image_format = "PNG"
    elif name == "normalized_lines":
        meta = {"x_axis": {"label": "Position", "scale": "linear", "min": 0, "max": 1, "ticks": [0, 0.25, 0.5, 0.75, 1]},
                "y_axis": {"label": "Frame fraction", "scale": "normalized", "min": 0, "max": 1, "ticks": [0, 0.25, 0.5, 0.75, 1]},
                "legend": {"loc": "lower right"}, "series": [
                    {"name": "fraction A", "color": "#56B4E9", "type": "line", "linestyle": "-"},
                    {"name": "fraction B", "color": "#E69F00", "type": "line", "linestyle": "--"}]}
        xx = np.linspace(0, 1, 241)
        truth = [line_truth("fraction A", xx, 0.5 + 0.32 * np.sin(2 * np.pi * xx)),
                 line_truth("fraction B", xx, 0.5 + 0.25 * np.cos(3 * np.pi * xx))]
        x = xx
        image_format = "PNG"
    elif name == "negative_bars":
        meta = {"x_axis": {"label": "Condition", "scale": "linear", "min": -0.5, "max": 3.5, "ticks": [0, 1, 2, 3]},
                "y_axis": {"label": "Change", "scale": "linear", "min": -40, "max": 80, "ticks": [-40, 0, 40, 80]},
                "legend": {"loc": "upper left"}, "series": [
                    {"name": "delta", "color": "#0072B2", "type": "bar", "baseline": 0}]}
        xx = np.array([0.0, 1.0, 2.0, 3.0])
        yy = np.array([-25.0, 42.0, -12.0, 65.0])
        truth = [{"series": "delta", "points": [[float(a), float(b)] for a, b in zip(xx, yy)], "error_bars": []}]
        x = xx
        image_format = "PNG"
    elif name == "jpeg_lines":
        meta = {"x_axis": {"label": "Wavelength", "scale": "linear", "min": 400, "max": 800, "ticks": [400, 500, 600, 700, 800]},
                "y_axis": {"label": "Intensity", "scale": "linear", "min": 0, "max": 1, "ticks": [0, 0.25, 0.5, 0.75, 1]},
                "legend": {"loc": "upper right"}, "series": [
                    {"name": "sample", "color": "#D55E00", "type": "line", "linestyle": "-", "marker": "o"}]}
        xx = np.linspace(400, 800, 241)
        truth = [line_truth("sample", xx, 0.5 + 0.35 * np.sin((xx - 400) / 55.0))]
        x = xx
        image_format = "JPEG"
    elif name == "nonuniform_log_ticks":
        meta = {"x_axis": {"label": "Time", "scale": "linear", "min": 0, "max": 10, "ticks": [0, 2, 4, 6, 8, 10]},
                "y_axis": {"label": "Signal", "scale": "log", "min": 1, "max": 1000, "ticks": [1, 2, 5, 10, 20, 50, 100, 200, 500, 1000]},
                "legend": {"loc": "upper right"}, "series": [
                    {"name": "log curve", "color": "#7B3294", "type": "line", "linestyle": "-"}]}
        truth = [line_truth("log curve", x, np.power(10.0, 0.6 * x + 0.3 * np.sin(0.8 * x)))]
        image_format = "PNG"
    elif name == "same_color_lines":
        meta = {"x_axis": {"label": "Time", "scale": "linear", "min": 0, "max": 10, "ticks": [0, 2, 4, 6, 8, 10]},
                "y_axis": {"label": "Response", "scale": "linear", "min": 0, "max": 10, "ticks": [0, 2, 4, 6, 8, 10]},
                "legend": {"loc": "upper right"}, "series": [
                    {"name": "solid", "color": "#0072B2", "type": "line", "linestyle": "-"},
                    {"name": "dashed", "color": "#0072B2", "type": "line", "linestyle": "--"}]}
        truth = [line_truth("solid", x, 5 + 2.5 * np.sin(0.8 * x)),
                 line_truth("dashed", x, 5 - 2.5 * np.sin(0.8 * x))]
        image_format = "PNG"
    else:
        raise ValueError(name)
    image_name = "chart.jpg" if image_format == "JPEG" else "chart.png"
    draw_chart(case_dir / image_name, meta, truth, image_format=image_format, quality=88)
    (case_dir / "meta.json").write_text(json.dumps(meta, indent=2) + "\n", encoding="utf-8")
    contract = {"fields": [{"name": "case_id", "type": "string"}, {"name": "data_csv", "type": "string"},
                            {"name": "figure_svg", "type": "string"}, {"name": "status", "type": "string"}]}
    case = {"case_id": "synthetic-" + name, "image": image_name, "meta": "meta.json", "output_contract": contract}
    (case_dir / "case.json").write_text(json.dumps(case, indent=2) + "\n", encoding="utf-8")
    with (case_dir / "truth.json").open("w", encoding="utf-8") as handle:
        json.dump({"image_format": image_format, "frame_pixels": FRAME, "series": truth}, handle, indent=2)
        handle.write("\n")
    return case


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    names = ["linear_lines", "log_lines", "normalized_lines", "negative_bars", "jpeg_lines", "nonuniform_log_ticks", "same_color_lines"]
    for name in names:
        build_case(args.output, name)
        print("generated", name)


if __name__ == "__main__":
    main()
