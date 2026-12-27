#!/usr/bin/env python3
"""Recover editable scientific chart data: digitize.py IMAGE META.json OUTPUT_DIR."""
from __future__ import annotations

import argparse
import csv
import json
import math
import sys
from collections import defaultdict
from pathlib import Path
from typing import Any

import numpy as np
from PIL import Image

from chart_model import AxisMap, detect_frame, detect_tick_pixels, parse_axis, parse_rgb, parse_series
from contract import result_document
from pixel_recovery import (attach_error_bars, color_support, detect_error_bars, extract_bars,
                            extract_line_paths, path_metrics, split_path, suppress_legend_components,
                            suppress_neutral_grid, mask_declared_legend)
from svg_writer import write_svg


def load_json(path: Path) -> Any:
    return json.loads(path.read_text(encoding="utf-8-sig"))


def dump_json(path: Path, value: Any) -> None:
    path.write_text(json.dumps(value, ensure_ascii=False, indent=2, allow_nan=False) + "\n", encoding="utf-8")


def style_rank(value: Any) -> int:
    text = str(value or "-").lower()
    if text in ("-", "solid", "none"):
        return 0
    if text in ("--", "-.", "dashed", "dashdot"):
        return 1
    return 2


def execute(image_path: Path, meta_path: Path, output: Path) -> int:
    output.mkdir(parents=True, exist_ok=True)
    meta = load_json(meta_path)
    if not isinstance(meta, dict):
        raise ValueError("meta.json must contain a JSON object")
    dump_json(output / "result.json", result_document(meta, "partial", "digitization in progress"))
    axes = {"x": parse_axis(meta, "x"), "y": parse_axis(meta, "y")}
    series = parse_series(meta)
    image = Image.open(image_path).convert("RGB")
    rgb = np.asarray(image)
    frame, frame_confidence, frame_notes = detect_frame(rgb, meta)
    left, top, right, bottom = frame
    for letter, endpoints in (("x", (left, right)), ("y", (bottom, top))):
        detected = detect_tick_pixels(rgb, frame, letter, len(axes[letter]["values"]))
        axes[letter]["detected_tick_pixels"] = detected
    maps = {"x": AxisMap(axes["x"], (left, right), axes["x"].get("detected_tick_pixels")),
            "y": AxisMap(axes["y"], (bottom, top), axes["y"].get("detected_tick_pixels"))}
    x0, x1 = int(math.ceil(left)) + 2, int(math.floor(right)) - 1
    y0, y1 = int(math.ceil(top)) + 2, int(math.floor(bottom)) - 1
    if x1 <= x0 or y1 <= y0:
        raise ValueError("plot frame interior is empty")
    interior = rgb[y0:y1, x0:x1]
    targets = [parse_rgb(item["color"]) for item in series]
    traces: dict[str, list[list[dict[str, float]]]] = defaultdict(list)
    bars: dict[str, list[dict[str, float]]] = defaultdict(list)
    rows: dict[str, list[tuple[float, float]]] = defaultdict(list)
    uncertainty_series: dict[str, dict[str, Any]] = {
        item["name"]: {"series": item["name"], "kind": item["kind"], "points": [], "error_bars": []} for item in series
    }
    recovery_report = []
    problems = []

    line_groups: dict[str, list[int]] = defaultdict(list)
    for index, item in enumerate(series):
        if item["kind"] == "line":
            line_groups[item["color"]].append(index)
    for color, indices in line_groups.items():
        support = color_support(interior, targets, indices[0])
        grid_removed = suppress_neutral_grid(support) if float(np.ptp(targets[indices[0]])) <= 25 else 0
        legend_removed, legend_declared = mask_declared_legend(support, meta, frame, x0, y0, len(series))
        stems, cleaned = detect_error_bars(support)
        paths, path_reports = extract_line_paths(cleaned, len(indices))
        attached = attach_error_bars(paths, stems)
        ordered_indices = sorted(indices, key=lambda index: (style_rank(series[index]["linestyle"]), index))
        if len(paths) < len(indices):
            problems.append(f"color {color}: recovered {len(paths)} of {len(indices)} declared line series")
        for path_index, path in enumerate(paths):
            spec = series[ordered_indices[path_index]]
            name = spec["name"]
            segments = split_path(path)
            converted_path = []
            for original_point_index, point in enumerate(path):
                absolute_x = point["x_px"] + x0
                absolute_y = point["y_px"] + y0
                x_value = float(maps["x"].value_at(absolute_x))
                y_value = float(maps["y"].value_at(absolute_y))
                pixel_uncertainty = maps["y"].pixel_uncertainty(absolute_y)
                converted = {"x": x_value, "y": y_value, "x_px": absolute_x, "y_px": absolute_y,
                             "spread": point["spread"], "pixel_y_minus": pixel_uncertainty["minus"],
                             "pixel_y_plus": pixel_uncertainty["plus"]}
                converted_path.append(converted)
                rows[name].append((x_value, y_value))
                uncertainty_series[name]["points"].append({"x": x_value, "y": y_value,
                                                            "pixel_y_minus": pixel_uncertainty["minus"],
                                                            "pixel_y_plus": pixel_uncertainty["plus"]})
                for stem in attached.get((path_index, original_point_index), []):
                    lower = float(maps["y"].value_at(stem["bottom_px"] + y0))
                    upper = float(maps["y"].value_at(stem["top_px"] + y0))
                    error_x = float(maps["x"].value_at(stem["x_px"] + x0))
                    error = {"x": error_x, "y": y_value, "y_lower": min(lower, upper), "y_upper": max(lower, upper),
                             "x_px": stem["x_px"] + x0, "center_px": absolute_y,
                             "lower_px": stem["bottom_px"] + y0, "upper_px": stem["top_px"] + y0,
                             "cap_score": stem["cap_score"]}
                    if not any(abs(item["x_px"] - error["x_px"]) < 1.0 for item in uncertainty_series[name]["error_bars"]):
                        uncertainty_series[name]["error_bars"].append(error)
            by_x = {point["x_px"] - x0: point for point in converted_path}
            traces[name] = [[by_x[point["x_px"]] for point in segment] for segment in segments]
            report = {"series": name, "kind": "line", "color": color, "segments": len(segments),
                      "grid_rows_or_columns_removed": grid_removed, "legend_keys_suppressed": legend_removed,
                      "error_bar_stems_in_color_group": len(stems), **path_reports[path_index]}
            recovery_report.append(report)
            if not segments:
                problems.append(f"no editable line objects recovered for {name}")

    for index, spec in enumerate(series):
        if spec["kind"] != "bar":
            continue
        support = color_support(interior, targets, index)
        grid_removed = suppress_neutral_grid(support) if float(np.ptp(targets[index])) <= 25 else 0
        legend_removed, legend_declared = mask_declared_legend(support, meta, frame, x0, y0, len(series))
        baseline = float(spec["baseline"])
        if not axes["y"]["min"] <= baseline <= axes["y"]["max"]:
            baseline = axes["y"]["min"]
        baseline_pixel = float(maps["y"].pixel_at(baseline))
        observed, qc = extract_bars(support, baseline_pixel - y0)
        for bar in observed:
            absolute_x = bar["x_px"] + x0
            absolute_value = bar["value_px"] + y0
            x_value = float(maps["x"].value_at(absolute_x))
            y_value = float(maps["y"].value_at(absolute_value))
            pixel_uncertainty = maps["y"].pixel_uncertainty(absolute_value)
            converted = {"x": x_value, "y": y_value, "x_px": absolute_x, "value_px": absolute_value,
                         "top_px": bar["top_px"] + y0, "bottom_px": bar["bottom_px"] + y0,
                         "width_px": bar["width_px"], "baseline_pixel": baseline_pixel,
                         "baseline": baseline, "pixel_y_minus": pixel_uncertainty["minus"],
                         "pixel_y_plus": pixel_uncertainty["plus"]}
            bars[spec["name"]].append(converted)
            rows[spec["name"]].append((x_value, y_value))
            uncertainty_series[spec["name"]]["points"].append({"x": x_value, "y": y_value,
                                                                "pixel_y_minus": pixel_uncertainty["minus"],
                                                                "pixel_y_plus": pixel_uncertainty["plus"]})
        recovery_report.append({"series": spec["name"], "kind": "bar", "color": spec["color"],
                                "grid_rows_or_columns_removed": grid_removed,
                                "legend_keys_suppressed": legend_removed, **qc})
        if not observed:
            problems.append(f"no editable bar objects recovered for {spec['name']}")

    with (output / "data.csv").open("w", encoding="utf-8", newline="") as handle:
        writer = csv.writer(handle, lineterminator="\n")
        writer.writerow(["series", "x", "y"])
        for spec in series:
            for x_value, y_value in sorted(rows[spec["name"]], key=lambda item: item[0]):
                writer.writerow([spec["name"], format(x_value, ".12g"), format(y_value, ".12g")])

    calibration = {"image": {"width": image.width, "height": image.height},
                   "plot_box_pixels": {"left": left, "top": top, "right": right, "bottom": bottom},
                   "frame_confidence": frame_confidence, "frame_notes": frame_notes,
                   "x": maps["x"].report(), "y": maps["y"].report(),
                   "interpretation": "Pixel estimates of visible marks, not original measurements."}
    total_points = sum(len(items) for items in rows.values())
    total_errors = sum(len(items["error_bars"]) for items in uncertainty_series.values())
    uncertainty = {"schema": "digitization-uncertainty/v2",
                   "method": "Half-pixel local calibration envelope plus visible error-bar stems when present.",
                   "summary": {"recovered_rows": total_points, "error_bar_stems": total_errors,
                               "x_rms_tick_residual_pixels": maps["x"].rms_pixels,
                               "y_rms_tick_residual_pixels": maps["y"].rms_pixels,
                               "frame_confidence": frame_confidence},
                   "series": [uncertainty_series[item["name"]] for item in series],
                   "limitations": ["Antialiasing, JPEG compression and marker width limit precision.",
                                   "Occluded or indistinguishable marks cannot be recovered uniquely.",
                                   "Recovered values are estimates, not original experimental records."]}
    status = "complete" if not problems and frame_confidence >= 0.5 else "partial"
    qc = {"status": status, "series": recovery_report, "failures": problems, "warnings": frame_notes,
          "checks": {"csv_header": True, "svg_live_text": True, "embedded_raster": False,
                     "error_bars_detected": total_errors},
          "limitations": uncertainty["limitations"]}
    manifest = write_svg(output / "figure.svg", image.size, frame, maps, series, traces, bars, uncertainty, meta)
    for entry in manifest["series"]:
        entry["svg_point_rows"] = entry["data_rows"]
        entry["data_rows"] = len(rows[entry["name"]])
        entry["csv_rows"] = len(rows[entry["name"]])
    manifest["calibration"] = calibration
    manifest["recovery"] = recovery_report
    manifest["problems"] = problems
    style = {"schema": "plot-style-tokens/v2", "font_family": "Helvetica, Arial, sans-serif",
             "axes": {"x": axes["x"]["label"], "y": axes["y"]["label"]},
             "series": {item["name"]: {"color": item["color"], "kind": item["kind"],
                                       "linestyle": item.get("linestyle", "-"), "marker": item.get("marker")}
                        for item in series}}
    dump_json(output / "calibration.json", calibration)
    dump_json(output / "uncertainty.json", uncertainty)
    dump_json(output / "recovery_qc.json", qc)
    dump_json(output / "svg_manifest.json", manifest)
    dump_json(output / "style.json", style)
    (output / "UNCERTAINTY.md").write_text(
        "# Uncertainty and interpretation\n\n"
        "All CSV values are pixel estimates of visible marks, not recovered original measurements. "
        "`uncertainty.json` records a local half-pixel calibration envelope for every point and explicit lower/upper values for detected error-bar stems. "
        "Tick-fit residuals and frame confidence are in `calibration.json`. Antialiasing, JPEG compression, occlusion, marker width and indistinguishable colors remain fundamental limits.\n",
        encoding="utf-8")
    final_result = result_document(meta, status, "; ".join(problems + frame_notes) if problems or frame_notes else None)
    dump_json(output / "result.json", final_result)
    return 0 if status == "complete" else 2


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("image", type=Path)
    parser.add_argument("meta", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    try:
        return execute(args.image, args.meta, args.output)
    except Exception as exc:
        args.output.mkdir(parents=True, exist_ok=True)
        try:
            meta = load_json(args.meta)
            if not isinstance(meta, dict):
                meta = {}
        except Exception:
            meta = {}
        dump_json(args.output / "result.json", result_document(meta, "failed", f"{type(exc).__name__}: {exc}"))
        print(f"digitize.py: {type(exc).__name__}: {exc}", file=sys.stderr)
        return 3


if __name__ == "__main__":
    raise SystemExit(main())
