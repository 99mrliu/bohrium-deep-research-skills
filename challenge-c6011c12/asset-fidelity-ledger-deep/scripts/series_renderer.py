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
import re
import sys
import xml.etree.ElementTree as ET
from pathlib import Path
from typing import Any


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
    style = load_json(style_path)
    spec = load_json(spec_path)
    validate_style(style)
    validate_spec(spec, style)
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
    prior_by_id: dict[str, Any] = {}
    if approved_dir:
        prior_manifest = load_json(approved_dir / "series_manifest.json")
        if prior_manifest.get("style_sha256") == style_hash:
            prior_by_id = {record["panel_id"]: record for record in prior_manifest.get("panels", [])}
    records: list[dict[str, Any]] = []
    reused: list[str] = []
    compiled_now: list[str] = []
    for panel in spec["panels"]:
        panel_hash = sha_bytes(canonical({"panel": panel, "style_sha256": style_hash}).encode("utf-8"))
        path = output_dir / "figures" / f"{safe_id(panel['id'])}.svg"
        prior = prior_by_id.get(panel["id"])
        approved_svg = approved_dir / "figures" / path.name if approved_dir else None
        if (prior and prior.get("spec_sha256") == panel_hash and approved_svg and approved_svg.is_file()
                and sha_bytes(approved_svg.read_bytes()) == prior.get("sha256")):
            xml = approved_svg.read_bytes()
            details = {"placements": prior.get("placements", []), "output_bytes": len(xml)}
            reused.append(panel["id"])
        else:
            xml, details = build_panel(panel, spec, style, symbols, style_hash)
            compiled_now.append(panel["id"])
        path.write_bytes(xml)
        records.append({**details, "panel_id": panel["id"], "spec_sha256": panel_hash,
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
        "style_sha256": style_hash, "panels": records,
        "legend_order": style["legend"]["order"], "status": "complete",
    })
    save_json(output_dir / "incremental_report.json", {
        "schema_version": "incremental-regression/v2",
        "approved_baseline_used": approved_dir is not None,
        "style_sha256": style_hash,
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
