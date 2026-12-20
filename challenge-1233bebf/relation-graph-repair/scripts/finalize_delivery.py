#!/usr/bin/env python3
"""Audit a real repaired image and write notes plus a case-specific result.json."""
import argparse
import json
from pathlib import Path
import struct
import sys


def read_json(path):
    with Path(path).open(encoding="utf-8") as handle:
        return json.load(handle)


def image_info(path):
    data = path.read_bytes()
    if data.startswith(b"\x89PNG\r\n\x1a\n") and len(data) >= 24:
        width, height = struct.unpack(">II", data[16:24])
        return "png", width, height
    if data.startswith(b"\xff\xd8\xff"):
        pos = 2
        while pos + 9 < len(data):
            if data[pos] != 0xFF:
                pos += 1
                continue
            marker = data[pos + 1]
            length = int.from_bytes(data[pos + 2:pos + 4], "big")
            if marker in set(range(0xC0, 0xC4)) | set(range(0xC5, 0xC8)) | set(range(0xC9, 0xCC)) | set(range(0xCD, 0xD0)):
                height = int.from_bytes(data[pos + 5:pos + 7], "big")
                width = int.from_bytes(data[pos + 7:pos + 9], "big")
                return "jpeg", width, height
            if length < 2:
                break
            pos += 2 + length
        return "jpeg", None, None
    prefix = data[:4096].lstrip()
    if b"<svg" in prefix:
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
    direct = [(k, v) for k, v in contract.items() if k not in reserved]
    for key, value in direct:
        yield key, value if isinstance(value, dict) else {"description": str(value)}


def expected_type(spec):
    kind = spec.get("type")
    if kind in {"array", "object", "string", "boolean", "number", "integer"}:
        return kind
    return "string"


def default_value(field, spec, image_name, status):
    kind = expected_type(spec)
    lowered = field.lower()
    if field == "case_id":
        return None
    if lowered == "status":
        return status
    if kind == "array":
        if any(token in lowered for token in ("image", "figure", "artifact", "output", "file")):
            return [image_name]
        return None
    if kind in {"object", "boolean"}:
        return None
    if kind in {"number", "integer"}:
        return None
    if any(token in lowered for token in ("image", "figure")):
        return image_name
    if "note" in lowered or "change" in lowered or "summary" in lowered:
        return "modification_notes.md"
    if "audit" in lowered or "verif" in lowered or "report" in lowered:
        return "visual_audit.json"
    return None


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
        case = read_json(args.case)
        plan = read_json(args.plan)
        audit = read_json(args.audit)
        values = read_json(args.values) if args.values else {}
        info = image_info(Path(args.image))
    except (OSError, ValueError, json.JSONDecodeError) as exc:
        print(f"delivery input error: {exc}", file=sys.stderr)
        return 2

    failures = []
    planned_nodes = {n["id"]: n for n in plan.get("nodes", [])}
    planned_edges = {e["id"]: e for e in plan.get("edges", [])}
    audited_nodes = {n.get("id"): n for n in audit.get("nodes", []) if isinstance(n, dict)}
    audited_edges = {e.get("id"): e for e in audit.get("edges", []) if isinstance(e, dict)}
    if len(audit.get("nodes", [])) != len(audited_nodes) or set(audited_nodes) != set(planned_nodes):
        failures.append("node audit ids do not cover the plan exactly once")
    if len(audit.get("edges", [])) != len(audited_edges) or set(audited_edges) != set(planned_edges):
        failures.append("edge audit ids do not cover the plan exactly once")
    for nid, node in planned_nodes.items():
        record = audited_nodes.get(nid, {})
        if record.get("status") != "pass" or record.get("label_exact") is not True or record.get("visible") is not True:
            failures.append(f"node {nid} is not fully passed")
    for eid, edge in planned_edges.items():
        record = audited_edges.get(eid, {})
        if record.get("status") != "pass" or record.get("unobstructed") is not True:
            failures.append(f"edge {eid} is not fully passed")
        if record.get("tail_node") != edge["source"] or record.get("head_node") != edge["target"]:
            failures.append(f"edge {eid} audited endpoints differ from the authority")
    layout = audit.get("layout", {})
    layout_lists = ("overlaps", "unreadable_labels", "unintended_junctions", "out_of_scope_changes")
    if (layout.get("status") != "pass" or layout.get("orientation_match") is not True or
            layout.get("aspect_ratio_match") is not True or any(layout.get(k) for k in layout_lists)):
        failures.append("layout audit is not fully passed")
    failures.extend(str(v) for v in audit.get("limitations", []))
    status = "complete" if not failures else "partial"

    image_path = Path(args.image)
    try:
        relative_image = image_path.resolve().relative_to(out.resolve()).as_posix()
    except ValueError:
        relative_image = image_path.name
    notes = [
        "# 修改说明",
        "",
        f"- case_id: `{case.get('case_id')}`",
        f"- 实际图片：`{relative_image}`（{info[0]}，{info[1] or 'unknown'} × {info[2] or 'unknown'} px）",
        f"- 状态：`{status}`",
        f"- 权威节点 {len(planned_nodes)} 个，权威关系 {len(planned_edges)} 条；逐项审计记录见 `visual_audit.json`。",
        "- 合成示例：`true`" if plan.get("synthetic") else "- 合成示例：`false`",
        "",
        "## 连线修正",
        "",
    ]
    for edge in planned_edges.values():
        notes.append(f"- `{edge['id']}`：`{edge['source']} → {edge['target']}`，{edge['kind']}；原图问题：{edge.get('observed_fault')}。")
    notes += ["", "## 未决限制", ""]
    notes += [f"- {item}" for item in failures] if failures else ["- 无；已完成实际图片与全量审计。"]
    (out / "modification_notes.md").write_text("\n".join(notes) + "\n", encoding="utf-8")
    (out / "visual_audit.json").write_text(json.dumps(audit, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    result = {"case_id": case.get("case_id"), "status": status,
              "corrected_image": relative_image, "modification_notes": "modification_notes.md",
              "visual_audit": "visual_audit.json", "limitations": failures}
    contract = case.get("output_contract", {})
    missing = []
    for field, spec in contract_items(contract):
        if field in values:
            result[field] = values[field]
        elif field == "case_id":
            result[field] = case.get("case_id")
        else:
            result[field] = default_value(field, spec, relative_image, status)
            if result[field] is None:
                missing.append(field)
    if missing:
        result["status"] = "partial"
        result["limitations"] = failures + [f"output_contract field requires a real value: {name}" for name in missing]
    (out / "result.json").write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({"status": result["status"], "image": info, "audit_failures": failures,
                      "unfilled_contract_fields": missing}, ensure_ascii=False))
    if args.require_complete and result["status"] != "complete":
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
