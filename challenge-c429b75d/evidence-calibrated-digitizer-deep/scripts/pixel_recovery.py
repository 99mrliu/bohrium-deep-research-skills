#!/usr/bin/env python3
"""Color-owned pixel evidence, error-bar detection, path tracing and bar reading."""
from __future__ import annotations

import math
from collections import defaultdict
from typing import Any

import numpy as np


def color_support(rgb: np.ndarray, targets: list[np.ndarray], index: int) -> np.ndarray:
    pixels = rgb.astype(float)
    target = targets[index].astype(float)
    ray = target - 255.0
    norm2 = float(ray @ ray)
    if norm2 < 1.0:
        raise ValueError("white series on a white canvas cannot be recovered automatically")
    delta = pixels - 255.0
    alpha = np.clip(np.sum(delta * ray, axis=2) / norm2, 0.0, 1.25)
    residual = np.linalg.norm(delta - alpha[..., None] * ray, axis=2)
    distances = np.stack([np.linalg.norm(pixels - item, axis=2) for item in targets], axis=2)
    nearest_distance = distances.min(axis=2)
    own_distance = distances[:, :, index]
    ownership = own_distance <= nearest_distance + 1.0
    support = alpha * np.exp(-0.5 * (residual / 30.0) ** 2)
    support[(alpha < 0.18) | (residual > 55.0) | ~ownership] = 0.0
    if float(np.ptp(target)) > 25.0:
        support[(pixels.max(axis=2) - pixels.min(axis=2)) < 7.0] = 0.0
    return support


def suppress_neutral_grid(support: np.ndarray) -> int:
    binary = support > 0.22
    height, width = binary.shape
    rows = np.flatnonzero(np.count_nonzero(binary, axis=1) > width * 0.55)
    columns = np.flatnonzero(np.count_nonzero(binary, axis=0) > height * 0.55)
    support[rows, :] = 0.0
    support[:, columns] = 0.0
    return int(len(rows) + len(columns))


def suppress_legend_components(support: np.ndarray) -> int:
    """Remove small horizontal color keys without deleting long data traces."""
    binary = support > 0.24
    height, width = binary.shape
    visited = np.zeros_like(binary, dtype=bool)
    removed = 0
    for start_y, start_x in zip(*np.nonzero(binary)):
        if visited[start_y, start_x]:
            continue
        stack = [(int(start_y), int(start_x))]
        visited[start_y, start_x] = True
        points = []
        while stack:
            y, x = stack.pop()
            points.append((y, x))
            for yy, xx in ((y - 1, x), (y + 1, x), (y, x - 1), (y, x + 1)):
                if 0 <= yy < height and 0 <= xx < width and binary[yy, xx] and not visited[yy, xx]:
                    visited[yy, xx] = True
                    stack.append((yy, xx))
        ys = [point[0] for point in points]
        xs = [point[1] for point in points]
        y0, y1, x0, x1 = min(ys), max(ys), min(xs), max(xs)
        box_w, box_h = x1 - x0 + 1, y1 - y0 + 1
        corner = x0 < width * 0.45 or x1 > width * 0.55
        vertical_corner = y0 < height * 0.38 or y1 > height * 0.62
        if corner and vertical_corner and 12 <= box_w <= 140 and box_h <= 11 and box_w >= 1.8 * box_h:
            support[max(0, y0 - 2):min(height, y1 + 3), max(0, x0 - 2):min(width, x1 + 3)] = 0.0
            removed += 1
    return removed


def mask_declared_legend(support: np.ndarray, meta: dict[str, Any], frame: list[float],
                         offset_x: int, offset_y: int, series_count: int) -> tuple[int, bool]:
    """Mask a declared opaque legend; use component keys for frameless legends."""
    setting = meta.get("legend", meta.get("legend_loc"))
    if setting is None:
        return suppress_legend_components(support), False
    if isinstance(setting, str):
        location = setting.lower()
        frameless = False
    elif isinstance(setting, dict):
        location = str(setting.get("loc", setting.get("location", "upper right"))).lower()
        frameless = not bool(setting.get("frameon", True))
    else:
        return suppress_legend_components(support), False
    if location in ("none", "false", "off", ""):
        return 0, True
    left, top, right, bottom = frame
    names = [str(item.get("name", "")) for item in meta.get("series", []) if isinstance(item, dict)]
    box_w = max(120, max((len(name) for name in names), default=4) * 7 + 50)
    box_h = 12 + 22 * max(series_count, 1)
    lx = left + 12 if "left" in location else right - box_w - 12
    ly = top + 12 if "upper" in location else bottom - box_h - 12
    x0, x1 = int(math.floor(lx - offset_x)), int(math.ceil(lx + box_w - offset_x))
    y0, y1 = int(math.floor(ly - offset_y)), int(math.ceil(ly + box_h - offset_y))
    x0, x1 = max(0, x0), min(support.shape[1], x1)
    y0, y1 = max(0, y0), min(support.shape[0], y1)
    if frameless:
        # Only key-sized components inside the declared legend are removed.
        before = int(np.count_nonzero(support > 0.24))
        sub = support[y0:y1, x0:x1]
        suppress_legend_components(sub)
        removed = before - int(np.count_nonzero(sub > 0.24))
        return removed, True
    removed = int(np.count_nonzero(support[y0:y1, x0:x1] > 0.24))
    support[y0:y1, x0:x1] = 0.0
    return removed, True


def column_candidates(support: np.ndarray, threshold: float = 0.20) -> dict[int, list[dict[str, float]]]:
    columns: dict[int, list[dict[str, float]]] = {}
    for x in range(support.shape[1]):
        ys = np.flatnonzero(support[:, x] > threshold)
        if not ys.size:
            continue
        groups = np.split(ys, np.flatnonzero(np.diff(ys) > 1) + 1)
        candidates = []
        for group in groups:
            weights = support[group, x]
            center = float(np.sum(group * weights) / np.sum(weights))
            spread = float(np.sqrt(np.sum(weights * (group - center) ** 2) / np.sum(weights)))
            candidates.append({"y": center, "spread": max(0.45, spread),
                               "strength": float(np.mean(weights)), "area": float(np.sum(weights))})
        candidates.sort(key=lambda item: item["area"], reverse=True)
        columns[x] = candidates[:8]
    return columns


def _trace_dp(columns: dict[int, list[dict[str, float]]], width: int,
              seed: tuple[int, float] | None = None) -> list[dict[str, float]]:
    xs = sorted(columns)
    if not xs:
        return []
    if seed is not None:
        xs = [x for x in xs if x >= seed[0]]
    if not xs:
        return []
    states: dict[int, list[dict[str, Any]]] = {}
    for x in xs:
        current = []
        for node in columns[x]:
            own = -2.8 * node["strength"] - 0.015 * min(node["area"], 24.0)
            if seed is not None and x == seed[0]:
                if abs(node["y"] - seed[1]) > 2.0:
                    continue
                current.append({"cost": own, "parent": None, **node})
                continue
            best: dict[str, Any] | None = None
            for previous_x in reversed(xs):
                if previous_x >= x:
                    continue
                gap = x - previous_x
                if gap > 40:
                    break
                for previous_index, previous in enumerate(states.get(previous_x, [])):
                    dy = node["y"] - previous["y"]
                    transition = 0.006 * gap + 0.030 * abs(dy) + 0.003 * dy * dy / max(gap, 1)
                    cost = previous["cost"] + own + transition
                    if best is None or cost < best["cost"]:
                        best = {"cost": cost, "parent": (previous_x, previous_index), **node}
            if best is None:
                best = {"cost": own + 0.001 * x, "parent": None, **node}
            current.append(best)
        states[x] = current
        if not current:
            states.pop(x, None)
    if not states:
        return []
    end_x = min(states, key=lambda x: min(state["cost"] + 0.001 * (width - 1 - x) for state in states[x]))
    end_index = min(range(len(states[end_x])), key=lambda index: states[end_x][index]["cost"])
    path = []
    cursor: tuple[int, int] | None = (end_x, end_index)
    while cursor is not None:
        x, index = cursor
        state = states[x][index]
        path.append({"x_px": float(x), "y_px": float(state["y"]), "spread": float(state["spread"]),
                     "strength": float(state["strength"])})
        cursor = state["parent"]
    path.reverse()
    return path


def path_metrics(path: list[dict[str, float]], width: int) -> dict[str, Any]:
    if not path:
        return {"points": 0, "supported_columns": 0, "span_fraction": 0.0, "column_fraction": 0.0,
                "continuity": 0.0, "median_spread_pixels": 0.0}
    span = path[-1]["x_px"] - path[0]["x_px"] + 1
    return {
        "points": len(path), "supported_columns": len(path), "span_fraction": float(span / width),
        "column_fraction": float(len(path) / width), "continuity": float(len(path) / max(span, 1.0)),
        "median_spread_pixels": float(np.median([point["spread"] for point in path])),
    }


def _deduplicate_paths(paths: list[list[dict[str, float]]]) -> list[list[dict[str, float]]]:
    result = []
    for path in paths:
        if len(path) < 3:
            continue
        duplicate = False
        for other in result:
            sample = np.linspace(0, len(other) - 1, min(40, len(path))).astype(int)
            differences = []
            for fraction in np.linspace(0, 1, min(40, len(path))):
                x = path[0]["x_px"] + fraction * (path[-1]["x_px"] - path[0]["x_px"])
                ox = np.array([point["x_px"] for point in other])
                oy = np.array([point["y_px"] for point in other])
                differences.append(abs(float(np.interp(x, ox, oy)) - float(np.interp(x, [p["x_px"] for p in path], [p["y_px"] for p in path]))))
            if float(np.mean(differences)) < 2.0:
                duplicate = True
                break
        if not duplicate:
            result.append(path)
    return result


def extract_line_paths(support: np.ndarray, count: int = 1) -> tuple[list[list[dict[str, float]]], list[dict[str, Any]]]:
    width = support.shape[1]
    columns = column_candidates(support)
    if not columns:
        return [], [{"reason": "no color-supported pixels"}]
    paths: list[list[dict[str, float]]] = []
    if count == 1:
        path = _trace_dp(columns, width)
        if path:
            paths.append(path)
    else:
        leftmost = min(columns)
        seeds = columns[leftmost][:max(count, 4)]
        for node in seeds:
            path = _trace_dp(columns, width, (leftmost, node["y"]))
            if path:
                paths.append(path)
        paths = _deduplicate_paths(paths)
        # If a line does not reach the left edge, recover remaining evidence by
        # removing already assigned corridors and tracing the residual support.
        residual = support.copy()
        for path in paths:
            for point in path:
                x = int(point["x_px"])
                y = int(round(point["y_px"]))
                radius = max(2, int(math.ceil(point["spread"] + 1)))
                residual[max(0, y - radius):min(residual.shape[0], y + radius + 1), x] = 0.0
        while len(paths) < count:
            extra_columns = column_candidates(residual)
            path = _trace_dp(extra_columns, width) if extra_columns else []
            if not path:
                break
            paths.append(path)
            for point in path:
                x = int(point["x_px"])
                y = int(round(point["y_px"]))
                radius = max(2, int(math.ceil(point["spread"] + 1)))
                residual[max(0, y - radius):min(residual.shape[0], y + radius + 1), x] = 0.0
        paths = sorted(paths, key=lambda path: path_metrics(path, width)["continuity"], reverse=True)[:count]
    reports = [path_metrics(path, width) for path in paths]
    return paths, reports


def simplify_path(points: list[dict[str, float]], epsilon: float = 0.45) -> list[dict[str, float]]:
    if len(points) <= 2:
        return points
    coordinates = np.array([[point["x_px"], point["y_px"]] for point in points])
    a, b = coordinates[0], coordinates[-1]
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
    left = simplify_path(points[:index + 1], epsilon)
    right = simplify_path(points[index:], epsilon)
    return left[:-1] + right


def split_path(points: list[dict[str, float]], max_gap: int = 2) -> list[list[dict[str, float]]]:
    if not points:
        return []
    segments = []
    current = [points[0]]
    for point in points[1:]:
        if point["x_px"] - current[-1]["x_px"] > max_gap:
            if len(current) >= 2:
                segments.append(simplify_path(current))
            current = [point]
        else:
            current.append(point)
    if len(current) >= 2:
        segments.append(simplify_path(current))
    return segments


def detect_error_bars(support: np.ndarray) -> tuple[list[dict[str, float]], np.ndarray]:
    """Find straight vertical stems with horizontal caps and remove their pixels."""
    binary = support > 0.20
    height, width = binary.shape
    candidates = []
    for x in range(2, width - 2):
        ys = np.flatnonzero(binary[:, x])
        if not ys.size:
            continue
        runs = np.split(ys, np.flatnonzero(np.diff(ys) > 1) + 1)
        for run in runs:
            if len(run) < 12:
                continue
            top, bottom = int(run[0]), int(run[-1])
            if top < 2 or bottom > height - 3:
                continue
            top_cap = int(np.count_nonzero(binary[max(0, top - 1):top + 2, max(0, x - 5):min(width, x + 6)]))
            bottom_cap = int(np.count_nonzero(binary[max(0, bottom - 1):bottom + 2, max(0, x - 5):min(width, x + 6)]))
            if top_cap >= 4 and bottom_cap >= 4:
                top_rows = range(max(0, top - 3), min(height, top + 5))
                bottom_rows = range(max(0, bottom - 3), min(height, bottom + 5))
                top = max(top_rows, key=lambda row: int(np.count_nonzero(binary[row, max(0, x - 6):min(width, x + 7)])))
                bottom = max(bottom_rows, key=lambda row: int(np.count_nonzero(binary[row, max(0, x - 6):min(width, x + 7)])))
                if bottom - top < 8:
                    continue
                top_cap = int(np.count_nonzero(binary[max(0, top - 1):top + 2, max(0, x - 5):min(width, x + 6)]))
                bottom_cap = int(np.count_nonzero(binary[max(0, bottom - 1):bottom + 2, max(0, x - 5):min(width, x + 6)]))
                candidates.append({"x_px": float(x), "top_px": float(top), "bottom_px": float(bottom),
                                   "cap_score": float(min(top_cap, bottom_cap))})
    # One representative per physical stem; antialiasing often yields 2-3 columns.
    candidates.sort(key=lambda item: (-item["cap_score"], item["x_px"]))
    selected = []
    for candidate in candidates:
        if any(abs(candidate["x_px"] - other["x_px"]) <= 3 and
               abs(candidate["top_px"] - other["top_px"]) <= 3 and
               abs(candidate["bottom_px"] - other["bottom_px"]) <= 3 for other in selected):
            continue
        selected.append(candidate)
    cleaned = support.copy()
    for item in selected:
        x = int(round(item["x_px"]))
        top = int(round(item["top_px"]))
        bottom = int(round(item["bottom_px"]))
        cleaned[max(0, top - 2):min(height, bottom + 3), max(0, x - 6):min(width, x + 7)] = 0.0
    selected.sort(key=lambda item: item["x_px"])
    return selected, cleaned


def attach_error_bars(paths: list[list[dict[str, float]]], stems: list[dict[str, float]]) -> dict[int, list[dict[str, float]]]:
    attached: dict[int, list[dict[str, float]]] = defaultdict(list)
    for stem in stems:
        best: tuple[float, int, int] | None = None
        for path_index, path in enumerate(paths):
            for point_index, point in enumerate(path):
                distance = abs(point["x_px"] - stem["x_px"])
                if distance <= 12.0 and (best is None or distance < best[0]):
                    best = (distance, path_index, point_index)
        if best is not None:
            attached[(best[1], best[2])].append(stem)
    return attached


def extract_bars(support: np.ndarray, baseline_pixel: float) -> tuple[list[dict[str, float]], dict[str, Any]]:
    active = np.flatnonzero(np.count_nonzero(support > 0.22, axis=0) >= 2)
    if not active.size:
        return [], {"bar_count": 0, "reason": "no bar-colored columns"}
    groups = np.split(active, np.flatnonzero(np.diff(active) > 2) + 1)
    candidates = []
    for group in groups:
        if len(group) < 2:
            continue
        region = support[:, group]
        counts = np.count_nonzero(region > 0.22, axis=1)
        rows = np.flatnonzero(counts >= max(2, len(group) // 4))
        if not rows.size:
            continue
        bands = np.split(rows, np.flatnonzero(np.diff(rows) > 2) + 1)
        for band in bands:
            if not len(band):
                continue
            top, bottom = float(band[0]), float(band[-1])
            distance = min(abs(top - baseline_pixel), abs(bottom - baseline_pixel))
            candidates.append({"x_px": float(np.mean(group)), "top_px": top, "bottom_px": bottom,
                               "width_px": float(len(group)), "baseline_distance": float(distance),
                               "strength": float(np.mean(region[region > 0.22]))})
    anchored = [item for item in candidates if item["baseline_distance"] <= 4.5]
    # If several row bands belong to one column group, retain the baseline-anchored
    # band with greatest colored area rather than legend/error-bar fragments.
    by_center: dict[float, dict[str, float]] = {}
    for item in sorted(anchored, key=lambda value: (-value["strength"], value["baseline_distance"])):
        key = round(item["x_px"], 1)
        by_center.setdefault(key, item)
    bars = sorted(by_center.values(), key=lambda item: item["x_px"])
    for bar in bars:
        top_distance = abs(bar["top_px"] - baseline_pixel)
        bottom_distance = abs(bar["bottom_px"] - baseline_pixel)
        bar["value_edge"] = "bottom" if top_distance < bottom_distance else "top"
        bar["value_px"] = bar["bottom_px"] if bar["value_edge"] == "bottom" else bar["top_px"]
    return bars, {"bar_count": len(bars), "candidate_groups": len(groups),
                  "non_baseline_candidates_rejected": len(candidates) - len(anchored)}
