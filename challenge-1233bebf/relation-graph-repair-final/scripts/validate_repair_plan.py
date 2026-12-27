#!/usr/bin/env python3
"""Validate an authoritative repair plan before any image edit."""
import argparse
import json
from pathlib import Path
import sys

FAULTS = {"reversed", "wrong_source", "wrong_target", "missing", "ambiguous", "none"}
KINDS = {"activation", "inhibition", "binding", "directed", "undirected", "bidirectional"}


def load_json(path):
    with Path(path).open(encoding="utf-8") as handle:
        return json.load(handle)


def duplicates(values):
    seen = set()
    repeated = set()
    for value in values:
        if value in seen:
            repeated.add(value)
        seen.add(value)
    return sorted(repeated)


def positive_ratio(value):
    try:
        left, right = str(value).replace(":", "/").split("/", 1)
        ratio = float(left) / float(right)
        return ratio if ratio > 0 else None
    except (ValueError, ZeroDivisionError):
        return None


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--plan", required=True)
    parser.add_argument("--report", required=True)
    args = parser.parse_args()
    errors = []
    try:
        plan = load_json(args.plan)
    except (OSError, json.JSONDecodeError) as exc:
        print(f"cannot read plan: {exc}", file=sys.stderr)
        return 2
    if not isinstance(plan, dict):
        print("plan must be a JSON object", file=sys.stderr)
        return 2

    nodes = plan.get("nodes")
    edges = plan.get("edges")
    if not isinstance(nodes, list) or not nodes:
        errors.append("nodes must be a non-empty array")
        nodes = []
    if not isinstance(edges, list):
        errors.append("edges must be an array")
        edges = []
    node_ids = [n.get("id") if isinstance(n, dict) else None for n in nodes]
    edge_ids = [e.get("id") if isinstance(e, dict) else None for e in edges]
    if any(not isinstance(v, str) or not v for v in node_ids + edge_ids):
        errors.append("every node and edge needs a non-empty string id")
    for repeated in duplicates([v for v in node_ids if isinstance(v, str)]):
        errors.append(f"duplicate node id: {repeated}")
    for repeated in duplicates([v for v in edge_ids if isinstance(v, str)]):
        errors.append(f"duplicate edge id: {repeated}")
    known = set(v for v in node_ids if isinstance(v, str))

    for node in nodes:
        if not isinstance(node, dict):
            errors.append("node entries must be objects")
            continue
        if not isinstance(node.get("label"), str) or not node.get("label").strip():
            errors.append(f"node {node.get('id')} has no exact label")
        bbox = node.get("bbox")
        if bbox is not None:
            valid = (isinstance(bbox, list) and len(bbox) == 4 and
                     all(isinstance(v, (int, float)) and not isinstance(v, bool) for v in bbox))
            if not valid or not all(0 <= v <= 1 for v in bbox):
                errors.append(f"node {node.get('id')} bbox must contain four normalized numbers")
            elif not (bbox[0] < bbox[2] and bbox[1] < bbox[3]):
                errors.append(f"node {node.get('id')} bbox has inverted bounds")
    for edge in edges:
        if not isinstance(edge, dict):
            errors.append("edge entries must be objects")
            continue
        eid = edge.get("id")
        if edge.get("source") not in known or edge.get("target") not in known:
            errors.append(f"edge {eid} has an unknown source or target")
        if edge.get("source") == edge.get("target"):
            errors.append(f"edge {eid} is a self-loop; use an explicit reviewed plan")
        if edge.get("kind") not in KINDS:
            errors.append(f"edge {eid} kind must be one of {sorted(KINDS)}")
        if edge.get("observed_fault") not in FAULTS:
            errors.append(f"edge {eid} has invalid observed_fault")
        if "label" in edge and not isinstance(edge["label"], str):
            errors.append(f"edge {eid} label must be a string")

    source = plan.get("source_image")
    source_path = Path(args.plan).resolve().parent / source if source and not Path(source).is_absolute() else Path(source or "")
    if not source or not source_path.is_file():
        errors.append(f"source_image does not exist: {source}")
    target = plan.get("target")
    if not isinstance(target, dict) or target.get("orientation") not in {"portrait", "landscape", "square", "unchanged"}:
        errors.append("target.orientation must be portrait, landscape, square, or unchanged")
    elif isinstance(target, dict):
        width, height = target.get("width"), target.get("height")
        if (width is None) != (height is None):
            errors.append("target width and height must be supplied together")
        if width is not None and height is not None:
            if (not isinstance(width, int) or isinstance(width, bool) or width <= 0 or
                    not isinstance(height, int) or isinstance(height, bool) or height <= 0):
                errors.append("target width and height must be positive integers")
            else:
                actual = "square" if width == height else ("portrait" if height > width else "landscape")
                if target.get("orientation") != "unchanged" and actual != target.get("orientation"):
                    errors.append(f"target dimensions imply {actual}, not {target.get('orientation')}")
                ratio = width / height
                if target.get("aspect_ratio") not in (None, "unchanged"):
                    declared = positive_ratio(target.get("aspect_ratio"))
                    if declared is None or abs(declared - ratio) > 0.001:
                        errors.append("target aspect_ratio contradicts exact width/height")
        elif target.get("aspect_ratio") not in (None, "unchanged"):
            ratio = positive_ratio(target.get("aspect_ratio"))
            if ratio is None:
                errors.append("target.aspect_ratio must be positive, for example 3:4")
            else:
                implied = "square" if abs(ratio - 1) < 0.001 else ("portrait" if ratio < 1 else "landscape")
                if target.get("orientation") != "unchanged" and implied != target.get("orientation"):
                    errors.append(f"target aspect_ratio implies {implied}, not {target.get('orientation')}")
    for key in ("allowed_changes", "locks"):
        if key in plan and (not isinstance(plan[key], list) or
                            not all(isinstance(item, str) for item in plan[key])):
            errors.append(f"{key} must be an array of strings")
    if not plan.get("case_id"):
        errors.append("case_id is required")

    report = {
        "status": "pass" if not errors else "fail",
        "node_count": len(nodes),
        "edge_count": len(edges),
        "source_image": str(source_path) if source else None,
        "errors": errors,
        "synthetic_example": bool(plan.get("synthetic", False)),
    }
    report_path = Path(args.report)
    report_path.parent.mkdir(parents=True, exist_ok=True)
    report_path.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(report, ensure_ascii=False))
    return 0 if not errors else 1


if __name__ == "__main__":
    sys.exit(main())
