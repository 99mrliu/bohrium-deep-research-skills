#!/usr/bin/env python3
"""Deterministic, semantics-first SVG series style compiler (stdlib only).

The compiler changes presentation, never scientific text or geometry.  It requires
semantic roles on visible SVG leaves; it is deliberately not an arbitrary artwork
restyler.  See references/semantic-contract.md for the input contract.
"""
from __future__ import annotations

import argparse
import copy
import hashlib
import json
import re
import sys
import xml.etree.ElementTree as ET
from pathlib import Path, PurePosixPath
from typing import Any

SVG_NS = "http://www.w3.org/2000/svg"
XLINK_NS = "http://www.w3.org/1999/xlink"
ET.register_namespace("", SVG_NS)
ET.register_namespace("xlink", XLINK_NS)
Q = lambda tag: f"{{{SVG_NS}}}{tag}"
XHREF = f"{{{XLINK_NS}}}href"
ROLE_RE = re.compile(r"^[a-z][a-z0-9-]*$")
SAFE_ID_RE = re.compile(r"[^A-Za-z0-9_.-]+")
GEOMETRY_ATTRS = {
    "x", "y", "x1", "x2", "y1", "y2", "cx", "cy", "r", "rx", "ry",
    "d", "points", "width", "height", "viewBox", "transform", "dx", "dy",
    "rotate", "refX", "refY", "markerWidth", "markerHeight", "orient",
}
MANAGED_ATTRS = {
    "fill", "fill-opacity", "fill-rule", "stroke", "stroke-width",
    "stroke-opacity", "stroke-linecap", "stroke-linejoin", "stroke-dasharray",
    "stroke-dashoffset", "font-family", "font-size", "font-weight", "font-style",
    "opacity", "color", "marker-start", "marker-mid", "marker-end", "text-anchor",
}
TEXT_TAGS = {"text", "textPath", "title", "desc"}
LEAF_TAGS = {
    "rect", "circle", "ellipse", "line", "polyline", "polygon", "path",
    "text", "use", "image",
}
SKIP_TAGS = {"defs", "marker", "clipPath", "mask", "pattern", "style"}


class CompilerError(Exception):
    """Actionable input, consistency, or preservation failure."""


def load_json(path: Path) -> Any:
    try:
        with path.open("r", encoding="utf-8") as handle:
            return json.load(handle)
    except json.JSONDecodeError as exc:
        raise CompilerError(f"invalid JSON in {path}: {exc}") from exc


def dump_json(path: Path, value: Any) -> None:
    path.write_text(json.dumps(value, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")


def sha_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def sha_file(path: Path) -> str:
    return sha_bytes(path.read_bytes())


def canonical(value: Any) -> str:
    return json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=False)


def local(tag: str) -> str:
    return tag.rsplit("}", 1)[-1]


def safe_component(value: str) -> str:
    result = SAFE_ID_RE.sub("-", value).strip("-")
    if not result:
        raise CompilerError(f"cannot make a safe SVG id from {value!r}")
    return result


def resolve_ref(value: Any, tokens: dict[str, Any], stack: tuple[str, ...] = ()) -> Any:
    if not isinstance(value, str) or not value.startswith("$"):
        return value
    name = value[1:]
    if name in stack:
        raise CompilerError(f"cyclic token reference: {' -> '.join(stack + (name,))}")
    if name not in tokens:
        raise CompilerError(f"unknown design token ${name}")
    return resolve_ref(tokens[name], tokens, stack + (name,))


def compile_style(spec: dict[str, Any]) -> dict[str, Any]:
    if not isinstance(spec, dict):
        raise CompilerError("style specification must be a JSON object")
    if spec.get("schema_version") != "series-style/v1":
        raise CompilerError("style schema_version must be 'series-style/v1'")
    tokens = spec.get("tokens")
    roles = spec.get("roles")
    markers = spec.get("markers", {})
    if not isinstance(tokens, dict) or not isinstance(roles, dict) or not isinstance(markers, dict):
        raise CompilerError("style requires object-valued tokens, roles, and markers")
    resolved_tokens = {key: resolve_ref(value, tokens) for key, value in sorted(tokens.items())}
    resolved_roles: dict[str, dict[str, Any]] = {}
    for role, properties in sorted(roles.items()):
        if not ROLE_RE.fullmatch(role):
            raise CompilerError(f"invalid semantic role name {role!r}")
        if not isinstance(properties, dict):
            raise CompilerError(f"role {role!r} must contain a property object")
        resolved: dict[str, Any] = {}
        for prop, raw in sorted(properties.items()):
            if prop not in MANAGED_ATTRS and prop != "text-anchor":
                raise CompilerError(f"role {role!r} uses unsupported property {prop!r}")
            value = resolve_ref(raw, tokens)
            if prop.startswith("marker-") and isinstance(value, str) and value != "none":
                if value not in markers:
                    raise CompilerError(f"role {role!r} property {prop} must be 'none' or a defined marker name")
                value = f"url(#ssc-{safe_component(value)})"
            if isinstance(value, str) and ("</style" in value.lower() or "\x00" in value):
                raise CompilerError(f"unsafe CSS value for {role}.{prop}")
            resolved[prop] = str(value)
        resolved_roles[role] = resolved
    resolved_markers: dict[str, dict[str, Any]] = {}
    for name, marker in sorted(markers.items()):
        if not isinstance(marker, dict):
            raise CompilerError(f"marker {name!r} must be an object")
        resolved_markers[name] = {
            key: resolve_ref(value, tokens) for key, value in sorted(marker.items())
        }
    lines = ["/* Deterministic series-style tokens; presentation attributes mirror these rules. */", ":root {"]
    for key, value in resolved_tokens.items():
        lines.append(f"  --ssc-{key.replace('.', '-')}: {value};")
    lines.append("}")
    for role, properties in resolved_roles.items():
        lines.append(f".ssc.role-{role} {{")
        for prop, value in properties.items():
            lines.append(f"  {prop}: {value};")
        lines.append("}")
    css = "\n".join(lines) + "\n"
    payload = {"tokens": resolved_tokens, "roles": resolved_roles, "markers": resolved_markers}
    return {
        "schema_version": "series-style-compiled/v1",
        "style_sha256": sha_bytes(canonical(payload).encode("utf-8")),
        **payload,
        "css": css,
    }


def write_tokens(compiled: dict[str, Any], output_dir: Path) -> None:
    output_dir.mkdir(parents=True, exist_ok=True)
    dump_json(output_dir / "style_tokens.json", compiled)
    (output_dir / "style.css").write_text(compiled["css"], encoding="utf-8")


def parse_svg(path: Path) -> ET.ElementTree:
    try:
        tree = ET.parse(path)
    except (ET.ParseError, OSError) as exc:
        raise CompilerError(f"cannot parse SVG {path}: {exc}") from exc
    if local(tree.getroot().tag) != "svg":
        raise CompilerError(f"{path} does not have an SVG root")
    return tree


def is_generated(element: ET.Element) -> bool:
    return element.get("data-ssc-generated") == "series-style-compiler"


def original_elements(root: ET.Element, include_style: bool = False) -> list[ET.Element]:
    result: list[ET.Element] = []

    def walk(element: ET.Element) -> None:
        if is_generated(element):
            return
        if local(element.tag) == "style" and not include_style:
            return
        result.append(element)
        for child in list(element):
            walk(child)

    walk(root)
    return result


def text_signature(root: ET.Element) -> list[str]:
    elements = original_elements(root)
    text_ids = {id(el) for el in elements if local(el.tag) in TEXT_TAGS}
    result = []
    for element in elements:
        if local(element.tag) not in TEXT_TAGS:
            continue
        # Only outer text containers; tspan content is included by itertext().
        result.append("".join(element.itertext()))
    return result


def protected_attrs(element: ET.Element, mapped_use: bool) -> dict[str, str]:
    ignored = set(MANAGED_ATTRS) | {"class", "style", "data-role", "data-ssc-inherited-role"}
    if local(element.tag) == "svg":
        ignored |= {"data-series-id", "data-style-hash"}
    if mapped_use:
        ignored |= {"href", XHREF}
    return {key: value for key, value in element.attrib.items() if key not in ignored}


def preservation_report(source: ET.Element, output: ET.Element) -> dict[str, Any]:
    before = original_elements(source)
    after = original_elements(output)
    if len(before) != len(after):
        raise CompilerError(f"scientific node count changed: {len(before)} -> {len(after)}")
    for index, (left, right) in enumerate(zip(before, after)):
        if local(left.tag) != local(right.tag):
            raise CompilerError(f"node {index} tag changed: {local(left.tag)} -> {local(right.tag)}")
        mapped = local(left.tag) == "use" and bool(left.get("data-asset"))
        if protected_attrs(left, mapped) != protected_attrs(right, mapped):
            raise CompilerError(f"protected geometry/content attribute changed at node {index} <{local(left.tag)}>")
    if text_signature(source) != text_signature(output):
        raise CompilerError("scientific text changed during style compilation")
    for attr in ("width", "height", "viewBox"):
        if source.get(attr) != output.get(attr):
            raise CompilerError(f"canvas orientation attribute {attr} changed")
    return {
        "source_original_node_count": len(before),
        "output_original_node_count": len(after),
        "text_sha256": sha_bytes(canonical(text_signature(source)).encode("utf-8")),
        "text_values": text_signature(source),
        "orientation": {key: source.get(key) for key in ("width", "height", "viewBox")},
        "protected_content_preserved": True,
    }


def role_from(element: ET.Element) -> str | None:
    explicit = element.get("data-role")
    if explicit:
        return explicit
    for cls in element.get("class", "").split():
        if cls.startswith("role-"):
            return cls[5:]
    return None


def normalize_tree(root: ET.Element, compiled: dict[str, Any], generated: bool = False) -> dict[str, int]:
    counts: dict[str, int] = {}

    def strip_managed(element: ET.Element) -> None:
        element.attrib.pop("style", None)
        for attr in MANAGED_ATTRS:
            element.attrib.pop(attr, None)

    def walk(element: ET.Element, inherited: str | None, in_definition: bool = False) -> None:
        tag = local(element.tag)
        if tag == "style" and not generated:
            return
        if tag in SKIP_TAGS and tag != "defs":
            return
        if tag == "defs":
            for child in list(element):
                if local(child.tag) == "symbol":
                    walk(child, None, True)
            return
        if tag == "foreignObject":
            raise CompilerError("foreignObject is not supported by deterministic normalization")
        own = role_from(element)
        role = own or inherited
        if own and own not in compiled["roles"]:
            raise CompilerError(f"unmapped semantic role {own!r}; add it to style.roles or correct the annotation")
        if tag in LEAF_TAGS and role is None:
            raise CompilerError(f"visible <{tag}> has no semantic data-role (or role-* class)")
        if role:
            if role not in compiled["roles"]:
                raise CompilerError(f"unmapped inherited semantic role {role!r}")
            strip_managed(element)
            element.set("class", f"ssc role-{role}")
            element.set("data-role", role)
            if own is None and inherited:
                element.set("data-ssc-inherited-role", inherited)
            for prop, value in compiled["roles"][role].items():
                element.set(prop, value)
            if own or tag in LEAF_TAGS:
                counts[role] = counts.get(role, 0) + 1
        elif tag in {"g", "svg", "symbol"}:
            element.set("class", "ssc")
        for child in list(element):
            # tspans inherit their outer text role and cannot carry stale overrides.
            if local(child.tag) == "tspan" and role:
                strip_managed(child)
                child.attrib.pop("class", None)
            walk(child, role, in_definition)

    walk(root, None)
    return counts


def marker_definition(name: str, spec: dict[str, Any]) -> ET.Element:
    marker = ET.Element(Q("marker"), {
        "id": f"ssc-{safe_component(name)}",
        "viewBox": str(spec.get("viewBox", "0 0 10 10")),
        "refX": str(spec.get("refX", "9")),
        "refY": str(spec.get("refY", "5")),
        "markerWidth": str(spec.get("width", spec.get("markerWidth", "7"))),
        "markerHeight": str(spec.get("height", spec.get("markerHeight", "7"))),
        "orient": str(spec.get("orient", "auto")),
        "markerUnits": str(spec.get("markerUnits", "strokeWidth")),
    })
    ET.SubElement(marker, Q("path"), {
        "d": str(spec.get("path", "M 0 0 L 10 5 L 0 10 z")),
        "fill": str(spec.get("fill", "#000000")),
        "stroke": str(spec.get("stroke", "none")),
    })
    return marker


def rewrite_asset_ids(element: ET.Element, prefix: str, id_map: dict[str, str]) -> None:
    for child in element.iter():
        if child is element:
            continue  # The public symbol id is the registry key; prefix only its contents.
        old = child.get("id")
        if old:
            id_map[old] = f"{prefix}-{safe_component(old)}"
    for child in element.iter():
        if child is element:
            continue
        for attr, value in list(child.attrib.items()):
            if attr == "id":
                child.set(attr, id_map[value])
            elif attr in {"href", XHREF} and value.startswith("#"):
                if value[1:] in id_map:
                    child.set(attr, "#" + id_map[value[1:]])
            else:
                def replace_url(match: re.Match[str]) -> str:
                    target = match.group(1)
                    return f"url(#{id_map.get(target, target)})"
                child.set(attr, re.sub(r"url\(#([^\)]+)\)", replace_url, value))


def asset_symbol(asset_id: str, path: Path, compiled: dict[str, Any]) -> tuple[ET.Element, dict[str, Any]]:
    tree = parse_svg(path)
    root = tree.getroot()
    view_box = root.get("viewBox")
    if not view_box:
        width, height = root.get("width"), root.get("height")
        if not width or not height or not re.fullmatch(r"[0-9.]+", width) or not re.fullmatch(r"[0-9.]+", height):
            raise CompilerError(f"asset {asset_id} needs viewBox or numeric width/height")
        view_box = f"0 0 {width} {height}"
    symbol_id = f"ssc-asset-{safe_component(asset_id)}"
    symbol = ET.Element(Q("symbol"), {"id": symbol_id, "viewBox": view_box})
    for child in list(root):
        if local(child.tag) == "style":
            continue
        symbol.append(copy.deepcopy(child))
    rewrite_asset_ids(symbol, symbol_id, {})
    counts = normalize_tree(symbol, compiled, generated=True)
    return symbol, {"symbol_id": symbol_id, "viewBox": view_box, "role_counts": counts}


def load_assets(map_path: Path | None) -> dict[str, Any]:
    if map_path is None:
        return {"schema_version": "asset-stage/v1", "assets": {}, "bindings": []}
    value = load_json(map_path)
    if not isinstance(value, dict):
        raise CompilerError("asset map must be a JSON object")
    if value.get("schema_version") != "asset-stage/v1":
        raise CompilerError("asset map schema_version must be 'asset-stage/v1'")
    if not isinstance(value.get("assets"), dict) or not isinstance(value.get("bindings"), list):
        raise CompilerError("asset map requires object assets and list bindings")
    return value


def bind_assets(
    root: ET.Element,
    panel_id: str,
    asset_map: dict[str, Any],
    map_path: Path | None,
    generated_defs: ET.Element,
    compiled: dict[str, Any],
) -> list[dict[str, Any]]:
    records = []
    made: dict[str, str] = {}
    for binding in asset_map["bindings"]:
        if binding.get("panel") != panel_id:
            continue
        asset_id = binding.get("asset")
        stage = binding.get("stage")
        target = binding.get("target")
        if not all(isinstance(v, str) and v for v in (asset_id, stage, target)):
            raise CompilerError(f"invalid asset binding for panel {panel_id}")
        if asset_id not in asset_map["assets"]:
            raise CompilerError(f"binding references unknown asset {asset_id!r}")
        asset = asset_map["assets"][asset_id]
        stages = asset.get("stages", [])
        if stages and stage not in stages:
            raise CompilerError(f"asset {asset_id!r} is not registered for stage {stage!r}")
        matches = [el for el in root.iter() if el.get("id") == target]
        if len(matches) != 1 or local(matches[0].tag) != "use":
            raise CompilerError(f"panel {panel_id}: binding target {target!r} must identify exactly one <use>")
        use = matches[0]
        declared = use.get("data-asset")
        if declared and declared != asset_id:
            raise CompilerError(f"target {target!r} declares {declared!r}, not bound asset {asset_id!r}")
        use.set("data-asset", asset_id)
        if asset_id not in made:
            if map_path is None:
                raise CompilerError("an asset map path is required when bindings exist")
            asset_path = (map_path.parent / asset["path"]).resolve()
            symbol, details = asset_symbol(asset_id, asset_path, compiled)
            generated_defs.append(symbol)
            made[asset_id] = details["symbol_id"]
            records.append({
                "asset": asset_id, "stage": stage, "target": target, "panel": panel_id,
                "asset_path": asset["path"], "asset_sha256": sha_file(asset_path),
                "symbol_id": details["symbol_id"], "resolved_count": 1,
                "source_reused": True,
            })
        else:
            records.append({
                "asset": asset_id, "stage": stage, "target": target, "panel": panel_id,
                "asset_path": asset["path"], "asset_sha256": sha_file((map_path.parent / asset["path"]).resolve()),
                "symbol_id": made[asset_id], "resolved_count": 1, "source_reused": True,
            })
        href = "#" + made[asset_id]
        use.set("href", href)
        use.set(XHREF, href)
    return records


def validate_uses(root: ET.Element) -> None:
    all_ids = [el.get("id") for el in root.iter() if el.get("id")]
    duplicates = sorted({value for value in all_ids if all_ids.count(value) > 1})
    if duplicates:
        raise CompilerError(f"duplicate SVG IDs make symbol/marker resolution ambiguous: {duplicates}")
    ids = set(all_ids)
    for use in root.iter(Q("use")):
        href = use.get("href") or use.get(XHREF)
        if not href:
            raise CompilerError("<use> has neither href nor xlink:href")
        if href.startswith("#"):
            if href[1:] not in ids:
                raise CompilerError(f"dangling SVG symbol reference {href}")
        elif use.get("data-asset"):
            raise CompilerError(f"mapped asset was not resolved locally: {href}")
        else:
            raise CompilerError(f"external <use> reference {href!r} must be registered in assets_map")


def compile_panel(
    source_path: Path,
    panel_id: str,
    series_id: str,
    compiled: dict[str, Any],
    asset_map: dict[str, Any],
    map_path: Path | None,
) -> tuple[bytes, dict[str, Any], list[dict[str, Any]]]:
    tree = parse_svg(source_path)
    source = copy.deepcopy(tree.getroot())
    root = tree.getroot()
    # Remove superseded source CSS. Scientific/style-free nodes remain in place.
    for parent in root.iter():
        for child in list(parent):
            if local(child.tag) == "style" and not is_generated(child):
                parent.remove(child)
    root.set("data-series-id", series_id)
    root.set("data-style-hash", compiled["style_sha256"])
    style = ET.Element(Q("style"), {"data-ssc-generated": "series-style-compiler"})
    style.text = compiled["css"]
    root.insert(0, style)
    defs = ET.Element(Q("defs"), {"data-ssc-generated": "series-style-compiler"})
    for name, marker in compiled["markers"].items():
        defs.append(marker_definition(name, marker))
    root.insert(1, defs)
    role_counts = normalize_tree(root, compiled)
    bindings = bind_assets(root, panel_id, asset_map, map_path, defs, compiled)
    # Normalize mapped <use> after bind_assets (which can add data-asset but not roles).
    for use in root.iter(Q("use")):
        if role_from(use) and not use.get("class"):
            raise CompilerError("internal error: mapped use was not normalized")
    validate_uses(root)
    preservation = preservation_report(source, root)
    xml = ET.tostring(root, encoding="utf-8", xml_declaration=True, short_empty_elements=True)
    reparsed = ET.fromstring(xml)
    preservation_report(source, reparsed)
    return xml, {"role_counts": role_counts, **preservation}, bindings


def safe_output_name(value: str) -> str:
    path = PurePosixPath(value)
    if path.is_absolute() or ".." in path.parts or "\\" in value or not value.endswith(".svg"):
        raise CompilerError(f"unsafe or non-SVG output path {value!r}")
    return value


def validate_manifest(manifest: dict[str, Any]) -> None:
    if manifest.get("schema_version") != "series-manifest/v1":
        raise CompilerError("manifest schema_version must be 'series-manifest/v1'")
    if not isinstance(manifest.get("series_id"), str) or not manifest["series_id"]:
        raise CompilerError("manifest requires a nonempty series_id")
    panels = manifest.get("panels")
    if not isinstance(panels, list) or not panels:
        raise CompilerError("manifest requires at least one panel")
    ids, outputs = set(), set()
    for panel in panels:
        pid, output = panel.get("id"), panel.get("output")
        if not isinstance(pid, str) or not pid or not isinstance(panel.get("source"), str):
            raise CompilerError("each panel requires id, source, and output")
        safe_output_name(output)
        if pid in ids or output in outputs:
            raise CompilerError("panel ids and output paths must be unique")
        ids.add(pid)
        outputs.add(output)


def approved_records(approved_dir: Path | None) -> tuple[dict[str, Any] | None, dict[str, Any]]:
    if approved_dir is None:
        return None, {}
    audit_path = approved_dir / "audit.json"
    if not audit_path.is_file():
        raise CompilerError(f"approved directory lacks audit.json: {approved_dir}")
    audit = load_json(audit_path)
    return audit, {p["id"]: p for p in audit.get("panels", [])}


def verify_output_svg(
    source_path: Path,
    output_path: Path,
    panel_id: str,
    series_id: str,
    compiled: dict[str, Any],
    asset_map: dict[str, Any],
) -> dict[str, Any]:
    source_tree = parse_svg(source_path)
    output_tree = parse_svg(output_path)
    root = output_tree.getroot()
    if root.get("data-style-hash") != compiled["style_sha256"]:
        raise CompilerError(f"{output_path}: frozen style hash differs")
    if root.get("data-series-id") != series_id:
        raise CompilerError(f"{output_path}: series id differs")
    styles = [el for el in root.iter(Q("style")) if is_generated(el)]
    if len(styles) != 1 or styles[0].text != compiled["css"]:
        raise CompilerError(f"{output_path}: embedded token CSS differs or is missing")
    # Direct checks on every semantic element detect drift even in a disposable
    # copy whose output hash was deliberately recomputed by a regression test.
    for element in original_elements(root):
        role = role_from(element)
        if role and local(element.tag) not in {"defs", "marker"}:
            if role not in compiled["roles"]:
                raise CompilerError(f"{output_path}: unmapped semantic role {role!r}")
            expected = compiled["roles"][role]
            for prop, value in expected.items():
                if element.get(prop) != value:
                    raise CompilerError(
                        f"{output_path}: token drift on {panel_id} role {role}: "
                        f"{prop}={element.get(prop)!r}, expected {value!r}"
                    )
            expected_class = f"ssc role-{role}"
            if element.get("class") != expected_class:
                raise CompilerError(f"{output_path}: unstable semantic class on role {role}")
    preservation = preservation_report(source_tree.getroot(), root)
    validate_uses(root)
    # Check binding target hrefs without adding a second copy of symbols.
    for binding in asset_map["bindings"]:
        if binding.get("panel") != panel_id:
            continue
        target = binding["target"]
        matches = [el for el in root.iter(Q("use")) if el.get("id") == target]
        expected_href = f"#ssc-asset-{safe_component(binding['asset'])}"
        if len(matches) != 1 or matches[0].get("href") != expected_href:
            raise CompilerError(f"{output_path}: asset binding drift at {target}")
    return preservation


def compile_series(args: argparse.Namespace) -> dict[str, Any]:
    manifest_path = Path(args.manifest).resolve()
    style_path = Path(args.style).resolve()
    output_dir = Path(args.output_dir).resolve()
    approved_dir = Path(args.approved_dir).resolve() if args.approved_dir else None
    if approved_dir == output_dir:
        raise CompilerError("--approved-dir must differ from --output-dir; never overwrite approved figures")
    manifest = load_json(manifest_path)
    validate_manifest(manifest)
    compiled = compile_style(load_json(style_path))
    map_value = args.assets_map or manifest.get("assets_map")
    map_path = (manifest_path.parent / map_value).resolve() if map_value else None
    asset_map = load_assets(map_path)
    output_dir.mkdir(parents=True, exist_ok=True)
    write_tokens(compiled, output_dir)
    registry_assets: dict[str, Any] = {}
    materialized_names: set[str] = set()
    for asset_id, raw_asset in asset_map["assets"].items():
        if not isinstance(raw_asset, dict) or not isinstance(raw_asset.get("path"), str):
            raise CompilerError(f"asset {asset_id!r} requires an object with a path")
        if map_path is None:
            raise CompilerError("registered assets require an asset map path")
        asset_source = (map_path.parent / raw_asset["path"]).resolve()
        asset_bytes = asset_source.read_bytes()
        # Parse now so a registered but malformed asset cannot silently enter a reusable registry.
        parse_svg(asset_source)
        relative_asset = f"assets/{safe_component(asset_id)}.svg"
        if relative_asset in materialized_names:
            raise CompilerError(f"asset IDs collide after safe filename normalization at {relative_asset}")
        materialized_names.add(relative_asset)
        materialized = output_dir / relative_asset
        materialized.parent.mkdir(parents=True, exist_ok=True)
        materialized.write_bytes(asset_bytes)
        registry_asset = dict(raw_asset)
        registry_asset["source_path"] = raw_asset["path"]
        registry_asset["path"] = relative_asset
        registry_asset["sha256"] = sha_bytes(asset_bytes)
        registry_assets[asset_id] = registry_asset
    approved_audit, approved_by_id = approved_records(approved_dir)
    if approved_audit and approved_audit.get("style_sha256") != compiled["style_sha256"]:
        # No approved panel may be reused under different frozen tokens.
        approved_by_id = {}
    panel_records, registry_records = [], []
    reused, compiled_now = [], []
    for panel in manifest["panels"]:
        pid = panel["id"]
        source_path = (manifest_path.parent / panel["source"]).resolve()
        output_path = output_dir / safe_output_name(panel["output"])
        output_path.parent.mkdir(parents=True, exist_ok=True)
        source_hash = sha_file(source_path)
        prior = approved_by_id.get(pid)
        did_reuse = False
        if prior and prior.get("source_sha256") == source_hash:
            approved_svg = approved_dir / panel["output"]
            if not approved_svg.is_file() or sha_file(approved_svg) != prior.get("output_sha256"):
                raise CompilerError(f"approved figure failed its recorded hash: {approved_svg}")
            verify_output_svg(source_path, approved_svg, pid, manifest["series_id"], compiled, asset_map)
            output_path.write_bytes(approved_svg.read_bytes())
            did_reuse = True
            reused.append(pid)
            preservation = verify_output_svg(source_path, output_path, pid, manifest["series_id"], compiled, asset_map)
            details = {"role_counts": prior.get("role_counts", {}), **preservation}
            # Reconstruct reusable registry metadata from the approved audit.
            registry_records.extend([r for r in approved_audit.get("asset_bindings", []) if r.get("panel") == pid])
        else:
            xml, details, bindings = compile_panel(
                source_path, pid, manifest["series_id"], compiled, asset_map, map_path
            )
            output_path.write_bytes(xml)
            verify_output_svg(source_path, output_path, pid, manifest["series_id"], compiled, asset_map)
            registry_records.extend(bindings)
            compiled_now.append(pid)
        output_hash = sha_file(output_path)
        if prior and prior.get("source_sha256") == source_hash and output_hash != prior.get("output_sha256"):
            raise CompilerError(f"unchanged approved panel {pid} did not remain byte-identical")
        panel_records.append({
            "id": pid, "source": panel["source"], "output": panel["output"],
            "source_sha256": source_hash, "output_sha256": output_hash,
            "reused_approved": did_reuse, **details,
        })
    audit = {
        "schema_version": "series-audit/v1",
        "synthetic_fixture": bool(manifest.get("synthetic_fixture", False)),
        "series_id": manifest["series_id"],
        "style_sha256": compiled["style_sha256"],
        "style_config": "style_tokens.json",
        "token_css": "style.css",
        "asset_registry": "asset_registry.json",
        "panels": panel_records,
        "asset_bindings": registry_records,
        "status": "complete",
        "checks": {
            "text_preserved": True, "geometry_and_orientation_preserved": True,
            "original_node_counts_preserved": True, "roles_mapped": True,
            "symbols_resolved": True, "frozen_tokens_match": True,
        },
    }
    dump_json(output_dir / "audit.json", audit)
    dump_json(output_dir / "asset_registry.json", {
        "schema_version": "asset-stage-registry/v1",
        "series_id": manifest["series_id"],
        "style_sha256": compiled["style_sha256"],
        "assets": registry_assets,
        "bindings": registry_records,
        "all_bindings_resolved": True,
    })
    incremental = {
        "schema_version": "incremental-regression/v1",
        "approved_baseline_used": approved_dir is not None,
        "style_sha256": compiled["style_sha256"],
        "unchanged_panels_reused_byte_identically": reused,
        "panels_compiled_from_current_sources": compiled_now,
        "approved_sources_modified": False,
        "prior_approved_files_written": False,
        "status": "complete",
    }
    dump_json(output_dir / "incremental_report.json", incremental)
    dump_json(output_dir / "series_manifest.json", {
        "schema_version": manifest["schema_version"], "series_id": manifest["series_id"],
        "synthetic_fixture": manifest.get("synthetic_fixture", False),
        "panels": [{"id": p["id"], "output": p["output"]} for p in manifest["panels"]],
    })
    return {"audit": audit, "incremental": incremental}


def verify_series(args: argparse.Namespace) -> dict[str, Any]:
    manifest_path = Path(args.manifest).resolve()
    manifest = load_json(manifest_path)
    validate_manifest(manifest)
    output_dir = Path(args.output_dir).resolve()
    compiled = compile_style(load_json(Path(args.style).resolve()))
    map_value = args.assets_map or manifest.get("assets_map")
    map_path = (manifest_path.parent / map_value).resolve() if map_value else None
    asset_map = load_assets(map_path)
    audit_path = output_dir / "audit.json"
    audit = load_json(audit_path)
    if audit.get("style_sha256") != compiled["style_sha256"]:
        raise CompilerError("audit and frozen style hashes differ")
    by_id = {p["id"]: p for p in audit.get("panels", [])}
    for panel in manifest["panels"]:
        pid = panel["id"]
        source_path = (manifest_path.parent / panel["source"]).resolve()
        output_path = output_dir / panel["output"]
        if pid not in by_id:
            raise CompilerError(f"audit is missing panel {pid}")
        if sha_file(output_path) != by_id[pid].get("output_sha256"):
            raise CompilerError(f"output hash drift for panel {pid}: {output_path}")
        verify_output_svg(source_path, output_path, pid, manifest["series_id"], compiled, asset_map)
    frozen = load_json(output_dir / "style_tokens.json")
    if (frozen.get("style_sha256") != compiled["style_sha256"] or frozen.get("roles") != compiled["roles"]
            or frozen.get("tokens") != compiled["tokens"] or frozen.get("markers") != compiled["markers"]
            or frozen.get("css") != compiled["css"]):
        raise CompilerError("style_tokens.json has drifted from the style specification")
    if (output_dir / "style.css").read_text(encoding="utf-8") != compiled["css"]:
        raise CompilerError("style.css has drifted from the style specification")
    registry = load_json(output_dir / "asset_registry.json")
    if registry.get("style_sha256") != compiled["style_sha256"]:
        raise CompilerError("asset registry and frozen style hashes differ")
    if registry.get("bindings") != audit.get("asset_bindings", []):
        raise CompilerError("asset registry bindings differ from the audit")
    for asset_id, record in registry.get("assets", {}).items():
        relative = PurePosixPath(record.get("path", ""))
        if relative.is_absolute() or ".." in relative.parts:
            raise CompilerError(f"unsafe registered asset path for {asset_id}")
        materialized = output_dir / Path(*relative.parts)
        if not materialized.is_file() or sha_file(materialized) != record.get("sha256"):
            raise CompilerError(f"registered reusable asset is missing or has hash drift: {asset_id}")
    return {"status": "complete", "panels_verified": len(manifest["panels"]), "style_sha256": compiled["style_sha256"]}


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)
    tokens = sub.add_parser("tokens", help="compile and freeze tokens/CSS only")
    tokens.add_argument("--style", required=True)
    tokens.add_argument("--output-dir", required=True)
    for name in ("compile", "verify"):
        cmd = sub.add_parser(name, help=f"{name} a semantic SVG series")
        cmd.add_argument("--manifest", required=True)
        cmd.add_argument("--style", required=True)
        cmd.add_argument("--output-dir", required=True)
        cmd.add_argument("--assets-map", help="override manifest assets_map")
        if name == "compile":
            cmd.add_argument("--approved-dir", help="read-only prior approved output for incremental reuse")
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    try:
        if args.command == "tokens":
            compiled = compile_style(load_json(Path(args.style).resolve()))
            write_tokens(compiled, Path(args.output_dir).resolve())
            result = {"status": "complete", "style_sha256": compiled["style_sha256"]}
        elif args.command == "compile":
            result = compile_series(args)
            result = {"status": "complete", **result["incremental"]}
        else:
            result = verify_series(args)
        print(json.dumps(result, ensure_ascii=False, sort_keys=True))
        return 0
    except (CompilerError, OSError, KeyError, TypeError, ValueError) as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
