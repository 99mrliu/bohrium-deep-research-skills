#!/usr/bin/env python3
"""Create per-figure instruction packets for real image-editing calls."""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from skill_lib import ContractError, load_json, write_json


def make_packets(contract: dict, out_dir: Path) -> dict:
    out_dir.mkdir(parents=True, exist_ok=True)
    manifest = {"schema_version": "asset-instruction-packets/v1", "case_id": contract["case_id"], "packets": []}
    for figure in contract["figures"]:
        required_assets = []
        reference_images = [figure["source"]["path"]]
        for use in figure["asset_use"]:
            asset = next(item for item in contract["assets"] if item["asset_id"] == use["asset_id"])
            required_assets.append({
                "asset_id": use["asset_id"], "exact_count": use["count"],
                "sha256": asset["fingerprint"]["sha256"], "source_path": asset["fingerprint"]["path"],
                "stage": use["stage"],
            })
            reference_images.append(asset["fingerprint"]["path"])
        reference_images.extend(contract.get("style_reference_images", []))
        reference_images = list(dict.fromkeys(reference_images))
        protected = figure["protected_topology"]
        prompt = (
            "Edit the supplied source figure using ALL listed reference images. Treat this as a scientific "
            "semantic-freeze task, not a redesign. Reuse each specified asset by its exact identity and count; "
            "do not substitute a lookalike. Preserve every protected text string verbatim, all node IDs, all "
            "directed edges, and the annotated layout orientation. Apply only the supplied style rules. Do not "
            "invent data, labels, nodes, edges, objects, or scientific claims. Return a visual proposal; the agent "
            "must separately reconstruct and audit editable SVG."
        )
        packet = {
            "figure_id": figure["figure_id"],
            "synthetic_fixture": contract["synthetic_fixture"],
            "operation": "image_edit_with_references",
            "reference_images": reference_images,
            "prompt": prompt,
            "protected_text_exact_ordered": figure["source"]["text"],
            "required_text_subset": figure["required_text"],
            "protected_topology": protected,
            "required_assets": required_assets,
            "style_config": contract["style"]["value"],
            "asset_map": contract["asset_map"]["value"],
            "output_targets": {"svg": figure["output_svg"], "png": figure["output_png"]},
            "reconstruction_requirements": [
                "Keep protected labels as editable SVG <text>, not rasterized or converted to paths.",
                "Mark each protected node with data-node-id and data-cx/data-cy; mark each edge with data-edge-id, data-edge-source, data-edge-target.",
                "Set data-orientation on the SVG root to the frozen orientation.",
                "Embed each supplied asset's original SVG bytes as data:image/svg+xml;base64 in an <image> element.",
                "Set data-asset-id and data-asset-sha256 on every asset instance; never redraw a required supplied asset.",
                "Record actual asset instances, model status, proposal path, and changes in placement_ledger.json.",
            ],
            "truth_boundary": "A generated proposal or packet is not evidence of preservation; only SVG audit plus visual inspection can accept delivery.",
        }
        path = out_dir / f"{figure['figure_id']}.packet.json"
        write_json(path, packet)
        manifest["packets"].append({"figure_id": figure["figure_id"], "path": str(path.resolve())})
    write_json(out_dir / "manifest.json", manifest)
    return manifest


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--contract", type=Path, required=True)
    parser.add_argument("--output-dir", type=Path, required=True)
    args = parser.parse_args()
    try:
        contract = load_json(args.contract)
        if contract.get("schema_version") != "asset-contract-guard/v1":
            raise ContractError("Unexpected contract schema")
        manifest = make_packets(contract, args.output_dir.resolve())
    except (ContractError, OSError) as exc:
        print(f"PACKET GENERATION FAILED: {exc}", file=sys.stderr)
        return 2
    print(json.dumps({"packet_count": len(manifest["packets"]), "output_dir": str(args.output_dir)}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
