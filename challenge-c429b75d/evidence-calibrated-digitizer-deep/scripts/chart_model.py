#!/usr/bin/env python3
"""Metadata normalization and evidence-based pixel/data calibration."""
from __future__ import annotations

import math
from typing import Any

import numpy as np
from PIL import ImageColor


def number(value: Any) -> float | None:
    if value is None or isinstance(value, bool):
        return None
    if isinstance(value, (int, float)):
        result = float(value)
        return result if math.isfinite(result) else None
    if isinstance(value, str):
        text = value.strip().replace(",", "")
        percent = text.endswith("%")
        if percent:
            text = text[:-1].strip()
        try:
            result = float(text)
        except ValueError:
            return None
        return result / 100.0 if percent else result
    return None


def first(mapping: dict[str, Any], keys: tuple[str, ...], default: Any = None) -> Any:
    for key in keys:
        if key in mapping and mapping[key] is not None:
            return mapping[key]
    return default


def parse_rgb(value: Any) -> np.ndarray:
    if isinstance(value, (list, tuple)) and len(value) in (3, 4):
        channels = [number(item) for item in value[:3]]
        if all(item is not None for item in channels):
            scale = 255.0 if max(channels) <= 1.0 else 1.0
            return np.array([item * scale for item in channels], dtype=float)
    if isinstance(value, dict):
        channels = [number(value.get(key)) for key in ("r", "g", "b")]
        if all(item is not None for item in channels):
            scale = 255.0 if max(channels) <= 1.0 else 1.0
            return np.array([item * scale for item in channels], dtype=float)
    aliases = {
        "tab:blue": "#1f77b4", "tab:orange": "#ff7f0e", "tab:green": "#2ca02c",
        "tab:red": "#d62728", "tab:purple": "#9467bd", "tab:brown": "#8c564b",
        "tab:pink": "#e377c2", "tab:gray": "#7f7f7f", "tab:grey": "#7f7f7f",
        "tab:olive": "#bcbd22", "tab:cyan": "#17becf", "black": "#000000",
        "white": "#ffffff", "blue": "#0000ff", "red": "#ff0000", "green": "#008000",
    }
    text = aliases.get(str(value).strip().lower(), str(value).strip())
    return np.array(ImageColor.getrgb(text), dtype=float)


def color_hex(value: Any) -> str:
    return "#%02x%02x%02x" % tuple(int(round(item)) for item in parse_rgb(value))


def parse_axis(meta: dict[str, Any], letter: str) -> dict[str, Any]:
    candidates: list[Any] = [meta.get(f"{letter}_axis"), meta.get(letter)]
    for container in ("axes", "axis", "coordinates"):
        value = meta.get(container)
        if isinstance(value, dict):
            candidates.extend((value.get(letter), value.get(f"{letter}_axis")))
    spec = next((dict(item) for item in candidates if isinstance(item, dict)), {})
    scale_raw = str(first(spec, ("scale", "type", "kind", "axis_type"), meta.get(f"{letter}_scale", "linear"))).lower()
    scale = "log" if "log" in scale_raw else "linear"
    ticks_raw = first(spec, ("ticks", "tick_values", "values", "labels"), meta.get(f"{letter}_ticks", []))
    if isinstance(ticks_raw, dict):
        ticks_raw = first(ticks_raw, ("values", "ticks", "labels"), [])
    if not isinstance(ticks_raw, list):
        ticks_raw = []
    ticks: list[dict[str, Any]] = []
    for index, item in enumerate(ticks_raw):
        if isinstance(item, dict):
            value = number(first(item, ("value", "position", "tick", "data")))
            label = first(item, ("label", "text", "name"), item.get("value", ""))
        else:
            value, label = number(item), item
        if value is None and not isinstance(item, dict):
            value = float(index)
        if value is not None:
            ticks.append({"value": float(value), "label": str(label if label is not None else item)})
    ticks.sort(key=lambda item: item["value"])
    limits = first(spec, ("limits", "range", "lim", "domain"), meta.get(f"{letter}_lim"))
    lower = number(first(spec, ("min", "minimum", "lower"), meta.get(f"{letter}_min")))
    upper = number(first(spec, ("max", "maximum", "upper"), meta.get(f"{letter}_max")))
    if isinstance(limits, dict):
        lower = number(first(limits, ("min", "lower", "start"), lower))
        upper = number(first(limits, ("max", "upper", "end"), upper))
    elif isinstance(limits, (list, tuple)) and len(limits) == 2:
        lower, upper = number(limits[0]), number(limits[1])
    values = [item["value"] for item in ticks]
    if lower is None and values:
        lower = min(values)
    if upper is None and values:
        upper = max(values)
    if len(values) < 2 and lower is not None and upper is not None:
        values = [lower, upper]
        ticks = [{"value": lower, "label": str(lower)}, {"value": upper, "label": str(upper)}]
    if len(values) < 2 or lower is None or upper is None or lower == upper:
        raise ValueError(f"{letter} axis requires two distinct numeric ticks or limits")
    if scale == "log" and (lower <= 0 or upper <= 0 or any(value <= 0 for value in values)):
        raise ValueError(f"{letter} log-axis ticks and limits must be positive")
    pixel_ticks = first(spec, ("pixel_ticks", "tick_pixels", "pixels"), meta.get(f"{letter}_pixel_ticks"))
    if isinstance(pixel_ticks, dict):
        pixel_ticks = first(pixel_ticks, ("pixels", "values", "ticks"), None)
    return {
        "label": str(first(spec, ("label", "title", "name"), meta.get(f"{letter}_label", "")) or ""),
        "scale": scale,
        "source_scale": scale_raw,
        "ticks": ticks,
        "values": values,
        "tick_labels": [item["label"] for item in ticks],
        "min": float(lower),
        "max": float(upper),
        "pixel_ticks": pixel_ticks if isinstance(pixel_ticks, list) else None,
    }


def parse_series(meta: dict[str, Any]) -> list[dict[str, Any]]:
    raw = first(meta, ("series", "curves", "data_series", "lines"), [])
    if isinstance(raw, dict):
        raw = [dict(value, name=name) if isinstance(value, dict) else {"name": name, "color": value}
               for name, value in raw.items()]
    if not isinstance(raw, list) or not raw:
        raise ValueError("meta.json must declare at least one series")
    result = []
    for index, item in enumerate(raw, 1):
        if not isinstance(item, dict):
            raise ValueError(f"series {index} must be an object")
        name = str(first(item, ("name", "label", "id"), f"series_{index}"))
        color = first(item, ("color", "colour", "line_color", "linecolor", "fill_color", "fillcolor", "stroke"))
        if color is None:
            raise ValueError(f"series {name!r} lacks a color")
        kind_raw = str(first(item, ("type", "kind", "chart_type", "plot_type"), meta.get("chart_type", "line"))).lower()
        baseline = number(first(item, ("baseline", "base"), 0.0))
        result.append({
            "name": name,
            "color": color_hex(color),
            "kind": "bar" if "bar" in kind_raw else "line",
            "linestyle": str(first(item, ("linestyle", "line_style", "style"), "-")),
            "marker": item.get("marker"),
            "baseline": 0.0 if baseline is None else baseline,
            "raw": item,
        })
    return result


def longest_run(row: np.ndarray) -> int:
    padded = np.r_[False, row, False].astype(np.int8)
    changes = np.diff(padded)
    starts = np.flatnonzero(changes == 1)
    ends = np.flatnonzero(changes == -1)
    return int(np.max(ends - starts)) if starts.size else 0


def _line_candidates(mask: np.ndarray, along_rows: bool, minimum_fraction: float) -> list[dict[str, Any]]:
    lines = mask if along_rows else mask.T
    count = lines.shape[1]
    candidates = []
    for index, line in enumerate(lines):
        run = longest_run(line)
        if run >= max(12, int(count * minimum_fraction)):
            darkness = float(np.clip(255.0 - line.mean(), 0, 255))
            candidates.append({"index": index, "run": run, "score": run * (0.15 + darkness / 255.0)})
    groups: list[dict[str, Any]] = []
    for item in candidates:
        if groups and item["index"] - groups[-1][-1]["index"] <= 2:
            groups[-1].append(item)
        else:
            groups.append([item])
    return [max(group, key=lambda item: item["score"]) | {"indices": [item["index"] for item in group]} for group in groups]


def detect_frame(rgb: np.ndarray, meta: dict[str, Any]) -> tuple[list[float], float, list[str]]:
    height, width = rgb.shape[:2]
    supplied = first(meta, ("plot_box", "plot_bbox", "axes_box", "plot_area", "frame_pixels"))
    if isinstance(supplied, dict):
        supplied = first(supplied, ("pixels", "bbox", "box", "values"), None)
    if isinstance(supplied, (list, tuple)) and len(supplied) == 4:
        values = [number(item) for item in supplied]
        if all(item is not None for item in values):
            left, top, right, bottom = [float(item) for item in values]
            if 0 <= left < right <= 1 and 0 <= top < bottom <= 1:
                left, right = left * width, right * width
                top, bottom = top * height, bottom * height
            if 0 <= left < right < width and 0 <= top < bottom < height:
                return [left, top, right, bottom], 1.0, ["explicit plot_box"]
            raise ValueError("explicit plot_box is outside the image or inverted")
    gray = rgb.mean(axis=2)
    neutral = (rgb.max(axis=2) - rgb.min(axis=2) < 55) & (gray < 235)
    rows = _line_candidates(neutral, True, 0.32)
    columns = _line_candidates(neutral, False, 0.32)
    row_pairs = [(a, b) for a in rows for b in rows if b["index"] - a["index"] >= height * 0.35]
    col_pairs = [(a, b) for a in columns for b in columns if b["index"] - a["index"] >= width * 0.30]
    notes: list[str] = []
    if row_pairs and col_pairs:
        top_row, bottom_row = max(row_pairs, key=lambda pair: pair[0]["score"] + pair[1]["score"])
        left_col, right_col = max(col_pairs, key=lambda pair: pair[0]["score"] + pair[1]["score"])
        frame = [float(left_col["index"]), float(top_row["index"]), float(right_col["index"]), float(bottom_row["index"])]
        confidence = 0.95
    else:
        # Tick marks and colored extents are safer than arbitrary image fractions.
        frame = [width * 0.12, height * 0.10, width * 0.92, height * 0.84]
        confidence = 0.30
        notes.append("plot frame not reliably detected; explicit plot_box is recommended")
    if frame[2] - frame[0] < 20 or frame[3] - frame[1] < 20:
        raise ValueError("detected plot frame is too small")
    return frame, confidence, notes


def expected_tick_pixels(axis: dict[str, Any], endpoints: tuple[float, float]) -> np.ndarray:
    values = np.array(axis["values"], dtype=float)
    limits = np.array([axis["min"], axis["max"]], dtype=float)
    transformed = np.log10(values) if axis["scale"] == "log" else values
    transformed_limits = np.log10(limits) if axis["scale"] == "log" else limits
    fractions = (transformed - transformed_limits[0]) / (transformed_limits[1] - transformed_limits[0])
    return endpoints[0] + fractions * (endpoints[1] - endpoints[0])


def detect_tick_pixels(rgb: np.ndarray, frame: list[float], letter: str, expected: int) -> list[float] | None:
    left, top, right, bottom = [int(round(value)) for value in frame]
    gray = rgb.mean(axis=2)
    neutral = (rgb.max(axis=2) - rgb.min(axis=2) < 55) & (gray < 205)
    if letter == "x":
        start = max(0, left - 2)
        band = neutral[bottom + 1:min(rgb.shape[0], bottom + 9), start:min(rgb.shape[1], right + 3)]
        signal = np.count_nonzero(band, axis=0)
        indices = np.flatnonzero(signal >= 1) + start
    else:
        start = max(0, top - 2)
        band = neutral[start:min(rgb.shape[0], bottom + 3), max(0, left - 10):max(0, left - 1)]
        signal = np.count_nonzero(band, axis=1)
        indices = np.flatnonzero(signal >= 1) + start
    if not indices.size:
        return None
    groups = np.split(indices, np.flatnonzero(np.diff(indices) > 1) + 1)
    centers = [float(np.mean(group)) for group in groups if len(group) <= 10]
    return centers if len(centers) == expected else None


def match_tick_subset(detected: list[float], predicted: np.ndarray, tolerance: float) -> list[float] | None:
    """Choose ordered detected marks nearest the metadata-predicted positions."""
    if not detected:
        return None
    candidates = np.array(detected, dtype=float)
    n, m = len(predicted), len(candidates)
    if m == n:
        return candidates.tolist()
    if m < n:
        chosen = []
        used: set[int] = set()
        for value in predicted:
            index = min((i for i in range(m) if i not in used), key=lambda i: abs(candidates[i] - value))
            if abs(candidates[index] - value) <= tolerance:
                chosen.append(float(candidates[index]))
                used.add(index)
            else:
                chosen.append(float(value))
        return chosen
    # Dynamic programming selects exactly n marks while preserving their order.
    inf = float("inf")
    cost = np.full((n + 1, m + 1), inf)
    back = np.full((n + 1, m + 1), -1, dtype=int)
    cost[0, :] = 0.0
    scale = max(float(np.ptp(predicted)), 1.0)
    for i in range(1, n + 1):
        for j in range(i, m + 1):
            local = ((candidates[j - 1] - predicted[i - 1]) / scale) ** 2
            options = [(cost[i - 1, j - 1] + local, j - 1), (cost[i, j - 1], j - 1)]
            cost[i, j], back[i, j] = min(options)
    if not math.isfinite(float(cost[n, m])):
        return None
    result = []
    i, j = n, m
    while i > 0:
        previous = int(back[i, j])
        if previous == j - 1 and math.isfinite(float(cost[i - 1, previous])):
            result.append(float(candidates[previous]))
            i -= 1
        j = previous
    result.reverse()
    return result


class AxisMap:
    def __init__(self, axis: dict[str, Any], endpoints: tuple[float, float], detected: list[float] | None = None):
        self.axis = axis
        values = np.array(axis["values"], dtype=float)
        predicted = expected_tick_pixels(axis, endpoints)
        source = "metadata"
        pixels = None
        if isinstance(axis.get("pixel_ticks"), list) and len(axis["pixel_ticks"]) == len(values):
            parsed = [number(item) for item in axis["pixel_ticks"]]
            if all(item is not None for item in parsed):
                pixels = np.array(parsed, dtype=float)
                source = "explicit pixel_ticks"
        if pixels is None and detected:
            pixels = np.array(match_tick_subset(detected, predicted, tolerance=max(3.0, np.ptp(predicted) * 0.015)), dtype=float)
            source = "detected tick marks"
        if pixels is None:
            pixels = predicted
        if (pixels[-1] - pixels[0]) * (endpoints[1] - endpoints[0]) < 0:
            pixels = pixels[::-1].copy()
        transformed = np.log10(values) if axis["scale"] == "log" else values
        design = np.column_stack([pixels, np.ones(len(pixels))])
        self.slope, self.intercept = np.linalg.lstsq(design, transformed, rcond=None)[0]
        if abs(self.slope) < 1e-15:
            raise ValueError("degenerate axis calibration")
        self.pixels = pixels
        residual = self.slope * pixels + self.intercept - transformed
        self.rms_pixels = float(np.sqrt(np.mean(residual ** 2)) / abs(self.slope))
        self.source = source

    def value_at(self, pixel: float | np.ndarray) -> float | np.ndarray:
        transformed = self.slope * np.asarray(pixel, dtype=float) + self.intercept
        return np.power(10.0, transformed) if self.axis["scale"] == "log" else transformed

    def pixel_at(self, value: float) -> float:
        transformed = math.log10(value) if self.axis["scale"] == "log" else value
        return float((transformed - self.intercept) / self.slope)

    def pixel_uncertainty(self, pixel: float) -> dict[str, float]:
        low = float(self.value_at(pixel - 0.5))
        high = float(self.value_at(pixel + 0.5))
        center = float(self.value_at(pixel))
        return {"y": center, "minus": abs(center - low), "plus": abs(high - center)}

    def report(self) -> dict[str, Any]:
        return {
            "label": self.axis["label"], "scale": self.axis["scale"], "source_scale": self.axis["source_scale"],
            "limits": [self.axis["min"], self.axis["max"]], "tick_values": self.axis["values"],
            "tick_labels": self.axis["tick_labels"], "tick_pixels": self.pixels.tolist(),
            "pixel_source": self.source, "rms_tick_residual_pixels": self.rms_pixels,
            "mapping": "log10(value)=slope*pixel+intercept" if self.axis["scale"] == "log" else "value=slope*pixel+intercept",
            "slope": float(self.slope), "intercept": float(self.intercept),
        }
