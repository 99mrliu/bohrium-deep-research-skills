#!/usr/bin/env python3
"""Render an editable, symbol-based SVG series from one frozen style profile.

All panels share the same typography, palette, stroke language, marker, layout
grid, legend order and canonical asset symbols. Output is deterministic and uses
only the Python standard library.
"""
from __future__ import annotations

import argparse
import copy
import hashlib
import html
import json
import math
import re
import sys
import xml.etree.ElementTree as ET
from pathlib import Path
from typing import Any

from typography import measure_text


SVG_NS = "http://www.w3.org/2000/svg"
ET.register_namespace("", SVG_NS)
Q = lambda tag: f"{{{SVG_NS}}}{tag}"
SAFE_RE = re.compile(r"[^A-Za-z0-9_.-]+")


def load_json(path: Path) -> Any:
    return json.loads(path.read_text(encoding="utf-8"))


def save_json(path: Path, value: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def sha_bytes(value: bytes) -> str:
    return hashlib.sha256(value).hexdigest()


def safe_id(value: str) -> str:
    result = SAFE_RE.sub("-", value).strip("-")
    if not result:
        raise ValueError(f"cannot make SVG id from {value!r}")
    return result


def canonical(value: Any) -> str:
    return json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=False)


def validate_style(style: dict[str, Any]) -> None:
    if style.get("schema_version") != "series-style-config/v2":
        raise ValueError("style schema_version must be series-style-config/v2")
    for key in ("canvas", "typography", "colors", "geometry", "layout", "legend"):
        if not isinstance(style.get(key), dict):
            raise ValueError(f"style requires object {key}")
    if not isinstance(style["legend"].get("order"), list) or not style["legend"]["order"]:
        raise ValueError("legend.order must be a non-empty list")
    family = style["typography"].get("family")
    if not isinstance(family, str) or not family:
        raise ValueError("typography.family is required")


def validate_spec(spec: dict[str, Any], style: dict[str, Any]) -> None:
    if spec.get("schema_version") != "series-spec/v1":
        raise ValueError("spec schema_version must be series-spec/v1")
    if not isinstance(spec.get("series_id"), str) or not spec["series_id"]:
        raise ValueError("series_id is required")
    panels = spec.get("panels")
    if not isinstance(panels, list) or not panels:
        raise ValueError("panels must be a non-empty list")
    ids: set[str] = set()
    for panel in panels:
        pid = panel.get("id")
        if not isinstance(pid, str) or not pid or pid in ids:
            raise ValueError("panel ids must be unique non-empty strings")
        ids.add(pid)
        nodes = panel.get("nodes")
        if not isinstance(nodes, list) or not nodes:
            raise ValueError(f"panel {pid}: nodes must be a non-empty list")
        for node in nodes:
            if not isinstance(node, str) or node not in style["legend"]["labels"]:
                raise ValueError(f"panel {pid}: unknown asset {node!r}")
        edges = panel.get("edges", [])
        if not isinstance(edges, list):
            raise ValueError(f"panel {pid}: edges must be a list")
        for edge in edges:
            if (not isinstance(edge, list) or len(edge) != 2
                    or any(not isinstance(i, int) or i < 0 or i >= len(nodes) for i in edge)):
                raise ValueError(f"panel {pid}: invalid edge {edge!r}")


def finite_number(value: Any, name: str, minimum: float = 0.0) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value) or value < minimum:
        raise ValueError(f"layout preflight: {name} must be a finite number >= {minimum}")
    return float(value)


def approved_svg_matches(
    path: Path, panel: dict[str, Any], spec: dict[str, Any], style: dict[str, Any],
    symbols: dict[str, ET.Element], style_hash: str,
) -> bool:
    """Fail closed when approved bytes are not bound to the current series assets."""
    try:
        root = ET.parse(path).getroot()
    except (ET.ParseError, OSError):
        return False
    if root.get("data-series-id") != spec["series_id"] or root.get("data-style-sha256") != style_hash:
        return False
    observed_symbols = {element.get("id"): element for element in root.iter(Q("symbol"))}
    for asset_id, expected in symbols.items():
        observed = observed_symbols.get(expected.get("id"))
        if observed is None or ET.tostring(observed, encoding="utf-8") != ET.tostring(expected, encoding="utf-8"):
            return False
    observed_assets = [element.get("data-asset") for element in root.iter(Q("use"))
                       if element.get("data-role") == "asset"]
    return observed_assets == panel["nodes"]


def layout_preflight(style: dict[str, Any], spec: dict[str, Any]) -> dict[str, Any]:
    """Reject clipped or colliding geometry before writing any panel."""
    canvas, typo, layout = style["canvas"], style["typography"], style["layout"]
    legend, geom = style["legend"], style["geometry"]
    width = finite_number(canvas.get("width"), "canvas.width", 1)
    height = finite_number(canvas.get("height"), "canvas.height", 1)
    sizes = {role: finite_number(typo[role].get("size"), f"typography.{role}.size", 1)
             for role in ("title", "subtitle", "label", "legend", "caption")}
    node_w = finite_number(layout.get("node_width"), "layout.node_width", 1)
    node_h = finite_number(layout.get("node_height"), "layout.node_height", 1)
    node_y = finite_number(layout.get("node_y"), "layout.node_y")
    label_y = finite_number(layout.get("label_y"), "layout.label_y")
    caption_y = finite_number(layout.get("caption_y"), "layout.caption_y")
    title_y = finite_number(layout.get("title_y"), "layout.title_y")
    subtitle_y = finite_number(layout.get("subtitle_y"), "layout.subtitle_y")
    legend_y = finite_number(legend.get("y"), "legend.y")
    swatch = finite_number(legend.get("swatch_size"), "legend.swatch_size", 1)
    item_width = finite_number(legend.get("item_width"), "legend.item_width", 1)
    stroke = finite_number(geom.get("stroke_width"), "geometry.stroke_width", 0.1)
    margin = max(4.0, stroke)
    metric_cache: dict[tuple[str, float, str, str], dict[str, Any]] = {}

    def metrics(value: str, role: str, size: float) -> dict[str, Any]:
        weight = str(typo[role]["weight"])
        key = (value, size, typo["family"], weight)
        if key not in metric_cache:
            metric_cache[key] = measure_text(value, size, typo["family"], weight)
        return metric_cache[key]

    def text_band(y: float, size: float, name: str) -> tuple[float, float, str]:
        top, bottom = y - size * 0.82, y + size * 0.24
        if top < margin or bottom > height - margin:
            raise ValueError(f"layout preflight: {name} is clipped by canvas (band={top:.1f}..{bottom:.1f})")
        return top, bottom, name

    title_band = text_band(title_y, sizes["title"], "title")
    subtitle_band = text_band(subtitle_y, sizes["subtitle"], "subtitle")
    label_band = text_band(label_y, sizes["label"], "node labels")
    caption_band = text_band(caption_y, sizes["caption"], "caption")
    legend_band = text_band(legend_y + swatch - sizes["legend"], sizes["legend"], "legend")
    legend_box = (legend_y - stroke, legend_y + swatch + stroke, "legend swatches")
    node_box = (node_y - node_h / 2 - stroke, node_y + node_h / 2 + stroke, "nodes")
    boxes = [title_band[:2] + ("title",), subtitle_band[:2] + ("subtitle",),
             node_box, label_band[:2] + ("node labels",), caption_band[:2] + ("caption",),
             legend_band[:2] + ("legend text",), legend_box[:2] + ("legend swatches",)]
    for index, (top1, bottom1, name1) in enumerate(boxes):
        for top2, bottom2, name2 in boxes[index + 1:]:
            # Swatches and their labels form one legend component; all other
            # vertical bands must remain disjoint.
            if {name1, name2} <= {"legend text", "legend swatches"}:
                continue
            if max(top1, top2) < min(bottom1, bottom2):
                raise ValueError(f"layout preflight: {name1} and {name2} overlap")

    order = legend["order"]
    total_legend_width = item_width * len(order)
    legend_left = (width - total_legend_width) / 2
    if legend_left < margin or legend_left + total_legend_width > width - margin:
        raise ValueError("layout preflight: legend row is clipped by canvas")
    symbol_ids = [f"asset-{safe_id(asset_id)}" for asset_id in order]
    if len(symbol_ids) != len(set(symbol_ids)):
        raise ValueError("layout preflight: asset ids collide after SVG-safe normalization")

    panel_records: list[dict[str, Any]] = []
    for panel in spec["panels"]:
        nodes = panel["nodes"]
        configured_x = layout.get("node_x", [])
        if len(nodes) == len(configured_x):
            xs = [finite_number(value, f"layout.node_x[{index}]") for index, value in enumerate(configured_x)]
        else:
            left = finite_number(layout.get("content_left"), "layout.content_left")
            right = finite_number(layout.get("content_right"), "layout.content_right")
            if right <= left:
                raise ValueError("layout preflight: content_right must exceed content_left")
            xs = [left + (right - left) * index / (len(nodes) - 1) for index in range(len(nodes))] if len(nodes) > 1 else [width / 2]
        node_bounds = []
        for index, x in enumerate(xs):
            left, right = x - node_w / 2 - stroke, x + node_w / 2 + stroke
            if left < margin or right > width - margin:
                raise ValueError(f"layout preflight: panel {panel['id']} node {index} is clipped horizontally")
            node_bounds.append((left, right))
        for index in range(len(node_bounds) - 1):
            if node_bounds[index][1] > node_bounds[index + 1][0]:
                raise ValueError(f"layout preflight: panel {panel['id']} nodes {index} and {index + 1} overlap")
        texts = [("title", panel["title"], title_y, sizes["title"])]
        if panel.get("subtitle"):
            texts.append(("subtitle", panel["subtitle"], subtitle_y, sizes["subtitle"]))
        if panel.get("caption"):
            texts.append(("caption", panel["caption"], caption_y, sizes["caption"]))
        for asset_id in nodes:
            texts.append(("label", legend["labels"][asset_id], label_y, sizes["label"]))
        text_records: list[dict[str, Any]] = []
        label_bounds: list[tuple[float, float, str]] = []
        for role, value, y, size in texts:
            measured = metrics(value, role, size)
            estimated = float(measured["width"])
            if estimated > width - 2 * margin:
                raise ValueError(f"layout preflight: panel {panel['id']} {role} is too wide ({estimated:.1f}px)")
            text_records.append({"role": role, "text": value, "width": estimated,
                                 "method": measured["method"], "font_file": measured["font_file"],
                                 "font_sha256": measured["font_sha256"]})
            if role == "label":
                asset_id = nodes[len(label_bounds)]
                label_bounds.append((xs[len(label_bounds)] - estimated / 2,
                                     xs[len(label_bounds)] + estimated / 2, asset_id))
        for index in range(len(label_bounds) - 1):
            left, right, left_id = label_bounds[index]
            next_left, _, right_id = label_bounds[index + 1]
            if right + 8 > next_left:
                raise ValueError(f"layout preflight: panel {panel['id']} node labels {left_id} and {right_id} overlap")
        for asset_id in order:
            measured = metrics(legend["labels"][asset_id], "legend", sizes["legend"])
            available = item_width - swatch - 24
            if float(measured["width"]) > available:
                raise ValueError(f"layout preflight: legend label {asset_id!r} is too wide for its item")
        panel_records.append({"panel_id": panel["id"], "node_bounds": node_bounds,
                               "text_measurements": text_records,
                               "text_width_method": sorted({record["method"] for record in text_records}),
                               "node_overlap": False, "canvas_clipping": False})
    return {"schema_version": "series-layout-preflight/v1", "status": "pass",
            "canvas": [width, height], "collision_checks": "vertical bands and same-row node bounds",
            "text_width_method": sorted({record["method"] for panel in panel_records for record in panel["text_measurements"]}),
            "font_metrics_scope": "TrueType advances when Pillow/fontconfig are available; conservative glyph envelope otherwise",
            "legend_bounds": [legend_left, legend_left + total_legend_width], "panels": panel_records}


def asset_symbol(asset_id: str, path: Path) -> tuple[ET.Element, dict[str, Any]]:
    try:
        root = ET.parse(path).getroot()
    except (ET.ParseError, OSError) as exc:
        raise ValueError(f"cannot parse asset {path}: {exc}") from exc
    if root.tag != Q("svg"):
        raise ValueError(f"asset {asset_id}: root must be SVG")
    view_box = root.get("viewBox")
    if not view_box:
        width, height = root.get("width"), root.get("height")
        if not width or not height:
            raise ValueError(f"asset {asset_id}: viewBox or width/height required")
        view_box = f"0 0 {width} {height}"
    symbol = ET.Element(Q("symbol"), {"id": f"asset-{safe_id(asset_id)}", "viewBox": view_box})
    for child in list(root):
        if child.tag not in {Q("title"), Q("desc")}:
            symbol.append(copy.deepcopy(child))
    return symbol, {
        "asset_id": asset_id,
        "source": str(path),
        "sha256": sha_bytes(path.read_bytes()),
        "symbol_id": symbol.get("id"),
        "viewBox": view_box,
    }


def css_block(style: dict[str, Any]) -> str:
    c = style["colors"]
    t = style["typography"]
    return "\n".join([
        ":root {",
        f"  --ink: {c['ink']}; --muted: {c['muted']}; --surface: {c['background']};",
        f"  --font: {t['family']};",
        "}",
        ".title { font-family: var(--font); font-weight: 700; fill: var(--ink); }",
        ".subtitle, .caption, .legend, .node-label { font-family: var(--font); fill: var(--ink); }",
        ".subtitle, .caption { fill: var(--muted); }",
        ".connector { fill: none; stroke: var(--ink); stroke-linecap: round; stroke-linejoin: round; }",
        ".node-label { font-weight: 600; }",
        ".legend { font-weight: 400; }",
    ]) + "\n"


def build_panel(
    panel: dict[str, Any], spec: dict[str, Any], style: dict[str, Any],
    symbols: dict[str, ET.Element], style_hash: str,
) -> tuple[bytes, dict[str, Any]]:
    canvas = style["canvas"]
    typo = style["typography"]
    colors = style["colors"]
    geom = style["geometry"]
    layout = style["layout"]
    legend = style["legend"]
    width, height = int(canvas["width"]), int(canvas["height"])
    root = ET.Element(Q("svg"), {
        "width": str(width), "height": str(height), "viewBox": f"0 0 {width} {height}",
        "data-series-id": spec["series_id"], "data-style-sha256": style_hash,
        "role": "img", "aria-labelledby": f"{safe_id(panel['id'])}-title",
    })
    ET.SubElement(root, Q("title"), {"id": f"{safe_id(panel['id'])}-title"}).text = panel["title"]
    ET.SubElement(root, Q("desc")).text = panel.get("description", "Synthetic scientific series figure; no experimental claim.")
    style_node = ET.SubElement(root, Q("style"), {"type": "text/css"})
    style_node.text = css_block(style)
    defs = ET.SubElement(root, Q("defs"))
    for asset_id in legend["order"]:
        defs.append(copy.deepcopy(symbols[asset_id]))
    marker = ET.SubElement(defs, Q("marker"), {
        "id": "series-arrow", "viewBox": "0 0 10 10", "refX": "9", "refY": "5",
        "markerWidth": str(geom["arrow"]["size"]), "markerHeight": str(geom["arrow"]["size"]),
        "orient": "auto", "markerUnits": "strokeWidth",
    })
    ET.SubElement(marker, Q("path"), {"d": "M 0 0 L 10 5 L 0 10 z", "fill": colors["ink"]})
    ET.SubElement(root, Q("rect"), {
        "x": "0", "y": "0", "width": str(width), "height": str(height),
        "fill": colors["background"], "data-role": "surface",
    })
    ET.SubElement(root, Q("text"), {
        "x": str(width / 2), "y": str(layout["title_y"]), "text-anchor": "middle",
        "class": "title", "font-family": typo["family"], "font-size": str(typo["title"]["size"]),
        "font-weight": str(typo["title"]["weight"]), "fill": colors["ink"], "data-role": "title",
    }).text = panel["title"]
    if panel.get("subtitle"):
        ET.SubElement(root, Q("text"), {
            "x": str(width / 2), "y": str(layout["subtitle_y"]), "text-anchor": "middle",
            "class": "subtitle", "font-family": typo["family"], "font-size": str(typo["subtitle"]["size"]),
            "font-weight": str(typo["subtitle"]["weight"]), "fill": colors["muted"], "data-role": "subtitle",
        }).text = panel["subtitle"]

    nodes = panel["nodes"]
    count = len(nodes)
    if count == len(layout.get("node_x", [])):
        xs = [float(x) for x in layout["node_x"]]
    else:
        left, right = float(layout["content_left"]), float(layout["content_right"])
        xs = [left + (right - left) * i / (count - 1) for i in range(count)] if count > 1 else [width / 2]
    node_w, node_h = float(layout["node_width"]), float(layout["node_height"])
    node_y = float(layout["node_y"])
    for start, end in panel.get("edges", []):
        x1, x2 = xs[start] + node_w / 2 + 18, xs[end] - node_w / 2 - 18
        if x2 <= x1:
            raise ValueError(f"panel {panel['id']}: nodes are too close for edge {start}->{end}")
        ET.SubElement(root, Q("line"), {
            "x1": f"{x1:.3f}", "y1": f"{node_y:.3f}", "x2": f"{x2:.3f}", "y2": f"{node_y:.3f}",
            "class": "connector", "stroke": colors["ink"], "stroke-width": str(geom["stroke_width"]),
            "marker-end": "url(#series-arrow)", "data-role": "connector",
            "data-from": str(start), "data-to": str(end),
        })
    placements: list[dict[str, Any]] = []
    for index, (asset_id, x) in enumerate(zip(nodes, xs)):
        use = ET.SubElement(root, Q("use"), {
            "href": f"#asset-{safe_id(asset_id)}",
            "x": f"{x - node_w / 2:.3f}", "y": f"{node_y - node_h / 2:.3f}",
            "width": f"{node_w:.3f}", "height": f"{node_h:.3f}",
            "data-asset": asset_id, "data-role": "asset", "data-node-index": str(index),
        })
        label = legend["labels"][asset_id]
        ET.SubElement(root, Q("text"), {
            "x": f"{x:.3f}", "y": str(layout["label_y"]), "text-anchor": "middle",
            "class": "node-label", "font-family": typo["family"], "font-size": str(typo["label"]["size"]),
            "font-weight": str(typo["label"]["weight"]), "fill": colors["ink"], "data-role": "label",
            "data-asset-label": asset_id,
        }).text = label
        placements.append({"node_index": index, "asset_id": asset_id, "symbol_id": use.get("href"),
                           "bounds": [x - node_w / 2, node_y - node_h / 2, node_w, node_h]})

    legend_group = ET.SubElement(root, Q("g"), {"data-legend": "series-assets", "data-role": "legend"})
    order = legend["order"]
    total_width = sum(float(legend.get("item_width", 220)) for _ in order)
    cursor = (width - total_width) / 2
    for asset_id in order:
        item = ET.SubElement(legend_group, Q("g"), {"data-legend-item": asset_id})
        ET.SubElement(item, Q("rect"), {
            "x": f"{cursor:.3f}", "y": str(legend["y"]), "width": str(legend["swatch_size"]),
            "height": str(legend["swatch_size"]), "rx": str(legend.get("swatch_radius", 4)),
            "fill": colors["assets"][asset_id], "stroke": colors["ink"],
            "stroke-width": str(geom["stroke_width"] * 0.45), "data-role": "legend-swatch",
        })
        ET.SubElement(item, Q("text"), {
            "x": f"{cursor + legend['swatch_size'] + 12:.3f}", "y": f"{legend['y'] + legend['swatch_size'] - 2:.3f}",
            "class": "legend", "font-family": typo["family"], "font-size": str(typo["legend"]["size"]),
            "font-weight": str(typo["legend"]["weight"]), "fill": colors["ink"], "data-role": "legend-label",
        }).text = legend["labels"][asset_id]
        cursor += float(legend.get("item_width", 220))
    if panel.get("caption"):
        ET.SubElement(root, Q("text"), {
            "x": str(width / 2), "y": str(layout["caption_y"]), "text-anchor": "middle",
            "class": "caption", "font-family": typo["family"], "font-size": str(typo["caption"]["size"]),
            "font-weight": str(typo["caption"]["weight"]), "fill": colors["muted"], "data-role": "caption",
        }).text = panel["caption"]
    xml = ET.tostring(root, encoding="utf-8", xml_declaration=True)
    return xml, {"panel_id": panel["id"], "placements": placements, "output_bytes": len(xml)}


def build_library(style: dict[str, Any], symbols: dict[str, ET.Element], registry: dict[str, Any], style_hash: str) -> bytes:
    width, height = 1200, 520
    root = ET.Element(Q("svg"), {
        "width": str(width), "height": str(height), "viewBox": f"0 0 {width} {height}",
        "data-style-sha256": style_hash, "role": "img",
    })
    ET.SubElement(root, Q("title")).text = "Canonical asset library"
    ET.SubElement(root, Q("rect"), {"width": str(width), "height": str(height), "fill": style["colors"]["background"]})
    defs = ET.SubElement(root, Q("defs"))
    for asset_id in style["legend"]["order"]:
        defs.append(copy.deepcopy(symbols[asset_id]))
    ET.SubElement(root, Q("text"), {
        "x": "60", "y": "70", "font-family": style["typography"]["family"], "font-size": "36",
        "font-weight": "700", "fill": style["colors"]["ink"],
    }).text = "Canonical asset library"
    for index, asset_id in enumerate(style["legend"]["order"]):
        x = 80 + index * 350
        ET.SubElement(root, Q("use"), {
            "href": f"#asset-{safe_id(asset_id)}", "x": str(x), "y": "140", "width": "180", "height": "180",
            "data-asset": asset_id,
        })
        ET.SubElement(root, Q("text"), {
            "x": str(x + 90), "y": "370", "text-anchor": "middle", "font-family": style["typography"]["family"],
            "font-size": "26", "font-weight": "600", "fill": style["colors"]["ink"],
        }).text = style["legend"]["labels"][asset_id]
        ET.SubElement(root, Q("text"), {
            "x": str(x + 90), "y": "410", "text-anchor": "middle", "font-family": style["typography"]["family"],
            "font-size": "16", "fill": style["colors"]["muted"],
        }).text = registry["assets"][asset_id]["sha256"][:16]
    return ET.tostring(root, encoding="utf-8", xml_declaration=True)


def render(args: argparse.Namespace) -> dict[str, Any]:
    style_path = Path(args.style).resolve()
    spec_path = Path(args.spec).resolve()
    asset_dir = Path(args.assets).resolve()
    output_dir = Path(args.output_dir).resolve()
    approved_dir = Path(args.approved_dir).resolve() if args.approved_dir else None
    if approved_dir == output_dir:
        raise ValueError("--approved-dir must differ from --output-dir")
    if approved_dir and (output_dir.is_relative_to(approved_dir) or approved_dir.is_relative_to(output_dir)):
        raise ValueError("--approved-dir and --output-dir must not contain one another")
    style = load_json(style_path)
    spec = load_json(spec_path)
    validate_style(style)
    validate_spec(spec, style)
    preflight = layout_preflight(style, spec)
    output_dir.mkdir(parents=True, exist_ok=True)
    (output_dir / "figures").mkdir(parents=True, exist_ok=True)

    symbols: dict[str, ET.Element] = {}
    registry_assets: dict[str, Any] = {}
    for asset_id in style["legend"]["order"]:
        source = asset_dir / f"{safe_id(asset_id)}.svg"
        symbol, record = asset_symbol(asset_id, source)
        symbols[asset_id] = symbol
        registry_assets[asset_id] = {**record, "path": f"assets/{safe_id(asset_id)}.svg"}
        materialized = output_dir / "assets" / f"{safe_id(asset_id)}.svg"
        materialized.parent.mkdir(parents=True, exist_ok=True)
        materialized.write_bytes(source.read_bytes())
    style_hash = sha_bytes(canonical(style).encode("utf-8"))
    asset_registry_sha256 = sha_bytes(canonical({
        asset_id: {key: record[key] for key in ("sha256", "symbol_id", "viewBox")}
        for asset_id, record in registry_assets.items()
    }).encode("utf-8"))
    prior_by_id: dict[str, Any] = {}
    if approved_dir:
        prior_manifest = load_json(approved_dir / "series_manifest.json")
        if (prior_manifest.get("style_sha256") == style_hash
                and prior_manifest.get("asset_registry_sha256") == asset_registry_sha256
                and prior_manifest.get("series_id") == spec["series_id"]
                and prior_manifest.get("legend_order") == style["legend"]["order"]):
            prior_by_id = {record["panel_id"]: record for record in prior_manifest.get("panels", [])}
    records: list[dict[str, Any]] = []
    reused: list[str] = []
    compiled_now: list[str] = []
    for panel in spec["panels"]:
        panel_hash = sha_bytes(canonical({"panel": panel, "style_sha256": style_hash}).encode("utf-8"))
        path = output_dir / "figures" / f"{safe_id(panel['id'])}.svg"
        prior = prior_by_id.get(panel["id"])
        approved_svg = approved_dir / "figures" / path.name if approved_dir else None
        if (prior and prior.get("spec_sha256") == panel_hash
                and prior.get("asset_registry_sha256") == asset_registry_sha256
                and approved_svg and approved_svg.is_file()
                and sha_bytes(approved_svg.read_bytes()) == prior.get("sha256")
                and approved_svg_matches(approved_svg, panel, spec, style, symbols, style_hash)):
            xml = approved_svg.read_bytes()
            details = {"placements": prior.get("placements", []), "output_bytes": len(xml)}
            reused.append(panel["id"])
        else:
            xml, details = build_panel(panel, spec, style, symbols, style_hash)
            compiled_now.append(panel["id"])
        path.write_bytes(xml)
        records.append({**details, "panel_id": panel["id"], "spec_sha256": panel_hash,
                        "asset_registry_sha256": asset_registry_sha256,
                        "output": f"figures/{path.name}", "sha256": sha_bytes(xml)})
    save_json(output_dir / "style_tokens.json", {
        "schema_version": "series-style-compiled/v2", "style_sha256": style_hash,
        "style": style, "css": css_block(style),
    })
    (output_dir / "style.css").write_text(css_block(style), encoding="utf-8")
    save_json(output_dir / "style_config.json", style)
    save_json(output_dir / "asset_registry.json", {
        "schema_version": "asset-stage-registry/v2", "series_id": spec["series_id"],
        "style_sha256": style_hash, "assets": registry_assets,
        "bindings": [{"panel": p["panel_id"], **placement} for p in records for placement in p["placements"]],
        "all_bindings_resolved": True,
    })
    save_json(output_dir / "series_manifest.json", {
        "schema_version": "series-manifest/v2", "series_id": spec["series_id"],
        "style_sha256": style_hash, "asset_registry_sha256": asset_registry_sha256, "panels": records,
        "legend_order": style["legend"]["order"], "status": "complete",
    })
    save_json(output_dir / "layout_preflight.json", preflight)
    save_json(output_dir / "incremental_report.json", {
        "schema_version": "incremental-regression/v2",
        "approved_baseline_used": approved_dir is not None,
        "style_sha256": style_hash,
        "asset_registry_sha256": asset_registry_sha256,
        "unchanged_panels_reused_byte_identically": reused,
        "panels_compiled_from_current_spec": compiled_now,
        "approved_sources_modified": False,
        "prior_approved_files_written": False,
        "status": "complete",
    })
    (output_dir / "component_library.svg").write_bytes(build_library(style, symbols, {"assets": registry_assets}, style_hash))
    return {"status": "complete", "style_sha256": style_hash, "panels": len(records),
            "output_dir": str(output_dir)}


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)
    cmd = sub.add_parser("render", help="render a symbol-based editable SVG series")
    cmd.add_argument("--style", required=True)
    cmd.add_argument("--spec", required=True)
    cmd.add_argument("--assets", required=True)
    cmd.add_argument("--output-dir", required=True)
    cmd.add_argument("--approved-dir", help="read-only prior approved output for byte-identical panel reuse")
    cmd.set_defaults(func=render)
    args = parser.parse_args(argv)
    try:
        result = args.func(args)
        print(json.dumps(result, ensure_ascii=False, sort_keys=True))
        return 0
    except (ValueError, OSError, KeyError, TypeError, ET.ParseError) as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
