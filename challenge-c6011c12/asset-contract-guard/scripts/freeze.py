#!/usr/bin/env python3
"""Freeze source identity and agent-supplied semantic protection into a contract."""
from __future__ import annotations

import argparse
import copy
import sys
from pathlib import Path

from skill_lib import (
    SCHEMA_VERSION, ContractError, extract_output_contract, load_json,
    normalize_edges, normalize_nodes, require_case_id, resolve_path,
    sha256_file, svg_fingerprint, write_json,
)


def build_contract(case_path: Path, task_path: Path, annotations_path: Path) -> dict:
    case_path = case_path.resolve()
    task_path = task_path.resolve()
    annotations_path = annotations_path.resolve()
    case = load_json(case_path)
    annotations = load_json(annotations_path)
    if not isinstance(case, dict) or not isinstance(annotations, dict):
        raise ContractError("case.json and annotations must be JSON objects")
    case_id = require_case_id(case)
    execution_mode = annotations.get("execution_mode", "model")
    if execution_mode not in {"model", "deterministic_fixture"}:
        raise ContractError("execution_mode must be 'model' or the explicitly local 'deterministic_fixture'")
    if execution_mode == "deterministic_fixture" and not bool(case.get("synthetic_fixture", annotations.get("synthetic_fixture", False))):
        raise ContractError("deterministic_fixture is forbidden for a non-synthetic case")
    output_fields = extract_output_contract(case)
    if not output_fields:
        raise ContractError("No output_contract fields found; do not invent delivery fields")
    if not task_path.is_file():
        raise ContractError(f"Missing task.md: {task_path}")

    base = annotations_path.parent
    figures_raw = annotations.get("figures")
    assets_raw = annotations.get("assets")
    if not isinstance(figures_raw, list) or not figures_raw:
        raise ContractError("annotations.figures must be a non-empty list")
    if not isinstance(assets_raw, list):
        raise ContractError("annotations.assets must be a list")

    assets = {}
    for item in assets_raw:
        if not isinstance(item, dict) or not isinstance(item.get("asset_id"), str):
            raise ContractError("Each asset needs a string asset_id")
        asset_id = item["asset_id"]
        if asset_id in assets:
            raise ContractError(f"Duplicate asset_id: {asset_id}")
        path = resolve_path(base, item.get("path", ""))
        fingerprint = svg_fingerprint(path)
        assets[asset_id] = {
            "asset_id": asset_id,
            "role": item.get("role", "unspecified; agent must not infer a new scientific role"),
            "fingerprint": fingerprint,
        }

    figures = []
    figure_ids = set()
    output_names = set()
    for item in figures_raw:
        if not isinstance(item, dict) or not isinstance(item.get("figure_id"), str):
            raise ContractError("Each figure needs a string figure_id")
        figure_id = item["figure_id"]
        if figure_id in figure_ids:
            raise ContractError(f"Duplicate figure_id: {figure_id}")
        figure_ids.add(figure_id)
        source_path = resolve_path(base, item.get("path", ""))
        fingerprint = svg_fingerprint(source_path)
        topology = item.get("protected_topology")
        if not isinstance(topology, dict):
            raise ContractError(f"{figure_id}: explicit protected_topology is required")
        orientation = topology.get("orientation")
        if not isinstance(orientation, str) or not orientation:
            raise ContractError(f"{figure_id}: protected orientation is required")
        nodes = normalize_nodes(topology.get("nodes"), figure_id)
        edges = normalize_edges(topology.get("edges"), nodes, figure_id)
        required_text = item.get("required_text", fingerprint["text"])
        if not isinstance(required_text, list) or not all(isinstance(text, str) for text in required_text):
            raise ContractError(f"{figure_id}: required_text must be a list of exact strings")
        missing = [text for text in required_text if text not in fingerprint["text"]]
        if missing:
            raise ContractError(f"{figure_id}: required_text absent from source: {missing}")
        asset_use = item.get("asset_use", [])
        if not isinstance(asset_use, list):
            raise ContractError(f"{figure_id}: asset_use must be a list")
        normalized_use = []
        for use in asset_use:
            if not isinstance(use, dict) or use.get("asset_id") not in assets:
                raise ContractError(f"{figure_id}: asset_use references an unknown asset")
            count = use.get("count")
            if not isinstance(count, int) or isinstance(count, bool) or count < 1:
                raise ContractError(f"{figure_id}: every asset count must be a positive integer")
            normalized_use.append({
                "asset_id": use["asset_id"], "count": count,
                "stage": use.get("stage", "unspecified"),
                "sha256": assets[use["asset_id"]]["fingerprint"]["sha256"],
            })
        output_svg = item.get("output_svg", f"{figure_id}_unified.svg")
        output_png = item.get("output_png", f"{figure_id}_unified.png")
        if Path(output_svg).name != output_svg or Path(output_png).name != output_png:
            raise ContractError(f"{figure_id}: output filenames must be basename-only")
        if output_svg in output_names or output_png in output_names:
            raise ContractError("Output filenames must be unique")
        output_names.update((output_svg, output_png))
        figures.append({
            "figure_id": figure_id,
            "source": fingerprint,
            "required_text": required_text,
            "protected_topology": {
                "orientation": orientation, "nodes": nodes, "edges": edges,
                "node_count": len(nodes), "edge_count": len(edges),
                "basis": topology.get("basis", "Explicit agent annotation; not inferred by this script"),
            },
            "asset_use": normalized_use,
            "output_svg": output_svg,
            "output_png": output_png,
        })

    style_path = resolve_path(base, annotations.get("style_path", "style.json"))
    asset_map_path = resolve_path(base, annotations.get("asset_map_path", "assets_map.json"))
    style = load_json(style_path)
    asset_map = load_json(asset_map_path)
    style_references = []
    for value in annotations.get("style_reference_images", []):
        if not isinstance(value, str):
            raise ContractError("style_reference_images must contain paths")
        path = resolve_path(base, value)
        if not path.is_file():
            raise ContractError(f"Missing style reference image: {path}")
        style_references.append(str(path))

    return {
        "schema_version": SCHEMA_VERSION,
        "case_id": case_id,
        "synthetic_fixture": bool(case.get("synthetic_fixture", annotations.get("synthetic_fixture", False))),
        "execution_mode": execution_mode,
        "case": {"path": str(case_path), "sha256": sha256_file(case_path)},
        "task": {"path": str(task_path), "sha256": sha256_file(task_path)},
        "annotations": {"path": str(annotations_path), "sha256": sha256_file(annotations_path)},
        "output_contract": output_fields,
        "figures": figures,
        "assets": [assets[key] for key in sorted(assets)],
        "style": {"path": str(style_path), "sha256": sha256_file(style_path), "value": style},
        "asset_map": {"path": str(asset_map_path), "sha256": sha256_file(asset_map_path), "value": asset_map},
        "style_reference_images": style_references,
        "semantic_freeze": {
            "text": "Exact ordered <text> strings are protected; no translation, rewording, deletion, or addition.",
            "topology": "Node/edge identities and orientation are agent-supplied assertions, not parser-inferred visual facts.",
            "assets": "Reused supplied SVGs must have byte-identical SHA-256 and exact per-figure counts.",
        },
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--case", type=Path, required=True)
    parser.add_argument("--task", type=Path, required=True)
    parser.add_argument("--annotations", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    try:
        contract = build_contract(args.case, args.task, args.annotations)
        write_json(args.output, contract)
    except ContractError as exc:
        print(f"FREEZE FAILED: {exc}", file=sys.stderr)
        return 2
    print(f"Froze {len(contract['figures'])} figures and {len(contract['assets'])} assets: {args.output}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
