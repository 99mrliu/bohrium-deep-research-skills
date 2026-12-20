#!/usr/bin/env python3
"""Digitize raster XY line/scatter charts from an explicit calibration plan."""

import argparse
import copy
import csv
import hashlib
import json
import math
from pathlib import Path
import sys

import numpy as np
from PIL import Image, ImageDraw


class DigitizerError(Exception):
    """A plan, calibration, input, or output error that must stop execution."""


def require(condition, message):
    if not condition:
        raise DigitizerError(message)


def finite_number(value, label):
    require(isinstance(value, (int, float)) and not isinstance(value, bool),
            f"{label} must be a finite number")
    value = float(value)
    require(math.isfinite(value), f"{label} must be a finite number")
    return value


def sha256(path):
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for block in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def fit_axis(name, config):
    require(isinstance(config, dict), f"axis {name} must be an object")
    scale = config.get("scale")
    require(scale in ("linear", "log10"), f"axis {name}: scale must be linear or log10")
    anchors = config.get("anchors")
    require(isinstance(anchors, list) and len(anchors) >= 2,
            f"axis {name}: at least two tick anchors are required")
    raw_anchors = copy.deepcopy(anchors)
    pixels = []
    values = []
    for index, anchor in enumerate(anchors):
        require(isinstance(anchor, dict), f"axis {name} anchor {index} must be an object")
        require("pixel" in anchor and "value" in anchor,
                f"axis {name} anchor {index} needs pixel and value")
        pixel = finite_number(anchor["pixel"], f"axis {name} anchor {index} pixel")
        value = finite_number(anchor["value"], f"axis {name} anchor {index} value")
        if scale == "log10":
            require(value > 0, f"axis {name}: log10 tick values must be > 0; got {value}")
        pixels.append(pixel)
        values.append(value)
    require(len(set(pixels)) == len(pixels), f"axis {name}: duplicate anchor pixels")
    pixels_array = np.asarray(pixels, dtype=float)
    values_array = np.asarray(values, dtype=float)
    transformed = np.log10(values_array) if scale == "log10" else values_array
    design = np.column_stack((pixels_array, np.ones(len(pixels_array))))
    slope, intercept = np.linalg.lstsq(design, transformed, rcond=None)[0]
    require(math.isfinite(float(slope)) and abs(float(slope)) > 1e-12,
            f"axis {name}: degenerate calibration (zero or nonfinite slope)")
    predicted_pixels = (transformed - intercept) / slope
    residuals = predicted_pixels - pixels_array
    max_residual = float(np.max(np.abs(residuals)))
    rmse = float(np.sqrt(np.mean(residuals ** 2)))
    residual_max_px = finite_number(config.get("residual_max_px", 1.0),
                                    f"axis {name} residual_max_px")
    require(residual_max_px >= 0, f"axis {name}: residual_max_px must be >= 0")
    require(max_residual <= residual_max_px + 1e-9,
            f"axis {name}: calibration max residual {max_residual:.6g} px exceeds "
            f"residual_max_px {residual_max_px:.6g} px")
    unit = config.get("unit", "")
    require(isinstance(unit, str), f"axis {name}: unit must be a string")
    allow_extrapolation = config.get("allow_extrapolation", False)
    require(isinstance(allow_extrapolation, bool),
            f"axis {name}: allow_extrapolation must be boolean")
    anchor_records = []
    for index, (anchor, predicted, residual) in enumerate(
            zip(raw_anchors, predicted_pixels, residuals)):
        anchor_records.append({
            "anchor_index": index,
            "raw": anchor,
            "predicted_pixel": float(predicted[index] if hasattr(predicted, "__len__") else predicted),
            "residual_px": float(residual),
        })
    return {
        "name": name,
        "scale": scale,
        "unit": unit,
        "slope": float(slope),
        "intercept": float(intercept),
        "slope_semantics": "value/pixel" if scale == "linear" else "log10(value)/pixel",
        "pixel_min": float(np.min(pixels_array)),
        "pixel_max": float(np.max(pixels_array)),
        "allow_extrapolation": allow_extrapolation,
        "residual_max_px": residual_max_px,
        "max_abs_residual_px": max_residual,
        "rmse_residual_px": rmse,
        "anchors": anchor_records,
    }


def axis_value(calibration, pixel):
    transformed = calibration["slope"] * float(pixel) + calibration["intercept"]
    if calibration["scale"] == "log10":
        try:
            value = 10.0 ** transformed
        except OverflowError as exc:
            raise DigitizerError(f"axis {calibration['name']}: log10 mapping overflow") from exc
        require(math.isfinite(value) and value > 0,
                f"axis {calibration['name']}: mapped value is not finite and positive")
        return float(value)
    value = float(transformed)
    require(math.isfinite(value), f"axis {calibration['name']}: mapped value is not finite")
    return value


def in_axis_domain(calibration, pixel):
    if calibration["allow_extrapolation"]:
        return True
    epsilon = 1e-7
    return calibration["pixel_min"] - epsilon <= pixel <= calibration["pixel_max"] + epsilon


def local_segment(calibration, pixel):
    anchors = sorted(calibration["anchors"], key=lambda item: item["raw"]["pixel"])
    for index in range(len(anchors) - 1):
        left = anchors[index]["raw"]
        right = anchors[index + 1]["raw"]
        if left["pixel"] <= pixel <= right["pixel"]:
            return left, right
    return (anchors[0]["raw"], anchors[1]["raw"]) if pixel < anchors[0]["raw"]["pixel"] else (
        anchors[-2]["raw"], anchors[-1]["raw"])


def reading_uncertainty(calibration, pixel, pixel_tolerance):
    """Heuristic local reading interval, not a statistical confidence interval."""
    left, right = local_segment(calibration, pixel)
    spacing = abs(float(right["pixel"]) - float(left["pixel"]))
    require(spacing > 0, f"axis {calibration['name']}: zero local tick spacing")
    center = axis_value(calibration, pixel)
    if calibration["scale"] == "linear":
        units_per_pixel = abs((float(right["value"]) - float(left["value"])) / spacing)
        uncertainty = units_per_pixel * pixel_tolerance
        lower = center - uncertainty
        upper = center + uncertainty
        local_span = abs(float(right["value"]) - float(left["value"]))
    else:
        decades_per_pixel = abs((math.log10(float(right["value"])) -
                                 math.log10(float(left["value"]))) / spacing)
        delta_decades = decades_per_pixel * pixel_tolerance
        lower = center * 10.0 ** (-delta_decades)
        upper = center * 10.0 ** delta_decades
        uncertainty = max(center - lower, upper - center)
        local_span = abs(float(right["value"]) - float(left["value"]))
    return {
        "uncertainty": float(uncertainty),
        "lower": float(lower),
        "upper": float(upper),
        "pixel_tolerance": float(pixel_tolerance),
        "local_tick_spacing_px": float(spacing),
        "local_tick_value_span": float(local_span),
    }


def parse_roi(series, width, height):
    roi = series.get("roi")
    require(isinstance(roi, list) and len(roi) == 4,
            f"series {series.get('id')}: roi must be [x0,y0,x1,y1], with exclusive maxima")
    require(all(isinstance(v, int) and not isinstance(v, bool) for v in roi),
            f"series {series.get('id')}: roi coordinates must be integers")
    x0, y0, x1, y1 = roi
    require(0 <= x0 < x1 <= width and 0 <= y0 < y1 <= height,
            f"series {series.get('id')}: roi {roi} is outside image bounds {width}x{height}")
    return roi


def y_components(matches, link_gap):
    if not matches:
        return []
    groups = []
    current = [matches[0]]
    for match in matches[1:]:
        if match[0] - current[-1][0] <= link_gap + 1:
            current.append(match)
        else:
            groups.append(current)
            current = [match]
    groups.append(current)
    components = []
    for group in groups:
        ys = [item[0] for item in group]
        components.append({
            "center": float(np.mean(ys)),
            "y_min": min(ys),
            "y_max": max(ys),
            "size": len(group),
            "mean_distance": float(np.mean([item[1] for item in group])),
        })
    return components


def choose_component(components, previous_y, selection, max_step_px):
    if not components:
        return None, False
    if selection == "nearest_previous" and previous_y is not None:
        nearest = min(components, key=lambda c: (abs(c["center"] - previous_y), c["center"]))
        if abs(nearest["center"] - previous_y) <= max_step_px:
            return nearest, False
        return max(components, key=lambda c: (c["size"], -c["center"])), True
    return max(components, key=lambda c: (c["size"], -c["center"])), False


def interpolate_gaps(rows, internal_runs, enabled, max_gap_columns):
    for run in internal_runs:
        start, end = run
        should_interpolate = enabled and (end - start + 1) <= max_gap_columns
        left = rows[start - 1]
        right = rows[end + 1]
        for index in range(start, end + 1):
            if should_interpolate:
                fraction = (index - (start - 1)) / (end + 1 - (start - 1))
                rows[index]["y_pixel"] = left["y_pixel"] + fraction * (
                    right["y_pixel"] - left["y_pixel"])
                rows[index]["status"] = "interpolated"
                rows[index]["matched_pixels"] = 0
                rows[index]["gap_columns"] = end - start + 1


def extract_series(series, image_array, calibrations, source_image):
    series_id = series.get("id")
    require(isinstance(series_id, str) and series_id.strip(), "every series needs a nonempty id")
    height, width = image_array.shape[:2]
    roi = parse_roi(series, width, height)
    axis_name = series.get("axis", "y")
    require(axis_name in ("y", "y2"), f"series {series_id}: axis must be y or y2")
    require(axis_name in calibrations, f"series {series_id}: axis {axis_name} is not calibrated")
    rgb = series.get("rgb")
    require(isinstance(rgb, list) and len(rgb) == 3 and
            all(isinstance(v, int) and not isinstance(v, bool) and 0 <= v <= 255 for v in rgb),
            f"series {series_id}: rgb must contain three integers in [0,255]")
    color_tolerance = finite_number(series.get("color_tolerance", 30),
                                    f"series {series_id} color_tolerance")
    require(0 <= color_tolerance <= math.sqrt(3 * 255 ** 2),
            f"series {series_id}: invalid color_tolerance")
    pixel_tolerance = series.get("pixel_tolerance", {})
    require(isinstance(pixel_tolerance, dict), f"series {series_id}: pixel_tolerance must be an object")
    x_tolerance = finite_number(pixel_tolerance.get("x", 0.5),
                                f"series {series_id} pixel_tolerance.x")
    y_tolerance = finite_number(pixel_tolerance.get("y", 1.0),
                                f"series {series_id} pixel_tolerance.y")
    require(x_tolerance >= 0 and y_tolerance >= 0,
            f"series {series_id}: pixel tolerances must be >= 0")
    extraction = series.get("extraction", {})
    require(isinstance(extraction, dict), f"series {series_id}: extraction must be an object")
    vertical_link_gap = extraction.get("vertical_link_gap", 0)
    require(isinstance(vertical_link_gap, int) and vertical_link_gap >= 0,
            f"series {series_id}: vertical_link_gap must be a nonnegative integer")
    selection = extraction.get("selection", "nearest_previous")
    require(selection in ("nearest_previous", "largest"),
            f"series {series_id}: selection must be nearest_previous or largest")
    max_step_px = finite_number(extraction.get("max_step_px", 1000000),
                                f"series {series_id} max_step_px")
    require(max_step_px >= 0, f"series {series_id}: max_step_px must be >= 0")
    max_gap_columns = extraction.get("max_gap_columns", 0)
    require(isinstance(max_gap_columns, int) and max_gap_columns >= 0,
            f"series {series_id}: max_gap_columns must be a nonnegative integer")
    interpolate = extraction.get("interpolate_gaps", False)
    require(isinstance(interpolate, bool), f"series {series_id}: interpolate_gaps must be boolean")
    min_observed_fraction = finite_number(extraction.get("min_observed_fraction", 0.0),
                                          f"series {series_id} min_observed_fraction")
    require(0 <= min_observed_fraction <= 1,
            f"series {series_id}: min_observed_fraction must be in [0,1]")

    x0, y0, x1, y1 = roi
    x_cal = calibrations["x"]
    y_cal = calibrations[axis_name]
    eligible_x0 = max(x0, int(math.ceil(x_cal["pixel_min"])))
    eligible_x1 = min(x1 - 1, int(math.floor(x_cal["pixel_max"])))
    require(eligible_x0 <= eligible_x1,
            f"series {series_id}: ROI has no columns inside x calibration domain")
    columns = list(range(eligible_x0, eligible_x1 + 1))
    rows = []
    previous_y = None
    tracking_resets = 0
    outside_y_domain = 0
    target = np.asarray(rgb, dtype=float)
    for x in columns:
        column = image_array[y0:y1, x, :3].astype(float)
        distances = np.sqrt(np.sum((column - target) ** 2, axis=1))
        matches = [(int(y + y0), float(distances[y])) for y in np.flatnonzero(distances <= color_tolerance)]
        components = y_components(matches, vertical_link_gap)
        chosen, reset = choose_component(components, previous_y, selection, max_step_px)
        tracking_resets += int(reset)
        x_data = axis_value(x_cal, x)
        x_error = reading_uncertainty(x_cal, x, x_tolerance)
        row = {
            "series_id": series_id,
            "axis": axis_name,
            "x_pixel": x,
            "y_pixel": None,
            "status": "missing",
            "matched_pixels": 0,
            "component_y_min": None,
            "component_y_max": None,
            "mean_rgb_distance": None,
            "x_value": x_data,
            "x_unit": x_cal["unit"],
            "x_uncertainty": x_error["uncertainty"],
            "x_lower": x_error["lower"],
            "x_upper": x_error["upper"],
            "y_value": None,
            "y_unit": y_cal["unit"],
            "y_uncertainty": None,
            "y_lower": None,
            "y_upper": None,
            "y_pixel_tolerance": None,
            "local_y_tick_spacing_px": None,
            "gap_columns": 0,
            "roi": roi.copy(),
            "source_image": str(source_image),
            "source_locator": f"{source_image}#pixel-column={x};roi={x0},{y0},{x1},{y1}",
        }
        if chosen is not None:
            center = chosen["center"]
            if in_axis_domain(y_cal, center):
                dynamic_y_tolerance = max(y_tolerance, (chosen["y_max"] - chosen["y_min"]) / 2.0)
                y_error = reading_uncertainty(y_cal, center, dynamic_y_tolerance)
                row.update({
                    "y_pixel": center,
                    "status": "observed",
                    "matched_pixels": chosen["size"],
                    "component_y_min": chosen["y_min"],
                    "component_y_max": chosen["y_max"],
                    "mean_rgb_distance": chosen["mean_distance"],
                    "y_value": axis_value(y_cal, center),
                    "y_uncertainty": y_error["uncertainty"],
                    "y_lower": y_error["lower"],
                    "y_upper": y_error["upper"],
                    "y_pixel_tolerance": dynamic_y_tolerance,
                    "local_y_tick_spacing_px": y_error["local_tick_spacing_px"],
                })
                previous_y = center
            else:
                outside_y_domain += 1
                row["status"] = "outside_calibration"
        rows.append(row)

    observed_indices = [index for index, row in enumerate(rows) if row["status"] == "observed"]
    internal_runs = []
    if observed_indices:
        index = observed_indices[0]
        while index <= observed_indices[-1]:
            if rows[index]["status"] == "observed":
                index += 1
                continue
            start = index
            while index <= observed_indices[-1] and rows[index]["status"] != "observed":
                index += 1
            internal_runs.append((start, index - 1))
    interpolate_gaps(rows, internal_runs, interpolate, max_gap_columns)

    # Convert interpolated pixel locations only after their provenance has been marked.
    for row in rows:
        if row["status"] == "interpolated":
            center = row["y_pixel"]
            tolerance = y_tolerance + row["gap_columns"] / 2.0
            y_error = reading_uncertainty(y_cal, center, tolerance)
            row.update({
                "y_value": axis_value(y_cal, center),
                "y_uncertainty": y_error["uncertainty"],
                "y_lower": y_error["lower"],
                "y_upper": y_error["upper"],
                "y_pixel_tolerance": tolerance,
                "local_y_tick_spacing_px": y_error["local_tick_spacing_px"],
            })

    gaps = []
    for start, end in internal_runs:
        interpolated = rows[start]["status"] == "interpolated"
        gaps.append({
            "start_x_pixel": rows[start]["x_pixel"],
            "end_x_pixel": rows[end]["x_pixel"],
            "width_columns": end - start + 1,
            "handling": "linear_pixel_interpolation" if interpolated else "left_missing",
        })
    observed_count = sum(row["status"] == "observed" for row in rows)
    interpolated_count = sum(row["status"] == "interpolated" for row in rows)
    coverage = observed_count / len(rows)
    warnings = []
    if observed_count < 2:
        warnings.append(f"series {series_id}: fewer than two observed columns")
    if coverage < min_observed_fraction:
        warnings.append(f"series {series_id}: observed coverage {coverage:.6g} is below "
                        f"min_observed_fraction {min_observed_fraction:.6g}")
    if outside_y_domain:
        warnings.append(f"series {series_id}: {outside_y_domain} selected centers outside y calibration domain")
    if tracking_resets:
        warnings.append(f"series {series_id}: component tracking reset {tracking_resets} times")
    if eligible_x0 > x0 or eligible_x1 < x1 - 1:
        warnings.append(f"series {series_id}: ROI columns outside x calibration domain were not extracted")
    return {
        "id": series_id,
        "axis": axis_name,
        "rgb": rgb,
        "color_tolerance": color_tolerance,
        "pixel_tolerance": {"x": x_tolerance, "y": y_tolerance},
        "roi": roi,
        "extraction": copy.deepcopy(extraction),
        "summary": {
            "eligible_columns": len(rows),
            "observed_columns": observed_count,
            "interpolated_columns": interpolated_count,
            "missing_columns": len(rows) - observed_count - interpolated_count,
            "observed_fraction": coverage,
            "tracking_resets": tracking_resets,
            "outside_y_calibration": outside_y_domain,
        },
        "gaps": gaps,
        "warnings": warnings,
        "points": rows,
    }


def flatten_points(series_results):
    return [point for series in series_results for point in series["points"]]


def write_csv(path, points):
    fields = [
        "series_id", "axis", "x_pixel", "y_pixel", "status", "matched_pixels",
        "x_value", "x_unit", "x_uncertainty", "x_lower", "x_upper",
        "y_value", "y_unit", "y_uncertainty", "y_lower", "y_upper",
        "y_pixel_tolerance", "local_y_tick_spacing_px", "gap_columns",
        "component_y_min", "component_y_max", "mean_rgb_distance", "roi",
        "source_image", "source_locator",
    ]
    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=fields, extrasaction="ignore")
        writer.writeheader()
        for point in points:
            row = dict(point)
            row["roi"] = json.dumps(row["roi"], separators=(",", ":"))
            writer.writerow(row)


def render_overlay(path, image, calibrations, series_results):
    overlay = image.convert("RGB").copy()
    draw = ImageDraw.Draw(overlay)
    for series in series_results:
        x0, y0, x1, y1 = series["roi"]
        draw.rectangle((x0, y0, x1 - 1, y1 - 1), outline=(255, 165, 0), width=1)
        for point in series["points"]:
            if point["y_pixel"] is None:
                continue
            x = point["x_pixel"]
            y = int(round(point["y_pixel"]))
            if point["status"] == "interpolated":
                draw.line((x - 2, y - 2, x + 2, y + 2), fill=(255, 0, 255), width=1)
                draw.line((x - 2, y + 2, x + 2, y - 2), fill=(255, 0, 255), width=1)
            else:
                draw.point((x, y), fill=(0, 0, 0))
    for name, calibration in calibrations.items():
        color = (0, 180, 180) if name == "x" else ((180, 0, 180) if name == "y" else (0, 120, 0))
        for anchor in calibration["anchors"]:
            pixel = int(round(anchor["raw"]["pixel"]))
            if name == "x":
                draw.line((pixel, 0, pixel, min(8, overlay.height - 1)), fill=color, width=1)
                draw.line((pixel, max(0, overlay.height - 9), pixel, overlay.height - 1), fill=color, width=1)
            else:
                draw.line((0, pixel, min(8, overlay.width - 1), pixel), fill=color, width=1)
                draw.line((max(0, overlay.width - 9), pixel, overlay.width - 1, pixel), fill=color, width=1)
    overlay.save(path, format="PNG")


def write_qa(path, result):
    lines = [
        "# Digitization QA",
        "",
        f"Status: **{result['status']}**",
        "",
        "Uncertainties are local tick-spacing/pixel-tolerance reading estimates, not statistical confidence intervals.",
        "Interpolated rows, when enabled, are explicitly marked and are not direct pixel observations.",
        "",
        "| Series | Axis | Observed | Interpolated | Missing | Coverage |",
        "|---|---|---:|---:|---:|---:|",
    ]
    for series in result["series"]:
        summary = series["summary"]
        lines.append(f"| {series['id']} | {series['axis']} | {summary['observed_columns']} | "
                     f"{summary['interpolated_columns']} | {summary['missing_columns']} | "
                     f"{summary['observed_fraction']:.4f} |")
    lines.extend(["", "## Calibration", ""])
    for name, calibration in result["calibration"].items():
        lines.append(f"- `{name}`: {calibration['scale']}; max residual "
                     f"{calibration['max_abs_residual_px']:.6g} px; "
                     f"{len(calibration['anchors'])} raw anchors preserved.")
    lines.extend(["", "## Warnings", ""])
    if result["warnings"]:
        lines.extend(f"- {warning}" for warning in result["warnings"])
    else:
        lines.append("- None.")
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")


def run(plan_path, output_dir):
    plan_path = plan_path.resolve()
    output_dir = output_dir.resolve()
    require(plan_path.is_file(), f"plan not found: {plan_path}")
    try:
        plan = json.loads(plan_path.read_text(encoding="utf-8"))
    except (json.JSONDecodeError, UnicodeError) as exc:
        raise DigitizerError(f"cannot parse plan JSON: {exc}") from exc
    require(isinstance(plan, dict), "plan root must be an object")
    require(plan.get("schema_version") == "axis-digitizer-plan-v1",
            "plan schema_version must be axis-digitizer-plan-v1")
    image_value = plan.get("image")
    require(isinstance(image_value, str) and image_value, "plan image must be a nonempty path string")
    image_path = Path(image_value)
    if not image_path.is_absolute():
        image_path = plan_path.parent / image_path
    image_path = image_path.resolve()
    require(image_path.is_file(), f"image not found: {image_path}")
    axes = plan.get("axes")
    require(isinstance(axes, dict) and "x" in axes and "y" in axes,
            "plan axes must contain x and y")
    require(set(axes).issubset({"x", "y", "y2"}), "only x, y, and y2 axes are supported")
    calibrations = {name: fit_axis(name, config) for name, config in axes.items()}
    series_plans = plan.get("series")
    require(isinstance(series_plans, list) and series_plans, "plan series must be a nonempty list")
    series_ids = [item.get("id") if isinstance(item, dict) else None for item in series_plans]
    require(len(set(series_ids)) == len(series_ids), "series ids must be unique")
    try:
        with Image.open(image_path) as opened:
            image = opened.convert("RGB")
            image.load()
    except Exception as exc:
        raise DigitizerError(f"cannot read image {image_path}: {exc}") from exc
    image_array = np.asarray(image)
    series_results = [extract_series(series, image_array, calibrations, image_path)
                      for series in series_plans]
    warnings = [warning for series in series_results for warning in series["warnings"]]
    status = "partial" if any(series["summary"]["observed_columns"] < 2 for series in series_results) else "success"
    result = {
        "schema_version": "axis-digitized-v1",
        "status": status,
        "source": {
            "image": str(image_path),
            "plan": str(plan_path),
            "image_sha256": sha256(image_path),
            "plan_sha256": sha256(plan_path),
        },
        "calibration": calibrations,
        "series": series_results,
        "warnings": warnings,
        "limitations": [
            "Values are raster readings limited by pixel resolution and the agent-authored calibration.",
            "Reading intervals are deterministic local tick-spacing/pixel-tolerance estimates, not statistical confidence intervals.",
            "One y center is returned per x column per series; vertical replicates and ambiguous overlapping traces need manual review.",
            "No universal OCR or automatic legend/axis detection is claimed.",
        ],
    }
    output_dir.mkdir(parents=True, exist_ok=True)
    write_csv(output_dir / "points.csv", flatten_points(series_results))
    (output_dir / "digitized.json").write_text(
        json.dumps(result, indent=2, sort_keys=True, allow_nan=False) + "\n", encoding="utf-8")
    audit = {
        "schema_version": "axis-digitizer-audit-v1",
        "status": status,
        "checks": [
            {"id": "plan_and_log_domains_valid", "passed": True},
            {"id": "calibration_residuals_within_limits", "passed": True},
            {"id": "raw_anchors_preserved", "passed": True},
            {"id": "all_series_have_two_observed_columns", "passed": status == "success"},
        ],
        "series_qa": [{"id": item["id"], **item["summary"], "gaps": item["gaps"]}
                      for item in series_results],
        "warnings": warnings,
        "limitations": result["limitations"],
    }
    (output_dir / "audit.json").write_text(
        json.dumps(audit, indent=2, sort_keys=True, allow_nan=False) + "\n", encoding="utf-8")
    write_qa(output_dir / "qa.md", result)
    render_overlay(output_dir / "overlay.png", image, calibrations, series_results)
    return result


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--plan", required=True, type=Path, help="Agent-authored axis-digitizer-plan-v1 JSON")
    parser.add_argument("--output-dir", required=True, type=Path, help="Directory for CSV, JSON, QA, and PNG outputs")
    args = parser.parse_args(argv)
    try:
        result = run(args.plan, args.output_dir)
    except (DigitizerError, OSError, ValueError) as exc:
        print(f"axis-digitizer: ERROR: {exc}", file=sys.stderr)
        return 2
    observed = sum(series["summary"]["observed_columns"] for series in result["series"])
    print(json.dumps({"status": result["status"], "observed_columns": observed,
                      "output_dir": str(args.output_dir.resolve())}, sort_keys=True))
    return 0


if __name__ == "__main__":
    sys.exit(main())
