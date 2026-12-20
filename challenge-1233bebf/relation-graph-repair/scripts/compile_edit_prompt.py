#!/usr/bin/env python3
"""Compile every authoritative plan item into one complete image-edit prompt."""
import argparse
import json
from pathlib import Path
import sys

MARKERS = {
    "activation": "one filled arrowhead at TARGET",
    "directed": "one filled arrowhead at TARGET",
    "inhibition": "a T-shaped bar at TARGET and no arrowhead",
    "binding": "an open circle at TARGET",
    "undirected": "no arrowhead at either end",
    "bidirectional": "one filled arrowhead at EACH endpoint",
}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--plan", required=True)
    parser.add_argument("--out", required=True)
    parser.add_argument("--candidate", help="current candidate for a corrective edit")
    args = parser.parse_args()
    try:
        with Path(args.plan).open(encoding="utf-8") as handle:
            plan = json.load(handle)
        nodes = plan["nodes"]
        edges = plan["edges"]
        marker_lines = [MARKERS[edge["kind"]] for edge in edges]
    except (OSError, json.JSONDecodeError, KeyError, TypeError) as exc:
        print(f"invalid or incomplete plan: {exc}", file=sys.stderr)
        return 2
    target = plan.get("target", {})
    lines = [
        "Edit the supplied scientific relation diagram and return a complete finished image.",
        "The ORIGINAL image is a visual-style reference, not an authority for connectivity.",
    ]
    if args.candidate:
        lines.append(f"Edit the CURRENT candidate {args.candidate}; preserve all regions not explicitly changed.")
    lines += [
        f"Target orientation: {target.get('orientation', 'unchanged')}; aspect ratio: {target.get('aspect_ratio', 'unchanged')}; dimensions: {target.get('width', 'unspecified')} x {target.get('height', 'unspecified')}.",
        "Preserve every node below with EXACT spelling, capitalization, symbols and visual identity:",
    ]
    for node in nodes:
        fixed = "; FIXED position" if node.get("fixed") else ""
        lines.append(f"- {node['id']} = {node['label']!r}{fixed}; original normalized bbox {node.get('bbox', 'inspect image')}.")
    lines.append("Render exactly these authoritative relations and no additional scientific relation:")
    for edge, marker in zip(edges, marker_lines):
        label = f"; edge label {edge['label']!r}" if edge.get("label") else ""
        lines.append(f"- {edge['id']}: {edge['source']} -> {edge['target']}; {edge['kind']}; {marker}{label}.")
    lines += [
        f"Allowed changes: {plan.get('allowed_changes', ['arrow correction and requested layout'])}.",
        f"Locked content and style: {plan.get('locks', ['all content outside the requested edit'])}.",
        "Keep every title, legend, node label and non-target visual element. Do not add scientific names, decorative captions, extra arrows, watermarks or explanatory text.",
        "Connect shafts to node boundaries. Keep lines outside unrelated nodes, distinguish crossings from true junctions, keep all endpoint markers visible, and make every label legible at final display size.",
        "Do not delete content to create space. Return the full canvas, not a crop, mask, prompt, or set of instructions.",
    ]
    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text("\n".join(lines) + "\n", encoding="utf-8")
    print(json.dumps({"status": "pass", "nodes": len(nodes), "edges": len(edges), "output": str(out)}))
    return 0


if __name__ == "__main__":
    sys.exit(main())
