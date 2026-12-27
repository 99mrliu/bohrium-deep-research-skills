#!/usr/bin/env python3
"""Deterministic helpers for axis calibration, table rechecks, and caption locators.

These helpers perform arithmetic and exact-text lookup only. They do not read
pixels, recognize labels, or infer scientific facts from filenames.
"""

import argparse
import csv
import hashlib
import json
import math
import re
import sys
from pathlib import Path

sys.dont_write_bytecode = True
from common import load_json


class ReadingError(ValueError):
    """A reading plan or exact source lookup is invalid."""


def _finite(value, label):
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value):
        raise ReadingError("%s must be a finite number" % label)
    return float(value)


def _text(value, label):
    if not isinstance(value, str) or not value.strip():
        raise ReadingError("%s must be a non-empty string" % label)
    return value


def _sha256(path):
    digest = hashlib.sha256()
    with Path(path).open("rb") as stream:
        for chunk in iter(lambda: stream.read(65536), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _fit_axis(axis):
    axis_type = axis.get("type", "linear")
    if axis_type not in {"linear", "log"}:
        raise ReadingError("axis type must be linear or log")
    direction = axis.get("axis")
    if direction not in {"x", "y"}:
        raise ReadingError("axis.axis must be x or y")
    _text(axis.get("axis_id"), "axis_id")
    _text(axis.get("figure_id"), "figure_id")
    _text(axis.get("panel_id"), "panel_id")
    unit = _text(axis.get("unit"), "axis.unit")
    source_id = _text(axis.get("source_id"), "axis.source_id")
    region = _text(axis.get("region"), "axis.region")
    sigma = _finite(axis.get("pixel_sigma", 0.0), "pixel_sigma")
    if sigma < 0:
        raise ReadingError("pixel_sigma must be nonnegative")
    ticks = axis.get("ticks")
    if not isinstance(ticks, list) or len(ticks) < 2:
        raise ReadingError("at least two distinct tick pixels are required")
    samples = []
    for index, tick in enumerate(ticks):
        if not isinstance(tick, dict):
            raise ReadingError("ticks[%d] must be an object" % index)
        pixel = _finite(tick.get("pixel"), "tick pixel")
        value = _finite(tick.get("value"), "tick value")
        if axis_type == "log" and value <= 0:
            raise ReadingError("log-axis ticks must be strictly positive")
        transformed = math.log10(value) if axis_type == "log" else value
        samples.append((pixel, value, transformed))
    if len({item[0] for item in samples}) != len(samples):
        raise ReadingError("tick pixels must be distinct")
    if len({item[1] for item in samples}) != len(samples):
        raise ReadingError("tick values must be distinct")
    pixels = [item[0] for item in samples]
    transformed = [item[2] for item in samples]
    mean_pixel = sum(pixels) / len(pixels)
    mean_value = sum(transformed) / len(transformed)
    variance = sum((pixel - mean_pixel) ** 2 for pixel in pixels)
    if variance == 0:
        raise ReadingError("tick pixels do not span a calibratable range")
    slope = sum((pixel - mean_pixel) * (value - mean_value) for pixel, _, value in samples) / variance
    intercept = mean_value - slope * mean_pixel
    if slope == 0 or not math.isfinite(slope) or not math.isfinite(intercept):
        raise ReadingError("axis calibration is degenerate")
    residuals = [value - (intercept + slope * pixel) for pixel, _, value in samples]
    return {
        "axis_id": axis["axis_id"],
        "figure_id": axis["figure_id"],
        "panel_id": axis["panel_id"],
        "axis": direction,
        "axis_type": axis_type,
        "unit": unit,
        "source_id": source_id,
        "region": region,
        "reading": "estimate",
        "method": "least-squares fit to Agent-transcribed tick pixels in log10 space" if axis_type == "log" else "least-squares fit to Agent-transcribed tick pixels",
        "input_ticks": [{"pixel": item[0], "value": item[1]} for item in samples],
        "pixel_sigma": sigma,
        "slope": slope,
        "intercept": intercept,
        "transformed_space": "log10(value)" if axis_type == "log" else "value",
        "max_tick_residual_transformed": max(abs(item) for item in residuals),
    }


def _map_value(calibration, pixel):
    transformed = calibration["intercept"] + calibration["slope"] * pixel
    if calibration["axis_type"] == "log":
        if transformed < -745:
            raise ReadingError("mapped log value underflows")
        return 10.0 ** transformed
    return transformed


def calibrate_axis(axis):
    """Map pixel positions through explicitly supplied ticks; never assert direct data."""
    if not isinstance(axis, dict):
        raise ReadingError("axis plan must be an object")
    calibration = _fit_axis(axis)
    if axis.get("reading", "estimate") != "estimate":
        raise ReadingError("pixel-derived readings must remain estimate, not direct")
    points = []
    measurements = axis.get("measurements", [])
    if not isinstance(measurements, list):
        raise ReadingError("measurements must be an array")
    for index, measurement in enumerate(measurements):
        if not isinstance(measurement, dict):
            raise ReadingError("measurements[%d] must be an object" % index)
        for key in ("figure_id", "panel_id"):
            if key in measurement and measurement[key] != calibration[key]:
                raise ReadingError("measurement %s does not match axis binding" % key)
        pixel = measurement.get("pixel")
        if not isinstance(pixel, dict):
            raise ReadingError("measurement pixel must contain x and y coordinates")
        x = _finite(pixel.get("x"), "measurement pixel.x")
        y = _finite(pixel.get("y"), "measurement pixel.y")
        position = x if calibration["axis"] == "x" else y
        value = _map_value(calibration, position)
        sigma = calibration["pixel_sigma"]
        bounds = [_map_value(calibration, position - sigma), _map_value(calibration, position + sigma)]
        residual = calibration["max_tick_residual_transformed"]
        if calibration["axis_type"] == "log":
            uncertainty = max(abs(item - value) for item in bounds) + residual * value
        else:
            uncertainty = max(abs(item - value) for item in bounds) + residual
        point = {
            "point_id": measurement.get("point_id", "point-%04d" % (index + 1)),
            "figure_id": calibration["figure_id"],
            "panel_id": calibration["panel_id"],
            "axis_id": calibration["axis_id"],
            "source_id": calibration["source_id"],
            "region": measurement.get("region", calibration["region"]),
            "reading": "estimate",
            "pixel": {"x": x, "y": y},
            "x": x,
            "y": y,
            "unit": calibration["unit"],
            "calibrated_axis": calibration["axis"],
            "calibrated_value": value,
            "calibrated_value_plus_minus": uncertainty,
            "uncertainty_basis": "tick-pixel sigma propagated through the fit plus maximum tick residual; excludes source-image and label-reading uncertainty",
        }
        if calibration["axis"] == "x":
            point["x"] = value
            point["x_plus_minus"] = uncertainty
        else:
            point["y"] = value
            point["y_plus_minus"] = uncertainty
        if "series_id" in measurement:
            point["series_id"] = _text(measurement.get("series_id"), "measurement series_id")
            point["legend_label"] = _text(measurement.get("legend_label"), "measurement legend_label")
        if "statistic" in measurement:
            point["statistic"] = _text(measurement.get("statistic"), "measurement statistic")
        points.append(point)
    return {"reading": "estimate", "axis_type": calibration["axis_type"], "calibration": calibration, "points": points}


def _unit_from_header(header, explicit):
    if explicit is not None:
        return _text(explicit, "unit")
    if re.fullmatch(r"n", header.strip(), re.IGNORECASE):
        return "1"
    matches = re.findall(r"\(([^()]+)\)", header)
    return matches[-1].strip() if matches else ""


def _statistic_from_header(header, explicit):
    if explicit is not None:
        return _text(explicit, "statistic")
    match = re.search(r"\b(mean|median|SD|SE|CI|n)\b", header, re.IGNORECASE)
    if not match:
        return ""
    word = match.group(1).lower()
    return {"mean": "mean", "median": "median", "sd": "SD", "se": "SE", "ci": "CI", "n": "n"}[word]


def lookup_table(path, rows=None, columns=None, row_column=None, unit=None, statistic=None, source_id=None):
    """Return exact CSV/TSV cells with header/row/line locators and a source hash."""
    path = Path(path)
    if path.suffix.lower() not in {".csv", ".tsv", ".tab"}:
        raise ReadingError("table lookup currently supports CSV/TSV/TAB text only")
    delimiter = "\t" if path.suffix.lower() in {".tsv", ".tab"} else ","
    try:
        stream = path.open("r", encoding="utf-8-sig", newline="")
    except OSError as exc:
        raise ReadingError("cannot read table: %s" % exc) from exc
    with stream:
        reader = csv.reader(stream, delimiter=delimiter)
        try:
            headers = next(reader)
        except StopIteration as exc:
            raise ReadingError("table is empty") from exc
        if not headers or any(not header.strip() for header in headers) or len(set(headers)) != len(headers):
            raise ReadingError("table headers must be nonempty and unique")
        records = []
        for row in reader:
            if not row or all(not cell for cell in row):
                continue
            if len(row) != len(headers):
                raise ReadingError("row ending at line %d has %d cells; expected %d" % (reader.line_num, len(row), len(headers)))
            records.append((reader.line_num, dict(zip(headers, row))))
    key = row_column or headers[0]
    if key not in headers:
        raise ReadingError("row key column is absent: %s" % key)
    requested_rows = rows if rows is not None else [record[key] for _, record in records]
    requested_columns = columns if columns is not None else headers
    if not isinstance(requested_rows, list) or not isinstance(requested_columns, list):
        raise ReadingError("rows and columns must be arrays")
    for row in requested_rows:
        if not isinstance(row, str):
            raise ReadingError("requested rows must be exact strings")
    for column in requested_columns:
        if column not in headers:
            raise ReadingError("requested column is absent: %s" % column)
    index = {}
    for line_number, record in records:
        if record[key] in index:
            raise ReadingError("row key is not unique: %s" % record[key])
        index[record[key]] = (line_number, record)
    cells = []
    for row in requested_rows:
        if row not in index:
            raise ReadingError("requested row is absent: %s" % row)
        line_number, record = index[row]
        for column in requested_columns:
            raw = record[column]
            numeric = None
            if re.fullmatch(r"[+-]?(?:\d+(?:\.\d*)?|\.\d+)(?:[eE][+-]?\d+)?", raw.strip()):
                numeric = _finite(float(raw.strip()), "table numeric cell")
            cells.append({
                "row": row,
                "column": column,
                "row_key_column": key,
                "line_number": line_number,
                "raw": raw,
                "numeric_value": numeric,
                "unit": _unit_from_header(column, unit),
                "statistic": _statistic_from_header(column, statistic),
                "source_id": source_id,
            })
    return {
        "path": str(path),
        "sha256": _sha256(path),
        "source_id": source_id,
        "headers": headers,
        "row_key_column": key,
        "cells": cells,
        "lookup": "exact case-sensitive row/column/header lookup; no fuzzy matching or cell imputation",
    }


def locate_caption(path, quote, figure_id=None, panel_id=None, series_label=None):
    """Locate a verbatim quote and inventory figure/panel mentions with line numbers."""
    path = Path(path)
    try:
        text = path.read_text(encoding="utf-8")
    except (OSError, UnicodeError) as exc:
        raise ReadingError("cannot read UTF-8 caption: %s" % exc) from exc
    figure_mentions = []
    panel_mentions = []
    for line_number, line in enumerate(text.splitlines(), 1):
        for match in re.finditer(r"\bFigure\s+([0-9]+[A-Za-z]?)\b", line, re.IGNORECASE):
            normalized = "Figure " + match.group(1)
            if normalized not in [item["figure_id"] for item in figure_mentions]:
                figure_mentions.append({"figure_id": normalized, "line_number": line_number, "text": line.strip()})
        for match in re.finditer(r"\bPanel\s+([A-Z]{1,3}|[0-9]+[A-Z]?)\b", line):
            panel_mentions.append({"panel_id": match.group(1), "line_number": line_number, "text": line.strip()})
    result = {
        "path": str(path),
        "sha256": _sha256(path),
        "figure_mentions": figure_mentions,
        "panel_mentions": panel_mentions,
        "quote": quote,
        "found": False,
        "line_number": None,
        "figure_id": figure_id,
        "panel_id": panel_id,
        "series_label": series_label,
    }
    if quote is None:
        return result
    quote = _text(quote, "quote")
    if quote not in text:
        raise ReadingError("caption quote is not verbatim")
    result["found"] = True
    for line_number, line in enumerate(text.splitlines(), 1):
        if quote in line:
            result["line_number"] = line_number
            result["line_text"] = line.strip()
            break
    if figure_id is not None:
        _text(figure_id, "figure_id")
        if not any(re.search(r"\bFigure\s+%s\b" % re.escape(figure_id.removeprefix("Figure ").strip()), line, re.IGNORECASE) for line in text.splitlines()):
            raise ReadingError("caption does not mention requested figure")
    if panel_id is not None:
        _text(panel_id, "panel_id")
        if not any(re.search(r"\bPanel\s+%s\b" % re.escape(panel_id), line, re.IGNORECASE) for line in text.splitlines()):
            raise ReadingError("caption does not mention requested panel")
    if series_label is not None:
        _text(series_label, "series_label")
        if series_label not in result.get("line_text", ""):
            raise ReadingError("caption quote line does not contain requested series label")
    return result


def reconcile_values(direct_value, estimated_value, estimated_plus_minus, unit, statistic, figure_unit=None, figure_statistic=None):
    """Compare like-semantics values without overwriting either source or declaring conflict."""
    direct = _finite(direct_value, "direct_value")
    estimated = _finite(estimated_value, "estimated_value")
    sigma = _finite(estimated_plus_minus, "estimated_plus_minus")
    if sigma < 0:
        raise ReadingError("estimated_plus_minus must be nonnegative")
    unit = _text(unit, "unit")
    statistic = _text(statistic, "statistic")
    if figure_unit is not None and figure_unit != unit:
        raise ReadingError("figure and table units differ; convert explicitly before comparison")
    if figure_statistic is not None and figure_statistic != statistic:
        raise ReadingError("figure and table statistics differ; do not compare as like values")
    difference = estimated - direct
    within = abs(difference) <= sigma + 1e-12
    return {
        "direct_value": direct,
        "estimated_value": estimated,
        "estimated_plus_minus": sigma,
        "unit": unit,
        "statistic": statistic,
        "difference_estimate_minus_direct": difference,
        "within_combined_uncertainty": within,
        "disposition": "consistent_with_reading_uncertainty" if within else "review_discrepancy_preserve_both",
        "note": "This arithmetic check is not a significance test and does not automatically create or resolve a scientific conflict. The direct table value remains authoritative for a table-backed field.",
    }


def parse_args():
    parser = argparse.ArgumentParser(description=__doc__)
    subparsers = parser.add_subparsers(dest="command", required=True)
    axis_parser = subparsers.add_parser("axis", help="Calibrate one axis from a JSON plan")
    axis_parser.add_argument("plan", help="JSON axis plan")
    axis_parser.add_argument("--csv", help="Optional point CSV destination")
    table_parser = subparsers.add_parser("table", help="Exact CSV/TSV cell lookup")
    table_parser.add_argument("path")
    table_parser.add_argument("--row", action="append", dest="rows")
    table_parser.add_argument("--column", action="append", dest="columns")
    table_parser.add_argument("--row-key")
    table_parser.add_argument("--unit")
    table_parser.add_argument("--statistic")
    table_parser.add_argument("--source-id")
    caption_parser = subparsers.add_parser("caption", help="Verify a caption quote or inventory mentions")
    caption_parser.add_argument("path")
    caption_parser.add_argument("--quote")
    caption_parser.add_argument("--figure")
    caption_parser.add_argument("--panel")
    caption_parser.add_argument("--series")
    reconcile_parser = subparsers.add_parser("reconcile", help="Compare direct table and estimated figure values")
    reconcile_parser.add_argument("--direct-value", type=float, required=True)
    reconcile_parser.add_argument("--estimated-value", type=float, required=True)
    reconcile_parser.add_argument("--estimated-plus-minus", type=float, required=True)
    reconcile_parser.add_argument("--unit", required=True)
    reconcile_parser.add_argument("--statistic", required=True)
    reconcile_parser.add_argument("--figure-unit")
    reconcile_parser.add_argument("--figure-statistic")
    return parser.parse_args()


def main():
    args = parse_args()
    try:
        if args.command == "axis":
            result = calibrate_axis(load_json(args.plan))
        elif args.command == "table":
            result = lookup_table(args.path, args.rows, args.columns, args.row_key, args.unit, args.statistic, args.source_id)
        elif args.command == "caption":
            result = locate_caption(args.path, args.quote, args.figure, args.panel, args.series)
        else:
            result = reconcile_values(args.direct_value, args.estimated_value, args.estimated_plus_minus, args.unit, args.statistic, args.figure_unit, args.figure_statistic)
    except (ReadingError, OSError, ValueError) as exc:
        print("READING_ERROR %s" % exc, file=sys.stderr)
        return 2
    print(json.dumps(result, ensure_ascii=False, indent=2, sort_keys=True, allow_nan=False))
    if args.command == "axis" and args.csv:
        destination = Path(args.csv)
        destination.parent.mkdir(parents=True, exist_ok=True)
        fields = ["point_id", "figure_id", "panel_id", "axis_id", "series_id", "legend_label", "reading", "x", "y", "x_plus_minus", "y_plus_minus", "unit", "calibrated_value", "calibrated_value_plus_minus", "source_id", "region"]
        with destination.open("w", encoding="utf-8", newline="") as stream:
            writer = csv.DictWriter(stream, fieldnames=fields, extrasaction="ignore", lineterminator="\n")
            writer.writeheader()
            writer.writerows(result["points"])
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
