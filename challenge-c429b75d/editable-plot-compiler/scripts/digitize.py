#!/usr/bin/env python3
"""Raster-to-semantic-SVG compiler: digitize.py IMAGE META.json OUTPUT_DIR."""
from __future__ import annotations

import argparse
import csv
import json
import math
import sys
from collections import deque
from pathlib import Path
from typing import Any

import numpy as np
from PIL import Image, ImageColor

from audit_svg import audit
from plot_svg import compile_svg
from result_contract import make_result


def read_json(path: Path) -> Any:
    return json.loads(path.read_text(encoding="utf-8-sig"))


def write_json(path: Path, data: Any) -> None:
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2, allow_nan=False) + "\n", encoding="utf-8")


def numeric(value: Any) -> float | None:
    if value is None or isinstance(value, bool):
        return None
    if isinstance(value, (int, float)):
        return float(value) if math.isfinite(float(value)) else None
    if isinstance(value, str):
        text = value.strip().replace(",", "")
        scale = 0.01 if text.endswith("%") else 1.0
        text = text.rstrip("%").strip()
        try:
            return float(text) * scale
        except ValueError:
            return None
    return None


def pick(mapping: dict[str, Any], names: tuple[str, ...], fallback: Any = None) -> Any:
    for name in names:
        if mapping.get(name) is not None:
            return mapping[name]
    return fallback


def parse_axis(meta: dict[str, Any], letter: str) -> dict[str, Any]:
    raw: Any = meta.get(f"{letter}_axis", meta.get(letter))
    for parent in ("axes", "axis", "coordinates"):
        if raw is None and isinstance(meta.get(parent), dict):
            raw = meta[parent].get(letter, meta[parent].get(f"{letter}_axis"))
    source = dict(raw) if isinstance(raw, dict) else {}
    ticks = pick(source, ("ticks", "values", "tick_values", "labels"), meta.get(f"{letter}_ticks", []))
    if isinstance(ticks, dict):
        ticks = pick(ticks, ("values", "ticks", "labels"), [])
    if not isinstance(ticks, list):
        ticks = []
    values, labels = [], []
    for tick in ticks:
        if isinstance(tick, dict):
            value = numeric(pick(tick, ("value", "position", "tick")))
            label = str(pick(tick, ("label", "text", "value"), ""))
        else:
            value, label = numeric(tick), str(tick)
        if value is not None:
            values.append(value)
            labels.append(label)
    bounds = pick(source, ("range", "limits", "lim"), meta.get(f"{letter}_lim"))
    lower = numeric(pick(source, ("min", "minimum", "lower"), meta.get(f"{letter}_min")))
    upper = numeric(pick(source, ("max", "maximum", "upper"), meta.get(f"{letter}_max")))
    if isinstance(bounds, list) and len(bounds) == 2:
        lower, upper = numeric(bounds[0]), numeric(bounds[1])
    if not values and ticks:
        values = [float(index) for index in range(len(ticks))]
        labels = [str(tick) for tick in ticks]
    if len(values) < 2 and lower is not None and upper is not None:
        values, labels = [lower, upper], [str(lower), str(upper)]
    if len(values) < 2:
        raise ValueError(f"{letter} axis requires two numeric ticks/limits")
    lower = min(values) if lower is None else lower
    upper = max(values) if upper is None else upper
    scale_text = str(pick(source, ("scale", "type", "kind"), meta.get(f"{letter}_scale", "linear"))).lower()
    pixels = pick(source, ("pixel_ticks", "tick_pixels", "pixels"), meta.get(f"{letter}_pixel_ticks"))
    return {"label": str(pick(source, ("label", "title", "name"), meta.get(f"{letter}_label", "")) or ""),
            "scale": "log" if "log" in scale_text else "linear", "scale_text": scale_text,
            "ticks": values, "tick_labels": labels, "min": lower, "max": upper,
            "pixel_ticks": pixels if isinstance(pixels, list) and len(pixels) == len(values) else None}


def color_hex(value: Any) -> str:
    if isinstance(value, (list, tuple)) and len(value) == 3:
        channels = [numeric(channel) for channel in value]
        if all(channel is not None for channel in channels):
            scale = 255.0 if max(channels) <= 1.0 else 1.0
            return "#%02x%02x%02x" % tuple(int(round(channel * scale)) for channel in channels)
    aliases = {"tab:blue": "#1f77b4", "tab:orange": "#ff7f0e", "tab:green": "#2ca02c",
               "tab:red": "#d62728", "tab:purple": "#9467bd", "tab:brown": "#8c564b",
               "tab:pink": "#e377c2", "tab:gray": "#7f7f7f", "tab:olive": "#bcbd22", "tab:cyan": "#17becf"}
    text = aliases.get(str(value).lower(), str(value))
    red, green, blue = ImageColor.getrgb(text)
    return "#%02x%02x%02x" % (red, green, blue)


def parse_series(meta: dict[str, Any]) -> list[dict[str, Any]]:
    source = pick(meta, ("series", "curves", "data_series", "lines"), [])
    if isinstance(source, dict):
        source = [{"name": name, **(value if isinstance(value, dict) else {"color": value})} for name, value in source.items()]
    if not isinstance(source, list) or not source:
        raise ValueError("meta.json must declare at least one series")
    parsed = []
    for index, value in enumerate(source, 1):
        if not isinstance(value, dict):
            raise ValueError("each series declaration must be an object")
        name = str(pick(value, ("name", "label", "id"), f"series {index}"))
        color = pick(value, ("color", "colour", "line_color", "fill_color", "fillcolor", "linecolor"))
        if color is None:
            raise ValueError(f"series {name!r} lacks a color")
        kind_text = str(pick(value, ("type", "kind", "chart_type", "plot_type"), meta.get("chart_type", "line"))).lower()
        baseline = numeric(pick(value, ("baseline", "base"), 0.0))
        parsed.append({"name": name, "color": color_hex(color), "kind": "bar" if "bar" in kind_text else "line",
                       "linestyle": pick(value, ("linestyle", "line_style", "style"), "-"),
                       "marker": value.get("marker"), "baseline": 0.0 if baseline is None else baseline})
    return parsed


def run_length(mask: np.ndarray) -> int:
    if not np.any(mask):
        return 0
    transitions = np.diff(np.r_[False, mask, False].astype(np.int8))
    return int(np.max(np.flatnonzero(transitions == -1) - np.flatnonzero(transitions == 1)))


def locate_frame(rgb: np.ndarray, meta: dict[str, Any]) -> tuple[list[float], bool, list[str]]:
    height, width = rgb.shape[:2]
    declared = pick(meta, ("plot_box", "plot_bbox", "axes_box", "plot_area"))
    if isinstance(declared, dict):
        declared = pick(declared, ("pixels", "box", "bbox"))
    if isinstance(declared, list) and len(declared) == 4:
        frame = [numeric(value) for value in declared]
        if all(value is not None for value in frame):
            left, top, right, bottom = [float(value) for value in frame]
            if 0 <= left < right < width and 0 <= top < bottom < height:
                return frame, True, []
    gray = rgb.mean(axis=2)
    neutral_dark = (gray < 215) & ((rgb.max(axis=2) - rgb.min(axis=2)) < 45)
    horizontal = np.array([run_length(line) for line in neutral_dark])
    vertical = np.array([run_length(line) for line in neutral_dark.T])
    rows = np.flatnonzero(horizontal >= width * 0.40)
    columns = np.flatnonzero(vertical >= height * 0.40)
    notes: list[str] = []
    reliable = rows.size >= 2 and columns.size >= 2
    if reliable:
        frame = [float(columns[0]), float(rows[0]), float(columns[-1]), float(rows[-1])]
    else:
        frame = [width * 0.12, height * 0.08, width * 0.94, height * 0.86]
        notes.append("frame fallback: explicit pixel plot_box is recommended for borderless charts")
    if frame[2] - frame[0] < 20 or frame[3] - frame[1] < 20:
        raise ValueError("invalid plot frame")
    return frame, reliable, notes


def detect_tick_pixels(rgb: np.ndarray, frame: list[float], letter: str, expected: int) -> list[float] | None:
    """Read tick marks outside the frame instead of assuming ticks touch frame limits."""
    left, top, right, bottom = [int(round(value)) for value in frame]
    gray = rgb.mean(axis=2)
    dark_neutral = (gray < 180) & ((rgb.max(axis=2) - rgb.min(axis=2)) < 45)
    if letter == "x":
        band = dark_neutral[bottom + 2:min(rgb.shape[0], bottom + 9), max(0, left-2):min(rgb.shape[1], right+3)]
        signal = np.count_nonzero(band, axis=0)
        indices = np.flatnonzero(signal >= 2) + max(0, left-2)
    else:
        band = dark_neutral[max(0, top-2):min(rgb.shape[0], bottom+3), max(0, left-8):max(0, left-1)]
        signal = np.count_nonzero(band, axis=1)
        indices = np.flatnonzero(signal >= 2) + max(0, top-2)
    if not indices.size:
        return None
    groups = np.split(indices, np.flatnonzero(np.diff(indices) > 1) + 1)
    centers = [float(np.mean(group)) for group in groups if len(group) <= 8]
    return centers if len(centers) == expected else None


class AxisMap:
    def __init__(self, axis: dict[str, Any], endpoints: tuple[float, float]):
        values = np.asarray(axis["ticks"], dtype=float)
        transformed = np.log10(values) if axis["scale"] == "log" else values
        if axis["scale"] == "log" and np.any(values <= 0):
            raise ValueError("log-axis ticks must be positive")
        if axis["pixel_ticks"] is not None:
            pixels = np.asarray([numeric(value) for value in axis["pixel_ticks"]], dtype=float)
        else:
            lower, upper = axis["min"], axis["max"]
            if upper != lower and (lower != float(np.min(values)) or upper != float(np.max(values))):
                if axis["scale"] == "log":
                    limits = np.log10(np.array([lower, upper], dtype=float))
                    tick_transform = np.log10(values)
                else:
                    limits = np.array([lower, upper], dtype=float)
                    tick_transform = values
                fractions = (tick_transform - limits[0]) / (limits[1] - limits[0])
                pixels = endpoints[0] + fractions * (endpoints[1] - endpoints[0])
            else:
                pixels = np.linspace(endpoints[0], endpoints[1], len(values))
        if (pixels[-1] - pixels[0]) * (endpoints[1] - endpoints[0]) < 0:
            pixels = pixels[::-1].copy()
        self.pixels = pixels
        self.axis = axis
        matrix = np.column_stack([transformed, np.ones(len(transformed))])
        self.a, self.b = np.linalg.lstsq(matrix, pixels, rcond=None)[0]
        predicted = self.a * transformed + self.b
        self.rms_pixels = float(np.sqrt(np.mean((predicted - pixels) ** 2)))

    def data_at(self, pixel: float) -> float:
        transformed = (pixel - self.b) / self.a
        return float(10.0 ** transformed if self.axis["scale"] == "log" else transformed)

    def pixel_at(self, value: float) -> float:
        transformed = math.log10(value) if self.axis["scale"] == "log" else value
        return self.a * transformed + self.b

    def report(self) -> dict[str, Any]:
        return {"scale": self.axis["scale"], "tick_values": self.axis["ticks"],
                "tick_pixels": self.pixels.tolist(), "rms_tick_residual_pixels": self.rms_pixels}


def support_plane(rgb: np.ndarray, colors: list[np.ndarray], selected: int) -> np.ndarray:
    target = colors[selected]
    ray = target - 255.0
    norm2 = float(ray @ ray)
    if norm2 < 1.0:
        raise ValueError("white series on white canvas is unsupported")
    delta = rgb.astype(float) - 255.0
    coverage = np.clip(np.sum(delta * ray, axis=2) / norm2, 0.0, 1.0)
    reconstruction_error = np.linalg.norm(delta - coverage[..., None] * ray, axis=2)
    all_distances = np.stack([np.linalg.norm(rgb.astype(float) - color, axis=2) for color in colors])
    ownership = np.argmin(all_distances, axis=0)
    plane = coverage * np.exp(-(reconstruction_error / 38.0) ** 2)
    plane[(coverage < 0.24) | (reconstruction_error > 58.0) | (ownership != selected)] = 0.0
    return plane


def weighted_center(values: np.ndarray, weights: np.ndarray) -> float:
    order = np.argsort(values)
    ordered_values, ordered_weights = values[order], weights[order]
    cumulative = np.cumsum(ordered_weights)
    return float(ordered_values[np.searchsorted(cumulative, cumulative[-1] / 2.0)])


def suppress_legend_samples(plane: np.ndarray) -> int:
    """Suppress short horizontal color keys in upper corners; retain long data traces."""
    height, width = plane.shape
    region_height = max(1, int(height * 0.30))
    binary = plane[:region_height] > 0.24
    joined = binary.copy()
    for dy in range(-4, 5):
        for dx in range(-4, 5):
            ys = slice(max(0, dy), min(region_height, region_height + dy))
            xs = slice(max(0, dx), min(width, width + dx))
            target_y = slice(max(0, -dy), min(region_height, region_height - dy))
            target_x = slice(max(0, -dx), min(width, width - dx))
            joined[target_y, target_x] |= binary[ys, xs]
    visited = np.zeros_like(joined, dtype=bool)
    removed = 0
    for start_y, start_x in zip(*np.nonzero(joined)):
        if visited[start_y, start_x]:
            continue
        queue = deque([(int(start_y), int(start_x))])
        visited[start_y, start_x] = True
        component = []
        while queue:
            y, x = queue.popleft()
            component.append((y, x))
            for dy, dx in ((-1, 0), (1, 0), (0, -1), (0, 1)):
                yy, xx = y + dy, x + dx
                if 0 <= yy < region_height and 0 <= xx < width and joined[yy, xx] and not visited[yy, xx]:
                    visited[yy, xx] = True
                    queue.append((yy, xx))
        ys = [point[0] for point in component]
        xs = [point[1] for point in component]
        y0, y1, x0, x1 = min(ys), max(ys), min(xs), max(xs)
        box_width, box_height = x1 - x0 + 1, y1 - y0 + 1
        corner = x0 < width * 0.36 or x1 > width * 0.64
        if corner and 10 <= box_width <= 100 and box_height <= 24 and box_width >= 1.5 * box_height:
            plane[max(0, y0-2):min(region_height, y1+3), max(0, x0-2):min(width, x1+3)] = 0.0
            removed += 1
    return removed


def read_line(plane: np.ndarray) -> tuple[list[list[dict[str, float]]], dict[str, Any]]:
    height, width = plane.shape
    centers = np.full(width, np.nan)
    spreads = np.zeros(width)
    previous: float | None = None
    for x in range(width):
        ys = np.flatnonzero(plane[:, x] > 0.27)
        if not ys.size:
            continue
        groups = np.split(ys, np.flatnonzero(np.diff(ys) > 1) + 1)
        if previous is not None:
            group = min(groups, key=lambda candidate: abs(float(np.median(candidate)) - previous))
        else:
            group = max(groups, key=lambda candidate: float(np.sum(plane[candidate, x])))
        weights = plane[group, x]
        centers[x] = weighted_center(group.astype(float), weights)
        spreads[x] = max(0.5, float(len(group)) / 2.0)
        previous = centers[x]
    valid = np.flatnonzero(np.isfinite(centers))
    if valid.size < 2:
        return [], {"supported_columns": int(valid.size)}
    # Bridge only short dash/antialias gaps; long occlusions remain separate SVG paths.
    for left, right in zip(valid, valid[1:]):
        gap = right - left
        if 1 < gap <= 6:
            centers[left:right+1] = np.interp(np.arange(left, right+1), [left, right], [centers[left], centers[right]])
    # Suppress isolated one-column noise without smoothing genuine extrema.
    for x in range(2, width - 2):
        neighborhood = np.array([centers[x-2], centers[x-1], centers[x+1], centers[x+2]])
        neighborhood = neighborhood[np.isfinite(neighborhood)]
        if np.isfinite(centers[x]) and neighborhood.size == 4 and abs(centers[x] - np.median(neighborhood)) > 16:
            centers[x] = np.median(neighborhood)
    segments = []
    finite = np.flatnonzero(np.isfinite(centers))
    groups = np.split(finite, np.flatnonzero(np.diff(finite) > 1) + 1)
    for group in groups:
        if group.size < 2:
            continue
        # Retain every third pixel column plus extrema and endpoints.
        chosen = {int(group[0]), int(group[-1])}
        chosen.update(int(x) for x in group[::3])
        for index in range(1, len(group)-1):
            x = int(group[index])
            if abs(centers[x-1] - 2*centers[x] + centers[x+1]) > 0.55:
                chosen.add(x)
        segment = [{"x_px": float(x), "y_px": float(centers[x]), "spread": float(spreads[x])} for x in sorted(chosen)]
        segments.append(segment)
    qc = {"supported_columns": int(valid.size), "column_fraction": float(valid.size / width),
          "segments": len(segments), "median_spread_pixels": float(np.median(spreads[valid]))}
    return segments, qc


def read_bars(plane: np.ndarray) -> tuple[list[dict[str, float]], dict[str, Any]]:
    columns = np.flatnonzero(np.count_nonzero(plane > 0.27, axis=0) >= 2)
    if columns.size == 0:
        return [], {"bar_count": 0}
    groups = np.split(columns, np.flatnonzero(np.diff(columns) > 2) + 1)
    bars = []
    for group in groups:
        if len(group) < 2:
            continue
        subplane = plane[:, group]
        row_strength = np.count_nonzero(subplane > 0.27, axis=1)
        rows = np.flatnonzero(row_strength >= max(1, len(group) // 4))
        if not rows.size:
            continue
        bands = np.split(rows, np.flatnonzero(np.diff(rows) > 2) + 1)
        band = max(bands, key=lambda candidate: int(np.sum(row_strength[candidate])))
        bars.append({"x_px": float(np.mean(group)), "top_px": float(band[0]), "bottom_px": float(band[-1]),
                     "width_px": float(len(group))})
    return bars, {"bar_count": len(bars), "candidate_groups": len(groups)}


def execute(image_path: Path, meta_path: Path, output: Path) -> int:
    output.mkdir(parents=True, exist_ok=True)
    meta = read_json(meta_path)
    if not isinstance(meta, dict):
        raise ValueError("meta.json must be a JSON object")
    write_json(output / "result.json", make_result(meta, "partial", "recovery started"))
    axes = {"x": parse_axis(meta, "x"), "y": parse_axis(meta, "y")}
    series = parse_series(meta)
    source = Image.open(image_path).convert("RGB")
    rgb = np.asarray(source)
    frame, reliable_frame, notes = locate_frame(rgb, meta)
    left, top, right, bottom = frame
    for letter in ("x", "y"):
        if axes[letter]["pixel_ticks"] is None:
            detected_ticks = detect_tick_pixels(rgb, frame, letter, len(axes[letter]["ticks"]))
            if detected_ticks is not None:
                axes[letter]["pixel_ticks"] = detected_ticks
    maps = {"x": AxisMap(axes["x"], (left, right)), "y": AxisMap(axes["y"], (bottom, top))}
    x0, x1 = int(math.ceil(left)) + 2, int(math.floor(right)) - 1
    y0, y1 = int(math.ceil(top)) + 2, int(math.floor(bottom)) - 1
    plot_pixels = rgb[y0:y1, x0:x1]
    colors = [np.asarray(ImageColor.getrgb(item["color"]), dtype=float) for item in series]
    traces: dict[str, list[list[dict[str, float]]]] = {}
    bars: dict[str, list[dict[str, float]]] = {}
    rows: list[tuple[str, float, float]] = []
    recovery_report = []
    problems = []
    for index, item in enumerate(series):
        plane = support_plane(plot_pixels, colors, index)
        legend = meta.get("legend", meta.get("legend_loc"))
        if isinstance(legend, dict):
            legend = pick(legend, ("loc", "location"))
        legend = str(legend or "").lower()
        if "left" in legend or "right" in legend:
            legend_height = min(plot_pixels.shape[0], 26 + 22 * len(series))
            legend_width = int(plot_pixels.shape[1] * 0.30)
            ly = 0 if "lower" not in legend else plot_pixels.shape[0] - legend_height
            lx = 0 if "left" in legend else plot_pixels.shape[1] - legend_width
            if "upper" in legend or "lower" in legend:
                plane[ly:ly + legend_height, lx:lx + legend_width] = 0.0
        suppressed_legend_keys = suppress_legend_samples(plane)
        name = item["name"]
        if item["kind"] == "line":
            segments, qc = read_line(plane)
            converted_segments = []
            for segment in segments:
                converted = [{"x": maps["x"].data_at(point["x_px"] + x0),
                              "y": maps["y"].data_at(point["y_px"] + y0), **point} for point in segment]
                converted_segments.append(converted)
                rows.extend((name, point["x"], point["y"]) for point in converted)
            traces[name] = converted_segments
            if not converted_segments:
                problems.append(f"no editable line objects recovered for {name}")
            recovery_report.append({"series": name, "kind": "line", "legend_keys_suppressed": suppressed_legend_keys, **qc})
        else:
            observed, qc = read_bars(plane)
            converted_bars = []
            baseline = item["baseline"]
            if not axes["y"]["min"] <= baseline <= axes["y"]["max"]:
                baseline = axes["y"]["min"]
                item["baseline"] = baseline
            baseline_pixel = maps["y"].pixel_at(baseline)
            anchored = []
            for bar in observed:
                distance = min(abs(bar["top_px"] + y0 - baseline_pixel), abs(bar["bottom_px"] + y0 - baseline_pixel))
                if distance <= max(7.0, 0.02 * plot_pixels.shape[0]):
                    anchored.append(bar)
            qc["non_baseline_candidates_rejected"] = len(observed) - len(anchored)
            observed = anchored
            for bar in observed:
                top_value = maps["y"].data_at(bar["top_px"] + y0)
                edge = bar["top_px"] if top_value >= baseline else bar["bottom_px"]
                converted = {"x": maps["x"].data_at(bar["x_px"] + x0),
                             "y": maps["y"].data_at(edge + y0), **bar}
                converted_bars.append(converted)
                rows.append((name, converted["x"], converted["y"]))
            bars[name] = converted_bars
            if not converted_bars:
                problems.append(f"no editable bar objects recovered for {name}")
            recovery_report.append({"series": name, "kind": "bar", "legend_keys_suppressed": suppressed_legend_keys, **qc})
    with (output / "data.csv").open("w", encoding="utf-8", newline="") as handle:
        writer = csv.writer(handle, lineterminator="\n")
        writer.writerow(["series", "x", "y"])
        for name, x, y in rows:
            writer.writerow([name, format(x, ".12g"), format(y, ".12g")])
    manifest, style = compile_svg(output / "figure.svg", source.size, frame, axes, maps, series, traces, bars, meta)
    manifest["calibration"] = {"x": maps["x"].report(), "y": maps["y"].report(),
                               "frame_reliable": reliable_frame, "notes": notes}
    manifest["recovery"] = recovery_report
    manifest["problems"] = problems
    write_json(output / "style.json", style)
    write_json(output / "svg_manifest.json", manifest)
    audit_report = audit(output)
    if audit_report["status"] != "passed":
        problems.append("semantic SVG audit failed")
    status = "complete" if reliable_frame and not problems else "partial"
    write_json(output / "result.json", make_result(meta, status, "; ".join(problems + notes) if problems or notes else None))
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
            meta = read_json(args.meta)
            if not isinstance(meta, dict):
                meta = {}
        except Exception:
            meta = {}
        write_json(args.output / "result.json", make_result(meta, "failed", f"{type(exc).__name__}: {exc}"))
        print(f"digitize.py: {type(exc).__name__}: {exc}", file=sys.stderr)
        return 3


if __name__ == "__main__":
    raise SystemExit(main())
