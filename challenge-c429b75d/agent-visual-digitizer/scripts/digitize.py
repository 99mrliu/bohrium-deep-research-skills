#!/usr/bin/env python3
"""Compile an Agent-reviewed chart estimate into CSV, SVG and result JSON.

This program deliberately performs no raster recognition.  It requires an
Agent-authored agent_review.json bound to the input image by SHA256.
"""
from __future__ import annotations

import argparse
import csv
import hashlib
import json
import math
import os
import shutil
import struct
import sys
from pathlib import Path
from typing import Any


GENERATED = (
    "data.csv", "figure.svg", "result.json", "agent_review.json",
    "calibration.json", "recovery_qc.json", "uncertainty.json",
    "style.json", "svg_manifest.json",
)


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
        result = float(str(value).strip().replace(",", ""))
        return result if math.isfinite(result) else None
    except (TypeError, ValueError):
        return None


def image_dimensions(path: Path) -> tuple[int, int]:
    data = path.read_bytes()
    if data.startswith(b"\x89PNG\r\n\x1a\n") and len(data) >= 24 and data[12:16] == b"IHDR":
        return struct.unpack(">II", data[16:24])
    if data.startswith(b"\xff\xd8"):
        offset = 2
        sof = {0xC0, 0xC1, 0xC2, 0xC3, 0xC5, 0xC6, 0xC7, 0xC9, 0xCA, 0xCB, 0xCD, 0xCE, 0xCF}
        while offset + 4 <= len(data):
            if data[offset] != 0xFF:
                offset += 1
                continue
            while offset < len(data) and data[offset] == 0xFF:
                offset += 1
            if offset >= len(data):
                break
            marker = data[offset]
            offset += 1
            if marker in (0xD8, 0xD9) or 0xD0 <= marker <= 0xD7:
                continue
            if offset + 2 > len(data):
                break
            length = struct.unpack(">H", data[offset:offset + 2])[0]
            if marker in sof and length >= 7 and offset + 7 <= len(data):
                height, width = struct.unpack(">HH", data[offset + 3:offset + 7])
                return width, height
            offset += length
    raise ValueError("unsupported or malformed PNG/JPG image")


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for block in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def read_context(meta_path: Path) -> tuple[dict[str, Any], Any]:
    meta = load_json(meta_path)
    if not isinstance(meta, dict):
        raise ValueError("meta.json must contain a JSON object")
    case: dict[str, Any] = {}
    contract: Any = None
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
        if contract is not None:
            break
    if isinstance(contract, str):
        contract = load_json((meta_path.parent / contract).resolve())
    if contract is None:
        contract = meta.get("output_contract", meta.get("result_contract"))
    merged = {**case, **meta}
    if contract is not None:
        merged["output_contract"] = contract
    return merged, contract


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
    }


CSS_COLORS = {
    "black": "#000000", "white": "#ffffff", "red": "#ff0000", "green": "#008000",
    "blue": "#0000ff", "orange": "#ffa500", "purple": "#800080", "gray": "#808080",
    "grey": "#808080", "brown": "#a52a2a", "pink": "#ffc0cb", "cyan": "#00ffff",
    "magenta": "#ff00ff", "yellow": "#ffff00", "navy": "#000080", "teal": "#008080",
    "tab:blue": "#1f77b4", "tab:orange": "#ff7f0e", "tab:green": "#2ca02c",
    "tab:red": "#d62728", "tab:purple": "#9467bd", "tab:brown": "#8c564b",
    "tab:pink": "#e377c2", "tab:gray": "#7f7f7f", "tab:grey": "#7f7f7f",
    "tab:olive": "#bcbd22", "tab:cyan": "#17becf",
}


def parse_color(value: Any) -> str:
    if isinstance(value, (list, tuple)) and len(value) >= 3:
        channels = [number(item) for item in value[:3]]
        if any(item is None for item in channels):
            raise ValueError("invalid RGB color")
        scale = 255.0 if max(channels) > 1.0 else 1.0
        rgb = [max(0, min(255, round(item * scale))) for item in channels]
        return "#%02x%02x%02x" % tuple(rgb)
    text = str(value).strip().lower()
    text = CSS_COLORS.get(text, text)
    if text.startswith("#") and len(text) == 7:
        int(text[1:], 16)
        return text
    if text.startswith("#") and len(text) == 4:
        return "#" + "".join(char * 2 for char in text[1:])
    raise ValueError(f"unsupported color: {value!r}")


def parse_series(meta: dict[str, Any]) -> list[dict[str, Any]]:
    raw = first(meta, ("series", "curves", "data_series", "lines"), [])
    if isinstance(raw, dict):
        raw = [dict(value, name=name) if isinstance(value, dict) else {"name": name, "color": value}
               for name, value in raw.items()]
    if not isinstance(raw, list) or not raw:
        raise ValueError("meta.json must declare at least one series")
    result: list[dict[str, Any]] = []
    names: set[str] = set()
    for index, item in enumerate(raw, 1):
        if not isinstance(item, dict):
            raise ValueError(f"series {index} must be an object")
        name = str(first(item, ("name", "label", "id"), f"series_{index}"))
        if name in names:
            raise ValueError(f"duplicate series name: {name}")
        names.add(name)
        color_value = first(item, ("color", "colour", "line_color", "fill_color", "stroke"))
        if color_value is None:
            raise ValueError(f"series {name!r} lacks color")
        kind = str(first(item, ("type", "kind", "chart_type", "plot_type"), meta.get("chart_type", "line"))).lower()
        result.append({
            "name": name,
            "color": parse_color(color_value),
            "kind": "bar" if "bar" in kind else "line",
            "baseline": number(first(item, ("baseline", "base"), 0.0)) or 0.0,
            "linestyle": str(first(item, ("linestyle", "line_style", "style"), "-")),
        })
    return result


def locate_review(image: Path, meta_path: Path, output: Path, meta: dict[str, Any]) -> Path:
    candidates: list[Path] = []
    environment = os.environ.get("DIGITIZE_AGENT_REVIEW")
    if environment:
        candidates.append(Path(environment))
    configured = first(meta, ("agent_review_file", "reviewed_calibration_file"))
    if isinstance(configured, str):
        candidates.append(meta_path.parent / configured)
    candidates.extend((
        output / "agent_review.json", image.parent / "agent_review.json",
        meta_path.parent / "agent_review.json", Path("/app/work/agent_review.json"),
    ))
    seen: set[Path] = set()
    for candidate in candidates:
        resolved = candidate.resolve()
        if resolved not in seen and resolved.is_file():
            return resolved
        seen.add(resolved)
    raise ValueError("Agent review required: create agent_review.json after visually reading the image; automatic raster recognition is intentionally unsupported")


def normalize_box(value: Any, width: int, height: int) -> list[float]:
    if isinstance(value, dict):
        value = first(value, ("pixels", "bbox", "box", "values"))
    if not isinstance(value, (list, tuple)) or len(value) != 4:
        raise ValueError("agent_review.plot_box must be [left, top, right, bottom] in pixels")
    box = [number(item) for item in value]
    if any(item is None for item in box):
        raise ValueError("plot_box values must be numeric")
    left, top, right, bottom = [float(item) for item in box]
    if not (0 <= left < right <= width and 0 <= top < bottom <= height):
        raise ValueError("plot_box is outside the image or inverted")
    return [left, top, right, bottom]


def reviewed_ticks(review: dict[str, Any], letter: str) -> list[tuple[float, float]]:
    axes = review.get("axes", {})
    raw = axes.get(letter, {}).get("ticks") if isinstance(axes, dict) else None
    if raw is None:
        raw = review.get(f"{letter}_ticks", [])
    if not isinstance(raw, list):
        raise ValueError(f"agent_review {letter}.ticks must be a list")
    pairs: list[tuple[float, float]] = []
    for item in raw:
        if isinstance(item, dict):
            value = number(first(item, ("value", "data")))
            pixel = number(first(item, ("pixel", "px", "position")))
        elif isinstance(item, (list, tuple)) and len(item) == 2:
            value, pixel = number(item[0]), number(item[1])
        else:
            raise ValueError(f"invalid {letter} tick: {item!r}")
        if value is None or pixel is None:
            raise ValueError(f"invalid {letter} tick: {item!r}")
        pairs.append((value, pixel))
    if len(pairs) < 2 or len({item[0] for item in pairs}) < 2 or len({item[1] for item in pairs}) < 2:
        raise ValueError(f"{letter} calibration needs at least two distinct value/pixel ticks")
    return sorted(pairs)


def fit_axis(axis: dict[str, Any], pairs: list[tuple[float, float]], letter: str) -> dict[str, Any]:
    values = [item[0] for item in pairs]
    pixels = [item[1] for item in pairs]
    tolerance = max(1e-9, abs(axis["max"] - axis["min"]) * 1e-9)
    if min(values) < axis["min"] - tolerance or max(values) > axis["max"] + tolerance:
        raise ValueError(f"{letter} reviewed ticks lie outside metadata limits")
    if abs(min(values) - axis["min"]) > tolerance or abs(max(values) - axis["max"]) > tolerance:
        raise ValueError(f"{letter} reviewed ticks must include both axis endpoints")
    transformed = [math.log10(value) if axis["scale"] == "log" else value for value in values]
    mean_x = sum(pixels) / len(pixels)
    mean_y = sum(transformed) / len(transformed)
    denominator = sum((pixel - mean_x) ** 2 for pixel in pixels)
    if denominator <= 0:
        raise ValueError(f"{letter} calibration is degenerate")
    slope = sum((pixel - mean_x) * (value - mean_y) for pixel, value in zip(pixels, transformed)) / denominator
    intercept = mean_y - slope * mean_x
    if not math.isfinite(slope) or abs(slope) < 1e-15:
        raise ValueError(f"{letter} calibration is degenerate")
    if (letter == "x" and slope <= 0) or (letter == "y" and slope >= 0):
        raise ValueError(f"{letter} calibration has the wrong pixel direction")
    residuals = [value - (slope * pixel + intercept) for pixel, value in zip(pixels, transformed)]
    rms = math.sqrt(sum(item * item for item in residuals) / len(residuals)) / abs(slope)
    return {
        "scale": axis["scale"], "slope": slope, "intercept": intercept,
        "tick_values": values, "tick_pixels": pixels, "rms_pixels": rms,
        "source": "agent_review",
    }


def map_value(mapping: dict[str, Any], pixel: float) -> float:
    transformed = mapping["slope"] * pixel + mapping["intercept"]
    return float(10 ** transformed) if mapping["scale"] == "log" else float(transformed)


def map_pixel(mapping: dict[str, Any], value: float) -> float:
    transformed = math.log10(value) if mapping["scale"] == "log" else value
    return float((transformed - mapping["intercept"]) / mapping["slope"])


def review_series(review: dict[str, Any]) -> dict[str, dict[str, Any]]:
    raw = review.get("series", [])
    if isinstance(raw, dict):
        raw = [dict(value, name=name) if isinstance(value, dict) else {"name": name, "points": value}
               for name, value in raw.items()]
    if not isinstance(raw, list):
        raise ValueError("agent_review.series must be a list or object")
    result: dict[str, dict[str, Any]] = {}
    for item in raw:
        if not isinstance(item, dict) or not isinstance(item.get("name"), str):
            raise ValueError("each reviewed series needs a name")
        name = item["name"]
        if name in result:
            raise ValueError(f"duplicate reviewed series: {name}")
        result[name] = item
    return result


def validate_data_point(x: float, y: float, axes: dict[str, Any], series: str) -> None:
    for letter, value in (("x", x), ("y", y)):
        axis = axes[letter]
        tolerance = max(1e-9, abs(axis["max"] - axis["min"]) * 1e-6)
        if value < axis["min"] - tolerance or value > axis["max"] + tolerance:
            raise ValueError(f"{series} {letter} value {value} lies outside axis range")
        if axis["scale"] == "log" and value <= 0:
            raise ValueError(f"{series} {letter} value must be positive on a log axis")


def recover_series(spec: dict[str, Any], item: dict[str, Any], maps: dict[str, Any], axes: dict[str, Any]) -> dict[str, Any]:
    name = spec["name"]
    if spec["kind"] == "bar":
        pixel_bars = item.get("pixel_bars")
        direct_bars = item.get("bars")
        if pixel_bars:
            bars = []
            for bar in pixel_bars:
                x_px = number(bar.get("x_px", bar.get("x")))
                y_px = number(bar.get("value_px", bar.get("y")))
                width_px = number(bar.get("width_px", bar.get("width")))
                if x_px is None or y_px is None or width_px is None or width_px <= 0:
                    raise ValueError(f"invalid reviewed pixel bar for {name}")
                x, y = map_value(maps["x"], x_px), map_value(maps["y"], y_px)
                validate_data_point(x, y, axes, name)
                bars.append({"x": x, "y": y, "width_px": width_px})
            return {"source": "agent_pixel_bars", "bars": bars}
        if direct_bars:
            bars = []
            for bar in direct_bars:
                x, y = number(bar.get("x")), number(bar.get("y"))
                width_px = number(bar.get("width_px"))
                width_data = number(bar.get("width", bar.get("bar_width")))
                if x is None or y is None:
                    raise ValueError(f"invalid reviewed direct bar for {name}")
                if width_px is None:
                    if width_data is None or width_data <= 0:
                        raise ValueError(f"reviewed bar {name} needs positive width_px or width")
                    width_px = abs(map_pixel(maps["x"], x + width_data) - map_pixel(maps["x"], x))
                validate_data_point(x, y, axes, name)
                bars.append({"x": x, "y": y, "width_px": width_px})
            return {"source": "agent_direct_bars", "bars": bars}
        raise ValueError(f"reviewed bar series {name} needs pixel_bars or bars")

    pixel_points = item.get("pixel_points")
    direct_points = item.get("points")
    if pixel_points:
        points = [(map_value(maps["x"], number(point[0])), map_value(maps["y"], number(point[1]))) for point in pixel_points]
        source = "agent_pixel_points"
    elif direct_points:
        points = [(number(point[0]), number(point[1])) for point in direct_points]
        source = "agent_direct_estimates"
    else:
        raise ValueError(f"reviewed line series {name} needs pixel_points or points")
    if len(points) < 2 or any(x is None or y is None or not math.isfinite(x) or not math.isfinite(y) for x, y in points):
        raise ValueError(f"reviewed line series {name} needs at least two finite points")
    for x, y in points:
        validate_data_point(x, y, axes, name)
    if any(points[index][0] < points[index - 1][0] for index in range(1, len(points))):
        raise ValueError(f"reviewed line series {name} points must be ordered by increasing x")
    return {"source": source, "points": points}


def contract_descriptors(raw: Any) -> list[dict[str, Any]]:
    if isinstance(raw, list):
        return [{"name": item, "type": "string", "required": True} if isinstance(item, str) else {**item, "name": str(first(item, ("name", "field", "key", "id")))} for item in raw if isinstance(item, (str, dict))]
    if not isinstance(raw, dict):
        return []
    if "required_fields" in raw:
        return contract_descriptors(raw["required_fields"])
    if "required" in raw and isinstance(raw["required"], list) and "properties" not in raw:
        return contract_descriptors(raw["required"])
    if "properties" in raw:
        required = raw.get("required", [])
        return [{**descriptor, "name": name, "required": name in required} for name, descriptor in raw["properties"].items()]
    for key in ("fields", "outputs"):
        if key in raw:
            return contract_descriptors(raw[key])
    if any(key in raw for key in ("name", "field", "key")) and "type" in raw:
        return [{**raw, "name": str(first(raw, ("name", "field", "key")))}]
    return [{**descriptor, "name": name} if isinstance(descriptor, dict) else {"name": name, "type": descriptor} for name, descriptor in raw.items()]


def make_result(meta: dict[str, Any], contract: Any, status: str, message: str | None = None) -> dict[str, Any]:
    case_id = first(meta, ("case_id", "id"), "standalone")
    result: dict[str, Any] = {
        "case_id": case_id, "status": status, "data_csv": "data.csv", "figure_svg": "figure.svg",
        "artifacts": {"data_csv": "data.csv", "figure_svg": "figure.svg"},
    }
    for field in contract_descriptors(contract):
        name = str(field.get("name", ""))
        if not name:
            continue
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
    if status == "complete":
        missing = [str(field.get("name")) for field in contract_descriptors(contract)
                   if field.get("required", True) and result.get(str(field.get("name"))) in (None, [], {})]
        if missing:
            status = "partial"
            result["status"] = status
            for field in contract_descriptors(contract):
                if "status" in str(field.get("name", "")).lower():
                    result[str(field["name"])] = status
            message = "; ".join(filter(None, [message, "unpopulated required contract fields: " + ", ".join(missing)]))
    if isinstance(contract, dict) and contract.get("additionalProperties") is False:
        allowed = {str(field.get("name")) for field in contract_descriptors(contract)}
        result = {key: value for key, value in result.items() if key in allowed}
    if message:
        if isinstance(contract, dict) and contract.get("additionalProperties") is False and "message" not in {str(field.get("name")) for field in contract_descriptors(contract)}:
            pass
        else:
            result["message"] = message
    return result


def xml_text(value: Any) -> str:
    return (str(value).replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")
            .replace('"', "&quot;").replace("'", "&apos;"))


def write_svg(path: Path, size: tuple[int, int], box: list[float], axes: dict[str, Any], maps: dict[str, Any],
              specs: list[dict[str, Any]], recovered: dict[str, dict[str, Any]], meta: dict[str, Any]) -> dict[str, Any]:
    width, height = size
    left, top, right, bottom = box
    title = str(first(meta, ("title", "figure_title", "name"), ""))
    elements = [
        '<?xml version="1.0" encoding="UTF-8"?>',
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{width}" height="{height}" viewBox="0 0 {width} {height}">',
        '<desc>Agent-reviewed pixel estimates compiled into editable vectors; no source raster embedded.</desc>',
        '<rect x="0" y="0" width="100%" height="100%" fill="white"/>',
        '<g id="axes" class="axes">',
    ]
    if title:
        elements.append(f'<text x="{width / 2:.3f}" y="20" text-anchor="middle" class="title">{xml_text(title)}</text>')
    for x1, y1, x2, y2 in ((left, top, left, bottom), (left, bottom, right, bottom), (right, bottom, right, top), (right, top, left, top)):
        elements.append(f'<line x1="{x1:.3f}" y1="{y1:.3f}" x2="{x2:.3f}" y2="{y2:.3f}" stroke="#333333" stroke-width="1.2"/>')
    for letter in ("x", "y"):
        for value in axes[letter]["values"]:
            pixel = map_pixel(maps[letter], value)
            if letter == "x":
                elements.append(f'<line x1="{pixel:.3f}" y1="{bottom:.3f}" x2="{pixel:.3f}" y2="{bottom + 6:.3f}" stroke="#333333"/>')
                elements.append(f'<text x="{pixel:.3f}" y="{bottom + 22:.3f}" text-anchor="middle" class="tick">{xml_text(format(value, ".6g"))}</text>')
            else:
                elements.append(f'<line x1="{left - 6:.3f}" y1="{pixel:.3f}" x2="{left:.3f}" y2="{pixel:.3f}" stroke="#333333"/>')
                elements.append(f'<text x="{left - 10:.3f}" y="{pixel + 4:.3f}" text-anchor="end" class="tick">{xml_text(format(value, ".6g"))}</text>')
    elements.append(f'<text x="{(left + right) / 2:.3f}" y="{min(height - 5, bottom + 45):.3f}" text-anchor="middle" class="axis-label">{xml_text(axes["x"]["label"])}</text>')
    elements.append(f'<text x="{max(12, left):.3f}" y="{max(12, top - 18):.3f}" class="axis-label">{xml_text(axes["y"]["label"])}</text>')
    elements.append('</g><style>text{font-family:Helvetica,Arial,sans-serif;fill:#222;font-size:12px}.tick{font-size:11px}.axis-label{font-size:13px}.title{font-size:15px}.legend-text{font-size:12px}</style>')
    manifest_series = []
    for index, spec in enumerate(specs, 1):
        group = f"series-{index}"
        dashed = str(spec["linestyle"]).strip().lower() in ("--", "-.", "dashed", "dashdot")
        dash_attr = ' stroke-dasharray="8 6"' if dashed else ""
        elements.append(f'<g id="{group}" data-series="{xml_text(spec["name"])}" data-kind="{spec["kind"]}" data-source="{recovered[spec["name"]]["source"]}">')
        if spec["kind"] == "line":
            points = recovered[spec["name"]]["points"]
            coordinates = " ".join(f"{map_pixel(maps['x'], x):.3f},{map_pixel(maps['y'], y):.3f}" for x, y in points)
            elements.append(f'<path id="{group}-path" class="data-line" d="M {coordinates}" fill="none" stroke="{spec["color"]}" stroke-width="2.5" stroke-linejoin="round" stroke-linecap="round"{dash_attr}/>')
            object_count = 1
        else:
            bars = recovered[spec["name"]]["bars"]
            baseline = spec["baseline"]
            if not axes["y"]["min"] <= baseline <= axes["y"]["max"]:
                baseline = axes["y"]["min"]
            baseline_pixel = map_pixel(maps["y"], baseline)
            for bar_index, bar in enumerate(bars, 1):
                value_pixel = map_pixel(maps["y"], bar["y"])
                y = min(baseline_pixel, value_pixel)
                bar_height = max(1.0, abs(baseline_pixel - value_pixel))
                bar_x = map_pixel(maps["x"], bar["x"]) - bar["width_px"] / 2
                elements.append(f'<rect id="{group}-bar-{bar_index}" class="data-bar" x="{bar_x:.3f}" y="{y:.3f}" width="{bar["width_px"]:.3f}" height="{bar_height:.3f}" fill="{spec["color"]}"/>')
            object_count = len(bars)
        legend_y = min(height - 20, top + 18 + (index - 1) * 22)
        legend_x = max(left + 8, right - 170)
        if spec["kind"] == "line":
            elements.append(f'<line x1="{legend_x:.3f}" y1="{legend_y:.3f}" x2="{legend_x + 24:.3f}" y2="{legend_y:.3f}" stroke="{spec["color"]}" stroke-width="2.5"{dash_attr}/>')
        else:
            elements.append(f'<rect x="{legend_x:.3f}" y="{legend_y - 7:.3f}" width="24" height="10" fill="{spec["color"]}"/>')
        elements.append(f'<text x="{legend_x + 30:.3f}" y="{legend_y + 4:.3f}" class="legend-text">{xml_text(spec["name"])}</text>')
        elements.append('</g>')
        manifest_series.append({"name": spec["name"], "group_id": group, "vector_objects": object_count, "source": recovered[spec["name"]]["source"]})
    elements.append('</svg>')
    path.write_text("\n".join(elements) + "\n", encoding="utf-8")
    return {"live_text": True, "embedded_raster": False, "series": manifest_series}


def execute(image_path: Path, meta_path: Path, output: Path) -> int:
    output.mkdir(parents=True, exist_ok=True)
    for name in GENERATED:
        (output / name).unlink(missing_ok=True)
    meta, contract = read_context(meta_path)
    axes = {"x": parse_axis(meta, "x"), "y": parse_axis(meta, "y")}
    specs = parse_series(meta)
    review_path = locate_review(image_path, meta_path, output, meta)
    review = load_json(review_path)
    if not isinstance(review, dict) or review.get("schema_version") != 1:
        raise ValueError("agent_review.json must be an object with schema_version=1")
    actual_sha = sha256(image_path)
    if review.get("image_sha256") != actual_sha:
        raise ValueError("agent_review image_sha256 does not match the input image")
    actual_size = image_dimensions(image_path)
    if review.get("image_size") != list(actual_size):
        raise ValueError("agent_review image_size does not match the input image")
    reviewer = str(review.get("reviewed_by", "")).strip()
    notes = review.get("visual_notes")
    if not reviewer or reviewer.upper().startswith("TODO"):
        raise ValueError("agent_review.reviewed_by must identify the reviewing Agent")
    if not isinstance(notes, str) or len(notes.strip()) < 12 or "TODO" in notes.upper():
        raise ValueError("agent_review.visual_notes must describe what the Agent actually saw")
    box = normalize_box(review.get("plot_box"), *actual_size)
    maps = {
        "x": fit_axis(axes["x"], reviewed_ticks(review, "x"), "x"),
        "y": fit_axis(axes["y"], reviewed_ticks(review, "y"), "y"),
    }
    reviewed = review_series(review)
    unknown = sorted(set(reviewed) - {spec["name"] for spec in specs})
    if unknown:
        raise ValueError("reviewed series not declared in meta: " + ", ".join(unknown))
    recovered: dict[str, dict[str, Any]] = {}
    rows: list[tuple[str, float, float]] = []
    series_reports = []
    for spec in specs:
        if spec["name"] not in reviewed:
            raise ValueError(f"missing Agent-reviewed series: {spec['name']}")
        item = recover_series(spec, reviewed[spec["name"]], maps, axes)
        recovered[spec["name"]] = item
        points = item.get("points", item.get("bars", []))
        for point in points:
            if isinstance(point, dict):
                rows.append((spec["name"], point["x"], point["y"]))
            else:
                rows.append((spec["name"], point[0], point[1]))
        series_reports.append({"series": spec["name"], "kind": spec["kind"], "rows": len(points), "source": item["source"]})
    with (output / "data.csv").open("w", encoding="utf-8", newline="") as handle:
        writer = csv.writer(handle, lineterminator="\n")
        writer.writerow(["series", "x", "y"])
        for series, x, y in rows:
            writer.writerow([series, format(x, ".12g"), format(y, ".12g")])
    shutil.copyfile(review_path, output / "agent_review.json")
    calibration = {
        "image": {"path": image_path.name, "width": actual_size[0], "height": actual_size[1], "sha256": actual_sha},
        "plot_box_pixels": {"left": box[0], "top": box[1], "right": box[2], "bottom": box[3]},
        "provenance": {"source": "agent_review", "path": review_path.name, "image_sha256": actual_sha,
                       "reviewed_by": reviewer, "visual_notes": notes},
        "x": maps["x"], "y": maps["y"],
        "interpretation": "Agent-reviewed estimates of visible marks, not original measurements.",
    }
    manifest = write_svg(output / "figure.svg", actual_size, box, axes, maps, specs, recovered, meta)
    uncertainty = {
        "schema": "agent-review-uncertainty/v1",
        "method": "Uncertainty derives from Agent reading precision and reviewed tick residuals; no raster algorithm is used.",
        "series": [{"series": spec["name"], "rows": report["rows"], "source": report["source"],
                    "x_half_pixel": abs(1.0 / maps["x"]["slope"]),
                    "y_half_pixel": abs(1.0 / maps["y"]["slope"])} for spec, report in zip(specs, series_reports)],
        "limitations": ["Estimates are not original measurements.", "Occluded or indistinguishable marks cannot be uniquely recovered."],
    }
    qc = {"status": "complete", "series": series_reports, "failures": [],
          "checks": {"csv_header": True, "svg_live_text": True, "embedded_raster": False,
                     "agent_review_required": True, "image_sha256_verified": True},
          "visual_review": {"reviewed_by": reviewer, "notes": notes}}
    style = {"axes": {letter: axes[letter]["label"] for letter in axes},
             "series": {spec["name"]: {"color": spec["color"], "kind": spec["kind"]} for spec in specs}}
    dump_json(output / "calibration.json", calibration)
    dump_json(output / "recovery_qc.json", qc)
    dump_json(output / "uncertainty.json", uncertainty)
    dump_json(output / "style.json", style)
    dump_json(output / "svg_manifest.json", manifest)
    result = make_result(meta, contract, "complete")
    dump_json(output / "result.json", result)
    return 0 if result.get("status", "complete") == "complete" else 2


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
        for name in GENERATED:
            if name != "result.json":
                (args.output / name).unlink(missing_ok=True)
        try:
            meta, contract = read_context(args.meta)
        except Exception:
            meta, contract = {}, None
        message = f"{type(exc).__name__}: {exc}"
        for directory in (args.image.parent, args.meta.parent):
            message = message.replace(str(directory), ".")
        dump_json(args.output / "result.json", make_result(meta, contract, "failed", message))
        print(f"digitize.py: {type(exc).__name__}: {exc}", file=sys.stderr)
        return 3


if __name__ == "__main__":
    raise SystemExit(main())
