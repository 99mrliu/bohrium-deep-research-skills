#!/usr/bin/env python3
"""Build an ORIGINAL synthetic deterministic model-free fixture, with optional deliberate defects."""
from __future__ import annotations

import argparse
import base64
import copy
import subprocess
import sys
import xml.etree.ElementTree as ET
from pathlib import Path

from render import render_svg
from skill_lib import ContractError, load_json, sha256_bytes, write_json


def _element(parent, tag, **attributes):
    return ET.SubElement(parent, tag, {key: str(value) for key, value in attributes.items()})


def build_demo(contract: dict, output_dir: Path, defect: str = "none", render: bool = True) -> dict:
    if contract.get("execution_mode") != "deterministic_fixture" or not contract.get("synthetic_fixture"):
        raise ContractError("demo.py refuses non-fixture contracts; real cases must use image generation/editing")
    output_dir.mkdir(parents=True, exist_ok=True)
    assets = {asset["asset_id"]: asset for asset in contract["assets"]}
    palette = contract["style"]["value"]
    ledger = {
        "schema_version": "placement-change-ledger/v1",
        "case_id": contract["case_id"],
        "synthetic_fixture": True,
        "deterministic_model_free_fixture": True,
        "model": {"status": "not_run", "reason": "SYNTHETIC LOCAL FIXTURE: deterministic stdlib vector construction; no model call is claimed"},
        "figures": [],
        "limitations": ["Deterministic construction is not evidence that an image model will preserve semantics."],
    }
    figure_paths, preview_paths = [], []
    backends = set()

    for figure in contract["figures"]:
        figure_id = figure["figure_id"]
        topology = figure["protected_topology"]
        count = len(topology["nodes"])
        width = max(900, 160 + 250 * count)
        height = 320
        centers = [125 + 250 * index for index in range(count)]
        svg = ET.Element("svg", {
            "xmlns": "http://www.w3.org/2000/svg", "xmlns:xlink": "http://www.w3.org/1999/xlink",
            "viewBox": f"0 0 {width} {height}", "width": str(width), "height": str(height),
            "data-figure-id": figure_id, "data-orientation": topology["orientation"], "data-synthetic": "true",
        })
        _element(svg, "metadata").text = "SYNTHETIC ORIGINAL FIXTURE; deterministic model-free output; no scientific measurements or model invocation."
        _element(svg, "rect", x=0, y=0, width=width, height=height, fill=palette["colors"]["background"])
        _element(svg, "style").text = (
            f"text{{font-family:{palette['font']['family']};font-size:{palette['font']['size']}px;"
            f"font-weight:{palette['font']['weight']};fill:{palette['colors']['text']}}}"
            f".edge{{stroke:{palette['colors']['edge']};stroke-width:{palette['stroke']['edge_width']};fill:none}}"
        )
        # Reuse internal source IDs only as output-local marker IDs; protected topology uses data-* identities.
        marker = _element(svg, "marker", id=f"arrow-{figure_id}", viewBox="0 0 10 10", refX=9, refY=5,
                          markerWidth=7, markerHeight=7, orient="auto-start-reverse")
        _element(marker, "path", d="M 0 0 L 10 5 L 0 10 z", fill=palette["colors"]["edge"])
        for index, edge in enumerate(topology["edges"]):
            source_index = next(i for i, node in enumerate(topology["nodes"]) if node["node_id"] == edge["source"])
            target_index = next(i for i, node in enumerate(topology["nodes"]) if node["node_id"] == edge["target"])
            _element(svg, "line", x1=centers[source_index] + 62, y1=140,
                     x2=centers[target_index] - 72, y2=140,
                     **{"class": "edge", "marker-end": f"url(#arrow-{figure_id})",
                        "data-edge-id": edge["edge_id"], "data-edge-source": edge["source"], "data-edge-target": edge["target"]})

        actual_assets = []
        for index, node in enumerate(topology["nodes"]):
            cx = centers[index]
            group = _element(svg, "g", **{"data-node-id": node["node_id"], "data-cx": cx, "data-cy": 140})
            _element(group, "rect", x=cx - 102, y=35, width=204, height=230, rx=16,
                     fill=palette["colors"]["panel"], stroke=palette["colors"]["panel_stroke"], **{"stroke-width": 1.5})
            asset_id = node.get("asset_id")
            if not asset_id or asset_id not in assets:
                raise ContractError(f"Demo node {node['node_id']} needs a valid asset_id annotation")
            skip = defect == "missing_asset" and figure_id == contract["figures"][0]["figure_id"] and asset_id == "plate_reader"
            if not skip:
                raw = Path(assets[asset_id]["fingerprint"]["path"]).read_bytes()
                digest = sha256_bytes(raw)
                encoded = base64.b64encode(raw).decode("ascii")
                _element(group, "image", x=cx - 60, y=55, width=120, height=120,
                         preserveAspectRatio="xMidYMid meet", href=f"data:image/svg+xml;base64,{encoded}",
                         **{"data-asset-id": asset_id, "data-asset-sha256": digest,
                            "data-asset-instance": f"{figure_id}:{node['node_id']}:{asset_id}"})
                actual_assets.append({"asset_id": asset_id, "sha256": digest, "instance": f"{figure_id}:{node['node_id']}:{asset_id}"})
            label = figure["source"]["text"][index]
            if defect == "protected_text" and figure_id == contract["figures"][0]["figure_id"] and index == 0:
                label = "Specimen"
            _element(group, "text", x=cx, y=230, **{"text-anchor": "middle"}).text = label

        svg_path = output_dir / figure["output_svg"]
        png_path = output_dir / figure["output_png"]
        ET.ElementTree(svg).write(svg_path, encoding="utf-8", xml_declaration=True)
        if render:
            backends.add(render_svg(svg_path, png_path, width=1600))
        figure_paths.append(figure["output_svg"])
        preview_paths.append(figure["output_png"])
        ledger["figures"].append({
            "figure_id": figure_id, "svg": figure["output_svg"], "png": figure["output_png"],
            "proposal": None, "assets": actual_assets,
            "changes": [{"kind": "deterministic_reconstruction", "detail": ("Intentional defect injection for negative validation; protected content is NOT fully retained" if defect != "none" and figure_id == contract["figures"][0]["figure_id"] else "Unified palette, panels, typography and asset scale; protected text/topology retained by construction")}],
            "deliberate_defect": defect if defect != "none" and figure_id == contract["figures"][0]["figure_id"] else "none",
        })

    stage_map = {
        "schema_version": "reusable-asset-stage-map/v1", "synthetic_fixture": True,
        "source_asset_map_sha256": contract["asset_map"]["sha256"],
        "assets": [{"asset_id": asset["asset_id"], "role": asset["role"], "source_sha256": asset["fingerprint"]["sha256"],
                    "stages": [{"figure_id": figure["figure_id"], "stage": use["stage"], "exact_count": use["count"]}
                               for figure in contract["figures"] for use in figure["asset_use"] if use["asset_id"] == asset["asset_id"]]}
                   for asset in contract["assets"]],
    }
    style_config = {
        "schema_version": "reusable-scientific-style/v1", "synthetic_fixture": True,
        "source_style_sha256": contract["style"]["sha256"], "rules": copy.deepcopy(contract["style"]["value"]),
        "reuse_policy": "Apply these visual rules without changing protected text, topology, orientation, or asset identities.",
    }
    write_json(output_dir / "asset_stage_map.json", stage_map)
    write_json(output_dir / "style_config.json", style_config)
    write_json(output_dir / "placement_ledger.json", ledger)

    values = {
        "figures": figure_paths, "previews": preview_paths,
        "asset_stage_map": "asset_stage_map.json", "style_config": "style_config.json",
        "placement_ledger": "placement_ledger.json", "audit_report": "audit_report.json",
        "status": "pending_validation",
    }
    result = {"case_id": copy.deepcopy(contract["case_id"]), "synthetic_fixture": True}
    for descriptor in contract["output_contract"]:
        name = descriptor["name"]
        if name == "case_id":
            continue
        if name not in values:
            raise ContractError(f"The synthetic fixture has no honest value for dynamic field {name!r}")
        result[name] = values[name]
    write_json(output_dir / "result.json", result)
    ledger["render_backends"] = sorted(backends)
    write_json(output_dir / "placement_ledger.json", ledger)
    return {"figures": figure_paths, "previews": preview_paths, "render_backends": sorted(backends), "defect": defect}


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--contract", type=Path, required=True)
    parser.add_argument("--output-dir", type=Path, required=True)
    parser.add_argument("--defect", choices=("none", "missing_asset", "protected_text"), default="none")
    parser.add_argument("--no-render", action="store_true", help="For negative tests only; required previews then fail audit")
    args = parser.parse_args()
    try:
        summary = build_demo(load_json(args.contract), args.output_dir.resolve(), args.defect, not args.no_render)
    except (ContractError, OSError, RuntimeError, subprocess.CalledProcessError) as exc:
        print(f"DEMO FAILED: {exc}", file=sys.stderr)
        return 2
    print(summary)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
