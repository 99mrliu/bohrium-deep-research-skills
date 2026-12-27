#!/usr/bin/env python3
"""Contract scaffolding and auditable, human-in-the-loop series-figure checks.

The audit verifies files, identifiers, dimensions, declared counts and recorded visual
checks. It does NOT claim to recognize scientific objects in pixels. Those observations
must be recorded by the agent after inspecting source and generated images.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import struct
import sys
import xml.etree.ElementTree as ET
from pathlib import Path
from typing import Any


def load_json(path: Path) -> Any:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, UnicodeError, json.JSONDecodeError) as exc:
        raise ValueError(f"cannot read JSON {path}: {exc}") from exc


def save_json(path: Path, value: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def contract_items(case: dict[str, Any]) -> list[tuple[str, Any]]:
    """Accept direct mappings, JSON-schema-like mappings, or field lists."""
    contract = case.get("output_contract", {})
    if isinstance(contract, list):
        items = []
        for entry in contract:
            if isinstance(entry, str):
                items.append((entry, {}))
            elif isinstance(entry, dict):
                name = entry.get("name") or entry.get("key") or entry.get("field")
                if name:
                    items.append((str(name), entry))
        return items
    if not isinstance(contract, dict):
        return []
    if isinstance(contract.get("properties"), dict):
        return [(str(k), v) for k, v in contract["properties"].items()]
    fields = contract.get("fields")
    if isinstance(fields, dict):
        return [(str(k), v) for k, v in fields.items()]
    if isinstance(fields, list):
        return contract_items({"output_contract": fields})
    return [(str(k), v) for k, v in contract.items() if k != "$schema"]


def empty_value(spec: Any) -> Any:
    kind = spec.get("type") if isinstance(spec, dict) else None
    if isinstance(kind, list):
        kind = next((x for x in kind if x != "null"), None)
    if isinstance(spec, dict):
        if "default" in spec:
            return spec["default"]
        if isinstance(spec.get("examples"), list) and spec["examples"]:
            return spec["examples"][0]
    return {"array": [], "object": {}, "string": "", "boolean": False}.get(kind)


def digest(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as handle:
        for block in iter(lambda: handle.read(1024 * 1024), b""):
            h.update(block)
    return h.hexdigest()


def png_size(path: Path) -> tuple[int, int] | None:
    try:
        with path.open("rb") as handle:
            header = handle.read(24)
        if header[:8] == b"\x89PNG\r\n\x1a\n" and header[12:16] == b"IHDR":
            return struct.unpack(">II", header[16:24])
    except OSError:
        pass
    return None


def svg_size(path: Path) -> tuple[float, float] | None:
    try:
        root = ET.parse(path).getroot()
        view_box = root.attrib.get("viewBox", "").replace(",", " ").split()
        if len(view_box) == 4:
            return float(view_box[2]), float(view_box[3])
        return float(root.attrib["width"].rstrip("px")), float(root.attrib["height"].rstrip("px"))
    except (OSError, KeyError, ValueError, ET.ParseError):
        return None


def jpeg_size(path: Path) -> tuple[int, int] | None:
    """Read JPEG dimensions without a third-party image package."""
    try:
        with path.open("rb") as handle:
            if handle.read(2) != b"\xff\xd8":
                return None
            while True:
                prefix = handle.read(1)
                if not prefix:
                    return None
                if prefix != b"\xff":
                    continue
                marker = handle.read(1)
                while marker == b"\xff":
                    marker = handle.read(1)
                if marker in (b"\xd8", b"\xd9"):
                    continue
                length_bytes = handle.read(2)
                if len(length_bytes) != 2:
                    return None
                length = struct.unpack(">H", length_bytes)[0]
                if marker and marker[0] in {0xC0, 0xC1, 0xC2, 0xC3, 0xC5, 0xC6, 0xC7,
                                           0xC9, 0xCA, 0xCB, 0xCD, 0xCE, 0xCF}:
                    frame = handle.read(5)
                    if len(frame) == 5:
                        height, width = struct.unpack(">HH", frame[1:5])
                        return width, height
                    return None
                handle.seek(length - 2, 1)
    except (OSError, struct.error):
        return None


def image_size(path: Path) -> tuple[float, float] | None:
    suffix = path.suffix.lower()
    if suffix == ".png":
        size = png_size(path)
        return (float(size[0]), float(size[1])) if size else None
    if suffix in (".jpg", ".jpeg"):
        size = jpeg_size(path)
        return (float(size[0]), float(size[1])) if size else None
    if suffix == ".svg":
        return svg_size(path)
    return None


def orientation(size: tuple[float, float] | None) -> str:
    if not size or not size[0] or not size[1]:
        return "unknown"
    if abs(size[0] - size[1]) < 1e-6:
        return "square"
    return "landscape" if size[0] > size[1] else "portrait"


def new_result(case: dict[str, Any], status: str = "partial") -> dict[str, Any]:
    result: dict[str, Any] = {
        "case_id": case.get("case_id", case.get("id")),
        "status": status,
        "sources": [],
        "limitations": ["Intake scaffold only; figure generation and visual verification are pending."],
        "artifacts": {},
    }
    for name, spec in contract_items(case):
        result[name] = case["case_id"] if name == "case_id" and case.get("case_id") else empty_value(spec)
    result["case_id"] = case.get("case_id", case.get("id"))
    result["status"] = status
    return result


def command_init(args: argparse.Namespace) -> int:
    case = load_json(args.case)
    if not isinstance(case, dict) or not case.get("case_id", case.get("id")):
        raise ValueError("case.json must be an object with case_id (or id)")
    result_path = args.output_dir / "result.json"
    if result_path.exists() and not args.force:
        raise ValueError(f"refusing to overwrite {result_path}; use --force only for a new run")
    save_json(result_path, new_result(case))
    print(f"wrote honest partial scaffold: {result_path}")
    return 0


def resolve_inside(root: Path, value: str) -> Path:
    candidate = Path(value)
    return candidate if candidate.is_absolute() else root / candidate


def nonempty(value: Any) -> bool:
    return value is not None and value != "" and value != [] and value != {}


def command_audit(args: argparse.Namespace) -> int:
    ledger = load_json(args.ledger)
    if not isinstance(ledger, dict):
        raise ValueError("ledger must be a JSON object")
    case = load_json(args.case) if args.case else None
    checks: list[dict[str, Any]] = []

    def check(name: str, passed: bool, detail: str, figure_id: str | None = None) -> None:
        item = {"check": name, "passed": bool(passed), "detail": detail}
        if figure_id:
            item["figure_id"] = figure_id
        checks.append(item)

    if case:
        check("case_id_match", ledger.get("case_id") == case.get("case_id"), "ledger and case identifiers")
    assets = ledger.get("assets", [])
    figures = ledger.get("figures", [])
    check("assets_is_nonempty_list", isinstance(assets, list) and bool(assets), "declared source assets")
    check("figures_is_nonempty_list", isinstance(figures, list) and bool(figures), "declared figure series")
    asset_ids: set[str] = set()
    for asset in assets if isinstance(assets, list) else []:
        asset_id = str(asset.get("asset_id", ""))
        check("asset_id_unique", bool(asset_id) and asset_id not in asset_ids, asset_id or "missing id")
        asset_ids.add(asset_id)
        source = resolve_inside(args.input_root, str(asset.get("source", "")))
        exists = source.is_file() and source.stat().st_size > 0
        check("asset_source_exists", exists, str(source))
        if exists:
            actual_hash = digest(source)
            expected_hash = asset.get("sha256")
            check("asset_hash_match", not expected_hash or expected_hash == actual_hash,
                  f"sha256={actual_hash}; fixed={'yes' if expected_hash else 'no'}")
            asset["resolved_sha256"] = actual_hash

    produced: list[str] = []
    style_records: list[tuple[str, dict[str, Any]]] = []
    for figure in figures if isinstance(figures, list) else []:
        fid = str(figure.get("figure_id", ""))
        check("figure_id_present", bool(fid), fid or "missing id")
        source_figure = resolve_inside(args.input_root, str(figure.get("source_figure", "")))
        source_exists = source_figure.is_file() and source_figure.stat().st_size > 0
        check("source_figure_exists", source_exists, str(source_figure), fid)
        decoded_source_orientation = orientation(image_size(source_figure)) if source_exists else "unknown"
        expected_declared = figure.get("orientation", {}).get("expected")
        check("expected_orientation_decoded_from_source", decoded_source_orientation == expected_declared,
              f"source={decoded_source_orientation}, declared={expected_declared}", fid)
        for key in ("output_png", "output_svg"):
            value = figure.get(key)
            required = key == "output_png" or bool(value) or ledger.get("svg_required", False)
            path = resolve_inside(args.output_dir, str(value or ""))
            exists = path.is_file() and path.stat().st_size > 0
            check(f"{key}_exists", exists if required else True, str(path), fid)
            if value and exists:
                produced.append(str(value))
                if key == "output_svg":
                    check("svg_xml_parse", svg_size(path) is not None, "XML and dimensions", fid)
                    if svg_size(path) is not None:
                        try:
                            from style_engine import analyze_svg
                            style_records.append((fid, analyze_svg(path)))
                        except ValueError as exc:
                            check("svg_style_parse", False, str(exc), fid)
        output_path = resolve_inside(args.output_dir, str(figure.get("output_png", "")))
        actual_orientation = orientation(image_size(output_path))
        expected_orientation = figure.get("orientation", {}).get("expected")
        declared_orientation = figure.get("orientation", {}).get("observed")
        check("png_orientation_observed", actual_orientation != "unknown",
              f"decoded={actual_orientation}", fid)
        check("png_orientation_matches_declaration", actual_orientation == declared_orientation,
              f"decoded={actual_orientation}, agent={declared_orientation}", fid)
        check("source_orientation_preserved", actual_orientation == expected_orientation,
              f"decoded={actual_orientation}, expected={expected_orientation}", fid)
        style_contract = ledger.get("style_contract", {})
        if isinstance(style_contract, dict) and style_contract.get("require_font_match"):
            render_report_path = args.output_dir / "render_report.json"
            render_report = load_json(render_report_path) if render_report_path.is_file() else {}
            font_contract = render_report.get("font_contract", {}) if isinstance(render_report, dict) else {}
            check("rendered_font_contract_match", font_contract.get("matched") is True,
                  f"requested={font_contract.get('requested_family')}; resolved={font_contract.get('resolved_family')}; "
                  f"font={font_contract.get('font_file')}", fid)
        nodes = figure.get("node_count", {})
        check("node_count_preserved", isinstance(nodes, dict) and nodes.get("observed") == nodes.get("expected")
              and isinstance(nodes.get("expected"), int), f"agent record={nodes}", fid)
        required_assets = figure.get("required_assets", {})
        observed_assets = figure.get("observed_asset_counts", {})
        if not isinstance(required_assets, dict):
            required_assets = {}
        for asset_id, required_count in required_assets.items():
            check("required_asset_is_declared", asset_id in asset_ids, str(asset_id), fid)
            check("asset_count_satisfied", observed_assets.get(asset_id) == required_count
                  and isinstance(required_count, int) and required_count >= 0,
                  f"{asset_id}: agent={observed_assets.get(asset_id)}, required={required_count}", fid)
        extra = set(observed_assets) - set(required_assets)
        check("no_undeclared_asset_instances", not extra, f"unexpected assets={sorted(extra)}", fid)
        text_checks = figure.get("text_checks", [])
        check("text_inventory_present", isinstance(text_checks, list) and bool(text_checks), "verbatim text checks", fid)
        for item in text_checks if isinstance(text_checks, list) else []:
            check("text_preserved", nonempty(item.get("text")) and item.get("preserved") is True,
                  str(item.get("text")), fid)
        inspection = figure.get("visual_inspection", {})
        check("visual_comparison_recorded", inspection.get("inspected") is True
              and inspection.get("passed") is True and nonempty(inspection.get("notes")),
              str(inspection.get("notes", "missing visual comparison")), fid)
        check("layout_comparison_passed", figure.get("layout_preserved") is True,
              "agent compared source and output layout", fid)

    style_analysis: dict[str, Any] = {"status": "not_applicable", "figures": []}
    if style_records:
        try:
            from style_engine import audit_series
            style_analysis = audit_series(ledger, style_records, check)
        except ValueError as exc:
            check("svg_style_analysis", False, str(exc))

    failures = [item for item in checks if not item["passed"]]
    report = {
        "case_id": ledger.get("case_id"),
        "status": "pass" if not failures else "fail",
        "scope": "Mechanical file/identifier/count checks plus explicitly labelled agent-reported visual assertions.",
        "automated_visual_semantics": False,
        "manual_assertions_not_independently_verified": [
            "observed_asset_counts", "node_count.observed", "text_checks", "visual_inspection", "layout_preserved"
        ],
        "svg_style_analysis": style_analysis,
        "checks": checks,
        "failure_count": len(failures),
        "produced_files": produced,
    }
    save_json(args.report, report)
    print(json.dumps({"status": report["status"], "checks": len(checks), "failures": len(failures)}, ensure_ascii=False))
    return 0 if not failures else 2


def command_finalize(args: argparse.Namespace) -> int:
    case = load_json(args.case)
    result_path = args.output_dir / "result.json"
    result = load_json(result_path) if result_path.exists() else new_result(case)
    fields = load_json(args.fields) if args.fields else {}
    if not isinstance(fields, dict):
        raise ValueError("--fields must contain a JSON object")
    report = load_json(args.report) if args.report else None
    allowed = {name for name, _ in contract_items(case)}
    for name, value in fields.items():
        result[name] = value
    result["case_id"] = case.get("case_id", case.get("id"))
    result["sources"] = args.source or result.get("sources", [])
    result["limitations"] = args.limitation or ([] if args.status == "complete" else result.get("limitations", []))
    result["artifacts"] = {"files": report.get("produced_files", []) if report else []}
    result["verification"] = {"report": str(args.report), "status": report.get("status") if report else "not_run"}
    missing = [name for name in allowed if name not in result]
    empty = [name for name in allowed if not nonempty(result.get(name))]
    requested_complete = args.status == "complete"
    blockers = []
    if missing:
        blockers.append(f"missing output_contract fields: {missing}")
    if requested_complete and empty:
        blockers.append(f"empty output_contract fields: {empty}")
    if requested_complete and (not report or report.get("status") != "pass"):
        blockers.append("complete status requires a passing audit report")
    actual_status = "partial" if blockers else args.status
    result["status"] = actual_status
    if blockers:
        result["limitations"] = list(dict.fromkeys(result.get("limitations", []) + blockers))
    save_json(result_path, result)
    print(json.dumps({"status": actual_status, "contract_fields": sorted(allowed),
                      "empty_fields": sorted(empty), "result": str(result_path)}, ensure_ascii=False))
    return 0 if actual_status != "failed" else 3


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)
    init = sub.add_parser("init", help="write partial result.json with all contract fields")
    init.add_argument("--case", type=Path, required=True)
    init.add_argument("--output-dir", type=Path, required=True)
    init.add_argument("--force", action="store_true")
    init.set_defaults(func=command_init)
    audit = sub.add_parser("audit", help="audit series against the asset/content ledger")
    audit.add_argument("--ledger", type=Path, required=True)
    audit.add_argument("--case", type=Path)
    audit.add_argument("--input-root", type=Path, required=True)
    audit.add_argument("--output-dir", type=Path, required=True)
    audit.add_argument("--report", type=Path, required=True)
    audit.set_defaults(func=command_audit)
    final = sub.add_parser("finalize", help="merge actual values and audit into result.json")
    final.add_argument("--case", type=Path, required=True)
    final.add_argument("--output-dir", type=Path, required=True)
    final.add_argument("--fields", type=Path, help="JSON object keyed by output_contract field names")
    final.add_argument("--report", type=Path)
    final.add_argument("--status", choices=("complete", "partial", "failed"), default="partial")
    final.add_argument("--source", action="append", default=[])
    final.add_argument("--limitation", action="append", default=[])
    final.set_defaults(func=command_finalize)
    return parser


def main() -> int:
    try:
        args = build_parser().parse_args()
        return args.func(args)
    except ValueError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
