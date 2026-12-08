#!/usr/bin/env python3
"""Compile a frozen visual system into shared SVG symbols and stage-specific figures.

Scene geometry and text are transcribed from supplied figures; this compiler does not
infer scientific content or rearrange a layout. Raster components made by an image model
are embedded once and reused by stable component ids.
"""
from __future__ import annotations

import argparse
import base64
import copy
import hashlib
import html
import json
import mimetypes
import re
import sys
import xml.etree.ElementTree as ET
from pathlib import Path
from typing import Any

SVG_NS = "http://www.w3.org/2000/svg"
XLINK_NS = "http://www.w3.org/1999/xlink"
HEX_COLOR = re.compile(r"^#[0-9a-fA-F]{6}$")


def read_json(path: Path) -> Any:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, UnicodeError, json.JSONDecodeError) as exc:
        raise ValueError(f"cannot read JSON {path}: {exc}") from exc


def write_text(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


def write_json(path: Path, value: Any) -> None:
    write_text(path, json.dumps(value, ensure_ascii=False, indent=2) + "\n")


def esc(value: Any) -> str:
    return html.escape(str(value), quote=True)


def resolved_color(role: str, colors: dict[str, str]) -> str:
    if role in colors:
        return colors[role]
    if HEX_COLOR.match(role):
        return role
    raise ValueError(f"unknown color role {role!r}; use a token or #RRGGBB")


def raster_data(path: Path) -> tuple[str, str]:
    if not path.is_file() or path.stat().st_size == 0:
        raise ValueError(f"raster component does not exist or is empty: {path}")
    mime = mimetypes.guess_type(path.name)[0]
    if mime not in ("image/png", "image/jpeg"):
        raise ValueError(f"raster component must be PNG or JPEG: {path}")
    payload = base64.b64encode(path.read_bytes()).decode("ascii")
    return f"data:{mime};base64,{payload}", hashlib.sha256(path.read_bytes()).hexdigest()


def component_body(component_id: str, component: dict[str, Any], colors: dict[str, str],
                   stroke_width: float, asset_root: Path, hashes: dict[str, str]) -> str:
    kind = component.get("kind")
    ink = resolved_color(str(component.get("outline", "ink")), colors)
    common = f' stroke="{ink}" stroke-width="{stroke_width}" stroke-linejoin="round"'
    if kind == "reactor":
        fill = resolved_color(str(component.get("color", "primary")), colors)
        return (f'<ellipse cx="50" cy="22" rx="28" ry="10" fill="{fill}"{common}/>'
                f'<path d="M22 22 L22 72 Q50 94 78 72 L78 22 Q50 42 22 22Z" fill="{fill}"{common}/>'
                f'<path d="M30 57 Q50 70 70 57 L70 72 Q50 86 30 72Z" fill="{colors["background"]}"{common}/>'
                f'<path d="M50 0 V24 M40 4 H60" fill="none"{common}/>' )
    if kind == "sensor":
        fill = resolved_color(str(component.get("color", "secondary")), colors)
        return (f'<polygon points="50,7 86,28 86,70 50,91 14,70 14,28" fill="{fill}"{common}/>'
                f'<circle cx="50" cy="49" r="19" fill="{colors["background"]}"{common}/>'
                f'<path d="M38 52 L46 43 L54 56 L63 39" fill="none"{common}/>' )
    if kind == "cell":
        fill = resolved_color(str(component.get("color", "accent")), colors)
        inner = resolved_color(str(component.get("inner_color", "secondary")), colors)
        return (f'<circle cx="50" cy="50" r="42" fill="{fill}"{common}/>'
                f'<circle cx="56" cy="46" r="15" fill="{inner}"{common}/>'
                f'<path d="M25 28 Q40 37 27 50 M70 63 Q57 60 62 78" fill="none"{common}/>' )
    if kind == "molecule":
        fill = resolved_color(str(component.get("color", "primary")), colors)
        second = resolved_color(str(component.get("inner_color", "secondary")), colors)
        return (f'<path d="M30 61 L50 34 L72 62" fill="none"{common}/>'
                f'<circle cx="27" cy="66" r="18" fill="{fill}"{common}/>'
                f'<circle cx="51" cy="29" r="19" fill="{second}"{common}/>'
                f'<circle cx="76" cy="66" r="16" fill="{fill}"{common}/>' )
    if kind == "image":
        href = str(component.get("href", ""))
        if not href:
            raise ValueError(f"image component {component_id} needs href")
        path = Path(href)
        if not path.is_absolute():
            path = asset_root / path
        data_uri, sha256 = raster_data(path)
        hashes[component_id] = sha256
        return (f'<image x="0" y="0" width="100" height="100" href="{data_uri}" '
                f'preserveAspectRatio="xMidYMid meet" data-source-sha256="{sha256}"/>')
    raise ValueError(f"component {component_id}: unsupported kind {kind!r}")


def definitions(spec: dict[str, Any], asset_root: Path) -> tuple[str, dict[str, str]]:
    tokens = spec["tokens"]
    colors = tokens["colors"]
    hashes: dict[str, str] = {}
    symbols = []
    for component_id in sorted(spec["components"]):
        component = spec["components"][component_id]
        if not re.match(r"^[a-z][a-z0-9_-]*$", component_id):
            raise ValueError(f"unsafe component id: {component_id!r}")
        body = component_body(component_id, component, colors, float(tokens["stroke_width"]), asset_root, hashes)
        symbols.append(f'<symbol id="component-{component_id}" viewBox="0 0 100 100" '
                       f'data-component-id="{component_id}">{body}</symbol>')
    markers = (f'<marker id="marker-arrow" viewBox="0 0 10 10" refX="9" refY="5" '
               f'markerWidth="7" markerHeight="7" orient="auto-start-reverse">'
               f'<path d="M0 0 L10 5 L0 10Z" fill="{colors["ink"]}"/></marker>'
               f'<marker id="marker-inhibit" viewBox="0 0 10 10" refX="5" refY="5" '
               f'markerWidth="8" markerHeight="8" orient="auto">'
               f'<path d="M5 0 V10" stroke="{colors["ink"]}" stroke-width="2"/></marker>')
    return "<defs>" + "".join(symbols) + markers + "</defs>", hashes


def canvas_for(spec: dict[str, Any], figure: dict[str, Any]) -> tuple[int, int]:
    base = spec.get("canvas", {})
    width = int(figure.get("width", base.get("width", 1200)))
    height = int(figure.get("height", base.get("height", 675)))
    if width < 200 or height < 200:
        raise ValueError(f"figure {figure.get('id')}: canvas too small")
    return width, height


def figure_svg(spec: dict[str, Any], figure: dict[str, Any], defs: str) -> str:
    tokens = spec["tokens"]
    colors = tokens["colors"]
    width, height = canvas_for(spec, figure)
    font = tokens["font_family"]
    sizes = tokens["font_sizes"]
    nodes = figure.get("nodes", [])
    edges = figure.get("edges", [])
    node_by_id = {node.get("id"): node for node in nodes}
    if len(node_by_id) != len(nodes):
        raise ValueError(f"figure {figure.get('id')}: duplicate node id")
    lines = [
        f'<svg xmlns="{SVG_NS}" xmlns:xlink="{XLINK_NS}" width="{width}" height="{height}" '
        f'viewBox="0 0 {width} {height}" role="img" aria-labelledby="title" '
        f'font-family="{esc(font)}" data-style-version="{esc(spec.get("version", "1"))}">',
        f'<title id="title">{esc(figure.get("title", figure.get("id", "Figure")))}</title>',
        f'<desc>Synthetic only when case_id declares a synthetic example; otherwise transcribed from the supplied source.</desc>',
        defs,
        f'<rect id="background" width="100%" height="100%" fill="{colors["background"]}"/>',
        f'<g id="figure-title" fill="{colors["ink"]}" font-size="{int(sizes["title"])}" font-weight="600">'
        f'<text x="{width / 2:g}" y="48" text-anchor="middle">{esc(figure.get("title", ""))}</text></g>',
        '<g id="figure-edges" fill="none">',
    ]
    for edge in edges:
        source, target = edge.get("from"), edge.get("to")
        if source not in node_by_id or target not in node_by_id:
            raise ValueError(f"figure {figure.get('id')}: edge endpoint missing: {source}->{target}")
        a, b = node_by_id[source], node_by_id[target]
        kind = edge.get("kind", "arrow")
        if kind not in ("arrow", "inhibit", "link"):
            raise ValueError(f"unsupported edge kind {kind!r}")
        ax, ay, bx, by = float(a["x"]), float(a["y"]), float(b["x"]), float(b["y"])
        dx, dy = bx - ax, by - ay
        distance = (dx * dx + dy * dy) ** 0.5
        if distance <= 1e-6:
            raise ValueError(f"figure {figure.get('id')}: zero-length edge {edge.get('id')}")
        ux, uy = dx / distance, dy / distance
        start_pad = 55 * float(a.get("scale", 1))
        end_pad = 58 * float(b.get("scale", 1))
        if distance <= start_pad + end_pad + 20:
            raise ValueError(f"figure {figure.get('id')}: nodes too close for edge {edge.get('id')}")
        x1, y1 = ax + ux * start_pad, ay + uy * start_pad
        x2, y2 = bx - ux * end_pad, by - uy * end_pad
        dash = ' stroke-dasharray="8 6"' if edge.get("dashed") else ""
        lines.append(f'<path id="edge-{esc(edge["id"])}" class="edge" data-from="{esc(source)}" '
                     f'data-to="{esc(target)}" data-kind="{kind}" d="M{x1:g} {y1:g} L{x2:g} {y2:g}" '
                     f'stroke="{colors["ink"]}" stroke-width="{float(tokens["stroke_width"])}"{dash}/>' )
        if kind == "arrow":
            px, py = -uy, ux
            base_x, base_y = x2 - ux * 14, y2 - uy * 14
            points = (f"{x2:g},{y2:g} {base_x + px * 7:g},{base_y + py * 7:g} "
                      f"{base_x - px * 7:g},{base_y - py * 7:g}")
            lines.append(f'<polygon class="edge-terminal" points="{points}" fill="{colors["ink"]}"/>')
        elif kind == "inhibit":
            px, py = -uy * 10, ux * 10
            lines.append(f'<path class="edge-terminal" d="M{x2 - px:g} {y2 - py:g} L{x2 + px:g} {y2 + py:g}" '
                         f'stroke="{colors["ink"]}" stroke-width="{float(tokens["stroke_width"])}"/>')
        if edge.get("label"):
            lines.append(f'<text x="{(float(a["x"]) + float(b["x"])) / 2:g}" '
                         f'y="{(float(a["y"]) + float(b["y"])) / 2 - 10:g}" text-anchor="middle" '
                         f'fill="{colors["ink"]}" stroke="none" font-size="{int(sizes["small"])}">'
                         f'{esc(edge["label"])}</text>')
    lines.append('</g><g id="figure-nodes">')
    for node in nodes:
        component = node.get("component")
        if f"component-{component}" not in defs:
            raise ValueError(f"figure {figure.get('id')}: undeclared component {component!r}")
        x, y, scale = float(node["x"]), float(node["y"]), float(node.get("scale", 1))
        lines.append(f'<g id="node-{esc(node["id"])}" class="node" data-component="{esc(component)}" '
                     f'transform="translate({x:g} {y:g}) scale({scale:g}) translate(-50 -50)">'
                     f'<use href="#component-{esc(component)}" xlink:href="#component-{esc(component)}" '
                     f'width="100" height="100" data-color-role="{esc(spec["components"][component].get("color", "raster"))}"/>'
                     f'</g>')
        if node.get("label"):
            lines.append(f'<text id="label-{esc(node["id"])}" x="{x:g}" y="{y + 64 * scale:g}" '
                         f'text-anchor="middle" fill="{colors["ink"]}" font-size="{int(sizes["label"])}">'
                         f'{esc(node["label"])}</text>')
    lines.extend(['</g>', '</svg>'])
    return "\n".join(lines) + "\n"


def style_board(spec: dict[str, Any], defs: str) -> str:
    tokens = spec["tokens"]
    colors = tokens["colors"]
    roles = list(colors)
    width = max(1000, 160 * len(roles) + 80)
    tiles = []
    for index, role in enumerate(roles):
        x = 40 + index * 160
        tiles.append(f'<rect x="{x}" y="110" width="120" height="64" rx="10" fill="{colors[role]}"/>'
                     f'<text x="{x}" y="202" font-size="16" fill="{colors["ink"]}">{esc(role)}</text>'
                     f'<text x="{x}" y="226" font-size="14" fill="{colors["ink"]}">{colors[role]}</text>')
    thumbnails = []
    for index, component_id in enumerate(sorted(spec["components"])):
        x = 70 + index * 150
        thumbnails.append(f'<use href="#component-{component_id}" x="{x}" y="270" width="100" height="100"/>'
                          f'<text x="{x + 50}" y="405" text-anchor="middle" font-size="16" '
                          f'fill="{colors["ink"]}">{esc(component_id)}</text>')
    return (f'<svg xmlns="{SVG_NS}" width="{width}" height="450" viewBox="0 0 {width} 450" '
            f'font-family="{esc(tokens["font_family"])}"><title>Frozen visual system</title>{defs}'
            f'<rect width="100%" height="100%" fill="{colors["background"]}"/>'
            f'<text x="40" y="55" font-size="{int(tokens["font_sizes"]["title"])}" font-weight="600" '
            f'fill="{colors["ink"]}">Visual system — frozen tokens and canonical components</text>'
            + "".join(tiles) + "".join(thumbnails) + '</svg>\n')


def compile_board(args: argparse.Namespace) -> int:
    """Render frozen tokens and existing components before missing model assets exist."""
    spec = read_json(args.spec)
    if not isinstance(spec.get("tokens"), dict) or not isinstance(spec["tokens"].get("colors"), dict):
        raise ValueError("board requires tokens.colors")
    board_spec = copy.deepcopy(spec)
    available = {}
    for component_id, component in board_spec.get("components", {}).items():
        if component.get("kind") != "image":
            available[component_id] = component
            continue
        href = Path(str(component.get("href", "")))
        path = href if href.is_absolute() else args.asset_root / href
        if path.is_file():
            available[component_id] = component
    board_spec["components"] = available
    defs, _ = definitions(board_spec, args.asset_root)
    write_json(args.output_dir / "style_tokens.json", board_spec["tokens"])
    write_text(args.output_dir / "style_board.svg", style_board(board_spec, defs))
    print(json.dumps({"status": "board_compiled", "available_components": sorted(available),
                      "style_board": str(args.output_dir / "style_board.svg")}, ensure_ascii=False))
    return 0


def compile_system(args: argparse.Namespace) -> int:
    spec = read_json(args.spec)
    required = ("case_id", "tokens", "components", "figures")
    for key in required:
        if key not in spec:
            raise ValueError(f"visual system missing {key}")
    tokens = spec["tokens"]
    for key in ("font_family", "font_sizes", "colors", "stroke_width", "corner_radius"):
        if key not in tokens:
            raise ValueError(f"tokens missing {key}")
    for role, value in tokens["colors"].items():
        if not isinstance(value, str) or not HEX_COLOR.match(value):
            raise ValueError(f"color {role} must be #RRGGBB, got {value!r}")
    for role in ("ink", "background"):
        if role not in tokens["colors"]:
            raise ValueError(f"colors missing {role}")
    for role in ("title", "label", "small"):
        if float(tokens["font_sizes"].get(role, 0)) <= 0:
            raise ValueError(f"font_sizes missing positive {role}")
    if not spec["figures"]:
        raise ValueError("at least one figure is required")
    defs, hashes = definitions(spec, args.asset_root)
    out = args.output_dir
    write_text(out / "component_library.svg",
               f'<svg xmlns="{SVG_NS}" width="1" height="1" viewBox="0 0 100 100">{defs}</svg>\n')
    write_text(out / "style_board.svg", style_board(spec, defs))
    write_json(out / "style_tokens.json", tokens)
    stage_map: list[dict[str, Any]] = []
    manifest = copy.deepcopy(spec)
    manifest["component_sha256"] = hashes
    manifest["figure_outputs"] = []
    seen_ids: set[str] = set()
    for figure in spec["figures"]:
        fid = str(figure.get("id", ""))
        if not re.match(r"^[a-z][a-z0-9_-]*$", fid) or fid in seen_ids:
            raise ValueError(f"invalid or repeated figure id: {fid!r}")
        seen_ids.add(fid)
        path = out / "figures" / f"{fid}.svg"
        write_text(path, figure_svg(spec, figure, defs))
        manifest["figure_outputs"].append(str(path.relative_to(out)))
        for node in figure.get("nodes", []):
            stage_map.append({"figure_id": fid, "stage_node_id": node["id"],
                              "component_id": node["component"],
                              "component_sha256": hashes.get(node["component"], "vector-symbol")})
    write_json(out / "asset_stage_map.json", {"case_id": spec["case_id"], "mappings": stage_map})
    write_json(out / "visual_system.resolved.json", manifest)
    print(json.dumps({"status": "compiled", "figures": len(spec["figures"]),
                      "components": len(spec["components"]), "output_dir": str(out)}, ensure_ascii=False))
    return 0


def verify_system(args: argparse.Namespace) -> int:
    spec = read_json(args.spec)
    out = args.output_dir
    checks: list[dict[str, Any]] = []

    def check(name: str, passed: bool, detail: str) -> None:
        checks.append({"check": name, "passed": bool(passed), "detail": detail})

    if args.case:
        case = read_json(args.case)
        check("case_id_match", case.get("case_id") == spec.get("case_id"), "visual spec and case identifiers")
    library = out / "component_library.svg"
    check("component_library_exists", library.is_file(), str(library))
    reference_defs = None
    allowed_colors = set(spec["tokens"]["colors"].values()) | {"none"}
    for figure in spec["figures"]:
        fid = figure["id"]
        path = out / "figures" / f"{fid}.svg"
        try:
            root = ET.parse(path).getroot()
        except (OSError, ET.ParseError) as exc:
            check("svg_parse", False, f"{fid}: {exc}")
            continue
        check("svg_parse", True, fid)
        defs = root.find(f"{{{SVG_NS}}}defs")
        canonical = ET.tostring(defs, encoding="unicode") if defs is not None else None
        if reference_defs is None:
            reference_defs = canonical
        check("shared_defs_identical", canonical == reference_defs, fid)
        check("font_token_frozen", root.attrib.get("font-family") == spec["tokens"]["font_family"], fid)
        nodes = root.findall(f".//{{{SVG_NS}}}g[@class='node']")
        edges = root.findall(f".//{{{SVG_NS}}}path[@class='edge']")
        check("node_count_regression", len(nodes) == len(figure.get("nodes", [])),
              f"{fid}: {len(nodes)} vs {len(figure.get('nodes', []))}")
        check("edge_count_regression", len(edges) == len(figure.get("edges", [])),
              f"{fid}: {len(edges)} vs {len(figure.get('edges', []))}")
        actual_pairs = {(node.attrib.get("id"), node.attrib.get("data-component")) for node in nodes}
        expected_pairs = {(f"node-{n['id']}", n["component"]) for n in figure.get("nodes", [])}
        check("stage_component_map", actual_pairs == expected_pairs, fid)
        actual_text = [element.text or "" for element in root.iter(f"{{{SVG_NS}}}text")]
        expected_text = ([n["label"] for n in figure.get("nodes", []) if n.get("label")]
                         + [e["label"] for e in figure.get("edges", []) if e.get("label")])
        check("all_stage_labels_verbatim", all(text in actual_text for text in expected_text), fid)
        width, height = canvas_for(spec, figure)
        check("canvas_regression", root.attrib.get("viewBox") == f"0 0 {width} {height}", fid)
        undeclared = []
        marker_nodes = [node for node in nodes]
        for group in marker_nodes:
            uses = list(group.iter(f"{{{SVG_NS}}}use"))
            if len(uses) != 1 or uses[0].attrib.get("href") != f"#component-{group.attrib.get('data-component')}":
                undeclared.append(group.attrib.get("id"))
        check("nodes_use_shared_symbols", not undeclared, f"{fid}: {undeclared}")
        bad_colors = []
        for element in root.iter():
            for attribute in ("fill", "stroke"):
                value = element.attrib.get(attribute)
                if value and value not in allowed_colors and not value.startswith("url(") and not value.startswith("data:"):
                    bad_colors.append(value)
        check("only_frozen_palette", not bad_colors, f"{fid}: {sorted(set(bad_colors))}")
    failures = [item for item in checks if not item["passed"]]
    report = {"case_id": spec["case_id"], "status": "pass" if not failures else "fail",
              "checks": checks, "failure_count": len(failures),
              "scope": "XML, symbol identity, frozen font/palette, exact declared text and scene-count regression checks."}
    write_json(args.report, report)
    print(json.dumps({"status": report["status"], "checks": len(checks), "failures": len(failures)}, ensure_ascii=False))
    return 0 if not failures else 2


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)
    board_parser = sub.add_parser("board", help="compile tokens and currently available components only")
    board_parser.add_argument("--spec", type=Path, required=True)
    board_parser.add_argument("--asset-root", type=Path, required=True)
    board_parser.add_argument("--output-dir", type=Path, required=True)
    board_parser.set_defaults(func=compile_board)
    compile_parser = sub.add_parser("compile")
    compile_parser.add_argument("--spec", type=Path, required=True)
    compile_parser.add_argument("--asset-root", type=Path, required=True)
    compile_parser.add_argument("--output-dir", type=Path, required=True)
    compile_parser.set_defaults(func=compile_system)
    verify_parser = sub.add_parser("verify")
    verify_parser.add_argument("--spec", type=Path, required=True)
    verify_parser.add_argument("--case", type=Path, help="optional case.json for case_id reconciliation")
    verify_parser.add_argument("--output-dir", type=Path, required=True)
    verify_parser.add_argument("--report", type=Path, required=True)
    verify_parser.set_defaults(func=verify_system)
    return parser


def main() -> int:
    try:
        args = build_parser().parse_args()
        return args.func(args)
    except (ValueError, KeyError, TypeError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
