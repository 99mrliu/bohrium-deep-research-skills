#!/usr/bin/env python3
"""Mechanical SVG style analysis for a scientific figure series.

The analyser is intentionally conservative. It compares presentation signatures
across SVGs and checks the frozen style contract; it does not infer scientific
meaning from pixels or claim that a geometrically unchanged figure is correct.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import math
import re
import sys
import xml.etree.ElementTree as ET
from pathlib import Path
from typing import Any, Callable


SVG_NS = "http://www.w3.org/2000/svg"
Q = lambda tag: f"{{{SVG_NS}}}{tag}"
HEX_RE = re.compile(r"^#[0-9a-fA-F]{3}(?:[0-9a-fA-F]{3})?$")
NUMBER_RE = re.compile(r"^[+-]?(?:\d+(?:\.\d*)?|\.\d+)(?:px|pt)?$")
STYLE_DECL_RE = re.compile(r"(?P<key>[\w-]+)\s*:\s*(?P<value>[^;]+)")


def local(tag: str) -> str:
    return tag.rsplit("}", 1)[-1]


def normalize_font(value: str | None) -> str | None:
    if not value:
        return None
    return " ".join(value.replace('"', "'").split()).strip()


def normalize_color(value: str | None) -> str | None:
    if not value:
        return None
    value = value.strip()
    if value.lower() in {"none", "transparent", "currentcolor", "inherit"} or value.startswith("url("):
        return None
    if HEX_RE.fullmatch(value):
        if len(value) == 4:
            value = "#" + "".join(ch * 2 for ch in value[1:])
        return value.upper()
    match = re.fullmatch(r"rgba?\(\s*(\d+)\s*,\s*(\d+)\s*,\s*(\d+)(?:\s*,\s*([\d.]+))?\s*\)", value)
    if match:
        rgb = tuple(min(255, int(x)) for x in match.groups()[:3])
        return "#" + "".join(f"{x:02X}" for x in rgb)
    return value


def normalize_number(value: str | None) -> float | None:
    if value is None or not NUMBER_RE.fullmatch(value.strip()):
        return None
    return float(re.sub(r"(?:px|pt)$", "", value.strip()))


def parse_style(value: str | None) -> dict[str, str]:
    return {m.group("key").strip().lower(): m.group("value").strip()
            for m in STYLE_DECL_RE.finditer(value or "")}


def effective_style(element: ET.Element, inherited: dict[str, str]) -> dict[str, str]:
    style = dict(inherited)
    for key in ("fill", "stroke", "stroke-width", "font-family", "font-size", "font-weight", "font-style"):
        if element.get(key) is not None:
            style[key] = element.get(key)  # type: ignore[assignment]
    style.update(parse_style(element.get("style")))
    return style


def legend_order(root: ET.Element) -> list[str]:
    orders: list[list[str]] = []
    for group in root.iter():
        if local(group.tag) != "g":
            continue
        marker = group.get("data-legend") or group.get("data-role") == "legend" or "legend" in group.get("class", "").split()
        if not marker:
            continue
        values: list[str] = []
        for item in group.iter():
            if local(item.tag) != "text":
                continue
            key = item.get("data-legend-item")
            if not key:
                parent = next((p for p in group.iter() if item in list(p)), None)
                key = parent.get("data-legend-item") if parent is not None else None
            text = "".join(item.itertext()).strip()
            values.append(str(key or text))
        if values:
            orders.append(values)
    return orders[0] if orders else []


def analyze_svg(path: Path) -> dict[str, Any]:
    try:
        root = ET.parse(path).getroot()
    except (ET.ParseError, OSError) as exc:
        raise ValueError(f"cannot parse SVG {path}: {exc}") from exc
    if local(root.tag) != "svg":
        raise ValueError(f"{path}: root element is not SVG")
    fonts: set[str] = set()
    sizes: set[float] = set()
    weights: set[str] = set()
    colors: set[str] = set()
    strokes: set[float] = set()
    text_values: list[str] = []
    vector_count = 0
    image_count = 0
    foreign_count = 0
    use_refs: list[str] = []
    text_role_records: list[dict[str, Any]] = []
    shape_tags = {"rect", "circle", "ellipse", "line", "polyline", "polygon", "path", "text", "use"}

    parents = {child: parent for parent in root.iter() for child in list(parent)}

    def text_role(element: ET.Element) -> str:
        explicit = element.get("data-role")
        if explicit:
            return {"legend-label": "legend", "node-label": "label"}.get(explicit, explicit)
        for class_name in element.get("class", "").split():
            if class_name in {"title", "subtitle", "caption", "legend"}:
                return class_name
            if class_name == "node-label":
                return "label"
        parent = parents.get(element)
        while parent is not None:
            if parent.get("data-legend-item") is not None or parent.get("data-legend") is not None:
                return "legend"
            parent = parents.get(parent)
        return "text"

    def walk(element: ET.Element, inherited: dict[str, str]) -> None:
        nonlocal vector_count, image_count, foreign_count
        tag = local(element.tag)
        if tag in {"defs", "marker", "clipPath", "mask", "pattern", "symbol", "style", "title", "desc"}:
            return
        style = effective_style(element, inherited)
        if tag in shape_tags:
            vector_count += 1
            font = normalize_font(style.get("font-family"))
            if font:
                fonts.add(font)
            size = normalize_number(style.get("font-size"))
            if size is not None:
                sizes.add(size)
            weight = style.get("font-weight")
            if weight:
                weights.add(weight.strip().lower())
            for key in ("fill", "stroke"):
                color = normalize_color(style.get(key))
                if color:
                    colors.add(color)
            width = normalize_number(style.get("stroke-width"))
            if width is not None and normalize_color(style.get("stroke")):
                strokes.add(width)
        if tag == "text":
            text_values.append("".join(element.itertext()))
            text_role_records.append({"role": text_role(element), "font_family": normalize_font(style.get("font-family")),
                                      "font_size": normalize_number(style.get("font-size")),
                                      "font_weight": (style.get("font-weight") or "").strip().lower() or None})
        if tag == "image":
            image_count += 1
        if tag == "foreignObject":
            foreign_count += 1
        if tag == "use":
            use_refs.append(element.get("href") or element.get(f"{{http://www.w3.org/1999/xlink}}href") or "")
        for child in list(element):
            walk(child, style)

    # Root-level CSS font declarations are included even when a renderer relies on
    # a class rather than explicit attributes. Class-specific semantics remain an
    # agent responsibility; this catches accidental family changes in shared CSS.
    css_fonts: set[str] = set()
    css_vars: dict[str, str] = {}
    for style_node in root.iter(Q("style")):
        for match in re.finditer(r"(--[\w-]+)\s*:\s*([^;}]+)", style_node.text or ""):
            css_vars[match.group(1)] = match.group(2).strip()
        for match in re.finditer(r"font-family\s*:\s*([^;}]+)", style_node.text or "", flags=re.I):
            value = match.group(1).strip()
            value = re.sub(r"var\((--[\w-]+)\)", lambda m: css_vars.get(m.group(1), m.group(0)), value)
            css_fonts.add(normalize_font(value) or "")
    walk(root, {})
    fonts.update(x for x in css_fonts if x)

    ids = [el.get("id") for el in root.iter() if el.get("id")]
    duplicates = sorted({value for value in ids if ids.count(value) > 1})
    id_set = set(ids)
    unresolved = sorted(ref for ref in use_refs if not ref or (ref.startswith("#") and ref[1:] not in id_set))
    external = sorted(ref for ref in use_refs if ref and not ref.startswith("#"))
    asset_symbols: dict[str, str] = {}
    for element in root.iter():
        if local(element.tag) == "symbol" and element.get("id"):
            payload = ET.tostring(element, encoding="utf-8")
            asset_symbols[element.get("id", "")] = hashlib.sha256(payload).hexdigest()
    typography_roles: dict[str, list[list[Any]]] = {}
    for record in text_role_records:
        signature = [record["font_family"], record["font_size"], record["font_weight"]]
        values = typography_roles.setdefault(record["role"], [])
        if signature not in values:
            values.append(signature)
    for values in typography_roles.values():
        values.sort(key=lambda item: json.dumps(item, ensure_ascii=False))
    view_box = root.get("viewBox", "").replace(",", " ").split()
    canvas = {
        "width": root.get("width"),
        "height": root.get("height"),
        "viewBox": root.get("viewBox"),
        "orientation": ("unknown" if len(view_box) != 4 else
                        "square" if math.isclose(float(view_box[2]), float(view_box[3])) else
                        "landscape" if float(view_box[2]) > float(view_box[3]) else "portrait"),
    }
    return {
        "fonts": sorted(fonts),
        "font_sizes": sorted(sizes),
        "font_weights": sorted(weights),
        "typography_roles": typography_roles,
        "asset_symbols": asset_symbols,
        "palette": sorted(colors),
        "stroke_widths": sorted(strokes),
        "legend_order": legend_order(root),
        "text_values": text_values,
        "vector_count": vector_count,
        "image_count": image_count,
        "foreign_object_count": foreign_count,
        "use_refs": use_refs,
        "unresolved_use_refs": unresolved,
        "external_use_refs": external,
        "duplicate_ids": duplicates,
        "canvas": canvas,
    }


def as_float_list(values: Any) -> list[float]:
    if not isinstance(values, list):
        return []
    return [float(x) for x in values if isinstance(x, (int, float)) and not isinstance(x, bool)]


def aspect_ratio(canvas: dict[str, Any]) -> float | None:
    try:
        values = [float(x) for x in str(canvas.get("viewBox", "")).replace(",", " ").split()]
        return values[2] / values[3] if len(values) == 4 and values[3] else None
    except (ValueError, ZeroDivisionError):
        return None


def audit_series(
    ledger: dict[str, Any],
    records: list[tuple[str, dict[str, Any]]],
    check: Callable[[str, bool, str, str | None], None],
) -> dict[str, Any]:
    """Emit style checks and return a JSON-serialisable aggregate."""
    if not records:
        return {"status": "not_applicable", "figures": []}
    contract = ledger.get("style_contract", {})
    if not isinstance(contract, dict):
        contract = {}
    expected_font = normalize_font(contract.get("font_family"))
    allowed_palette = {normalize_color(x) for x in contract.get("palette", []) if normalize_color(x)}
    allowed_strokes = set(as_float_list(contract.get("stroke_widths")))
    allowed_sizes = set(as_float_list(contract.get("font_sizes")))
    allowed_weights = {str(x).lower() for x in contract.get("font_weights", [])}
    expected_legend = ledger.get("legend_order", [])
    require_editable = bool(ledger.get("require_object_editable_svg", ledger.get("svg_required", False)))

    baseline = records[0][1]
    for figure_id, record in records:
        check("style_font_family_consistent", record["fonts"] == baseline["fonts"],
              f"fonts={record['fonts']}; baseline={baseline['fonts']}", figure_id)
        check("style_font_size_scale_consistent", (set(record["font_sizes"]).issubset(allowed_sizes) if allowed_sizes
              else record["font_sizes"] == baseline["font_sizes"]),
              f"sizes={record['font_sizes']}; baseline={baseline['font_sizes']}", figure_id)
        check("style_font_weight_consistent", (set(record["font_weights"]).issubset(allowed_weights) if allowed_weights
              else record["font_weights"] == baseline["font_weights"]),
              f"weights={record['font_weights']}; baseline={baseline['font_weights']}", figure_id)
        check("style_typography_roles_consistent", record["typography_roles"] == baseline["typography_roles"],
              f"roles={record['typography_roles']}; baseline={baseline['typography_roles']}", figure_id)
        check("style_asset_symbols_consistent", record["asset_symbols"] == baseline["asset_symbols"],
              f"symbols={record['asset_symbols']}; baseline={baseline['asset_symbols']}", figure_id)
        check("style_palette_consistent", (set(record["palette"]).issubset(allowed_palette) if allowed_palette
              else record["palette"] == baseline["palette"]),
              f"palette={record['palette']}; baseline={baseline['palette']}", figure_id)
        check("style_stroke_width_consistent", (set(record["stroke_widths"]).issubset(allowed_strokes) if allowed_strokes
              else record["stroke_widths"] == baseline["stroke_widths"]),
              f"widths={record['stroke_widths']}; baseline={baseline['stroke_widths']}", figure_id)
        left_ratio, right_ratio = aspect_ratio(record["canvas"]), aspect_ratio(baseline["canvas"])
        check("style_canvas_consistent", record["canvas"]["orientation"] == baseline["canvas"]["orientation"]
              and left_ratio is not None and right_ratio is not None and math.isclose(left_ratio, right_ratio, rel_tol=0.01),
              f"canvas={record['canvas']}; baseline={baseline['canvas']}", figure_id)
        check("svg_ids_unique", not record["duplicate_ids"], f"duplicates={record['duplicate_ids']}", figure_id)
        check("svg_asset_symbols_resolved", not record["unresolved_use_refs"] and not record["external_use_refs"],
              f"unresolved={record['unresolved_use_refs']}; external={record['external_use_refs']}", figure_id)
        if require_editable:
            check("svg_object_editable", record["image_count"] == 0 and record["foreign_object_count"] == 0
                  and record["vector_count"] > 0,
                  f"vector={record['vector_count']}, image={record['image_count']}, foreignObject={record['foreign_object_count']}",
                  figure_id)
        if expected_font:
            check("style_contract_font_family", record["fonts"] == [expected_font],
                  f"fonts={record['fonts']}; expected={expected_font!r}", figure_id)
        if allowed_palette:
            check("style_contract_palette", set(record["palette"]).issubset(allowed_palette),
                  f"unexpected={sorted(set(record['palette']) - allowed_palette)}", figure_id)
        if allowed_strokes:
            check("style_contract_stroke_widths", set(record["stroke_widths"]).issubset(allowed_strokes),
                  f"unexpected={sorted(set(record['stroke_widths']) - allowed_strokes)}", figure_id)
        if expected_legend:
            check("style_legend_order_matches_contract", record["legend_order"] == expected_legend,
                  f"legend={record['legend_order']}; expected={expected_legend}", figure_id)
        role_contract = contract.get("typography_roles", {})
        if isinstance(role_contract, dict):
            for role, expected in role_contract.items():
                if not isinstance(expected, dict):
                    continue
                observed = record["typography_roles"].get(str(role), [])
                signatures = [[normalize_font(expected.get("font_family")),
                               normalize_number(str(expected.get("font_size"))) if expected.get("font_size") is not None else None,
                               str(expected.get("font_weight")).lower() if expected.get("font_weight") is not None else None]]
                check("style_typography_role_contract", observed == signatures,
                      f"{role}: observed={observed}; expected={signatures}", figure_id)
    expected_symbols = contract.get("asset_symbol_sha256", {})
    if isinstance(expected_symbols, dict):
        for figure_id, record in records:
            mismatches = {key: {"observed": record["asset_symbols"].get(key), "expected": value}
                          for key, value in expected_symbols.items() if record["asset_symbols"].get(key) != value}
            check("style_asset_symbol_contract", not mismatches, str(mismatches), figure_id)
    if expected_legend:
        check("style_legend_present_in_every_figure", all(record["legend_order"] for _, record in records),
              "every figure must expose the frozen legend order")
    if len(records) > 1:
        check("style_legend_order_consistent", all(record["legend_order"] == baseline["legend_order"] for _, record in records),
              f"baseline={baseline['legend_order']}")
    return {
        "status": "analyzed",
        "automated_visual_semantics": False,
        "scope": "Computed SVG presentation signatures; scientific correctness still requires source comparison.",
        "baseline_figure": records[0][0],
        "figures": [{"figure_id": figure_id, **record} for figure_id, record in records],
        "contract": contract,
        "expected_legend_order": expected_legend,
    }


def command_analyze(args: argparse.Namespace) -> int:
    records = [(str(path), analyze_svg(path)) for path in args.svgs]
    print(json.dumps({"status": "complete", "figures": records}, ensure_ascii=False, indent=2))
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)
    analyze = sub.add_parser("analyze", help="print computed SVG style signatures")
    analyze.add_argument("svgs", type=Path, nargs="+")
    analyze.set_defaults(func=command_analyze)
    args = parser.parse_args(argv)
    try:
        return args.func(args)
    except (ValueError, OSError) as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
