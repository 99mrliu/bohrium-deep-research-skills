#!/usr/bin/env python3
"""Semantic SVG compiler for recovered chart objects (standard library only)."""
from __future__ import annotations

import html
import json
import math
from pathlib import Path
from typing import Any


def fmt(value: float) -> str:
    return format(float(value), ".6f").rstrip("0").rstrip(".")


def esc(value: Any) -> str:
    return html.escape(str(value), quote=True)


def compile_svg(destination: Path, image_size: tuple[int, int], frame: list[float], axes: dict[str, Any],
                calibrators: dict[str, Any], series: list[dict[str, Any]], traces: dict[str, list[list[dict[str, float]]]],
                bars: dict[str, list[dict[str, float]]], meta: dict[str, Any]) -> tuple[dict[str, Any], dict[str, Any]]:
    width, height = image_size
    left, top, right, bottom = frame
    x_axis, y_axis = axes["x"], axes["y"]
    x_cal, y_cal = calibrators["x"], calibrators["y"]
    grid_setting = meta.get("grid", False)
    if isinstance(grid_setting, dict):
        x_grid = bool(grid_setting.get("x", grid_setting.get("enabled", False)))
        y_grid = bool(grid_setting.get("y", grid_setting.get("enabled", False)))
    else:
        x_grid = y_grid = bool(grid_setting)
    legend_setting = meta.get("legend", meta.get("legend_loc", "upper right"))
    if isinstance(legend_setting, dict):
        legend_setting = legend_setting.get("loc", legend_setting.get("location", "upper right"))
    legend_location = str(legend_setting or "upper right").lower()
    font_family = "Helvetica, Arial, sans-serif"
    svg = [
        '<svg xmlns="http://www.w3.org/2000/svg" width="%d" height="%d" viewBox="0 0 %d %d" role="img" aria-label="Editable reconstruction of a scientific chart">' % (width, height, width, height),
        '<title>Editable chart reconstruction</title>',
        '<desc>All labels are text; every line and bar is a vector object bound to data.csv. No source raster is embedded.</desc>',
        '<style>text{font-family:%s;fill:#222;font-size:12px}.tick{font-size:11px}.axis-label{font-size:13px}.grid{stroke:#dedede;stroke-width:1}.spine{stroke:#333;stroke-width:1.2}.data-line{fill:none;stroke-linejoin:round;stroke-linecap:round}</style>' % font_family,
        '<rect id="canvas-background" x="0" y="0" width="%d" height="%d" fill="white"/>' % (width, height),
        '<g id="coordinate-system">',
    ]
    for value, pixel, label in zip(x_axis["ticks"], x_cal.pixels, x_axis["tick_labels"]):
        if x_grid:
            svg.append('<line class="grid" x1="%s" y1="%s" x2="%s" y2="%s"/>' % (fmt(pixel), fmt(top), fmt(pixel), fmt(bottom)))
        svg.append('<line class="spine" x1="%s" y1="%s" x2="%s" y2="%s"/>' % (fmt(pixel), fmt(bottom), fmt(pixel), fmt(bottom + 5)))
        svg.append('<text class="tick" text-anchor="middle" x="%s" y="%s">%s</text>' % (fmt(pixel), fmt(bottom + 21), esc(label)))
    for value, pixel, label in zip(y_axis["ticks"], y_cal.pixels, y_axis["tick_labels"]):
        if y_grid:
            svg.append('<line class="grid" x1="%s" y1="%s" x2="%s" y2="%s"/>' % (fmt(left), fmt(pixel), fmt(right), fmt(pixel)))
        svg.append('<line class="spine" x1="%s" y1="%s" x2="%s" y2="%s"/>' % (fmt(left - 5), fmt(pixel), fmt(left), fmt(pixel)))
        svg.append('<text class="tick" text-anchor="end" x="%s" y="%s">%s</text>' % (fmt(left - 8), fmt(pixel + 4), esc(label)))
    svg.extend([
        '<rect id="plot-frame" x="%s" y="%s" width="%s" height="%s" fill="none" class="spine"/>' % (fmt(left), fmt(top), fmt(right-left), fmt(bottom-top)),
        '</g>',
        '<text id="x-axis-label" class="axis-label" text-anchor="middle" x="%s" y="%s">%s</text>' % (fmt((left+right)/2), fmt(min(height-10, bottom+47)), esc(x_axis["label"])),
        '<text id="y-axis-label" class="axis-label" text-anchor="middle" x="%s" y="%s" transform="rotate(-90 %s %s)">%s</text>' % (fmt(max(13, left-48)), fmt((top+bottom)/2), fmt(max(13, left-48)), fmt((top+bottom)/2), esc(y_axis["label"])),
    ])
    manifest: dict[str, Any] = {"schema": "semantic-svg-manifest/v1", "canvas": {"width": width, "height": height},
                                "frame": frame, "series": [], "text_ids": ["x-axis-label", "y-axis-label"]}
    style: dict[str, Any] = {"schema": "plot-style-tokens/v1", "font_family": font_family,
                             "colors": {"foreground": "#222222", "grid": "#dedede", "background": "#ffffff"},
                             "axes": {"x": x_axis["label"], "y": y_axis["label"]}, "series": {}}
    for index, item in enumerate(series, 1):
        name, kind, color = item["name"], item["kind"], item["color"]
        group_id = "series-%03d" % index
        entry = {"id": group_id, "name": name, "kind": kind, "objects": []}
        style["series"][name] = {"color": color, "element_id": group_id,
                                 "linestyle": item.get("linestyle", "-"), "marker": item.get("marker")}
        svg.append('<g id="%s" data-series="%s" data-kind="%s">' % (group_id, esc(name), kind))
        if kind == "line":
            for segment_index, points in enumerate(traces.get(name, []), 1):
                if len(points) < 2:
                    continue
                coordinates = [(float(x_cal.pixel_at(p["x"])), float(y_cal.pixel_at(p["y"]))) for p in points]
                d = "M " + " L ".join("%s %s" % (fmt(x), fmt(y)) for x, y in coordinates)
                object_id = "%s-path-%03d" % (group_id, segment_index)
                dash = {"--": "7 5", ":": "2 4", "-.": "7 4 2 4"}.get(item.get("linestyle"), "")
                dash_attribute = ' stroke-dasharray="%s"' % dash if dash else ""
                svg.append('<path id="%s" class="data-line" d="%s" stroke="%s" stroke-width="2"%s data-series="%s" data-rows="%d"/>' %
                           (object_id, d, esc(color), dash_attribute, esc(name), len(points)))
                entry["objects"].append(object_id)
                if item.get("marker") and str(item["marker"]).lower() not in ("none", ""):
                    stride = max(1, len(coordinates) // 12)
                    for marker_index, (x, y) in enumerate(coordinates[::stride], 1):
                        marker_id = "%s-marker-%03d-%03d" % (group_id, segment_index, marker_index)
                        svg.append('<circle id="%s" cx="%s" cy="%s" r="3" fill="%s" data-series="%s"/>' %
                                   (marker_id, fmt(x), fmt(y), esc(color), esc(name)))
                        entry["objects"].append(marker_id)
        else:
            ordered = sorted(bars.get(name, []), key=lambda bar: bar["x"])
            differences = [b["x"] - a["x"] for a, b in zip(ordered, ordered[1:]) if b["x"] > a["x"]]
            data_width = 0.55 * min(differences) if differences else 0.06 * (x_axis["max"] - x_axis["min"])
            baseline = float(item.get("baseline", 0.0))
            for bar_index, bar in enumerate(ordered, 1):
                center = float(x_cal.pixel_at(bar["x"]))
                value_pixel = float(y_cal.pixel_at(bar["y"]))
                baseline_pixel = float(y_cal.pixel_at(baseline))
                fallback_half_width = abs(float(x_cal.pixel_at(bar["x"] + data_width/2)) - center)
                half_width = float(bar.get("width_px", 2.0 * fallback_half_width)) / 2.0
                object_id = "%s-bar-%03d" % (group_id, bar_index)
                svg.append('<rect id="%s" x="%s" y="%s" width="%s" height="%s" fill="%s" data-series="%s" data-x="%s" data-y="%s"/>' %
                           (object_id, fmt(center-half_width), fmt(min(value_pixel, baseline_pixel)), fmt(2*half_width),
                            fmt(abs(baseline_pixel-value_pixel)), esc(color), esc(name), fmt(bar["x"]), fmt(bar["y"])))
                entry["objects"].append(object_id)
        svg.append('</g>')
        entry["data_rows"] = sum(len(segment) for segment in traces.get(name, [])) if kind == "line" else len(bars.get(name, []))
        manifest["series"].append(entry)
    if legend_location not in ("none", "false", "off"):
        legend_width = max(100, max((len(item["name"]) for item in series), default=4) * 7 + 44)
        legend_height = 12 + 22 * len(series)
        legend_x = left + 12 if "left" in legend_location else right - legend_width - 12
        legend_y = bottom - legend_height - 12 if "lower" in legend_location else top + 12
        svg.append('<g id="legend">')
        svg.append('<rect x="%s" y="%s" width="%s" height="%s" fill="white" fill-opacity="0.88" stroke="#cccccc"/>' %
                   (fmt(legend_x), fmt(legend_y), fmt(legend_width), fmt(legend_height)))
        for index, item in enumerate(series):
            y = legend_y + 20 + 22 * index
            if item["kind"] == "line":
                svg.append('<line x1="%s" y1="%s" x2="%s" y2="%s" stroke="%s" stroke-width="2"/>' %
                           (fmt(legend_x+9), fmt(y-4), fmt(legend_x+33), fmt(y-4), esc(item["color"])))
            else:
                svg.append('<rect x="%s" y="%s" width="24" height="10" fill="%s"/>' % (fmt(legend_x+9), fmt(y-10), esc(item["color"])))
            svg.append('<text x="%s" y="%s">%s</text>' % (fmt(legend_x+40), fmt(y), esc(item["name"])))
        svg.append('</g>')
    svg.append('</svg>')
    destination.write_text("\n".join(svg) + "\n", encoding="utf-8")
    return manifest, style
