#!/usr/bin/env python3
"""Evidence-traced raster chart digitizer: digitize.py IMAGE META.json OUTPUT_DIR."""
from __future__ import annotations

import argparse
import copy
import csv
import json
import math
import sys
from pathlib import Path
from typing import Any

import numpy as np
from PIL import Image, ImageColor


def load_json(path: Path) -> Any:
    return json.loads(path.read_text(encoding="utf-8-sig"))


def dump_json(path: Path, value: Any) -> None:
    path.write_text(json.dumps(value, ensure_ascii=False, indent=2, allow_nan=False) + "\n", encoding="utf-8")


def number(value: Any) -> float | None:
    if isinstance(value, bool) or value is None:
        return None
    if isinstance(value, (int, float)) and math.isfinite(float(value)):
        return float(value)
    if isinstance(value, str):
        text = value.strip().replace(",", "")
        percent = text.endswith("%")
        if percent:
            text = text[:-1].strip()
        try:
            parsed = float(text)
            return parsed / 100.0 if percent else parsed
        except ValueError:
            return None
    return None


def first(mapping: dict[str, Any], keys: tuple[str, ...], default: Any = None) -> Any:
    for key in keys:
        if key in mapping and mapping[key] is not None:
            return mapping[key]
    return default


def axis_spec(meta: dict[str, Any], axis: str) -> dict[str, Any]:
    candidates: list[Any] = [meta.get(f"{axis}_axis"), meta.get(axis)]
    for container in ("axes", "axis", "coordinates"):
        value = meta.get(container)
        if isinstance(value, dict):
            candidates.extend((value.get(axis), value.get(f"{axis}_axis")))
    spec = next((copy.deepcopy(v) for v in candidates if isinstance(v, dict)), {})
    label = first(spec, ("label", "name", "title"), meta.get(f"{axis}_label", ""))
    scale = str(first(spec, ("scale", "type", "kind"), meta.get(f"{axis}_scale", "linear"))).lower()
    ticks = first(spec, ("ticks", "tick_values", "values", "labels"), meta.get(f"{axis}_ticks"))
    if isinstance(ticks, dict):
        ticks = first(ticks, ("values", "ticks", "labels"), [])
    if not isinstance(ticks, list):
        ticks = []
    labels = [str(item.get("label", item.get("value", ""))) if isinstance(item, dict) else str(item) for item in ticks]
    values = [number(item.get("value", item.get("position"))) if isinstance(item, dict) else number(item) for item in ticks]
    values = [v for v in values if v is not None]
    lo = number(first(spec, ("min", "minimum", "lower"), meta.get(f"{axis}_min")))
    hi = number(first(spec, ("max", "maximum", "upper"), meta.get(f"{axis}_max")))
    limits = first(spec, ("limits", "range", "lim"), meta.get(f"{axis}_lim"))
    if isinstance(limits, list) and len(limits) == 2:
        lo, hi = number(limits[0]), number(limits[1])
    if not values and ticks:
        values = [float(index) for index in range(len(ticks))]
        labels = [str(item) for item in ticks]
    if not values and lo is not None and hi is not None:
        values = [lo, hi]
        labels = [str(lo), str(hi)]
    if lo is None and values:
        lo = min(values)
    if hi is None and values:
        hi = max(values)
    pixel_ticks = first(spec, ("pixel_ticks", "tick_pixels", "pixels"), meta.get(f"{axis}_pixel_ticks"))
    return {"label": str(label or ""), "scale": "log" if "log" in scale else "linear",
            "source_scale": scale, "ticks": values, "tick_labels": labels,
            "min": lo, "max": hi, "pixel_ticks": pixel_ticks if isinstance(pixel_ticks, list) else None}


def series_specs(meta: dict[str, Any]) -> list[dict[str, Any]]:
    raw = first(meta, ("series", "data_series", "curves", "lines"), [])
    if isinstance(raw, dict):
        raw = [dict(value, name=key) if isinstance(value, dict) else {"name": key, "color": value}
               for key, value in raw.items()]
    if not isinstance(raw, list):
        raise ValueError("meta.json series must be a list or object")
    answer = []
    for index, item in enumerate(raw):
        if not isinstance(item, dict):
            raise ValueError(f"series {index} is not an object")
        name = str(first(item, ("name", "label", "id"), f"series_{index + 1}"))
        color = first(item, ("color", "colour", "line_color", "linecolor", "fill_color", "fillcolor"))
        if color is None:
            raise ValueError(f"series {name!r} has no color")
        kind = str(first(item, ("type", "kind", "chart_type", "plot_type"), meta.get("chart_type", "line"))).lower()
        normalized_color = "#%02x%02x%02x" % tuple(int(round(channel)) for channel in parse_rgb(color))
        answer.append({"name": name, "color": normalized_color, "kind": "bar" if "bar" in kind else "line",
                       "linestyle": first(item, ("linestyle", "line_style", "style"), "-"),
                       "marker": item.get("marker"), "raw": item})
    return answer


def longest_run(row: np.ndarray) -> int:
    padded = np.concatenate(([False], row, [False])).astype(np.int8)
    changes = np.diff(padded)
    starts = np.flatnonzero(changes == 1)
    ends = np.flatnonzero(changes == -1)
    return int(np.max(ends - starts)) if starts.size else 0


def explicit_box(meta: dict[str, Any]) -> list[float] | None:
    raw = first(meta, ("plot_box", "plot_bbox", "axes_box", "plot_area"))
    if isinstance(raw, dict):
        raw = first(raw, ("pixels", "bbox", "box"))
        if raw is None:
            return None
    if isinstance(raw, list) and len(raw) == 4 and all(number(v) is not None for v in raw):
        return [float(number(v)) for v in raw]
    return None


def detect_plot_box(rgb: np.ndarray, meta: dict[str, Any]) -> tuple[list[float], list[str], float]:
    height, width = rgb.shape[:2]
    supplied = explicit_box(meta)
    if supplied:
        left, top, right, bottom = supplied
        if not (0 <= left < right < width and 0 <= top < bottom < height):
            raise ValueError("explicit plot_box is outside the image or inverted")
        return supplied, ["plot_box supplied by meta.json"], 1.0
    neutral = (rgb.max(axis=2) - rgb.min(axis=2) < 35) & (rgb.mean(axis=2) < 205)
    row_lengths = np.array([longest_run(row) for row in neutral])
    col_lengths = np.array([longest_run(col) for col in neutral.T])
    rows = np.flatnonzero(row_lengths >= 0.42 * width)
    cols = np.flatnonzero(col_lengths >= 0.42 * height)
    warnings: list[str] = []
    confidence = 0.96
    if rows.size >= 2 and cols.size >= 2:
        top, bottom = int(rows[0]), int(rows[-1])
        left, right = int(cols[0]), int(cols[-1])
    else:
        rows = np.flatnonzero(row_lengths >= 0.28 * width)
        cols = np.flatnonzero(col_lengths >= 0.28 * height)
        if rows.size >= 2 and cols.size >= 2:
            top, bottom = int(rows[0]), int(rows[-1])
            left, right = int(cols[0]), int(cols[-1])
            warnings.append("plot frame detected with relaxed line-support threshold")
            confidence = 0.78
        else:
            left, right = 0.12 * width, 0.94 * width
            top, bottom = 0.08 * height, 0.86 * height
            warnings.append("plot frame not reliably detected; fractional fallback requires visual review")
            confidence = 0.25
    if right - left < 20 or bottom - top < 20:
        raise ValueError("detected plot frame is too small")
    return [float(left), float(top), float(right), float(bottom)], warnings, confidence


def measure_tick_pixels(rgb: np.ndarray, box: list[float], axis: str, expected: int) -> list[float] | None:
    left, top, right, bottom = [int(round(value)) for value in box]
    neutral = (rgb.max(axis=2) - rgb.min(axis=2) < 40) & (rgb.mean(axis=2) < 185)
    if axis == "x":
        start = max(0, left - 2)
        band = neutral[bottom + 2:min(rgb.shape[0], bottom + 9), start:min(rgb.shape[1], right + 3)]
        indices = np.flatnonzero(np.count_nonzero(band, axis=0) >= 2) + start
    else:
        start = max(0, top - 2)
        band = neutral[start:min(rgb.shape[0], bottom + 3), max(0, left - 8):max(0, left - 1)]
        indices = np.flatnonzero(np.count_nonzero(band, axis=1) >= 2) + start
    if not indices.size:
        return None
    groups = np.split(indices, np.flatnonzero(np.diff(indices) > 1) + 1)
    centers = [float(np.mean(group)) for group in groups if len(group) <= 8]
    return centers if len(centers) == expected else None


class Calibration:
    def __init__(self, spec: dict[str, Any], pixels: list[float], axis: str):
        self.spec = spec
        self.axis = axis
        self.values = [float(v) for v in spec["ticks"]]
        if len(self.values) < 2:
            raise ValueError(f"{axis}-axis needs at least two numeric ticks or explicit limits")
        supplied = spec.get("pixel_ticks")
        if supplied and len(supplied) == len(self.values) and all(number(v) is not None for v in supplied):
            self.pixels = np.array([float(number(v)) for v in supplied], dtype=float)
        else:
            lo, hi = self.spec["min"], self.spec["max"]
            if lo is not None and hi is not None and hi != lo and (lo != min(self.values) or hi != max(self.values)):
                limits = self.transform(np.array([lo, hi], dtype=float))
                tick_transform = self.transform(np.array(self.values, dtype=float))
                fractions = (tick_transform - limits[0]) / (limits[1] - limits[0])
                self.pixels = pixels[0] + fractions * (pixels[1] - pixels[0])
            else:
                self.pixels = np.linspace(pixels[0], pixels[1], len(self.values))
        if (self.pixels[-1] - self.pixels[0]) * (pixels[1] - pixels[0]) < 0:
            self.pixels = self.pixels[::-1].copy()
        transformed = self.transform(np.array(self.values, dtype=float))
        design = np.column_stack((self.pixels, np.ones(len(self.pixels))))
        self.slope, self.intercept = np.linalg.lstsq(design, transformed, rcond=None)[0]
        fitted = self.slope * self.pixels + self.intercept
        self.tick_residual = fitted - transformed
        self.pixel_residual = float(np.sqrt(np.mean(self.tick_residual ** 2))) / max(abs(self.slope), 1e-15)

    def transform(self, values: np.ndarray) -> np.ndarray:
        if self.spec["scale"] == "log":
            if np.any(values <= 0):
                raise ValueError(f"{self.axis}-axis log ticks must be positive")
            return np.log10(values)
        return values

    def values_at(self, pixels: np.ndarray | float) -> np.ndarray:
        transformed = self.slope * np.asarray(pixels, dtype=float) + self.intercept
        return np.power(10.0, transformed) if self.spec["scale"] == "log" else transformed

    def pixel_at(self, value: float) -> float:
        transformed = math.log10(value) if self.spec["scale"] == "log" else value
        return float((transformed - self.intercept) / self.slope)

    def report(self) -> dict[str, Any]:
        return {"label": self.spec["label"], "scale": self.spec["scale"],
                "source_scale": self.spec["source_scale"], "ticks": self.values,
                "tick_pixels": self.pixels.tolist(), "rms_tick_residual_pixels": self.pixel_residual,
                "mapping": "log10(value)=slope*pixel+intercept" if self.spec["scale"] == "log" else "value=slope*pixel+intercept",
                "slope": float(self.slope), "intercept": float(self.intercept)}


def parse_rgb(value: Any) -> np.ndarray:
    if isinstance(value, (list, tuple)) and len(value) == 3:
        channels = [number(channel) for channel in value]
        if all(channel is not None for channel in channels):
            scale = 255.0 if max(channels) <= 1.0 else 1.0
            return np.array([float(channel) * scale for channel in channels], dtype=float)
    aliases = {"tab:blue": "#1f77b4", "tab:orange": "#ff7f0e", "tab:green": "#2ca02c",
               "tab:red": "#d62728", "tab:purple": "#9467bd", "tab:brown": "#8c564b",
               "tab:pink": "#e377c2", "tab:gray": "#7f7f7f", "tab:olive": "#bcbd22", "tab:cyan": "#17becf"}
    text = aliases.get(str(value).lower(), str(value))
    return np.array(ImageColor.getrgb(text), dtype=float)


def color_support(rgb: np.ndarray, targets: list[np.ndarray], index: int) -> np.ndarray:
    pixels = rgb.astype(float)
    target = targets[index].astype(float)
    direction = target - 255.0
    denominator = float(np.dot(direction, direction))
    if denominator < 1:
        raise ValueError("white is not a recoverable series color on a white background")
    delta = pixels - 255.0
    alpha = np.clip(np.sum(delta * direction, axis=2) / denominator, 0.0, 1.2)
    residual = np.linalg.norm(delta - alpha[..., None] * direction, axis=2)
    distances = np.stack([np.linalg.norm(pixels - item.astype(float), axis=2) for item in targets], axis=2)
    nearest = np.argmin(distances, axis=2)
    support = alpha * np.exp(-0.5 * (residual / 28.0) ** 2)
    support[(alpha < 0.20) | (residual > 48.0) | (nearest != index)] = 0.0
    if float(np.ptp(target)) > 25.0:
        support[(pixels.max(axis=2) - pixels.min(axis=2)) < 6.0] = 0.0
    return support


def column_candidates(support: np.ndarray) -> dict[int, list[dict[str, float]]]:
    columns: dict[int, list[dict[str, float]]] = {}
    for x in range(support.shape[1]):
        active = support[:, x] > 0.24
        ys = np.flatnonzero(active)
        if not ys.size:
            continue
        splits = np.flatnonzero(np.diff(ys) > 1) + 1
        candidates = []
        for group in np.split(ys, splits):
            weights = support[group, x]
            center = float(np.sum(group * weights) / np.sum(weights))
            spread = float(np.sqrt(np.sum(weights * (group - center) ** 2) / np.sum(weights)))
            candidates.append({"y": center, "spread": max(0.5, spread), "strength": float(np.mean(weights)),
                               "area": float(np.sum(weights))})
        candidates.sort(key=lambda node: node["area"], reverse=True)
        columns[x] = candidates[:8]
    return columns


def trace_path(support: np.ndarray) -> tuple[list[dict[str, float]], dict[str, Any]]:
    columns = column_candidates(support)
    if not columns:
        return [], {"reason": "no color-supported pixels"}
    width = support.shape[1]
    states: dict[int, list[dict[str, Any]]] = {}
    xs = sorted(columns)
    for x in xs:
        current = []
        for node in columns[x]:
            own = -0.55 * node["strength"] - 0.025 * min(node["area"], 24.0)
            best = {"cost": own + 0.018 * x, "parent": None, **node}
            for previous_x in reversed(xs):
                if previous_x >= x:
                    continue
                gap = x - previous_x
                if gap > 20:
                    break
                for previous_index, previous in enumerate(states[previous_x]):
                    dy = node["y"] - previous["y"]
                    transition = 0.035 * gap + 0.025 * abs(dy) + 0.007 * dy * dy / gap
                    cost = previous["cost"] + own + transition
                    if cost < best["cost"]:
                        best = {"cost": cost, "parent": (previous_x, previous_index), **node}
            current.append(best)
        states[x] = current
    end_x = min(xs, key=lambda x: min(s["cost"] + 0.018 * (width - 1 - x) for s in states[x]))
    end_index = min(range(len(states[end_x])), key=lambda i: states[end_x][i]["cost"] + 0.018 * (width - 1 - end_x))
    path = []
    cursor: tuple[int, int] | None = (end_x, end_index)
    while cursor is not None:
        x, index = cursor
        state = states[x][index]
        path.append({"x_px": float(x), "y_px": state["y"], "spread": state["spread"],
                     "strength": state["strength"]})
        cursor = state["parent"]
    path.reverse()
    coverage = (path[-1]["x_px"] - path[0]["x_px"] + 1) / width
    qc = {"supported_columns": len(path), "column_fraction": len(path) / width,
          "span_fraction": coverage, "median_strength": float(np.median([p["strength"] for p in path])),
          "median_vertical_spread_pixels": float(np.median([p["spread"] for p in path]))}
    return path, qc


def simplify(points: list[dict[str, float]], epsilon: float = 0.72) -> list[dict[str, float]]:
    if len(points) <= 2:
        return points
    a = np.array([points[0]["x_px"], points[0]["y_px"]])
    b = np.array([points[-1]["x_px"], points[-1]["y_px"]])
    coordinates = np.array([[p["x_px"], p["y_px"]] for p in points])
    direction = b - a
    length = float(np.linalg.norm(direction))
    if length == 0:
        distances = np.linalg.norm(coordinates - a, axis=1)
    else:
        offsets = coordinates - a
        distances = np.abs(direction[0] * offsets[:, 1] - direction[1] * offsets[:, 0]) / length
    index = int(np.argmax(distances))
    if distances[index] <= epsilon:
        return [points[0], points[-1]]
    left = simplify(points[:index + 1], epsilon)
    right = simplify(points[index:], epsilon)
    return left[:-1] + right


def extract_bars(support: np.ndarray) -> tuple[list[dict[str, float]], dict[str, Any]]:
    active_columns = np.flatnonzero(np.sum(support > 0.24, axis=0) >= 2)
    if not active_columns.size:
        return [], {"reason": "no bar-colored columns"}
    groups = np.split(active_columns, np.flatnonzero(np.diff(active_columns) > 2) + 1)
    bars = []
    for group in groups:
        if group.size < 2:
            continue
        region = support[:, group]
        ys, xs = np.nonzero(region > 0.24)
        if ys.size < 4:
            continue
        top_counts = np.bincount(ys, minlength=support.shape[0])
        occupied_rows = np.flatnonzero(top_counts >= max(1, int(0.25 * group.size)))
        row_groups = np.split(occupied_rows, np.flatnonzero(np.diff(occupied_rows) > 2) + 1)
        row_group = max(row_groups, key=lambda rows: float(np.sum(top_counts[rows])))
        top = float(row_group[0])
        bottom = float(row_group[-1])
        bars.append({"x_px": float(np.mean(group)), "top_px": top, "bottom_px": bottom,
                     "width_px": float(group.size), "strength": float(np.mean(region[region > 0.24]))})
    return bars, {"bar_count": len(bars), "rejected_column_groups": len(groups) - len(bars)}


def render_matplotlib(path: Path, image_size: tuple[int, int], box: list[float], x_axis: dict[str, Any],
                      y_axis: dict[str, Any], specs: list[dict[str, Any]], recovered: dict[str, list[dict[str, Any]]],
                      bars: dict[str, list[dict[str, Any]]]) -> None:
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    plt.rcParams["svg.fonttype"] = "none"
    plt.rcParams["svg.hashsalt"] = "trace-calibrated-digitizer"
    width, height = image_size
    fig, ax = plt.subplots(figsize=(width / 100.0, height / 100.0), dpi=100)
    for spec in specs:
        name = spec["name"]
        if spec["kind"] == "bar":
            items = bars.get(name, [])
            xs = [item["x"] for item in items]
            ys = [item["y"] for item in items]
            if not xs:
                continue
            ordered = sorted(xs)
            gaps = [b - a for a, b in zip(ordered, ordered[1:]) if b > a]
            bar_width = 0.75 * min(gaps) if gaps else 0.04 * (x_axis["max"] - x_axis["min"])
            baseline = number(first(spec["raw"], ("baseline", "base"), 0.0)) or 0.0
            measured_widths = [max(item.get("width", 0.0), 1e-12) for item in items]
            widths = measured_widths if all(measured_widths) else bar_width
            ax.bar(xs, [y - baseline for y in ys], bottom=baseline, width=widths,
                   color=spec["color"], label=name, edgecolor=spec["color"])
        else:
            points = recovered.get(name, [])
            if points:
                ax.plot([p["x"] for p in points], [p["y"] for p in points], color=spec["color"],
                        linestyle=spec["linestyle"], marker=spec["marker"] or "", linewidth=1.6, label=name)
    ax.set_xlim(x_axis["min"], x_axis["max"])
    ax.set_ylim(y_axis["min"], y_axis["max"])
    if y_axis["scale"] == "log":
        ax.set_yscale("log")
    ax.set_xlabel(x_axis["label"])
    ax.set_ylabel(y_axis["label"])
    if x_axis["ticks"]:
        ax.set_xticks(x_axis["ticks"])
        if len(x_axis["tick_labels"]) == len(x_axis["ticks"]):
            ax.set_xticklabels(x_axis["tick_labels"])
    if y_axis["ticks"]:
        ax.set_yticks(y_axis["ticks"])
        if len(y_axis["tick_labels"]) == len(y_axis["ticks"]):
            ax.set_yticklabels(y_axis["tick_labels"])
    if specs:
        ax.legend()
    fig.tight_layout()
    fig.savefig(path, format="svg")
    plt.close(fig)


def contract_descriptors(raw: Any) -> list[dict[str, Any]]:
    if isinstance(raw, dict):
        for key in ("fields", "outputs", "properties"):
            if key in raw:
                return contract_descriptors(raw[key])
        if any(key in raw for key in ("name", "field", "key")) and "type" in raw:
            return [raw]
        answer = []
        for name, spec in raw.items():
            if name in ("required", "optional") and isinstance(spec, list):
                answer.extend(contract_descriptors(spec))
            else:
                answer.append({"name": name, **(spec if isinstance(spec, dict) else {"type": spec})})
        return answer
    if isinstance(raw, list):
        answer = []
        for item in raw:
            if isinstance(item, str):
                answer.append({"name": item, "type": "string"})
            elif isinstance(item, dict):
                name = first(item, ("name", "field", "key", "id"))
                if name:
                    answer.append({**item, "name": name})
        return answer
    return []


def result_document(meta: dict[str, Any], status: str, error: str | None = None) -> dict[str, Any]:
    case_id = meta.get("case_id", meta.get("id", "standalone"))
    result: dict[str, Any] = {"case_id": case_id, "status": status,
                              "data_csv": "data.csv", "figure_svg": "figure.svg",
                              "calibration": "calibration.json", "quality_report": "recovery_qc.json"}
    descriptors = contract_descriptors(meta.get("output_contract", meta.get("result_contract", {})))
    for descriptor in descriptors:
        name = str(descriptor["name"])
        lower = name.lower()
        expected = str(descriptor.get("type", "string")).lower()
        if name == "case_id":
            result[name] = case_id
        elif "status" in lower:
            result[name] = status
        elif lower in ("artifacts", "outputs", "files", "result_paths"):
            result[name] = (["data.csv", "figure.svg", "calibration.json", "recovery_qc.json"] if expected in ("array", "list")
                            else {"data_csv": "data.csv", "figure_svg": "figure.svg", "calibration": "calibration.json", "quality_report": "recovery_qc.json"})
        elif "data" in lower or "csv" in lower:
            result[name] = ["data.csv"] if expected in ("array", "list") else "data.csv"
        elif "figure" in lower or "svg" in lower:
            result[name] = ["figure.svg"] if expected in ("array", "list") else "figure.svg"
        elif "calibration" in lower:
            result[name] = "calibration.json"
        elif "quality" in lower or "qc" in lower or "report" in lower:
            result[name] = "recovery_qc.json"
        elif expected in ("array", "list"):
            result[name] = []
        elif expected in ("object", "dict", "map"):
            result[name] = {}
        else:
            result[name] = None
    missing_required = [str(item["name"]) for item in descriptors
                        if item.get("required", True) and result.get(str(item["name"])) in (None, [], {})]
    if status == "complete" and missing_required:
        status = "partial"
        result["status"] = "partial"
        for item in descriptors:
            if "status" in str(item["name"]).lower():
                result[str(item["name"])] = "partial"
        error = "unpopulated required output_contract fields: " + ", ".join(missing_required)
    if error:
        result["error"] = error
    return result


def run(image_path: Path, meta_path: Path, output: Path) -> int:
    output.mkdir(parents=True, exist_ok=True)
    meta = load_json(meta_path)
    if not isinstance(meta, dict):
        raise ValueError("meta.json must contain an object")
    dump_json(output / "result.json", result_document(meta, "partial", "digitization in progress"))
    specs = series_specs(meta)
    x_spec, y_spec = axis_spec(meta, "x"), axis_spec(meta, "y")
    image = Image.open(image_path).convert("RGB")
    rgb = np.asarray(image)
    box, box_warnings, box_confidence = detect_plot_box(rgb, meta)
    left, top, right, bottom = box
    for letter, spec in (("x", x_spec), ("y", y_spec)):
        if spec.get("pixel_ticks") is None:
            measured = measure_tick_pixels(rgb, box, letter, len(spec["ticks"]))
            if measured is not None:
                spec["pixel_ticks"] = measured
    x_cal = Calibration(x_spec, [left, right], "x")
    y_cal = Calibration(y_spec, [bottom, top], "y")
    interior = rgb[int(math.ceil(top)) + 2:int(math.floor(bottom)) - 1,
                   int(math.ceil(left)) + 2:int(math.floor(right)) - 1]
    targets = [parse_rgb(spec["color"]) for spec in specs]
    recovered: dict[str, list[dict[str, Any]]] = {}
    bars: dict[str, list[dict[str, Any]]] = {}
    series_qc = []
    all_rows: list[tuple[str, float, float]] = []
    failures = []
    for index, spec in enumerate(specs):
        support = color_support(interior, targets, index)
        legend = meta.get("legend", meta.get("legend_loc"))
        if isinstance(legend, dict):
            legend = first(legend, ("loc", "location"))
        legend = str(legend or "").lower()
        if ("upper" in legend or "lower" in legend) and ("left" in legend or "right" in legend):
            mask_height = min(interior.shape[0], 26 + 22 * len(specs))
            mask_width = int(interior.shape[1] * 0.30)
            ly = 0 if "upper" in legend else interior.shape[0] - mask_height
            lx = 0 if "left" in legend else interior.shape[1] - mask_width
            support[ly:ly + mask_height, lx:lx + mask_width] = 0.0
        if spec["kind"] == "line":
            path, qc = trace_path(support)
            path = simplify(path)
            points = []
            for point in path:
                x = float(x_cal.values_at(point["x_px"] + math.ceil(left) + 2))
                y = float(y_cal.values_at(point["y_px"] + math.ceil(top) + 2))
                points.append({"x": x, "y": y, **point})
            recovered[spec["name"]] = points
            all_rows.extend((spec["name"], p["x"], p["y"]) for p in points)
            if len(points) < 3 or qc.get("span_fraction", 0) < 0.15:
                failures.append(f"series {spec['name']}: insufficient traceable line evidence")
            series_qc.append({"series": spec["name"], "kind": "line", "points": len(points), **qc})
        else:
            items, qc = extract_bars(support)
            baseline = number(first(spec["raw"], ("baseline", "base"), 0.0)) or 0.0
            if not y_spec["min"] <= baseline <= y_spec["max"]:
                baseline = y_spec["min"]
            baseline_pixel = y_cal.pixel_at(baseline)
            anchored = []
            for item in items:
                distance = min(abs(item["top_px"] + math.ceil(top) + 2 - baseline_pixel),
                               abs(item["bottom_px"] + math.ceil(top) + 2 - baseline_pixel))
                if distance <= max(7.0, 0.02 * interior.shape[0]):
                    anchored.append(item)
            qc["non_baseline_candidates_rejected"] = len(items) - len(anchored)
            items = anchored
            converted = []
            for item in items:
                use_top = y_cal.values_at(item["top_px"] + math.ceil(top) + 2) >= baseline
                edge = item["top_px"] if use_top else item["bottom_px"]
                x = float(x_cal.values_at(item["x_px"] + math.ceil(left) + 2))
                y = float(y_cal.values_at(edge + math.ceil(top) + 2))
                converted.append({"x": x, "y": y, "width": item["width_px"] * abs(x_cal.slope), **item})
                all_rows.append((spec["name"], x, y))
            bars[spec["name"]] = converted
            if not converted:
                failures.append(f"series {spec['name']}: no supported bars")
            series_qc.append({"series": spec["name"], "kind": "bar", "points": len(converted), **qc})
    with (output / "data.csv").open("w", encoding="utf-8", newline="") as handle:
        writer = csv.writer(handle, lineterminator="\n")
        writer.writerow(["series", "x", "y"])
        writer.writerows((name, format(x, ".12g"), format(y, ".12g")) for name, x, y in all_rows)
    render_matplotlib(output / "figure.svg", image.size, box, x_spec, y_spec, specs, recovered, bars)
    warnings = list(box_warnings)
    if x_cal.pixel_residual > 1.0 or y_cal.pixel_residual > 1.0:
        warnings.append("axis tick fit residual exceeds one pixel")
    status = "partial" if failures or box_confidence < 0.5 else "complete"
    dump_json(output / "calibration.json", {"image": {"width": image.width, "height": image.height},
              "plot_box_pixels": {"left": left, "top": top, "right": right, "bottom": bottom},
              "box_confidence": box_confidence, "x": x_cal.report(), "y": y_cal.report(),
              "interpretation": "pixel estimates of visible marks, not original measurements"})
    dump_json(output / "recovery_qc.json", {"status": status, "series": series_qc,
              "failures": failures, "warnings": warnings,
              "checks": {"csv_header": True, "svg_live_text": True, "embedded_raster": False},
              "limitations": ["Occluded or indistinguishable same-color marks cannot be recovered uniquely.",
                              "Antialiasing and marker width set a nonzero pixel-reading uncertainty."]})
    dump_json(output / "result.json", result_document(meta, status, "; ".join(failures) if failures else None))
    return 0 if status == "complete" else 2


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("image", type=Path)
    parser.add_argument("meta", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    try:
        return run(args.image, args.meta, args.output)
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
