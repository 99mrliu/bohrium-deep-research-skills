#!/usr/bin/env python3
"""Generate a wholly synthetic dual-axis chart and its calibration plan at run time."""

import argparse
import json
import math
from pathlib import Path
import sys

from PIL import Image, ImageDraw


WIDTH = 760
HEIGHT = 420
LEFT = 80
RIGHT = 680
TOP = 40
BOTTOM = 340
RED = (214, 39, 40)
BLUE = (31, 119, 180)


def x_value(pixel):
    return (pixel - LEFT) * 10.0 / (RIGHT - LEFT)


def primary_value(x):
    return 70.0 + 2.0 * x + 3.0 * math.sin(0.9 * x)


def secondary_value(x):
    return 2.0 * 10.0 ** (0.17 * x)


def primary_pixel(value):
    return BOTTOM - (value / 100.0) * (BOTTOM - TOP)


def secondary_pixel(value):
    return BOTTOM - (math.log10(value) / 3.0) * (BOTTOM - TOP)


def generate(output_dir):
    output_dir.mkdir(parents=True, exist_ok=True)
    image = Image.new("RGB", (WIDTH, HEIGHT), "white")
    draw = ImageDraw.Draw(image)
    draw.text((80, 8), "SYNTHETIC dual-axis example - not scientific observations", fill="black")
    draw.text((570, 20), "red: linear response", fill=RED)
    draw.text((570, 31), "blue: log response", fill=BLUE)

    for value in range(0, 11, 2):
        pixel = round(LEFT + (value / 10.0) * (RIGHT - LEFT))
        draw.line((pixel, TOP, pixel, BOTTOM), fill=(225, 225, 225), width=1)
        draw.line((pixel, BOTTOM, pixel, BOTTOM + 5), fill="black", width=1)
        draw.text((pixel - 4, BOTTOM + 8), str(value), fill="black")
    for value in range(0, 101, 25):
        pixel = round(primary_pixel(value))
        draw.line((LEFT, pixel, RIGHT, pixel), fill=(225, 225, 225), width=1)
        draw.line((LEFT - 5, pixel, LEFT, pixel), fill="black", width=1)
        draw.text((45, pixel - 4), str(value), fill="black")
    for value in (1, 10, 100, 1000):
        pixel = round(secondary_pixel(value))
        draw.line((RIGHT, pixel, RIGHT + 5, pixel), fill="black", width=1)
        draw.text((RIGHT + 8, pixel - 4), str(value), fill="black")
    draw.line((LEFT, TOP, LEFT, BOTTOM), fill="black", width=1)
    draw.line((RIGHT, TOP, RIGHT, BOTTOM), fill="black", width=1)
    draw.line((LEFT, BOTTOM, RIGHT, BOTTOM), fill="black", width=1)
    draw.text((340, 390), "time (s)", fill="black")
    draw.text((4, 15), "primary (a.u.)", fill="black")
    draw.text((690, 15), "secondary (counts)", fill="black")

    previous_red = None
    previous_blue = None
    for pixel in range(LEFT, RIGHT + 1):
        x = x_value(pixel)
        red_point = (pixel, round(primary_pixel(primary_value(x))))
        blue_point = (pixel, round(secondary_pixel(secondary_value(x))))
        if previous_red is not None:
            draw.line((previous_red, red_point), fill=RED, width=3)
        if previous_blue is not None:
            draw.line((previous_blue, blue_point), fill=BLUE, width=3)
        previous_red = red_point
        previous_blue = blue_point

    # Deliberately remove a two-column red segment to demonstrate explicit gap handling.
    gap_y = round(primary_pixel(primary_value(x_value(330))))
    draw.rectangle((330, gap_y - 5, 331, gap_y + 5), fill="white")

    image_path = output_dir / "synthetic_dual_axis.png"
    image.save(image_path, format="PNG")
    plan = {
        "schema_version": "axis-digitizer-plan-v1",
        "image": image_path.name,
        "axes": {
            "x": {
                "scale": "linear",
                "unit": "s",
                "residual_max_px": 0.5,
                "anchors": [
                    {"pixel": 80, "value": 0, "label": "0"},
                    {"pixel": 380, "value": 5, "label": "5"},
                    {"pixel": 680, "value": 10, "label": "10"}
                ]
            },
            "y": {
                "scale": "linear",
                "unit": "a.u.",
                "residual_max_px": 0.5,
                "anchors": [
                    {"pixel": 340, "value": 0, "label": "0"},
                    {"pixel": 265, "value": 25, "label": "25"},
                    {"pixel": 190, "value": 50, "label": "50"},
                    {"pixel": 115, "value": 75, "label": "75"},
                    {"pixel": 40, "value": 100, "label": "100"}
                ]
            },
            "y2": {
                "scale": "log10",
                "unit": "counts",
                "residual_max_px": 0.5,
                "anchors": [
                    {"pixel": 340, "value": 1, "label": "1"},
                    {"pixel": 240, "value": 10, "label": "10"},
                    {"pixel": 140, "value": 100, "label": "100"},
                    {"pixel": 40, "value": 1000, "label": "1000"}
                ]
            }
        },
        "series": [
            {
                "id": "synthetic_linear",
                "axis": "y",
                "rgb": list(RED),
                "color_tolerance": 25,
                "pixel_tolerance": {"x": 0.5, "y": 1.0},
                "roi": [80, 40, 681, 341],
                "extraction": {
                    "selection": "nearest_previous",
                    "vertical_link_gap": 0,
                    "max_step_px": 12,
                    "interpolate_gaps": True,
                    "max_gap_columns": 3,
                    "min_observed_fraction": 0.95
                }
            },
            {
                "id": "synthetic_log",
                "axis": "y2",
                "rgb": list(BLUE),
                "color_tolerance": 25,
                "pixel_tolerance": {"x": 0.5, "y": 1.0},
                "roi": [80, 40, 681, 341],
                "extraction": {
                    "selection": "nearest_previous",
                    "vertical_link_gap": 0,
                    "max_step_px": 12,
                    "interpolate_gaps": False,
                    "max_gap_columns": 0,
                    "min_observed_fraction": 0.95
                }
            }
        ]
    }
    case = {
        "case_id": "SYNTHETIC-AXIS-DIGITIZER-001",
        "figures": [{"id": "Synthetic Figure 1", "image": image_path.name,
                     "caption": "Two generated curves; no real experimental data."}],
        "tables": [],
        "caption_mentioned_figures": ["Synthetic Figure S1"],
        "output_contract": {
            "points": {"description": "Digitized point artifacts and row counts"},
            "axis_summary": {"description": "Calibration types, units, and residuals"},
            "missing_figures": {"description": "Caption-mentioned figures without supplied pixels"}
        }
    }
    truth = {
        "synthetic_only": True,
        "x_formula": "(pixel_x - 80) * 10 / 600",
        "primary_formula": "70 + 2*x + 3*sin(0.9*x)",
        "secondary_formula": "2 * 10**(0.17*x)",
        "intentional_red_gap_pixels": [330, 331],
        "acceptance": {
            "primary_max_abs_error_au": 0.6,
            "secondary_max_relative_error": 0.06,
            "minimum_observed_columns_per_series": 590
        }
    }
    missing = [{"figure": "Synthetic Figure S1", "status": "missing_pixels",
                "source_locator": "case.json#caption_mentioned_figures[0]",
                "reason": "Mentioned in synthetic metadata but no image pixels were supplied; not constructed."}]
    (output_dir / "plan.json").write_text(json.dumps(plan, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    (output_dir / "case.json").write_text(json.dumps(case, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    (output_dir / "truth.json").write_text(json.dumps(truth, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    (output_dir / "missing_figures.json").write_text(json.dumps(missing, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({"status": "success", "synthetic": True, "image": str(image_path),
                      "plan": str(output_dir / "plan.json")}, sort_keys=True))


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output-dir", required=True, type=Path)
    args = parser.parse_args(argv)
    try:
        generate(args.output_dir.resolve())
    except (OSError, ValueError) as exc:
        print(f"generate example: ERROR: {exc}", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
