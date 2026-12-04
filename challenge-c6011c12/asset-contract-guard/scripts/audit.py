#!/usr/bin/env python3
"""Audit editable SVG, exact asset evidence, ledger, result fields, and visual review separately."""
from __future__ import annotations

import argparse
import math
import sys
from collections import Counter
from pathlib import Path
from typing import Any, Dict, List

from skill_lib import (
    ContractError, embedded_asset_bytes, is_path_field, iter_path_values, load_json,
    local_name, nonempty, parse_svg, resolve_path, sha256_bytes, svg_texts, write_json,
)


class Audit:
    def __init__(self) -> None:
        self.checks: List[Dict[str, Any]] = []

    def check(self, name: str, ok: bool, detail: Any, figure_id: str = "") -> None:
        self.checks.append({"name": name, "status": "pass" if ok else "fail", "figure_id": figure_id, "detail": detail})

    @property
    def errors(self) -> List[Dict[str, Any]]:
        return [item for item in self.checks if item["status"] == "fail"]


def _nodes_and_edges(root, expected):
    nodes = [node for node in root.iter() if node.get("data-node-id")]
    edges = [node for node in root.iter() if node.get("data-edge-id")]
    return nodes, edges


def _orientation_geometry(nodes, topology) -> (bool, str):
    orientation = topology["orientation"]
    positions = {}
    for node in nodes:
        try:
            cx, cy = float(node.get("data-cx", "nan")), float(node.get("data-cy", "nan"))
        except ValueError:
            return False, "Non-numeric data-cx/data-cy"
        if not math.isfinite(cx) or not math.isfinite(cy):
            return False, f"Missing finite coordinates on {node.get('data-node-id')}"
        positions[node.get("data-node-id")] = (cx, cy)
    ordered = [positions.get(node["node_id"]) for node in topology["nodes"]]
    if any(value is None for value in ordered):
        return False, "Cannot compare geometry without all protected nodes"
    if orientation == "left_to_right":
        ok = all(a[0] < b[0] for a, b in zip(ordered, ordered[1:]))
    elif orientation == "right_to_left":
        ok = all(a[0] > b[0] for a, b in zip(ordered, ordered[1:]))
    elif orientation == "top_to_bottom":
        ok = all(a[1] < b[1] for a, b in zip(ordered, ordered[1:]))
    elif orientation == "bottom_to_top":
        ok = all(a[1] > b[1] for a, b in zip(ordered, ordered[1:]))
    else:
        return True, "Orientation attribute checked; this orientation still requires visual inspection"
    return ok, "Protected node centers must be strictly ordered along the declared axis"


def audit_figure(audit: Audit, figure: dict, assets: dict, ledger_figure: dict, output_dir: Path) -> None:
    figure_id = figure["figure_id"]
    svg_path = output_dir / figure["output_svg"]
    png_path = output_dir / figure["output_png"]
    audit.check("svg_exists", svg_path.is_file(), str(svg_path), figure_id)
    audit.check("png_exists_nonempty", png_path.is_file() and png_path.stat().st_size > 0, str(png_path), figure_id)
    if not svg_path.is_file():
        return
    try:
        root = parse_svg(svg_path)
    except ContractError as exc:
        audit.check("svg_parse", False, str(exc), figure_id)
        return
    audit.check("svg_parse", True, str(svg_path), figure_id)

    actual_text = svg_texts(root)
    source_text = figure["source"]["text"]
    audit.check("protected_text_exact_ordered", actual_text == source_text,
                {"expected": source_text, "actual": actual_text}, figure_id)
    required = figure["required_text"]
    missing = [text for text in required if text not in actual_text]
    audit.check("required_text_present", not missing, {"missing": missing}, figure_id)

    topology = figure["protected_topology"]
    audit.check("orientation_attribute", root.get("data-orientation") == topology["orientation"],
                {"expected": topology["orientation"], "actual": root.get("data-orientation")}, figure_id)
    nodes, edges = _nodes_and_edges(root, topology)
    node_ids = [node.get("data-node-id") for node in nodes]
    expected_node_ids = [node["node_id"] for node in topology["nodes"]]
    audit.check("node_ids_and_count", Counter(node_ids) == Counter(expected_node_ids),
                {"expected_count": len(expected_node_ids), "actual_count": len(node_ids),
                 "expected_ids": expected_node_ids, "actual_ids": node_ids}, figure_id)
    actual_edges = [{"edge_id": edge.get("data-edge-id"), "source": edge.get("data-edge-source"), "target": edge.get("data-edge-target")} for edge in edges]
    audit.check("edge_ids_endpoints_and_count", Counter((e["edge_id"], e["source"], e["target"]) for e in actual_edges) ==
                Counter((e["edge_id"], e["source"], e["target"]) for e in topology["edges"]),
                {"expected_count": len(topology["edges"]), "actual_count": len(actual_edges),
                 "expected": topology["edges"], "actual": actual_edges}, figure_id)
    if len(nodes) == len(expected_node_ids):
        ok, detail = _orientation_geometry(nodes, topology)
        audit.check("orientation_node_geometry", ok, detail, figure_id)

    actual_instances = []
    asset_errors = []
    for image in root.iter():
        if local_name(image.tag) != "image" or not image.get("data-asset-id"):
            continue
        asset_id = image.get("data-asset-id")
        data, error = embedded_asset_bytes(image, svg_path)
        digest = sha256_bytes(data) if data is not None else None
        actual_instances.append({"asset_id": asset_id, "sha256": digest, "instance": image.get("data-asset-instance")})
        if error:
            asset_errors.append({"asset_id": asset_id, "error": error})
            continue
        if asset_id not in assets:
            asset_errors.append({"asset_id": asset_id, "error": "Undeclared supplied asset identity"})
            continue
        expected_hash = assets[asset_id]["fingerprint"]["sha256"]
        if digest != expected_hash:
            asset_errors.append({"asset_id": asset_id, "error": "Embedded bytes differ from supplied asset", "expected": expected_hash, "actual": digest})
        if image.get("data-asset-sha256") != digest:
            asset_errors.append({"asset_id": asset_id, "error": "data-asset-sha256 does not match embedded bytes"})
    expected_counter = Counter({use["asset_id"]: use["count"] for use in figure["asset_use"]})
    actual_counter = Counter(item["asset_id"] for item in actual_instances)
    audit.check("required_asset_exact_counts", actual_counter == expected_counter,
                {"expected": dict(expected_counter), "actual": dict(actual_counter)}, figure_id)
    audit.check("reused_asset_byte_hashes", not asset_errors, asset_errors or "All asset instances decode and match source SHA-256", figure_id)

    ledger_assets = ledger_figure.get("assets", []) if isinstance(ledger_figure, dict) else []
    ledger_counter = Counter((item.get("asset_id"), item.get("sha256")) for item in ledger_assets if isinstance(item, dict))
    actual_hash_counter = Counter((item["asset_id"], item["sha256"]) for item in actual_instances)
    audit.check("placement_ledger_matches_svg", ledger_counter == actual_hash_counter,
                {"ledger": sorted((str(a), str(h)) for a, h in ledger_counter.elements()),
                 "svg": sorted((str(a), str(h)) for a, h in actual_hash_counter.elements())}, figure_id)
    audit.check("change_ledger_present", isinstance(ledger_figure, dict) and isinstance(ledger_figure.get("changes"), list),
                "Every figure needs a changes array, including an empty array", figure_id)


def audit_result(audit: Audit, contract: dict, result: Any, output_dir: Path, report_path: Path) -> None:
    if not isinstance(result, dict):
        audit.check("result_object", False, "result.json must contain an object")
        return
    audit.check("result_case_id_verbatim", result.get("case_id") == contract["case_id"],
                {"expected": contract["case_id"], "actual": result.get("case_id")})
    for descriptor in contract["output_contract"]:
        name = descriptor["name"]
        present = name in result
        audit.check("output_contract_field_present", present, name)
        if not present:
            continue
        value = result[name]
        audit.check("output_contract_field_nonempty", nonempty(value), {"field": name, "required": descriptor.get("required")})
        if nonempty(value) and is_path_field(descriptor):
            missing = []
            for raw in iter_path_values(value):
                path = resolve_path(output_dir, raw)
                if path != report_path.resolve() and not path.exists():
                    missing.append(str(path))
            audit.check("output_contract_paths_exist", not missing, {"field": name, "missing": missing})


def visual_summary(contract: dict, review: Any, output_dir: Path) -> Dict[str, Any]:
    expected = {figure["figure_id"]: figure for figure in contract["figures"]}
    if review is None:
        return {"status": "required_not_performed", "figures": {}, "detail": "Machine checks do not establish visual identity or appearance"}
    records = review.get("figures", []) if isinstance(review, dict) else []
    by_id = {item.get("figure_id"): item for item in records if isinstance(item, dict)}
    summary = {}
    for figure_id, figure in expected.items():
        item = by_id.get(figure_id, {})
        preview = item.get("preview", figure["output_png"])
        preview_path = resolve_path(output_dir, preview) if isinstance(preview, str) else output_dir / figure["output_png"]
        passed = (item.get("status") == "passed" and preview_path.is_file() and
                  bool(item.get("notes")) and isinstance(review.get("inspector"), str) and bool(review.get("inspector")))
        summary[figure_id] = {"status": "passed" if passed else "failed_or_incomplete", "preview": str(preview_path), "notes": item.get("notes")}
    status = "passed" if all(item["status"] == "passed" for item in summary.values()) else "failed_or_incomplete"
    return {"status": status, "figures": summary, "inspector": review.get("inspector") if isinstance(review, dict) else None}


def run_audit(contract: dict, ledger: dict, result: Any, review: Any, output_dir: Path, report_path: Path) -> dict:
    audit = Audit()
    audit.check("contract_case_matches_ledger", ledger.get("case_id") == contract["case_id"], contract["case_id"])
    assets = {asset["asset_id"]: asset for asset in contract["assets"]}
    ledger_figures = {item.get("figure_id"): item for item in ledger.get("figures", []) if isinstance(item, dict)}
    for figure in contract["figures"]:
        audit_figure(audit, figure, assets, ledger_figures.get(figure["figure_id"], {}), output_dir)
    if contract.get("execution_mode") == "model":
        model = ledger.get("model", {})
        audit.check("model_completion_recorded", model.get("status") == "completed",
                    "Self-reported model evidence only; it is not visual validation")
        for figure in contract["figures"]:
            proposal = ledger_figures.get(figure["figure_id"], {}).get("proposal")
            audit.check("model_proposal_file_exists", isinstance(proposal, str) and bool(proposal) and resolve_path(output_dir, proposal).is_file(),
                        proposal, figure["figure_id"])
    else:
        audit.check("deterministic_fixture_disclosure", ledger.get("deterministic_model_free_fixture") is True and model_status(ledger) == "not_run",
                    "Non-model mode is valid only for the explicitly disclosed local fixture")
    audit_result(audit, contract, result, output_dir, report_path)
    machine_status = "passed" if not audit.errors else "failed"
    visual = visual_summary(contract, review, output_dir)
    overall = "failed" if machine_status == "failed" or visual["status"] == "failed_or_incomplete" else ("partial" if visual["status"] != "passed" else "passed")
    return {
        "schema_version": "asset-contract-audit/v1",
        "case_id": contract["case_id"],
        "overall_status": overall,
        "machine_status": machine_status,
        "visual_inspection": visual,
        "check_count": len(audit.checks),
        "failure_count": len(audit.errors),
        "checks": audit.checks,
        "truth_boundary": "Machine checks establish file/text/topology/byte evidence only. Visual inspection is reported separately; metadata is never treated as visual proof.",
    }


def model_status(ledger: dict) -> Any:
    model = ledger.get("model")
    return model.get("status") if isinstance(model, dict) else None


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--contract", type=Path, required=True)
    parser.add_argument("--ledger", type=Path, required=True)
    parser.add_argument("--result", type=Path, required=True)
    parser.add_argument("--output-dir", type=Path, required=True)
    parser.add_argument("--report", type=Path, required=True)
    parser.add_argument("--visual-review", type=Path)
    parser.add_argument("--allow-visual-pending", action="store_true", help="Return 0 for machine pass with visual review pending; report remains partial")
    args = parser.parse_args()
    try:
        contract = load_json(args.contract)
        ledger = load_json(args.ledger)
        result = load_json(args.result)
        review = load_json(args.visual_review) if args.visual_review else None
        report = run_audit(contract, ledger, result, review, args.output_dir.resolve(), args.report.resolve())
        write_json(args.report, report)
    except (ContractError, OSError) as exc:
        print(f"AUDIT COULD NOT RUN: {exc}", file=sys.stderr)
        return 2
    print(f"Audit: overall={report['overall_status']} machine={report['machine_status']} visual={report['visual_inspection']['status']} failures={report['failure_count']}")
    if report["machine_status"] == "failed":
        for error in report["checks"]:
            if error["status"] == "fail":
                print(f"FAIL {error.get('figure_id', '')} {error['name']}: {error['detail']}", file=sys.stderr)
    if report["overall_status"] == "passed" or (args.allow_visual_pending and report["overall_status"] == "partial"):
        return 0
    return 2 if report["overall_status"] == "partial" else 1


if __name__ == "__main__":
    raise SystemExit(main())
