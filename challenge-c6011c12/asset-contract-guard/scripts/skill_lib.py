#!/usr/bin/env python3
"""Shared stdlib helpers for asset-contract-guard. No visual truth is inferred here."""
from __future__ import annotations

import base64
import copy
import hashlib
import json
import re
import urllib.parse
import xml.etree.ElementTree as ET
from collections import Counter
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional, Tuple

SCHEMA_VERSION = "asset-contract-guard/v1"
XLINK_HREF = "{http://www.w3.org/1999/xlink}href"


class ContractError(ValueError):
    """An input, contract, or artifact does not satisfy the machine contract."""


def load_json(path: Path) -> Any:
    try:
        with Path(path).open("r", encoding="utf-8") as handle:
            return json.load(handle)
    except (OSError, UnicodeError, json.JSONDecodeError) as exc:
        raise ContractError(f"Cannot read UTF-8 JSON {path}: {exc}") from exc


def write_json(path: Path, value: Any) -> None:
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8", newline="\n") as handle:
        json.dump(value, handle, ensure_ascii=False, indent=2)
        handle.write("\n")


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def sha256_file(path: Path) -> str:
    try:
        return sha256_bytes(Path(path).read_bytes())
    except OSError as exc:
        raise ContractError(f"Cannot hash {path}: {exc}") from exc


def resolve_path(base: Path, value: str) -> Path:
    path = Path(value).expanduser()
    return path.resolve() if path.is_absolute() else (base / path).resolve()


def local_name(tag: str) -> str:
    return tag.rsplit("}", 1)[-1]


def parse_svg(path: Path) -> ET.Element:
    try:
        root = ET.parse(str(path)).getroot()
    except (OSError, ET.ParseError) as exc:
        raise ContractError(f"Cannot parse SVG {path}: {exc}") from exc
    if local_name(root.tag) != "svg":
        raise ContractError(f"Not an SVG root: {path}")
    return root


def svg_texts(root: ET.Element) -> List[str]:
    # One entry per source <text>; descendants are concatenated without normalization.
    return ["".join(node.itertext()) for node in root.iter() if local_name(node.tag) == "text"]


def viewbox_list(root: ET.Element) -> Optional[List[float]]:
    raw = root.get("viewBox")
    if not raw:
        return None
    try:
        values = [float(part) for part in re.split(r"[\s,]+", raw.strip()) if part]
    except ValueError as exc:
        raise ContractError(f"Invalid viewBox: {raw}") from exc
    if len(values) != 4 or values[2] <= 0 or values[3] <= 0:
        raise ContractError(f"Invalid viewBox dimensions: {raw}")
    return values


def svg_fingerprint(path: Path) -> Dict[str, Any]:
    root = parse_svg(path)
    ids = [node.get("id") for node in root.iter() if node.get("id")]
    duplicates = sorted(key for key, count in Counter(ids).items() if count > 1)
    if duplicates:
        raise ContractError(f"Duplicate SVG IDs in {path}: {duplicates}")
    elements = Counter(local_name(node.tag) for node in root.iter())
    return {
        "path": str(Path(path).resolve()),
        "sha256": sha256_file(path),
        "bytes": Path(path).stat().st_size,
        "viewBox": root.get("viewBox"),
        "width": root.get("width"),
        "height": root.get("height"),
        "text": svg_texts(root),
        "text_count": len(svg_texts(root)),
        "ids": ids,
        "id_count": len(ids),
        "element_counts": dict(sorted(elements.items())),
        "source_node_ids": [node.get("data-node-id") for node in root.iter() if node.get("data-node-id")],
        "source_edge_ids": [node.get("data-edge-id") for node in root.iter() if node.get("data-edge-id")],
    }


def normalize_nodes(raw: Any, figure_id: str) -> List[Dict[str, Any]]:
    if not isinstance(raw, list) or not raw:
        raise ContractError(f"{figure_id}: protected_topology.nodes must be a non-empty list")
    nodes: List[Dict[str, Any]] = []
    for index, item in enumerate(raw):
        if isinstance(item, str):
            node = {"node_id": item}
        elif isinstance(item, dict) and isinstance(item.get("node_id", item.get("id")), str):
            node = copy.deepcopy(item)
            node["node_id"] = item.get("node_id", item.get("id"))
            node.pop("id", None)
        else:
            raise ContractError(f"{figure_id}: invalid node at index {index}")
        nodes.append(node)
    identities = [node["node_id"] for node in nodes]
    if len(set(identities)) != len(identities):
        raise ContractError(f"{figure_id}: duplicate protected node IDs")
    return nodes


def normalize_edges(raw: Any, nodes: List[Dict[str, Any]], figure_id: str) -> List[Dict[str, str]]:
    if not isinstance(raw, list):
        raise ContractError(f"{figure_id}: protected_topology.edges must be a list")
    node_ids = {node["node_id"] for node in nodes}
    edges: List[Dict[str, str]] = []
    for index, item in enumerate(raw):
        if not isinstance(item, dict):
            raise ContractError(f"{figure_id}: edge {index} must be an object")
        edge_id = item.get("edge_id", item.get("id"))
        source = item.get("source", item.get("from"))
        target = item.get("target", item.get("to"))
        if not all(isinstance(value, str) and value for value in (edge_id, source, target)):
            raise ContractError(f"{figure_id}: edge {index} needs edge_id, source, target")
        if source not in node_ids or target not in node_ids:
            raise ContractError(f"{figure_id}: edge {edge_id} references an unknown node")
        edges.append({"edge_id": edge_id, "source": source, "target": target})
    identities = [edge["edge_id"] for edge in edges]
    if len(set(identities)) != len(identities):
        raise ContractError(f"{figure_id}: duplicate protected edge IDs")
    return edges


def _descriptor(name: str, spec: Any = None, required: bool = True) -> Dict[str, Any]:
    result = copy.deepcopy(spec) if isinstance(spec, dict) else {}
    if isinstance(spec, str) and spec and "description" not in result:
        result["description"] = spec
    result["name"] = name
    result["required"] = bool(result.get("required", required))
    if "type" not in result and isinstance(spec, str) and spec.lower() in {
        "string", "array", "object", "boolean", "number", "integer", "path", "file"
    }:
        result["type"] = spec.lower()
    return result


def parse_output_contract(raw: Any) -> List[Dict[str, Any]]:
    """Accept common dict/list/JSON-schema-like contracts, retaining unknown metadata."""
    found: List[Dict[str, Any]] = []

    def add(name: Any, spec: Any = None, required: bool = True) -> None:
        if not isinstance(name, str) or not name.strip():
            return
        found.append(_descriptor(name.strip(), spec, required))

    def visit(value: Any, required: bool = True, context: str = "contract") -> None:
        if value is None:
            return
        if isinstance(value, str):
            add(value, required=required)
            return
        if isinstance(value, list):
            for item in value:
                if isinstance(item, str):
                    add(item, required=required)
                elif isinstance(item, dict):
                    name = item.get("field", item.get("name", item.get("key")))
                    if name is not None:
                        add(name, item, required)
                    else:
                        visit(item, required, context)
            return
        if not isinstance(value, dict):
            return

        direct = value.get("field", value.get("name", value.get("key")))
        if direct is not None and not isinstance(direct, (dict, list)):
            add(direct, value, required)
            return

        # JSON Schema-like form: required names + property descriptors.
        properties = value.get("properties")
        required_names = value.get("required") if isinstance(value.get("required"), list) else []
        if isinstance(properties, dict):
            required_set = set(required_names)
            for name, spec in properties.items():
                add(name, spec, name in required_set if required_names else required)
            return

        wrappers = (
            "output_contract", "result_contract", "fields", "output_fields",
            "result_fields", "outputs", "items"
        )
        consumed = False
        for wrapper in wrappers:
            if wrapper in value:
                visit(value[wrapper], required, wrapper)
                consumed = True
        if isinstance(value.get("required"), list):
            for name in value["required"]:
                add(name, required=True)
            consumed = True
        if isinstance(value.get("optional"), list):
            for name in value["optional"]:
                add(name, required=False)
            consumed = True
        if consumed:
            return

        # Direct mapping form: {"figure_paths": {"type": "array"}, "status": "string"}.
        reserved = {"description", "title", "type", "schema_version", "$schema"}
        for name, spec in value.items():
            if name not in reserved:
                if isinstance(spec, dict):
                    nested_name = spec.get("field", spec.get("name", spec.get("key")))
                    add(nested_name or name, spec, required)
                elif isinstance(spec, (str, bool, int, float)) or spec is None:
                    add(name, spec, required if spec is not False else False)

    visit(raw)
    unique: List[Dict[str, Any]] = []
    positions: Dict[str, int] = {}
    for item in found:
        name = item["name"]
        if name in positions:
            old = unique[positions[name]]
            merged = dict(old)
            merged.update(item)
            merged["required"] = bool(old.get("required") or item.get("required"))
            unique[positions[name]] = merged
        else:
            positions[name] = len(unique)
            unique.append(item)
    return unique


def extract_output_contract(case: Dict[str, Any]) -> List[Dict[str, Any]]:
    for key in ("output_contract", "result_contract"):
        if key in case:
            return parse_output_contract(case[key])
    for parent in ("output", "delivery", "contract"):
        value = case.get(parent)
        if isinstance(value, dict):
            for key in ("output_contract", "result_contract", "fields", "outputs"):
                if key in value:
                    return parse_output_contract(value[key])
    return []


def require_case_id(case: Dict[str, Any]) -> Any:
    if "case_id" not in case or case["case_id"] is None:
        raise ContractError("case.json must contain a non-null case_id")
    return case["case_id"]


def embedded_asset_bytes(image: ET.Element, svg_path: Path) -> Tuple[Optional[bytes], Optional[str]]:
    href = image.get("href") or image.get(XLINK_HREF)
    if not href:
        return None, "missing href"
    if href.startswith("data:"):
        match = re.match(r"^data:([^,]*?),(.*)$", href, flags=re.DOTALL)
        if not match:
            return None, "malformed data URI"
        metadata, payload = match.groups()
        try:
            if metadata.lower().endswith(";base64"):
                return base64.b64decode(payload, validate=True), None
            return urllib.parse.unquote_to_bytes(payload), None
        except (ValueError, UnicodeError) as exc:
            return None, f"invalid data URI: {exc}"
    external = resolve_path(svg_path.parent, urllib.parse.unquote(href.split("#", 1)[0]))
    try:
        return external.read_bytes(), None
    except OSError as exc:
        return None, f"cannot read external asset: {exc}"


def is_path_field(descriptor: Dict[str, Any]) -> bool:
    kind = str(descriptor.get("type", "")).lower()
    name = str(descriptor.get("name", "")).lower()
    if kind in {"path", "file", "directory", "svg", "png", "image", "filepath", "file_path"}:
        return True
    if name.endswith(("_path", "_file", "_files", "_paths", "_svg", "_png")):
        return True
    return name in {
        "figures", "figure_paths", "svgs", "previews", "preview_paths", "pngs",
        "style_config", "asset_map", "assets_map", "asset_stage_map", "placement_ledger"
    }


def iter_path_values(value: Any) -> Iterable[str]:
    if isinstance(value, str):
        yield value
    elif isinstance(value, list):
        for item in value:
            yield from iter_path_values(item)
    elif isinstance(value, dict):
        for key in ("path", "file", "svg", "png"):
            if isinstance(value.get(key), str):
                yield value[key]


def nonempty(value: Any) -> bool:
    if value is None:
        return False
    if isinstance(value, (str, list, dict)):
        return bool(value)
    return True
