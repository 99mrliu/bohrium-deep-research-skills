#!/usr/bin/env python3
"""Audit real pixels and geometry, emit editable sources and case-specific result."""
import argparse
from html import escape
import hashlib
import json
import math
from pathlib import Path
import struct
import sys
import xml.etree.ElementTree as ET

MARKERS = {"activation": "arrow", "directed": "arrow", "inhibition": "T_bar",
           "binding": "circle", "undirected": "none", "bidirectional": "double_arrow"}
PALETTE = (("#dceeff", "#3478a8"), ("#e9e1f8", "#73569b"),
           ("#e2f4e7", "#43835a"), ("#fff1df", "#aa7534"),
           ("#f8e9ed", "#a65c71"), ("#e8f3f3", "#417e7e"))


def read_json(path):
    with Path(path).open(encoding="utf-8") as handle:
        return json.load(handle)


def image_info(path):
    data = path.read_bytes()
    if data.startswith(b"\x89PNG\r\n\x1a\n") and len(data) >= 24:
        return ("png",) + struct.unpack(">II", data[16:24])
    if data.startswith(b"\xff\xd8\xff"):
        pos = 2
        while pos + 9 < len(data):
            if data[pos] != 0xFF:
                pos += 1
                continue
            marker = data[pos + 1]
            length = int.from_bytes(data[pos + 2:pos + 4], "big")
            if marker in set(range(0xC0, 0xC4)) | set(range(0xC5, 0xC8)) | set(range(0xC9, 0xCC)) | set(range(0xCD, 0xD0)):
                return "jpeg", int.from_bytes(data[pos + 7:pos + 9], "big"), int.from_bytes(data[pos + 5:pos + 7], "big")
            if length < 2:
                break
            pos += 2 + length
        return "jpeg", None, None
    if b"<svg" in data[:4096].lstrip():
        return "svg", None, None
    raise ValueError("unsupported or invalid image; expected PNG, JPEG, or SVG")


def contract_items(contract):
    if isinstance(contract, list):
        for entry in contract:
            if isinstance(entry, str):
                yield entry, {}
            elif isinstance(entry, dict):
                name = entry.get("name") or entry.get("key") or entry.get("field")
                if name:
                    yield name, entry
        return
    if not isinstance(contract, dict):
        return
    for wrapper in ("fields", "properties"):
        fields = contract.get(wrapper)
        if isinstance(fields, dict):
            yield from fields.items()
            return
        if isinstance(fields, list):
            yield from contract_items(fields)
            return
    reserved = {"required", "description", "title", "type", "additionalProperties"}
    for key, value in contract.items():
        if key not in reserved:
            yield key, value if isinstance(value, dict) else {"description": str(value)}


def expected_type(spec):
    kind = spec.get("type")
    return kind if kind in {"array", "object", "string", "boolean", "number", "integer"} else "string"


def default_value(field, spec, image_name, status, editable_name):
    kind = expected_type(spec)
    lowered = field.lower()
    if lowered == "status":
        return status
    if kind == "array":
        if "editable" in lowered:
            return [editable_name] if editable_name else None
        if any(token in lowered for token in ("image", "figure", "artifact", "output", "file")):
            return [image_name]
        return None
    if kind in {"object", "boolean", "number", "integer"}:
        return None
    if "editable" in lowered or lowered.endswith("svg"):
        return editable_name
    if any(token in lowered for token in ("image", "figure")):
        return image_name
    if "note" in lowered or "change" in lowered or "summary" in lowered:
        return "modification_notes.md"
    if "audit" in lowered or "verif" in lowered or "report" in lowered:
        return "visual_audit.json"
    return None


def numeric_sequence(value, length):
    return (isinstance(value, list) and len(value) == length and
            all(isinstance(v, (int, float)) and not isinstance(v, bool) and 0 <= v <= 1 for v in value))


def valid_bbox(value):
    return numeric_sequence(value, 4) and value[0] < value[2] and value[1] < value[3]


def on_boundary(point, bbox, tolerance=0.03):
    if not numeric_sequence(point, 2) or not valid_bbox(bbox):
        return False
    x, y = point
    left, top, right, bottom = bbox
    vertical = (abs(x - left) <= tolerance or abs(x - right) <= tolerance) and top - tolerance <= y <= bottom + tolerance
    horizontal = (abs(y - top) <= tolerance or abs(y - bottom) <= tolerance) and left - tolerance <= x <= right + tolerance
    return vertical or horizontal


def parse_aspect(value):
    try:
        left, right = str(value).replace(":", "/").split("/", 1)
        ratio = float(left) / float(right)
        return ratio if ratio > 0 else None
    except (ValueError, ZeroDivisionError):
        return None


def file_sha256(path):
    digest = hashlib.sha256()
    with Path(path).open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def segment_intersects_box(start, end, bbox, shrink=0.002):
    """Return True when a segment enters the interior of an axis-aligned box."""
    left, top, right, bottom = bbox
    left, right = left + shrink, right - shrink
    top, bottom = top + shrink, bottom - shrink
    if left >= right or top >= bottom:
        return False
    x0, y0 = start
    x1, y1 = end
    dx, dy = x1 - x0, y1 - y0
    t0, t1 = 0.0, 1.0
    for p, q in ((-dx, x0 - left), (dx, right - x0),
                 (-dy, y0 - top), (dy, bottom - y0)):
        if abs(p) < 1e-12:
            if q < 0:
                return False
            continue
        ratio = q / p
        if p < 0:
            t0 = max(t0, ratio)
        else:
            t1 = min(t1, ratio)
        if t0 > t1:
            return False
    return t1 >= 0 and t0 <= 1


def path_midpoint(points):
    """Return the point halfway along the polyline's arc length."""
    lengths = []
    total = 0.0
    for start, end in zip(points, points[1:]):
        length = math.hypot(end[0] - start[0], end[1] - start[1])
        lengths.append(length)
        total += length
    remaining = total / 2
    for index, length in enumerate(lengths):
        if remaining <= length and length > 0:
            ratio = remaining / length
            start, end = points[index], points[index + 1]
            return [start[0] + (end[0] - start[0]) * ratio,
                    start[1] + (end[1] - start[1]) * ratio]
        remaining -= length
    return list(points[len(points) // 2])


def wrap_exact_label(label, width, height):
    """Wrap without changing label characters; return lines and fitted font size."""
    explicit_lines = str(label).splitlines() or [""]
    max_size = max(10.0, min(30.0, height * 0.30))
    min_size = 9.0
    for size in (max_size - step for step in range(0, 25)):
        if size < min_size:
            break
        available = max(12.0, width - 24.0)
        max_chars = max(1, int(available / (size * 0.56)))
        lines = []
        for explicit in explicit_lines:
            words = explicit.split(" ")
            current = ""
            for word in words:
                candidate = word if not current else current + " " + word
                if len(candidate) <= max_chars:
                    current = candidate
                    continue
                if current:
                    lines.append(current)
                    current = ""
                while len(word) > max_chars:
                    lines.append(word[:max_chars])
                    word = word[max_chars:]
                current = word
            lines.append(current)
        if len(lines) * size * 1.18 <= max(12.0, height - 16.0):
            return lines, round(size, 2)
    return explicit_lines, min_size


def value_matches_type(value, spec):
    kind = expected_type(spec)
    if kind == "array":
        return isinstance(value, list)
    if kind == "object":
        return isinstance(value, dict)
    if kind == "string":
        return isinstance(value, str)
    if kind == "boolean":
        return isinstance(value, bool)
    if kind == "number":
        return isinstance(value, (int, float)) and not isinstance(value, bool)
    if kind == "integer":
        return isinstance(value, int) and not isinstance(value, bool)
    return True


def editable_svg(case_id, info, plan, audit, image_name):
    width, height = info[1], info[2]
    nodes = {n["id"]: n for n in plan.get("nodes", [])}
    audited_nodes = {n["id"]: n for n in audit.get("nodes", [])}
    parts = [f'<svg xmlns="http://www.w3.org/2000/svg" width="{width}" height="{height}" viewBox="0 0 {width} {height}">',
             '<defs><marker id="arrow" markerWidth="12" markerHeight="12" refX="12" refY="6" orient="auto" markerUnits="userSpaceOnUse"><path d="M0 0 L12 6 L0 12 z" fill="#26364a"/></marker>',
             '<marker id="bar" markerWidth="10" markerHeight="16" refX="1" refY="8" orient="auto" markerUnits="userSpaceOnUse"><path d="M1 0 V16" stroke="#26364a" stroke-width="3"/></marker>',
             '<marker id="circle" markerWidth="12" markerHeight="12" refX="5" refY="6" orient="auto" markerUnits="userSpaceOnUse"><circle cx="5" cy="6" r="4" fill="white" stroke="#26364a" stroke-width="2"/></marker></defs>',
             f'<rect id="canvas-background" width="{width}" height="{height}" fill="#fbfcfe"/>',
             f'<metadata>Editable reconstruction for {escape(str(case_id))}; raster reference: {escape(image_name)}</metadata>',
             '<g id="node-shapes" font-family="Arial,Noto Sans CJK SC,sans-serif">']
    for index, (nid, node) in enumerate(nodes.items()):
        record = audited_nodes[nid]
        left, top, right, bottom = record["bbox"]
        x, y, w, h = left * width, top * height, (right - left) * width, (bottom - top) * height
        default_fill, default_stroke = PALETTE[index % len(PALETTE)]
        fill, stroke = record.get("fill", default_fill), record.get("stroke", default_stroke)
        shape = record.get("shape", "rounded_rect")
        common = f'id="node-{escape(nid, quote=True)}" data-node="{escape(nid, quote=True)}" fill="{escape(fill, quote=True)}" stroke="{escape(stroke, quote=True)}" stroke-width="3"'
        if shape == "ellipse":
            parts.append(f'<ellipse {common} cx="{x+w/2}" cy="{y+h/2}" rx="{w/2}" ry="{h/2}"/>')
        elif shape == "rect":
            parts.append(f'<rect {common} x="{x}" y="{y}" width="{w}" height="{h}"/>')
        else:
            parts.append(f'<rect {common} x="{x}" y="{y}" width="{w}" height="{h}" rx="{min(18, h/4)}"/>')
    parts.append('</g><g id="edges" fill="none" stroke="#26364a" stroke-width="4" stroke-linejoin="round">')
    for edge in plan.get("edges", []):
        record = next(e for e in audit.get("edges", []) if e["id"] == edge["id"])
        points = [(p[0] * width, p[1] * height) for p in record["points"]]
        path = "M" + " L".join(f"{x:.2f} {y:.2f}" for x, y in points)
        marker = {"arrow": "arrow", "T_bar": "bar", "circle": "circle"}.get(record["marker"])
        attrs = f' marker-end="url(#{marker})"' if marker else ""
        if record["marker"] == "double_arrow":
            attrs += ' marker-start="url(#arrow)"'
        parts.append(f'<path id="edge-{escape(edge["id"], quote=True)}" data-edge="{escape(edge["id"], quote=True)}" data-source="{escape(edge["source"], quote=True)}" data-target="{escape(edge["target"], quote=True)}" data-kind="{escape(edge["kind"], quote=True)}" d="{path}"{attrs}/>')
    parts.append('</g><g id="labels" font-family="Arial,Noto Sans CJK SC,sans-serif" text-anchor="middle">')
    for nid, node in nodes.items():
        record = audited_nodes[nid]
        left, top, right, bottom = record["bbox"]
        x, y = (left + right) * width / 2, (top + bottom) * height / 2
        node_w, node_h = (right - left) * width, (bottom - top) * height
        lines, font_size = wrap_exact_label(node["label"], node_w, node_h)
        line_height = font_size * 1.18
        first_y = y - (len(lines) - 1) * line_height / 2 + font_size * 0.34
        parts.append(f'<text id="label-{escape(nid, quote=True)}" data-label-for="{escape(nid, quote=True)}" data-exact-label="{escape(node["label"], quote=True)}" x="{x}" y="{first_y}" font-size="{font_size}" fill="#1d2d3d">')
        for index, line in enumerate(lines):
            parts.append(f'<tspan x="{x}" dy="{0 if index == 0 else line_height}">{escape(line)}</tspan>')
        parts.append('</text>')
    for edge in plan.get("edges", []):
        if not edge.get("label"):
            continue
        record = next(e for e in audit.get("edges", []) if e["id"] == edge["id"])
        middle = path_midpoint(record["points"])
        label_width = max(32, len(edge["label"]) * 9 + 16)
        label_x, label_y = middle[0] * width, middle[1] * height
        parts.append(f'<rect id="edge-label-bg-{escape(edge["id"], quote=True)}" x="{label_x-label_width/2}" y="{label_y-24}" width="{label_width}" height="24" rx="4" fill="#fbfcfe" opacity="0.96"/>')
        parts.append(f'<text id="edge-label-{escape(edge["id"], quote=True)}" data-label-for="{escape(edge["id"], quote=True)}" x="{label_x}" y="{label_y-8}" font-size="16" fill="#34495c">{escape(edge["label"])}</text>')
    parts.append('</g></svg>')
    return "\n".join(parts) + "\n"


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--case", required=True)
    parser.add_argument("--plan", required=True)
    parser.add_argument("--audit", required=True)
    parser.add_argument("--image", required=True)
    parser.add_argument("--output-dir", required=True)
    parser.add_argument("--values", help="JSON object with real output_contract values")
    parser.add_argument("--require-complete", action="store_true")
    args = parser.parse_args()
    out = Path(args.output_dir)
    out.mkdir(parents=True, exist_ok=True)
    try:
        case, plan, audit = read_json(args.case), read_json(args.plan), read_json(args.audit)
        values = read_json(args.values) if args.values else {}
        info = image_info(Path(args.image))
        if not isinstance(values, dict):
            raise ValueError("--values must contain a JSON object")
    except (OSError, ValueError, json.JSONDecodeError) as exc:
        print(f"delivery input error: {exc}", file=sys.stderr)
        return 2

    # A failed rerun must not leave editable files that look current.
    for stale_name in ("editable_layout.svg", "edit_manifest.json"):
        (out / stale_name).unlink(missing_ok=True)

    failures = []
    planned_nodes = {n["id"]: n for n in plan.get("nodes", [])}
    planned_edges = {e["id"]: e for e in plan.get("edges", [])}
    audited_nodes = {n.get("id"): n for n in audit.get("nodes", []) if isinstance(n, dict)}
    audited_edges = {e.get("id"): e for e in audit.get("edges", []) if isinstance(e, dict)}
    if len(audit.get("nodes", [])) != len(audited_nodes) or set(audited_nodes) != set(planned_nodes):
        failures.append("node audit ids do not cover the plan exactly once")
    if len(audit.get("edges", [])) != len(audited_edges) or set(audited_edges) != set(planned_edges):
        failures.append("edge audit ids do not cover the plan exactly once")
    if audit.get("image_size") != [info[1], info[2]]:
        failures.append(f"audit image_size {audit.get('image_size')} does not equal actual {[info[1], info[2]]}")
    geometry_ok = True
    actual_hash = file_sha256(Path(args.image))
    if audit.get("image_sha256") != actual_hash:
        failures.append("audit image_sha256 is missing or does not match the final image bytes")
        geometry_ok = False
    for nid in planned_nodes:
        record = audited_nodes.get(nid, {})
        if record.get("status") != "pass" or record.get("label_exact") is not True or record.get("visible") is not True:
            failures.append(f"node {nid} is not fully passed")
            geometry_ok = False
        if not valid_bbox(record.get("bbox")):
            failures.append(f"node {nid} lacks a valid final normalized bbox")
            geometry_ok = False
    valid_boxes = {nid: record.get("bbox") for nid, record in audited_nodes.items()
                   if valid_bbox(record.get("bbox"))}
    box_ids = list(valid_boxes)
    for index, left_id in enumerate(box_ids):
        for right_id in box_ids[index + 1:]:
            left_box, right_box = valid_boxes[left_id], valid_boxes[right_id]
            if (min(left_box[2], right_box[2]) - max(left_box[0], right_box[0]) > 0.002 and
                    min(left_box[3], right_box[3]) - max(left_box[1], right_box[1]) > 0.002):
                failures.append(f"node boxes overlap: {left_id} and {right_id}")
                geometry_ok = False
    for eid, edge in planned_edges.items():
        record = audited_edges.get(eid, {})
        if record.get("status") != "pass" or record.get("unobstructed") is not True:
            failures.append(f"edge {eid} is not fully passed")
            geometry_ok = False
        if record.get("tail_node") != edge["source"] or record.get("head_node") != edge["target"]:
            failures.append(f"edge {eid} audited endpoints differ from the authority")
            geometry_ok = False
        expected_marker = MARKERS.get(edge["kind"])
        if record.get("marker") != expected_marker:
            failures.append(f"edge {eid} marker {record.get('marker')} should be {expected_marker}")
            geometry_ok = False
        points = record.get("points")
        if not isinstance(points, list) or len(points) < 2 or not all(numeric_sequence(p, 2) for p in points):
            failures.append(f"edge {eid} lacks a valid final normalized path")
            geometry_ok = False
        elif set(audited_nodes) == set(planned_nodes):
            source_box = audited_nodes.get(edge["source"], {}).get("bbox")
            target_box = audited_nodes.get(edge["target"], {}).get("bbox")
            if not on_boundary(points[0], source_box, tolerance=0.012):
                failures.append(f"edge {eid} first point is not on the source boundary")
                geometry_ok = False
            if not on_boundary(points[-1], target_box, tolerance=0.012):
                failures.append(f"edge {eid} last point is not on the target boundary")
                geometry_ok = False
            for other_id, other_box in valid_boxes.items():
                if other_id in {edge["source"], edge["target"]}:
                    continue
                if any(segment_intersects_box(start, end, other_box)
                       for start, end in zip(points, points[1:])):
                    failures.append(f"edge {eid} passes through unrelated node {other_id}")
                    geometry_ok = False
    layout = audit.get("layout", {})
    layout_lists = ("overlaps", "unreadable_labels", "unintended_junctions", "out_of_scope_changes")
    if (layout.get("status") != "pass" or layout.get("orientation_match") is not True or
            layout.get("tool_watermark_present") is not False or layout.get("canvas_reaudit_required") is True or
            any(layout.get(k) for k in layout_lists)):
        failures.append("layout, watermark, or post-canvas re-audit is not fully passed")
    target = plan.get("target", {})
    width, height = info[1], info[2]
    if width and height:
        orientation = target.get("orientation", "unchanged")
        actual_orientation = "square" if width == height else ("portrait" if height > width else "landscape")
        if orientation != "unchanged" and actual_orientation != orientation:
            failures.append(f"actual orientation {actual_orientation} does not match {orientation}")
        if target.get("aspect_ratio") not in (None, "unchanged"):
            expected_aspect = parse_aspect(target.get("aspect_ratio"))
            if not expected_aspect or abs(width / height - expected_aspect) > 0.001:
                failures.append(f"actual aspect {width / height:.6f} does not match {target.get('aspect_ratio')}")
            if layout.get("aspect_ratio_match") is not True:
                failures.append("layout aspect_ratio_match is not confirmed")
        if target.get("width") is not None or target.get("height") is not None:
            if width != target.get("width") or height != target.get("height"):
                failures.append(f"actual dimensions {width}x{height} do not match {target.get('width')}x{target.get('height')}")
            if layout.get("dimensions_match") is not True:
                failures.append("layout dimensions_match is not confirmed")
    else:
        failures.append("raster dimensions are required for target verification")
    failures.extend(str(v) for v in audit.get("limitations", []))
    status = "complete" if not failures else "partial"

    image_path = Path(args.image)
    try:
        relative_image = image_path.resolve().relative_to(out.resolve()).as_posix()
    except ValueError:
        relative_image = image_path.name
    editable_written = False
    if geometry_ok and set(audited_nodes) == set(planned_nodes) and set(audited_edges) == set(planned_edges):
        svg = editable_svg(case.get("case_id"), info, plan, audit, relative_image)
        ET.fromstring(svg)
        (out / "editable_layout.svg").write_text(svg, encoding="utf-8")
        manifest = {"case_id": case.get("case_id"), "canvas": {"width": width, "height": height},
                    "corrected_image": relative_image, "source_image": plan.get("source_image"),
                    "nodes": [{"id": nid, "label": node["label"], "bbox": audited_nodes[nid]["bbox"],
                               "shape": audited_nodes[nid].get("shape", "rounded_rect")} for nid, node in planned_nodes.items()],
                    "edges": [{**edge, "points": audited_edges[eid]["points"]} for eid, edge in planned_edges.items()]}
        (out / "edit_manifest.json").write_text(json.dumps(manifest, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        editable_written = True
    else:
        failures.append("editable SVG was not generated because final geometry is incomplete")
        status = "partial"

    result = {"case_id": case.get("case_id"), "status": status, "corrected_image": relative_image,
              "editable_source": "editable_layout.svg" if editable_written else None,
              "edit_manifest": "edit_manifest.json" if editable_written else None,
              "modification_notes": "modification_notes.md", "visual_audit": "visual_audit.json",
              "limitations": failures}
    missing = []
    for field, spec in contract_items(case.get("output_contract", {})):
        if field == "case_id":
            result[field] = case.get("case_id")
        elif field == "status":
            result[field] = status
        elif field in values:
            result[field] = values[field]
        else:
            result[field] = default_value(field, spec, relative_image, status,
                                           "editable_layout.svg" if editable_written else None)
        if result[field] is None:
            missing.append(f"{field} (requires a real value)")
        elif not value_matches_type(result[field], spec):
            missing.append(f"{field} (expected {expected_type(spec)})")
    if missing:
        failures.extend(missing)
        status = "partial"
    result["status"] = status
    if "status" in result:
        result["status"] = status
    result["limitations"] = failures

    notes = ["# 修改说明", "", f"- case_id: `{case.get('case_id')}`",
             f"- 实际图片：`{relative_image}`（{info[0]}，{info[1] or 'unknown'} × {info[2] or 'unknown'} px）",
             f"- 图片 SHA256：`{actual_hash}`",
             f"- 状态：`{status}`", f"- 可编辑 SVG：`{'editable_layout.svg' if editable_written else '未生成'}`",
             f"- 权威节点 {len(planned_nodes)} 个，权威关系 {len(planned_edges)} 条；逐项路径审计见 `visual_audit.json`。",
             "- 合成示例：`true`" if plan.get("synthetic") else "- 合成示例：`false`", "", "## 连线修正", ""]
    for edge in planned_edges.values():
        notes.append(f"- `{edge['id']}`：`{edge['source']} → {edge['target']}`，{edge['kind']}；原图问题：{edge.get('observed_fault')}。")
    notes += ["", "## 未决限制", ""]
    notes += [f"- {item}" for item in failures] if failures else ["- 无；实际图片、全路径审计、尺寸和可编辑源均已核验。"]
    (out / "modification_notes.md").write_text("\n".join(notes) + "\n", encoding="utf-8")
    (out / "visual_audit.json").write_text(json.dumps(audit, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    (out / "result.json").write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({"status": result["status"], "image": info, "editable_source": editable_written,
                      "audit_failures": failures, "unfilled_contract_fields": missing}, ensure_ascii=False))
    if args.require_complete and result["status"] != "complete":
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
