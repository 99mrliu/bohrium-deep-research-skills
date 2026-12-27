#!/usr/bin/env python3
"""Deterministic calibration, color separation, CSV/SVG export and contract handling."""
from __future__ import annotations

import argparse
import csv
import hashlib
import json
import math
import os
import sys
from collections import defaultdict
from pathlib import Path
from typing import Any

import numpy as np
from PIL import Image, ImageColor


def load_json(path: Path) -> Any:
    return json.loads(path.read_text(encoding="utf-8-sig"))


def dump_json(path: Path, value: Any) -> None:
    path.write_text(json.dumps(value, ensure_ascii=False, indent=2, allow_nan=False) + "\n", encoding="utf-8")


def first(mapping: dict[str, Any], keys: tuple[str, ...], default: Any = None) -> Any:
    for key in keys:
        if key in mapping and mapping[key] is not None:
            return mapping[key]
    return default


def number(value: Any) -> float | None:
    if value is None or isinstance(value, bool):
        return None
    try:
        text = str(value).strip().replace(",", "")
        percent = text.endswith("%")
        if percent:
            text = text[:-1].strip()
        result = float(text)
        if not math.isfinite(result):
            return None
        return result / 100.0 if percent else result
    except (TypeError, ValueError):
        return None


def read_context(meta_path: Path) -> tuple[dict[str, Any], dict[str, Any], Path | None]:
    meta = load_json(meta_path)
    if not isinstance(meta, dict):
        raise ValueError("meta.json must contain a JSON object")
    case: dict[str, Any] = {}
    contract: Any = None
    contract_path: Path | None = None
    for name in ("case.json", "output_contract.json"):
        candidate = meta_path.with_name(name)
        if not candidate.is_file():
            continue
        document = load_json(candidate)
        if not isinstance(document, dict):
            continue
        if name == "case.json":
            case = document
            contract = document.get("output_contract", contract)
        else:
            contract = document.get("output_contract", document)
        contract_path = candidate
        if contract is not None:
            break
    if isinstance(contract, str):
        referenced = (meta_path.parent / contract).resolve()
        contract = load_json(referenced)
        contract_path = referenced
    if contract is None:
        contract = meta.get("output_contract", meta.get("result_contract"))
    if isinstance(case.get("case_id"), str) and not case["case_id"]:
        raise ValueError("case_id must not be empty")
    merged = {**meta, **case}
    if contract is not None:
        merged["output_contract"] = contract
    return merged, case, contract_path


def parse_axis(meta: dict[str, Any], letter: str) -> dict[str, Any]:
    candidates: list[Any] = [meta.get(f"{letter}_axis"), meta.get(letter)]
    for key in ("axes", "axis", "coordinates"):
        nested = meta.get(key)
        if isinstance(nested, dict):
            candidates.extend((nested.get(letter), nested.get(f"{letter}_axis")))
    spec = next((dict(item) for item in candidates if isinstance(item, dict)), {})
    scale_text = str(first(spec, ("scale", "type", "kind", "axis_type"), "linear")).lower()
    scale = "log" if "log" in scale_text else "linear"
    raw_ticks = first(spec, ("ticks", "tick_values", "values", "labels"), [])
    if isinstance(raw_ticks, dict):
        raw_ticks = first(raw_ticks, ("values", "ticks", "labels"), [])
    if not isinstance(raw_ticks, list):
        raw_ticks = []
    values: list[float] = []
    for index, item in enumerate(raw_ticks):
        value = number(first(item, ("value", "position", "tick", "data")) if isinstance(item, dict) else item)
        if value is None and not isinstance(item, dict):
            value = float(index)
        if value is not None:
            values.append(value)
    values = sorted(set(values))
    limits = first(spec, ("limits", "range", "lim", "domain"))
    lower = number(first(spec, ("min", "minimum", "lower")))
    upper = number(first(spec, ("max", "maximum", "upper")))
    if isinstance(limits, dict):
        lower = number(first(limits, ("min", "lower", "start"), lower))
        upper = number(first(limits, ("max", "upper", "end"), upper))
    elif isinstance(limits, (list, tuple)) and len(limits) == 2:
        lower, upper = number(limits[0]), number(limits[1])
    if lower is None and values:
        lower = values[0]
    if upper is None and values:
        upper = values[-1]
    if len(values) < 2 and lower is not None and upper is not None:
        values = [lower, upper]
    if lower is None or upper is None or lower == upper:
        raise ValueError(f"{letter} axis requires two distinct ticks or limits")
    if scale == "log" and (lower <= 0 or upper <= 0 or any(value <= 0 for value in values)):
        raise ValueError(f"{letter} log axis requires positive ticks and limits")
    return {
        "label": str(first(spec, ("label", "title", "name"), "")),
        "scale": scale,
        "min": float(lower),
        "max": float(upper),
        "values": values,
        "pixel_ticks": first(spec, ("pixel_ticks", "tick_pixels"), None),
    }


def parse_series(meta: dict[str, Any]) -> list[dict[str, Any]]:
    raw = first(meta, ("series", "curves", "data_series", "lines"), [])
    if isinstance(raw, dict):
        raw = [dict(value, name=name) if isinstance(value, dict) else {"name": name, "color": value}
               for name, value in raw.items()]
    if not isinstance(raw, list) or not raw:
        raise ValueError("meta.json must declare at least one series")
    aliases = {"tab:blue": "#1f77b4", "tab:orange": "#ff7f0e", "tab:green": "#2ca02c",
               "tab:red": "#d62728", "tab:purple": "#9467bd", "tab:brown": "#8c564b",
               "tab:pink": "#e377c2", "tab:gray": "#7f7f7f", "tab:grey": "#7f7f7f",
               "tab:olive": "#bcbd22", "tab:cyan": "#17becf"}
    result = []
    names: set[str] = set()
    for index, item in enumerate(raw, 1):
        if not isinstance(item, dict):
            raise ValueError(f"series {index} must be an object")
        name = str(first(item, ("name", "label", "id"), f"series_{index}"))
        if name in names:
            raise ValueError(f"duplicate series name: {name}")
        names.add(name)
        color = first(item, ("color", "colour", "line_color", "fill_color", "stroke"))
        if color is None:
            raise ValueError(f"series {name!r} lacks color")
        if isinstance(color, (list, tuple)) and len(color) >= 3:
            channels = [number(value) for value in color[:3]]
            if all(value is not None for value in channels):
                scale = 255.0 if max(channels) > 1.0 else 1.0
                rgb = [int(round(value * scale)) for value in channels]
            else:
                raise ValueError(f"invalid color for {name}")
        else:
            text = aliases.get(str(color).strip().lower(), str(color).strip())
            rgb = list(ImageColor.getrgb(text)[:3])
        kind = str(first(item, ("type", "kind", "chart_type", "plot_type"), meta.get("chart_type", "line"))).lower()
        result.append({"name": name, "color": "#%02x%02x%02x" % tuple(rgb), "rgb": np.array(rgb, dtype=float),
                       "kind": "bar" if "bar" in kind else "line",
                       "baseline": number(first(item, ("baseline", "base"), 0.0)) or 0.0,
                       "linestyle": str(first(item, ("linestyle", "line_style", "style"), "-")),
                       "marker": item.get("marker")})
    return result


def longest_run(row: np.ndarray) -> int:
    padded = np.r_[False, row, False].astype(np.int8)
    changes = np.diff(padded)
    starts = np.flatnonzero(changes == 1)
    ends = np.flatnonzero(changes == -1)
    return int(np.max(ends - starts)) if starts.size else 0


def detect_frame(rgb: np.ndarray) -> tuple[list[float], float, list[str]]:
    height, width = rgb.shape[:2]
    gray = rgb.mean(axis=2)
    neutral = (rgb.max(axis=2) - rgb.min(axis=2) < 50) & (gray < 220)
    row_candidates = [(index, longest_run(row)) for index, row in enumerate(neutral)]
    col_candidates = [(index, longest_run(column)) for index, column in enumerate(neutral.T)]
    rows = [(index, run) for index, run in row_candidates if run >= max(20, int(width * 0.35))]
    cols = [(index, run) for index, run in col_candidates if run >= max(20, int(height * 0.35))]
    row_pairs = [(a, b) for a in rows for b in rows if b[0] - a[0] >= height * 0.30]
    col_pairs = [(a, b) for a in cols for b in cols if b[0] - a[0] >= width * 0.30]
    if row_pairs and col_pairs:
        top, bottom = max(row_pairs, key=lambda pair: pair[0][1] + pair[1][1])
        left, right = max(col_pairs, key=lambda pair: pair[0][1] + pair[1][1])
        frame = [float(left[0]), float(top[0]), float(right[0]), float(bottom[0])]
        if frame[2] - frame[0] >= 20 and frame[3] - frame[1] >= 20:
            return frame, 0.95, ["detected long neutral spines"]
    raise ValueError("plot frame not reliably detected; provide reviewed calibration.plot_box")


def normalize_box(value: Any, width: int, height: int) -> list[float]:
    if isinstance(value, dict):
        value = first(value, ("pixels", "bbox", "box", "values"))
    if not isinstance(value, (list, tuple)) or len(value) != 4:
        raise ValueError("plot_box must be [left, top, right, bottom]")
    box = [number(item) for item in value]
    if any(item is None for item in box):
        raise ValueError("plot_box values must be numeric")
    left, top, right, bottom = [float(item) for item in box]
    if 0 <= left < right <= 1 and 0 <= top < bottom <= 1:
        left, right, top, bottom = left * width, right * width, top * height, bottom * height
    if not (0 <= left < right < width and 0 <= top < bottom < height):
        raise ValueError("plot_box is outside the image or inverted")
    return [left, top, right, bottom]


def calibration_candidates(meta_path: Path, output: Path, meta: dict[str, Any]) -> list[Path]:
    candidates: list[Path] = []
    environment = os.environ.get("DIGITIZE_CALIBRATION")
    if environment:
        candidates.append(Path(environment))
    configured = first(meta, ("calibration_file", "reviewed_calibration"))
    if isinstance(configured, str):
        candidates.append(meta_path.parent / configured)
    candidates.extend((output / "calibration.reviewed.json", meta_path.with_name("calibration.reviewed.json"),
                       meta_path.with_name("calibration.json")))
    unique: list[Path] = []
    for path in candidates:
        resolved = path.resolve()
        if resolved.is_file() and resolved not in unique:
            unique.append(resolved)
    return unique


def resolve_calibration(rgb: np.ndarray, image_path: Path, meta: dict[str, Any], meta_path: Path,
                        output: Path) -> tuple[list[float], dict[str, list[list[float]]], list[list[float]], float, list[str], dict[str, Any]]:
    width, height = rgb.shape[1], rgb.shape[0]
    digest = hashlib.sha256(image_path.read_bytes()).hexdigest()
    for path in calibration_candidates(meta_path, output, meta):
        reviewed = load_json(path)
        if not isinstance(reviewed, dict):
            raise ValueError(f"calibration {path} must be an object")
        if reviewed.get("image_sha256") and reviewed["image_sha256"] != digest:
            raise ValueError(f"calibration image SHA256 mismatch: {path.name}")
        box = normalize_box(first(reviewed, ("plot_box", "plot_bbox", "axes_box"), meta.get("plot_box")), width, height)
        ticks = {
            "x": reviewed.get("x_ticks", meta.get("x_ticks", [])),
            "y": reviewed.get("y_ticks", meta.get("y_ticks", [])),
        }
        legends = reviewed.get("legend_boxes", meta.get("legend_boxes", []))
        provenance = {"source": "reviewed", "path": path.name, "image_sha256": digest}
        return box, ticks, legends, 1.0, ["reviewed pixel calibration"], provenance
    if any(key in meta for key in ("plot_box", "plot_bbox", "axes_box")):
        box = normalize_box(first(meta, ("plot_box", "plot_bbox", "axes_box")), width, height)
        ticks = {"x": meta.get("x_ticks", []), "y": meta.get("y_ticks", [])}
        return box, ticks, meta.get("legend_boxes", []), 0.9, ["explicit metadata plot_box"], {"source": "metadata", "image_sha256": digest}
    box, confidence, notes = detect_frame(rgb)
    return box, {"x": [], "y": []}, [], confidence, notes, {"source": "auto-frame", "image_sha256": digest}


def axis_map(axis: dict[str, Any], ticks_raw: Any, endpoints: tuple[float, float], letter: str,
             rgb: np.ndarray, box: list[float]) -> dict[str, Any]:
    values = np.array(axis["values"], dtype=float)
    supplied_pixels = axis.get("pixel_ticks")
    if isinstance(supplied_pixels, list) and len(supplied_pixels) == len(values):
        pixels = np.array([number(item) for item in supplied_pixels], dtype=float)
        source = "meta-pixel-ticks"
    else:
        pixels = None
        source = "axis-endpoints"
    if pixels is None and isinstance(ticks_raw, list) and len(ticks_raw) >= 2:
        pairs = []
        for item in ticks_raw:
            if isinstance(item, dict):
                value = number(first(item, ("value", "data")))
                pixel = number(first(item, ("pixel", "px", "position")))
            elif isinstance(item, (list, tuple)) and len(item) == 2:
                value, pixel = number(item[0]), number(item[1])
            else:
                continue
            if value is not None and pixel is not None:
                pairs.append((value, pixel))
        if len(pairs) >= 2 and len({item[0] for item in pairs}) >= 2:
            pairs.sort(key=lambda item: item[0])
            values = np.array([item[0] for item in pairs], dtype=float)
            pixels = np.array([item[1] for item in pairs], dtype=float)
            source = "reviewed-ticks"
    if pixels is None:
        transformed = np.log10(values) if axis["scale"] == "log" else values
        low = math.log10(axis["min"]) if axis["scale"] == "log" else axis["min"]
        high = math.log10(axis["max"]) if axis["scale"] == "log" else axis["max"]
        fractions = (transformed - low) / (high - low)
        pixels = endpoints[0] + fractions * (endpoints[1] - endpoints[0])
        values_for_fit = values
    else:
        values_for_fit = values
    if not np.all(np.isfinite(pixels)) or len(np.unique(pixels)) < 2:
        raise ValueError(f"{letter} axis calibration needs two distinct pixel positions")
    transformed = np.log10(values_for_fit) if axis["scale"] == "log" else values_for_fit
    slope, intercept = np.polyfit(pixels, transformed, 1)
    if not math.isfinite(float(slope)) or abs(float(slope)) < 1e-15:
        raise ValueError(f"{letter} axis calibration is degenerate")
    if (letter == "x" and slope <= 0) or (letter == "y" and slope >= 0):
        raise ValueError(f"{letter} axis calibration has the wrong pixel direction")
    if min(values_for_fit) < axis["min"] - 1e-9 or max(values_for_fit) > axis["max"] + 1e-9:
        raise ValueError(f"{letter} calibration ticks lie outside metadata limits")
    residuals = transformed - (slope * pixels + intercept)
    return {"scale": axis["scale"], "slope": float(slope), "intercept": float(intercept),
            "source": source, "tick_pixels": [float(item) for item in pixels],
            "tick_values": [float(item) for item in values_for_fit],
            "rms_pixels": float(np.sqrt(np.mean((residuals / slope) ** 2)))}


def map_value(mapping: dict[str, Any], pixel: float) -> float:
    transformed = mapping["slope"] * pixel + mapping["intercept"]
    return float(10 ** transformed) if mapping["scale"] == "log" else float(transformed)


def map_pixel(mapping: dict[str, Any], value: float) -> float:
    transformed = math.log10(value) if mapping["scale"] == "log" else value
    return float((transformed - mapping["intercept"]) / mapping["slope"])


def color_mask(rgb: np.ndarray, specs: list[dict[str, Any]], box: list[float], legends: list[list[float]],
               offset: tuple[int, int]) -> dict[str, np.ndarray]:
    left, top, right, bottom = [int(math.ceil(value)) for value in box]
    interior = rgb[top:bottom, left:right]
    masks: dict[str, np.ndarray] = {}
    color_counts: dict[tuple[int, int, int], int] = {}
    for other in specs:
        key = tuple(int(value) for value in other["rgb"])
        color_counts[key] = color_counts.get(key, 0) + 1
    for spec in specs:
        own_distance = np.stack([np.linalg.norm(interior.astype(float) - other["rgb"], axis=2) for other in specs], axis=0)
        nearest = np.argmin(own_distance, axis=0)
        target_index = min(index for index, other in enumerate(specs) if other["name"] == spec["name"])
        mask = (nearest == target_index) & (own_distance[target_index] < 105.0)
        first_of_color = next(index for index, other in enumerate(specs)
                              if np.array_equal(other["rgb"], spec["rgb"]))
        if color_counts[tuple(int(value) for value in spec["rgb"])] > 1 and target_index != first_of_color:
            mask[:] = False
        mask &= interior.min(axis=2) < 245
        # Keep thin one-pixel scientific traces; per-column median below rejects isolated specks.
        for legend in legends:
            lx0, ly0, lx1, ly1 = [int(round(value)) for value in legend]
            ax0, ay0 = max(lx0, int(math.ceil(box[0]))) - int(math.ceil(left)), max(ly0, int(math.ceil(box[1]))) - int(math.ceil(top))
            ax1, ay1 = min(lx1, int(math.floor(box[2]))) - int(math.ceil(left)), min(ly1, int(math.floor(box[3]))) - int(math.ceil(top))
            if ax1 > ax0 and ay1 > ay0:
                mask[max(0, ay0):max(0, ay1), max(0, ax0):max(0, ax1)] = False
        full = np.zeros(rgb.shape[:2], dtype=bool)
        fy0, fy1 = max(0, int(math.ceil(top))), min(rgb.shape[0], int(math.floor(bottom)))
        fx0, fx1 = max(0, int(math.ceil(left))), min(rgb.shape[1], int(math.floor(box[2])))
        full[fy0:fy1, fx0:fx1] = mask[:fy1 - fy0, :fx1 - fx0]
        masks[spec["name"]] = full
    return masks


def recover_lines(mask: np.ndarray, box: list[float]) -> list[list[tuple[float, float]]]:
    left, top, right, bottom = box
    x0, x1 = int(math.ceil(left)), int(math.floor(right))
    y0, y1 = int(math.ceil(top)), int(math.floor(bottom))
    region = mask[y0:y1, x0:x1]
    columns: list[tuple[int, float]] = []
    for local_x in range(region.shape[1]):
        ys = np.flatnonzero(region[:, local_x])
        if ys.size:
            columns.append((x0 + local_x, y0 + float(np.median(ys))))
    if not columns:
        return []
    segments: list[list[tuple[float, float]]] = []
    segment: list[tuple[float, float]] = []
    previous_x: int | None = None
    for x, y in columns:
        if previous_x is not None and x - previous_x > 4:
            if len(segment) >= 2:
                segments.append(segment)
            segment = []
        segment.append((float(x), float(y)))
        previous_x = x
    if len(segment) >= 2:
        segments.append(segment)
    return segments


def recover_bars(mask: np.ndarray, box: list[float], baseline_pixel: float) -> list[dict[str, float]]:
    left, top, right, bottom = box
    x0, x1 = int(math.ceil(left)), int(math.floor(right))
    y0, y1 = int(math.ceil(top)), int(math.floor(bottom))
    region = mask[y0:y1, x0:x1]
    occupied = region.sum(axis=0) >= 2
    padded = np.r_[False, occupied, False].astype(np.int8)
    changes = np.diff(padded)
    starts = np.flatnonzero(changes == 1)
    ends = np.flatnonzero(changes == -1)
    bars = []
    for start, end in zip(starts, ends):
        if end - start < 2:
            continue
        sub = region[:, start:end]
        ys, xs = np.nonzero(sub)
        if not ys.size:
            continue
        upper, lower = y0 + float(ys.min()), y0 + float(ys.max())
        value_pixel = lower if abs(lower - baseline_pixel) >= abs(upper - baseline_pixel) else upper
        center = x0 + (float(start) + float(end - 1)) / 2.0
        bars.append({"x_px": center, "value_px": value_pixel, "top_px": upper, "bottom_px": lower,
                     "width_px": float(end - start)})
    return bars


def contract_descriptors(raw: Any) -> list[dict[str, Any]]:
    if isinstance(raw, list):
        result = []
        for item in raw:
            if isinstance(item, str):
                result.append({"name": item, "type": "string", "required": True})
            elif isinstance(item, dict):
                name = first(item, ("name", "field", "key", "id"))
                if name:
                    result.append({**item, "name": str(name)})
        return result
    if not isinstance(raw, dict):
        return []
    if "required_fields" in raw:
        return contract_descriptors(raw["required_fields"])
    if "required" in raw and isinstance(raw["required"], list) and "properties" not in raw:
        return contract_descriptors(raw["required"])
    if "properties" in raw:
        required = raw.get("required", [])
        result = []
        for name, descriptor in raw["properties"].items():
            if isinstance(descriptor, dict):
                result.append({**descriptor, "name": name, "required": name in required})
            else:
                result.append({"name": name, "type": descriptor, "required": name in required})
        return result
    for key in ("fields", "outputs"):
        if key in raw:
            return contract_descriptors(raw[key])
    if any(key in raw for key in ("name", "field", "key")) and "type" in raw:
        return [{**raw, "name": str(first(raw, ("name", "field", "key")))}]
    result = []
    for name, descriptor in raw.items():
        if isinstance(descriptor, dict):
            result.append({**descriptor, "name": name})
        else:
            result.append({"name": name, "type": descriptor})
    return result


def default_result(meta: dict[str, Any], status: str, supplied: dict[str, Any] | None = None,
                   error: str | None = None) -> dict[str, Any]:
    case_id = first(meta, ("case_id", "id"), "standalone")
    values = {
        "case_id": case_id,
        "status": status,
        "data_csv": "data.csv",
        "figure_svg": "figure.svg",
        "calibration": "calibration.json",
        "quality_report": "recovery_qc.json",
        "uncertainty": "uncertainty.json",
        "artifacts": {"data_csv": "data.csv", "figure_svg": "figure.svg"},
    }
    result: dict[str, Any] = dict(values)
    for field in contract_descriptors(first(meta, ("output_contract", "result_contract"), {})):
        name = str(field["name"])
        lower = name.lower()
        expected = str(field.get("type", "string")).lower()
        is_list = expected in ("array", "list", "sequence")
        if lower in ("case_id", "id"):
            value = case_id
        elif "status" in lower or lower in ("state", "outcome"):
            value = status
        elif lower in ("artifacts", "outputs", "files", "result_paths", "output_files"):
            value = ["data.csv", "figure.svg"] if is_list else {"data_csv": "data.csv", "figure_svg": "figure.svg"}
        elif "data" in lower or "csv" in lower:
            value = ["data.csv"] if is_list else "data.csv"
        elif "figure" in lower or "svg" in lower:
            value = ["figure.svg"] if is_list else "figure.svg"
        elif "calibr" in lower:
            value = ["calibration.json"] if is_list else "calibration.json"
        elif "uncert" in lower or "error" in lower:
            value = ["uncertainty.json"] if is_list else "uncertainty.json"
        elif "quality" in lower or "qc" in lower or "report" in lower:
            value = ["recovery_qc.json"] if is_list else "recovery_qc.json"
        elif "style" in lower:
            value = ["style.json"] if is_list else "style.json"
        elif "manifest" in lower:
            value = ["svg_manifest.json"] if is_list else "svg_manifest.json"
        elif is_list:
            value = []
        elif expected in ("object", "dict", "map"):
            value = {}
        else:
            value = None
        result[name] = value
    if supplied:
        result.update(supplied)
    missing = []
    for field in contract_descriptors(first(meta, ("output_contract", "result_contract"), {})):
        if field.get("required", True) and result.get(str(field["name"])) in (None, [], {}):
            missing.append(str(field["name"]))
    if missing and status == "complete":
        result["status"] = "partial"
        for field in contract_descriptors(first(meta, ("output_contract", "result_contract"), {})):
            if "status" in str(field["name"]).lower():
                result[str(field["name"])] = "partial"
        error = "; ".join(filter(None, [error, "unpopulated required output_contract fields: " + ", ".join(missing)]))
    if error:
        result["message"] = error
    raw_contract = first(meta, ("output_contract", "result_contract"), {})
    if isinstance(raw_contract, dict) and raw_contract.get("additionalProperties") is False:
        allowed = {str(field["name"]) for field in contract_descriptors(raw_contract)}
        result = {key: value for key, value in result.items() if key in allowed}
    return result


def xml_text(value: Any) -> str:
    return (str(value).replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")
            .replace('"', "&quot;").replace("'", "&apos;"))


def write_svg(path: Path, size: tuple[int, int], box: list[float], axes: dict[str, Any], maps: dict[str, Any],
              specs: list[dict[str, Any]], traces: dict[str, list[list[tuple[float, float]]]],
              bars: dict[str, list[dict[str, float]]]) -> dict[str, Any]:
    width, height = size
    left, top, right, bottom = box
    elements = ['<?xml version="1.0" encoding="UTF-8"?>',
                f'<svg xmlns="http://www.w3.org/2000/svg" width="{width}" height="{height}" viewBox="0 0 {width} {height}">',
                '<desc>Pixel-estimated scientific chart recovery. Live text and real vectors; no source raster embedded.</desc>',
                '<rect x="0" y="0" width="100%" height="100%" fill="white"/>',
                '<g id="axes" class="axes">']
    for x1, y1, x2, y2 in ((left, top, left, bottom), (left, bottom, right, bottom), (right, bottom, right, top), (right, top, left, top)):
        elements.append(f'<line x1="{x1:.3f}" y1="{y1:.3f}" x2="{x2:.3f}" y2="{y2:.3f}" stroke="#333333" stroke-width="1.2"/>')
    for letter, mapping in maps.items():
        axis = axes[letter]
        for value in axis["values"]:
            pixel = map_pixel(mapping, value)
            if letter == "x":
                elements.append(f'<line x1="{pixel:.3f}" y1="{bottom:.3f}" x2="{pixel:.3f}" y2="{bottom + 6:.3f}" stroke="#333333"/>')
                elements.append(f'<text x="{pixel:.3f}" y="{bottom + 22:.3f}" text-anchor="middle" class="tick">{xml_text(format(value, ".6g"))}</text>')
            else:
                elements.append(f'<line x1="{left - 6:.3f}" y1="{pixel:.3f}" x2="{left:.3f}" y2="{pixel:.3f}" stroke="#333333"/>')
                elements.append(f'<text x="{left - 10:.3f}" y="{pixel + 4:.3f}" text-anchor="end" class="tick">{xml_text(format(value, ".6g"))}</text>')
    elements.append(f'<text x="{(left + right) / 2:.3f}" y="{min(height - 5, bottom + 45):.3f}" text-anchor="middle" class="axis-label">{xml_text(axis_label(axes, "x"))}</text>')
    xlabel_y = top - 18 if top >= 35 else 12
    elements.append(f'<text x="{max(12, left):.3f}" y="{xlabel_y:.3f}" class="axis-label">{xml_text(axis_label(axes, "y"))}</text>')
    elements.append('</g><style>text{font-family:Helvetica,Arial,sans-serif;fill:#222;font-size:12px}.tick{font-size:11px}.axis-label{font-size:13px}.legend-text{font-size:12px}</style>')
    manifest_series = []
    for index, spec in enumerate(specs, 1):
        group = f"series-{index}"
        dashed = str(spec.get("linestyle", "-")).strip().lower() in ("--", "-.", "dashed", "dashdot")
        dash_attr = ' stroke-dasharray="8 6"' if dashed else ""
        elements.append(f'<g id="{group}" data-series="{xml_text(spec["name"])}" data-kind="{spec["kind"]}" data-linestyle="{xml_text(spec.get("linestyle", "-"))}">')
        if spec["kind"] == "line":
            for segment_index, segment in enumerate(traces.get(spec["name"], []), 1):
                points = " ".join(f"{x:.3f},{y:.3f}" for x, y in segment)
                elements.append(f'<path id="{group}-path-{segment_index}" class="data-line" d="M {points}" fill="none" stroke="{spec["color"]}" stroke-width="2.5" stroke-linejoin="round" stroke-linecap="round"{dash_attr}/>')
            object_count = len(traces.get(spec["name"], []))
        else:
            for bar_index, bar in enumerate(bars.get(spec["name"], []), 1):
                baseline = map_pixel(maps["y"], spec["baseline"])
                y = min(baseline, bar["value_px"])
                height_value = max(1.0, abs(baseline - bar["value_px"]))
                elements.append(f'<rect id="{group}-bar-{bar_index}" class="data-bar" x="{bar["x_px"] - bar["width_px"] / 2:.3f}" y="{y:.3f}" width="{bar["width_px"]:.3f}" height="{height_value:.3f}" fill="{spec["color"]}"/>')
            object_count = len(bars.get(spec["name"], []))
        legend_y = min(height - 20, top + 18 + (index - 1) * 22)
        legend_x = max(left + 8, right - 170)
        if spec["kind"] == "line":
            elements.append(f'<line x1="{legend_x:.3f}" y1="{legend_y:.3f}" x2="{legend_x + 24:.3f}" y2="{legend_y:.3f}" stroke="{spec["color"]}" stroke-width="2.5"{dash_attr}/>')
        else:
            elements.append(f'<rect x="{legend_x:.3f}" y="{legend_y - 7:.3f}" width="24" height="10" fill="{spec["color"]}"/>')
        elements.append(f'<text x="{legend_x + 30:.3f}" y="{legend_y + 4:.3f}" class="legend-text">{xml_text(spec["name"])}</text>')
        elements.append('</g>')
        manifest_series.append({"name": spec["name"], "group_id": group, "vector_objects": object_count})
    elements.append('</svg>')
    path.write_text("\n".join(elements) + "\n", encoding="utf-8")
    return {"live_text": True, "embedded_raster": False, "series": manifest_series}


def axis_label(axes: dict[str, Any], letter: str) -> str:
    return str(axes[letter].get("label", ""))


def execute(image_path: Path, meta_path: Path, output: Path) -> int:
    output.mkdir(parents=True, exist_ok=True)
    meta, case, contract_path = read_context(meta_path)
    dump_json(output / "result.json", default_result(meta, "partial", error="digitization in progress"))
    image = Image.open(image_path)
    image.load()
    rgb = np.asarray(image.convert("RGB"))
    box, reviewed_ticks, legends, frame_confidence, notes, calibration_source = resolve_calibration(
        rgb, image_path, meta, meta_path, output)
    axes = {"x": parse_axis(meta, "x"), "y": parse_axis(meta, "y")}
    specs = parse_series(meta)
    maps = {
        "x": axis_map(axes["x"], reviewed_ticks.get("x"), (box[0], box[2]), "x", rgb, box),
        "y": axis_map(axes["y"], reviewed_ticks.get("y"), (box[3], box[1]), "y", rgb, box),
    }
    masks = color_mask(rgb, specs, box, legends, (0, 0))
    traces: dict[str, list[list[tuple[float, float]]]] = {}
    bars: dict[str, list[dict[str, float]]] = {}
    rows: dict[str, list[tuple[float, float]]] = defaultdict(list)
    reports = []
    problems = []
    for spec in specs:
        mask = masks[spec["name"]]
        if spec["kind"] == "line":
            pixel_segments = recover_lines(mask, box)
            traces[spec["name"]] = pixel_segments
            points = [(map_value(maps["x"], x), map_value(maps["y"], y)) for segment in pixel_segments for x, y in segment]
            reports.append({"series": spec["name"], "kind": "line", "segments": len(pixel_segments), "rows": len(points)})
        else:
            baseline = spec["baseline"]
            if not axes["y"]["min"] <= baseline <= axes["y"]["max"]:
                baseline = axes["y"]["min"]
            baseline_pixel = map_pixel(maps["y"], baseline)
            observed = recover_bars(mask, box, baseline_pixel)
            bars[spec["name"]] = observed
            points = [(map_value(maps["x"], bar["x_px"]), map_value(maps["y"], bar["value_px"])) for bar in observed]
            reports.append({"series": spec["name"], "kind": "bar", "bars": len(observed), "rows": len(points)})
        if not points:
            problems.append(f"no visible data recovered for series {spec['name']}")
        else:
            rows[spec["name"]].extend(points)
    with (output / "data.csv").open("w", encoding="utf-8", newline="") as handle:
        writer = csv.writer(handle, lineterminator="\n")
        writer.writerow(["series", "x", "y"])
        for spec in specs:
            for x, y in sorted(rows[spec["name"]], key=lambda item: (item[0], item[1])):
                writer.writerow([spec["name"], format(x, ".12g"), format(y, ".12g")])
    calibration = {"image": {"path": image_path.name, "width": image.width, "height": image.height,
                              "sha256": calibration_source["image_sha256"]},
                   "plot_box_pixels": {"left": box[0], "top": box[1], "right": box[2], "bottom": box[3]},
                   "provenance": calibration_source, "frame_confidence": frame_confidence,
                   "x": maps["x"], "y": maps["y"], "notes": notes,
                   "interpretation": "Pixel estimates of visible marks, not original measurements."}
    manifest = write_svg(output / "figure.svg", image.size, box, axes, maps, specs, traces, bars)
    uncertainty = {"schema": "reviewed-calibration-uncertainty/v1",
                   "method": "Half-pixel local mapping envelope; antialiasing and line width can dominate.",
                   "series": [{"series": spec["name"], "rows": len(rows[spec["name"]]),
                               "x_half_pixel": abs(1.0 / maps["x"]["slope"]),
                               "y_half_pixel": abs(1.0 / maps["y"]["slope"])} for spec in specs],
                   "limitations": ["Recovered values are estimates, not original measurements.",
                                   "Occluded or indistinguishable marks cannot be uniquely recovered."]}
    status = "complete" if not problems and frame_confidence >= 0.5 else "partial"
    qc = {"status": status, "series": reports, "failures": problems, "warnings": notes,
          "checks": {"csv_header": True, "svg_live_text": True, "embedded_raster": False},
          "visual_review": "required_from_runtime_agent"}
    style = {"axes": {letter: axes[letter]["label"] for letter in axes},
             "series": {spec["name"]: {"color": spec["color"], "kind": spec["kind"]} for spec in specs}}
    dump_json(output / "calibration.json", calibration)
    dump_json(output / "recovery_qc.json", qc)
    dump_json(output / "uncertainty.json", uncertainty)
    dump_json(output / "style.json", style)
    manifest["calibration"] = calibration["provenance"]
    manifest["problems"] = problems
    dump_json(output / "svg_manifest.json", manifest)
    result = default_result(meta, status, error="; ".join(problems + notes) if problems or notes else None)
    dump_json(output / "result.json", result)
    return 0 if result.get("status", status) == "complete" else 2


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
            meta, _, _ = read_context(args.meta)
        except Exception:
            meta = {}
        message = f"{type(exc).__name__}: {exc}"
        for directory in (args.image.parent, args.meta.parent):
            message = message.replace(str(directory), ".")
        dump_json(args.output / "result.json", default_result(meta, "failed", error=message))
        print(f"digitize.py: {type(exc).__name__}: {exc}", file=sys.stderr)
        return 3


if __name__ == "__main__":
    raise SystemExit(main())
