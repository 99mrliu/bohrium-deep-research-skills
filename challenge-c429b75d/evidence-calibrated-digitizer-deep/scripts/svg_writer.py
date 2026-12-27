#!/usr/bin/env python3
"""Deterministic semantic SVG writer with live text and data-bound vectors."""
from __future__ import annotations

import html
import json
from pathlib import Path
from typing import Any

from chart_model import AxisMap


def fmt(value: float) -> str:
    return format(float(value), ".6f").rstrip("0").rstrip(".")


def esc(value: Any) -> str:
    return html.escape(str(value), quote=True)


def write_svg(destination: Path, image_size: tuple[int, int], frame: list[float],
              axes: dict[str, AxisMap], series: list[dict[str, Any]],
              traces: dict[str, list[list[dict[str, float]]]],
              bars: dict[str, list[dict[str, float]]],
              uncertainty: dict[str, Any], meta: dict[str, Any]) -> dict[str, Any]:
    width, height = image_size
    left, top, right, bottom = frame
    x_axis, y_axis = axes["x"].axis, axes["y"].axis
    grid_setting = meta.get("grid", True)
    if isinstance(grid_setting, dict):
        x_grid = bool(grid_setting.get("x", grid_setting.get("enabled", False)))
        y_grid = bool(grid_setting.get("y", grid_setting.get("enabled", False)))
    else:
        x_grid = y_grid = bool(grid_setting)
    legend_setting = meta.get("legend", meta.get("legend_loc", {"loc": "upper right"}))
    if isinstance(legend_setting, str):
        legend_location = legend_setting.lower()
    elif isinstance(legend_setting, dict):
        legend_location = str(legend_setting.get("loc", legend_setting.get("location", "upper right"))).lower()
    else:
        legend_location = "upper right"
    svg = [
        '<svg xmlns="http://www.w3.org/2000/svg" width="%d" height="%d" viewBox="0 0 %d %d" role="img" aria-label="Editable scientific chart reconstruction">' % (width, height, width, height),
        '<title>Editable scientific chart reconstruction</title>',
        '<desc>Pixel-estimated data, not original measurements. Labels are live text; curves, bars and error bars are SVG vectors. No source raster is embedded.</desc>',
        '<style>text{font-family:Helvetica,Arial,sans-serif;fill:#222;font-size:12px}.tick{font-size:11px}.axis-label{font-size:13px}.note{font-size:10px;fill:#555}.grid{stroke:#e2e2e2;stroke-width:1}.spine{stroke:#333;stroke-width:1.2}.data-line{fill:none;stroke-linejoin:round;stroke-linecap:round}.error-bar{stroke-width:1.2;fill:none}</style>',
        '<rect id="canvas-background" x="0" y="0" width="%d" height="%d" fill="white"/>' % (width, height),
        '<g id="coordinate-system">',
    ]
    for value, pixel, label in zip(x_axis["values"], axes["x"].pixels, x_axis["tick_labels"]):
        if x_grid:
            svg.append('<line class="grid" x1="%s" y1="%s" x2="%s" y2="%s"/>' % (fmt(pixel), fmt(top), fmt(pixel), fmt(bottom)))
        svg.append('<line class="spine" x1="%s" y1="%s" x2="%s" y2="%s"/>' % (fmt(pixel), fmt(bottom), fmt(pixel), fmt(bottom + 5)))
        svg.append('<text class="tick" text-anchor="middle" x="%s" y="%s">%s</text>' % (fmt(pixel), fmt(min(height - 22, bottom + 20)), esc(label)))
    for value, pixel, label in zip(y_axis["values"], axes["y"].pixels, y_axis["tick_labels"]):
        if y_grid:
            svg.append('<line class="grid" x1="%s" y1="%s" x2="%s" y2="%s"/>' % (fmt(left), fmt(pixel), fmt(right), fmt(pixel)))
        svg.append('<line class="spine" x1="%s" y1="%s" x2="%s" y2="%s"/>' % (fmt(left - 5), fmt(pixel), fmt(left), fmt(pixel)))
        svg.append('<text class="tick" text-anchor="end" x="%s" y="%s">%s</text>' % (fmt(left - 8), fmt(pixel + 4), esc(label)))
    svg.extend([
        '<rect id="plot-frame" x="%s" y="%s" width="%s" height="%s" fill="none" class="spine"/>' % (fmt(left), fmt(top), fmt(right - left), fmt(bottom - top)),
        '</g>',
        '<text id="x-axis-label" class="axis-label" text-anchor="middle" x="%s" y="%s">%s</text>' % (fmt((left + right) / 2), fmt(min(height - 25, bottom + 43)), esc(x_axis["label"])),
        '<text id="y-axis-label" class="axis-label" text-anchor="middle" x="%s" y="%s" transform="rotate(-90 %s %s)">%s</text>' % (fmt(max(13, left - 45)), fmt((top + bottom) / 2), fmt(max(13, left - 45)), fmt((top + bottom) / 2), esc(y_axis["label"])),
    ])
    manifest: dict[str, Any] = {"schema": "semantic-svg-manifest/v2", "canvas": {"width": width, "height": height},
                                "frame": frame, "series": [], "text_ids": ["x-axis-label", "y-axis-label"],
                                "embedded_raster": False, "live_text": True}
    style: dict[str, Any] = {"schema": "plot-style-tokens/v2", "font_family": "Helvetica, Arial, sans-serif",
                             "colors": {"foreground": "#222222", "grid": "#e2e2e2", "background": "#ffffff"},
                             "axes": {"x": x_axis["label"], "y": y_axis["label"]}, "series": {}}
    for series_index, item in enumerate(series, 1):
        name, kind, color = item["name"], item["kind"], item["color"]
        group_id = "series-%03d" % series_index
        entry = {"id": group_id, "name": name, "kind": kind, "objects": [], "data_rows": 0}
        style["series"][name] = {"color": color, "element_id": group_id,
                                 "linestyle": item.get("linestyle", "-"), "marker": item.get("marker")}
        svg.append('<g id="%s" data-series="%s" data-kind="%s">' % (group_id, esc(name), kind))
        if kind == "line":
            dash = {"--": "7 5", ":": "2 4", "-.": "7 4 2 4"}.get(item.get("linestyle"), "")
            dash_attribute = ' stroke-dasharray="%s"' % dash if dash else ""
            for segment_index, points in enumerate(traces.get(name, []), 1):
                if len(points) < 2:
                    continue
                d = "M " + " L ".join("%s %s" % (fmt(point["x_px"]), fmt(point["y_px"])) for point in points)
                object_id = "%s-path-%03d" % (group_id, segment_index)
                svg.append('<path id="%s" class="data-line" d="%s" stroke="%s" stroke-width="2"%s data-series="%s" data-rows="%d"/>' %
                           (object_id, d, esc(color), dash_attribute, esc(name), len(points)))
                entry["objects"].append(object_id)
                entry["data_rows"] += len(points)
            error_items = uncertainty.get("series", [])
            series_uncertainty = next((value for value in error_items if value["series"] == name), {"error_bars": []})
            for error_index, error in enumerate(series_uncertainty.get("error_bars", []), 1):
                x = error["x_px"]
                low, high = error["lower_px"], error["upper_px"]
                stem_id = "%s-error-stem-%03d" % (group_id, error_index)
                svg.append('<line id="%s" class="error-bar" x1="%s" y1="%s" x2="%s" y2="%s" stroke="%s" data-series="%s" data-x="%s" data-y-lower="%s" data-y-upper="%s"/>' %
                           (stem_id, fmt(x), fmt(low), fmt(x), fmt(high), esc(color), esc(name), fmt(error["x"]), fmt(error["y_lower"]), fmt(error["y_upper"])))
                entry["objects"].append(stem_id)
                for suffix, yy in (("lower", low), ("upper", high)):
                    cap_id = "%s-error-%s-cap-%03d" % (group_id, suffix, error_index)
                    svg.append('<line id="%s" class="error-bar" x1="%s" y1="%s" x2="%s" y2="%s" stroke="%s" data-series="%s"/>' %
                               (cap_id, fmt(x - 5), fmt(yy), fmt(x + 5), fmt(yy), esc(color), esc(name)))
                    entry["objects"].append(cap_id)
        else:
            for bar_index, bar in enumerate(sorted(bars.get(name, []), key=lambda value: value["x"]), 1):
                center = bar["x_px"]
                value_pixel = bar["value_px"]
                baseline_pixel = bar["baseline_pixel"]
                half = bar["width_px"] / 2.0
                object_id = "%s-bar-%03d" % (group_id, bar_index)
                svg.append('<rect id="%s" x="%s" y="%s" width="%s" height="%s" fill="%s" data-series="%s" data-x="%s" data-y="%s"/>' %
                           (object_id, fmt(center - half), fmt(min(value_pixel, baseline_pixel)), fmt(2 * half),
                            fmt(abs(baseline_pixel - value_pixel)), esc(color), esc(name), fmt(bar["x"]), fmt(bar["y"])))
                entry["objects"].append(object_id)
                entry["data_rows"] += 1
        svg.append('</g>')
        manifest["series"].append(entry)
    if legend_location not in ("none", "false", "off", ""):
        legend_width = max(120, max((len(item["name"]) for item in series), default=4) * 7 + 50)
        legend_height = 12 + 22 * len(series)
        legend_x = left + 12 if "left" in legend_location else right - legend_width - 12
        legend_y = bottom - legend_height - 12 if "lower" in legend_location else top + 12
        svg.append('<g id="legend">')
        svg.append('<rect x="%s" y="%s" width="%s" height="%s" fill="white" fill-opacity="0.92" stroke="#cccccc"/>' %
                   (fmt(legend_x), fmt(legend_y), fmt(legend_width), fmt(legend_height)))
        for index, item in enumerate(series):
            y = legend_y + 20 + 22 * index
            if item["kind"] == "line":
                dash = {"--": "7 5", ":": "2 4", "-.": "7 4 2 4"}.get(item.get("linestyle"), "")
                dash_attribute = ' stroke-dasharray="%s"' % dash if dash else ""
                svg.append('<line x1="%s" y1="%s" x2="%s" y2="%s" stroke="%s" stroke-width="2"%s/>' %
                           (fmt(legend_x + 9), fmt(y - 4), fmt(legend_x + 33), fmt(y - 4), esc(item["color"]), dash_attribute))
            else:
                svg.append('<rect x="%s" y="%s" width="24" height="10" fill="%s"/>' % (fmt(legend_x + 9), fmt(y - 10), esc(item["color"])))
            svg.append('<text x="%s" y="%s">%s</text>' % (fmt(legend_x + 40), fmt(y), esc(item["name"])))
        svg.append('</g>')
    svg.append('<text id="uncertainty-note" class="note" text-anchor="end" x="%s" y="%s">Pixel-estimated data; not original measurements</text>' % (fmt(width - 8), fmt(height - 6)))
    metadata = {"calibration": {"x": axes["x"].report(), "y": axes["y"].report()},
                "uncertainty": uncertainty.get("summary", {}), "source": "digitize.py"}
    svg.append('<metadata id="recovery-metadata">%s</metadata>' % esc(json.dumps(metadata, ensure_ascii=False, separators=(",", ":"))))
    svg.append('</svg>')
    destination.write_text("\n".join(svg) + "\n", encoding="utf-8")
    return manifest
