#!/usr/bin/env python3
"""Compile a relation layout spec to routed SVG plus geometric audit (stdlib only)."""
import argparse
from html import escape
import itertools
import json
import math
from pathlib import Path
import sys
import unicodedata

KINDS = {"activation", "directed", "inhibition", "binding", "undirected", "bidirectional"}
PALETTE = (("#e8f2fb", "#39739d"), ("#f0eafa", "#795d9d"),
           ("#e8f5ec", "#4b8760"), ("#fff1df", "#aa7534"),
           ("#f8e9ed", "#a65c71"), ("#e8f3f3", "#417e7e"))


def read_json(path):
    with Path(path).open(encoding="utf-8") as handle:
        return json.load(handle)


def units(text):
    return sum(2 if unicodedata.east_asian_width(ch) in "WF" else 1 for ch in text)


def wrap_label(text, limit=24):
    lines = []
    for paragraph in str(text).splitlines() or [""]:
        current = ""
        for token in paragraph.split(" "):
            candidate = token if not current else current + " " + token
            if current and units(candidate) > limit:
                lines.append(current)
                current = token
            else:
                current = candidate
            while units(current) > limit:
                cut = 1
                for index in range(1, len(current) + 1):
                    if units(current[:index]) <= limit:
                        cut = index
                    else:
                        break
                lines.append(current[:cut])
                current = current[cut:]
        lines.append(current)
    return lines or [""]


def prepare(spec):
    errors = []
    nodes = spec.get("nodes", [])
    edges = spec.get("edges", [])
    if not isinstance(nodes, list) or not nodes:
        errors.append("nodes must be a non-empty array")
        nodes = []
    if not isinstance(edges, list):
        errors.append("edges must be an array")
        edges = []
    ids = [n.get("id") for n in nodes if isinstance(n, dict)]
    eids = [e.get("id") for e in edges if isinstance(e, dict)]
    if len(ids) != len(set(ids)) or any(not isinstance(v, str) or not v for v in ids):
        errors.append("node ids must be unique non-empty strings")
    if len(eids) != len(set(eids)) or any(not isinstance(v, str) or not v for v in eids):
        errors.append("edge ids must be unique non-empty strings")
    known = set(ids)
    for node in nodes:
        if not isinstance(node.get("label"), str) or not node["label"].strip():
            errors.append(f"node {node.get('id')} has an empty label")
        node["lines"] = wrap_label(node.get("label", ""))
        natural_width = max(132, min(250, max(units(line) for line in node["lines"]) * 8 + 34))
        node["width"] = float(node.get("width", natural_width))
        node["height"] = float(node.get("height", max(64, len(node["lines"]) * 25 + 30)))
        if node["width"] < 60 or node["height"] < 40:
            errors.append(f"node {node.get('id')} is too small")
    for edge in edges:
        if edge.get("source") not in known or edge.get("target") not in known:
            errors.append(f"edge {edge.get('id')} has unknown endpoints")
        if edge.get("source") == edge.get("target"):
            errors.append(f"self-loop {edge.get('id')} requires manual routing")
        if edge.get("kind") not in KINDS:
            errors.append(f"edge {edge.get('id')} has unsupported kind")
    canvas = spec.get("canvas", {})
    if canvas.get("orientation") not in {"portrait", "landscape", "square"}:
        errors.append("canvas.orientation must be portrait, landscape, or square")
    if (not isinstance(canvas.get("width"), (int, float)) or
            not isinstance(canvas.get("height"), (int, float)) or
            canvas.get("width", 0) < 300 or canvas.get("height", 0) < 300):
        errors.append("canvas width and height must be numbers >= 300")
    return errors


def assign_ranks(nodes, edges):
    given = [n.get("rank") for n in nodes]
    if all(isinstance(v, int) and v >= 0 for v in given):
        return []
    warnings = ["one or more ranks were estimated; review the main-axis order"]
    by_id = {n["id"]: n for n in nodes}
    indegree = {n["id"]: 0 for n in nodes}
    outgoing = {n["id"]: [] for n in nodes}
    for edge in edges:
        s, t = edge.get("source"), edge.get("target")
        if s in by_id and t in by_id and s != t:
            outgoing[s].append(t)
            indegree[t] += 1
    queue = sorted(n["id"] for n in nodes if indegree[n["id"]] == 0)
    rank = {n["id"]: 0 for n in nodes}
    visited = []
    while queue:
        current = queue.pop(0)
        visited.append(current)
        for target in outgoing[current]:
            rank[target] = max(rank[target], rank[current] + 1)
            indegree[target] -= 1
            if indegree[target] == 0:
                queue.append(target)
                queue.sort()
    for index, node in enumerate(nodes):
        if not isinstance(node.get("rank"), int) or node.get("rank", -1) < 0:
            node["rank"] = rank[node["id"]] if node["id"] in visited else index
    for index, node in enumerate(sorted(nodes, key=lambda n: (n["rank"], n.get("order", 0), n["id"]))):
        node.setdefault("order", index)
    return warnings


def order_candidates(nodes, cap=64):
    ranks = {}
    for node in nodes:
        ranks.setdefault(node["rank"], []).append(node)
    choices = []
    for rank in sorted(ranks):
        group = sorted(ranks[rank], key=lambda n: (n.get("order", 0), n["id"]))
        if len(group) <= 5:
            variants = list(itertools.islice(itertools.permutations([n["id"] for n in group]), 12))
        else:
            variants = [tuple(n["id"] for n in group), tuple(n["id"] for n in reversed(group))]
        choices.append((rank, variants))
    combinations = [dict()]
    for rank, variants in choices:
        expanded = []
        for previous in combinations:
            for variant in variants:
                updated = dict(previous)
                updated[rank] = list(variant)
                expanded.append(updated)
        combinations = expanded[:cap]
    return combinations


def positions(nodes, ordering, canvas, title):
    width, height = float(canvas["width"]), float(canvas["height"])
    margin = max(24, float(canvas.get("margin", 60)))
    top = margin + (46 if title else 0)
    vertical = canvas["orientation"] == "portrait"
    ranks = sorted(set(n["rank"] for n in nodes))
    max_lanes = max(len(v) for v in ordering.values())
    result = {}
    for node in nodes:
        rank_index = ranks.index(node["rank"])
        lane = ordering[node["rank"]].index(node["id"])
        count = len(ordering[node["rank"]])
        if vertical:
            slot = (width - 2 * margin) / max_lanes
            x = margin + ((max_lanes - count) / 2 + lane + 0.5) * slot
            y = top + (rank_index + 0.5) * (height - top - margin) / len(ranks)
        else:
            slot = (height - top - margin) / max_lanes
            y = top + ((max_lanes - count) / 2 + lane + 0.5) * slot
            x = margin + (rank_index + 0.5) * (width - 2 * margin) / len(ranks)
        if node.get("fixed") and isinstance(node.get("x"), (int, float)) and isinstance(node.get("y"), (int, float)):
            x, y = float(node["x"]), float(node["y"])
        result[node["id"]] = (x, y)
    return result


def box(node, center):
    x, y = center
    return (x - node["width"] / 2, y - node["height"] / 2,
            x + node["width"] / 2, y + node["height"] / 2)


def end_sides(edge, by_id, centers, orientation):
    source, target = by_id[edge["source"]], by_id[edge["target"]]
    sx, sy = centers[source["id"]]
    tx, ty = centers[target["id"]]
    dr = target["rank"] - source["rank"]
    if orientation == "portrait":
        if dr > 1:
            return "right", "right"
        if dr < 0:
            return "left", "left"
        if dr > 0:
            return "bottom", "top"
        return ("right", "left") if tx >= sx else ("left", "right")
    if dr > 1:
        return "bottom", "bottom"
    if dr < 0:
        return "top", "top"
    if dr > 0:
        return "right", "left"
    return ("bottom", "top") if ty >= sy else ("top", "bottom")


def allocate_ports(nodes, edges, centers, orientation):
    by_id = {n["id"]: n for n in nodes}
    sides = {e["id"]: end_sides(e, by_id, centers, orientation) for e in edges}
    occupants = {(n["id"], side): [] for n in nodes for side in ("top", "bottom", "left", "right")}
    for edge in edges:
        ss, ts = sides[edge["id"]]
        occupants[(edge["source"], ss)].append((edge["id"], "source"))
        occupants[(edge["target"], ts)].append((edge["id"], "target"))
    ports = {}
    for (nid, side), entries in occupants.items():
        entries.sort()
        node = by_id[nid]
        left, top, right, bottom = box(node, centers[nid])
        for index, (eid, end) in enumerate(entries):
            fraction = (index + 1) / (len(entries) + 1)
            if side == "top":
                point = (left + node["width"] * fraction, top)
            elif side == "bottom":
                point = (left + node["width"] * fraction, bottom)
            elif side == "left":
                point = (left, top + node["height"] * fraction)
            else:
                point = (right, top + node["height"] * fraction)
            ports[(eid, end)] = point
    return sides, ports


def dedup(points):
    result = []
    for point in points:
        rounded = (round(point[0], 2), round(point[1], 2))
        if not result or rounded != result[-1]:
            result.append(rounded)
    return result


def route(edge, index, sides, ports, canvas):
    eid = edge["id"]
    ss, ts = sides[eid]
    start, end = ports[(eid, "source")], ports[(eid, "target")]
    width, height = float(canvas["width"]), float(canvas["height"])
    margin = max(24, float(canvas.get("margin", 60)))
    channel_offset = min(margin * 0.45, 30) + (index % 6) * 9
    if ss == ts and ss in {"left", "right"}:
        x = channel_offset if ss == "left" else width - channel_offset
        return dedup([start, (x, start[1]), (x, end[1]), end])
    if ss == ts and ss in {"top", "bottom"}:
        y = channel_offset if ss == "top" else height - channel_offset
        return dedup([start, (start[0], y), (end[0], y), end])
    if {ss, ts} == {"bottom", "top"}:
        middle = (start[1] + end[1]) / 2
        return dedup([start, (start[0], middle), (end[0], middle), end])
    if {ss, ts} == {"right", "left"}:
        middle = (start[0] + end[0]) / 2
        return dedup([start, (middle, start[1]), (middle, end[1]), end])
    return dedup([start, end])


def overlap_area(a, b):
    return max(0, min(a[2], b[2]) - max(a[0], b[0])) * max(0, min(a[3], b[3]) - max(a[1], b[1]))


def segment_hits_rect(a, b, rect):
    left, top, right, bottom = rect
    if abs(a[0] - b[0]) < 0.01:
        x = a[0]
        overlap = min(max(a[1], b[1]), bottom) - max(min(a[1], b[1]), top)
        return left + 1 < x < right - 1 and overlap > 2
    if abs(a[1] - b[1]) < 0.01:
        y = a[1]
        overlap = min(max(a[0], b[0]), right) - max(min(a[0], b[0]), left)
        return top + 1 < y < bottom - 1 and overlap > 2
    return False


def crossing(a, b, c, d):
    eps = 0.01
    a_vertical = abs(a[0] - b[0]) < eps
    c_vertical = abs(c[0] - d[0]) < eps
    if a_vertical == c_vertical:
        if a_vertical and abs(a[0] - c[0]) < eps:
            length = min(max(a[1], b[1]), max(c[1], d[1])) - max(min(a[1], b[1]), min(c[1], d[1]))
            return (a[0], (max(a[1], b[1]) + max(c[1], d[1])) / 2) if length > 2 else None
        if not a_vertical and abs(a[1] - c[1]) < eps:
            length = min(max(a[0], b[0]), max(c[0], d[0])) - max(min(a[0], b[0]), min(c[0], d[0]))
            return (a[0], a[1]) if length > 2 else None
        return None
    v1, v2, h1, h2 = (a, b, c, d) if a_vertical else (c, d, a, b)
    x, y = v1[0], h1[1]
    inside = (min(v1[1], v2[1]) - eps <= y <= max(v1[1], v2[1]) + eps and
              min(h1[0], h2[0]) - eps <= x <= max(h1[0], h2[0]) + eps)
    return (x, y) if inside else None


def evaluate(nodes, edges, centers, routes, canvas):
    by_id = {n["id"]: n for n in nodes}
    boxes = {n["id"]: box(n, centers[n["id"]]) for n in nodes}
    out, overlaps, edge_nodes, crossings = [], [], [], []
    width, height = float(canvas["width"]), float(canvas["height"])
    for nid, rect in boxes.items():
        if rect[0] < 0 or rect[1] < 0 or rect[2] > width or rect[3] > height:
            out.append(nid)
    for first, second in itertools.combinations(sorted(boxes), 2):
        if overlap_area(boxes[first], boxes[second]) > 1:
            overlaps.append([first, second])
    for edge in edges:
        points = routes[edge["id"]]
        for a, b in zip(points, points[1:]):
            for node in nodes:
                if node["id"] in {edge["source"], edge["target"]}:
                    continue
                if segment_hits_rect(a, b, boxes[node["id"]]):
                    item = {"edge": edge["id"], "node": node["id"]}
                    if item not in edge_nodes:
                        edge_nodes.append(item)
    for e1, e2 in itertools.combinations(edges, 2):
        p1, p2 = routes[e1["id"]], routes[e2["id"]]
        shared = {e1["source"], e1["target"]} & {e2["source"], e2["target"]}
        hit_found = False
        for a, b in zip(p1, p1[1:]):
            for c, d in zip(p2, p2[1:]):
                point = crossing(a, b, c, d)
                if point is None:
                    continue
                if shared and any(math.dist(point, p) < 3 for p in (a, b, c, d)):
                    continue
                crossings.append({"edges": [e1["id"], e2["id"]], "at": list(point)})
                hit_found = True
                break
            if hit_found:
                break
    length = sum(math.dist(a, b) for points in routes.values() for a, b in zip(points, points[1:]))
    failures = len(out) + len(overlaps) + len(edge_nodes) + len(crossings)
    metrics = {"out_of_bounds": out, "node_overlaps": overlaps,
               "edge_node_collisions": edge_nodes, "edge_crossings": crossings,
               "total_path_length": round(length, 2)}
    return failures, metrics


def render_svg(spec, nodes, edges, centers, routes, sides, ports):
    canvas = spec["canvas"]
    width, height = canvas["width"], canvas["height"]
    title = spec.get("title", "")
    parts = [f'<svg xmlns="http://www.w3.org/2000/svg" width="{width}" height="{height}" viewBox="0 0 {width} {height}">',
             '<defs>',
             '<marker id="arrow" markerWidth="12" markerHeight="12" refX="10" refY="6" orient="auto" markerUnits="userSpaceOnUse"><path d="M0 0 L12 6 L0 12 z" fill="#26384a"/></marker>',
             '<marker id="bar" markerWidth="10" markerHeight="16" refX="1" refY="8" orient="auto" markerUnits="userSpaceOnUse"><path d="M1 0 V16" fill="none" stroke="#26384a" stroke-width="3"/></marker>',
             '<marker id="circle" markerWidth="12" markerHeight="12" refX="5" refY="6" orient="auto" markerUnits="userSpaceOnUse"><circle cx="5" cy="6" r="4" fill="white" stroke="#26384a" stroke-width="2"/></marker>',
             '</defs>', f'<rect width="{width}" height="{height}" fill="#fbfcfe"/>']
    if title:
        parts.append(f'<text id="figure-title" x="{width/2}" y="42" text-anchor="middle" font-family="Arial,Noto Sans CJK SC,sans-serif" font-size="25" font-weight="600" fill="#213246">{escape(str(title))}</text>')
    groups = {}
    for node in nodes:
        if node.get("group"):
            groups.setdefault(str(node["group"]), []).append(box(node, centers[node["id"]]))
    parts.append('<g id="groups">')
    for index, (label, boxes) in enumerate(sorted(groups.items())):
        rect = (min(b[0] for b in boxes) - 20, min(b[1] for b in boxes) - 38,
                max(b[2] for b in boxes) + 20, max(b[3] for b in boxes) + 20)
        parts.append(f'<g data-group="{escape(label, quote=True)}"><rect x="{rect[0]}" y="{rect[1]}" width="{rect[2]-rect[0]}" height="{rect[3]-rect[1]}" rx="16" fill="#f1f4f8" stroke="#c6cfda" stroke-width="1.5"/><text x="{rect[0]+12}" y="{rect[1]+24}" font-family="Arial,Noto Sans CJK SC,sans-serif" font-size="16" fill="#526275">{escape(label)}</text></g>')
    parts.append('</g><g id="edges" fill="none" stroke="#26384a" stroke-width="3" stroke-linejoin="round">')
    for edge in edges:
        points = routes[edge["id"]]
        path = "M" + " L".join(f"{x} {y}" for x, y in points)
        marker = {"activation": "arrow", "directed": "arrow"}.get(edge["kind"])
        attrs = f' marker-end="url(#{marker})"' if marker else ""
        if edge["kind"] == "bidirectional":
            attrs += ' marker-start="url(#arrow)"'
        parts.append(f'<path id="edge-{escape(edge["id"], quote=True)}" data-edge="{escape(edge["id"], quote=True)}" data-source="{escape(edge["source"], quote=True)}" data-target="{escape(edge["target"], quote=True)}" data-kind="{escape(edge["kind"], quote=True)}" d="{path}"{attrs}/>')
    parts.append('</g><g id="nodes" font-family="Arial,Noto Sans CJK SC,sans-serif">')
    for index, node in enumerate(nodes):
        x, y = centers[node["id"]]
        rect = box(node, (x, y))
        fill, stroke = PALETTE[index % len(PALETTE)]
        parts.append(f'<g id="node-{escape(node["id"], quote=True)}" data-node="{escape(node["id"], quote=True)}" data-label="{escape(node["label"], quote=True)}">')
        parts.append(f'<rect x="{rect[0]}" y="{rect[1]}" width="{node["width"]}" height="{node["height"]}" rx="14" fill="{fill}" stroke="{stroke}" stroke-width="2.5"/>')
        first_y = y - (len(node["lines"]) - 1) * 13 + 7
        parts.append(f'<text x="{x}" y="{first_y}" text-anchor="middle" font-size="20" fill="#1d2d3d">')
        for line_index, line in enumerate(node["lines"]):
            dy = 0 if line_index == 0 else 26
            parts.append(f'<tspan x="{x}" dy="{dy}">{escape(line)}</tspan>')
        parts.append('</text></g>')
    parts.append('</g><g id="terminal-overlays" fill="none" stroke="#26384a" stroke-width="3">')
    for edge in edges:
        if edge["kind"] not in {"inhibition", "binding"}:
            continue
        points = routes[edge["id"]]
        previous, end = points[-2], points[-1]
        if edge["kind"] == "binding":
            parts.append(f'<circle cx="{end[0]}" cy="{end[1]}" r="5" fill="#fbfcfe"/>')
        elif abs(end[1] - previous[1]) >= abs(end[0] - previous[0]):
            parts.append(f'<path d="M{end[0]-8} {end[1]} H{end[0]+8}"/>')
        else:
            parts.append(f'<path d="M{end[0]} {end[1]-8} V{end[1]+8}"/>')
    parts.append('</g><g id="edge-labels" font-family="Arial,Noto Sans CJK SC,sans-serif" font-size="16" fill="#34495c">')
    for edge in edges:
        if not edge.get("label"):
            continue
        points = routes[edge["id"]]
        segments = list(zip(points, points[1:]))
        segment = max(segments, key=lambda pair: math.dist(*pair))
        x = (segment[0][0] + segment[1][0]) / 2
        y = (segment[0][1] + segment[1][1]) / 2 - 9
        label = str(edge["label"])
        parts.append(f'<rect x="{x-units(label)*4.2-5}" y="{y-16}" width="{units(label)*8.4+10}" height="23" rx="4" fill="#fbfcfe"/>')
        parts.append(f'<text x="{x}" y="{y}" text-anchor="middle">{escape(label)}</text>')
    parts.append('</g></svg>')
    return "\n".join(parts) + "\n"


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--spec", required=True)
    parser.add_argument("--svg", required=True)
    parser.add_argument("--report", required=True)
    args = parser.parse_args()
    try:
        spec = read_json(args.spec)
    except (OSError, json.JSONDecodeError) as exc:
        print(f"cannot read spec: {exc}", file=sys.stderr)
        return 2
    errors = prepare(spec)
    if errors:
        Path(args.report).write_text(json.dumps({"status": "fail", "errors": errors}, indent=2) + "\n", encoding="utf-8")
        for error in errors:
            print(f"ERROR: {error}", file=sys.stderr)
        return 2
    nodes, edges = spec["nodes"], spec["edges"]
    warnings = assign_ranks(nodes, edges)
    by_id = {n["id"]: n for n in nodes}
    best = None
    candidates = order_candidates(nodes)
    for ordering in candidates:
        centers = positions(nodes, ordering, spec["canvas"], spec.get("title"))
        sides, ports = allocate_ports(nodes, edges, centers, spec["canvas"]["orientation"])
        routes = {e["id"]: route(e, index, sides, ports, spec["canvas"]) for index, e in enumerate(edges)}
        failures, metrics = evaluate(nodes, edges, centers, routes, spec["canvas"])
        score = (len(metrics["out_of_bounds"]) + len(metrics["node_overlaps"]),
                 len(metrics["edge_node_collisions"]), len(metrics["edge_crossings"]), metrics["total_path_length"])
        if best is None or score < best[0]:
            best = (score, failures, metrics, centers, sides, ports, routes, ordering)
    score, failures, metrics, centers, sides, ports, routes, ordering = best
    svg_path, report_path = Path(args.svg), Path(args.report)
    svg_path.parent.mkdir(parents=True, exist_ok=True)
    report_path.parent.mkdir(parents=True, exist_ok=True)
    svg_path.write_text(render_svg(spec, nodes, edges, centers, routes, sides, ports), encoding="utf-8")
    report = {"status": "pass" if failures == 0 else "fail", "synthetic_example": bool(spec.get("synthetic")),
              "candidates_evaluated": len(candidates), "selected_order": ordering,
              "score": score, "metrics": metrics, "warnings": warnings,
              "nodes": [{"id": n["id"], "label": n["label"], "center": centers[n["id"]], "box": box(n, centers[n["id"]])} for n in nodes],
              "edges": [{"id": e["id"], "source": e["source"], "target": e["target"], "kind": e["kind"], "points": routes[e["id"]]} for e in edges]}
    report_path.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({"status": report["status"], "candidates": len(candidates), "failures": failures,
                      "crossings": len(metrics["edge_crossings"]), "edge_node_collisions": len(metrics["edge_node_collisions"])}))
    return 0 if failures == 0 else 1


if __name__ == "__main__":
    sys.exit(main())
