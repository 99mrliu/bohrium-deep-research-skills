#!/usr/bin/env python3
"""Read organizer inputs, audit candidates, and emit an early partial result."""
from __future__ import annotations

import sys
sys.dont_write_bytecode = True

import argparse
import decimal
import hashlib
import json
from pathlib import Path
from typing import Any

from common import (audit_candidates, build_result, case_identifier, extract_resource_contract,
                    material_sources, parameter_domains, read_json, rel_artifact, resource_limits,
                    write_blocked_result, write_json)


def file_source(path: Path, kind: str) -> dict[str, Any]:
    data = path.read_bytes()
    return {"path": str(path), "kind": kind, "status": "read", "bytes": len(data), "sha256": hashlib.sha256(data).hexdigest()}


def spec_template(case: dict[str, Any], sources: list[dict[str, Any]]) -> dict[str, Any]:
    planning = case.get("planning", {}) if isinstance(case.get("planning"), dict) else {}
    limits = resource_limits(case)
    deadline = limits["deadline_days"]
    budget = limits["budget_cap"]
    resources = extract_resource_contract(case)
    inventory = [{
        "resource_id": resource["id"],
        "available_quantity": resource.get("stock_quantity"),
        "unit": resource.get("unit"),
        "reorder_point": resource.get("reorder_point") or "0",
        "lead_time_minutes": resource.get("lead_time_minutes") or "0",
        "confirmation_status": resource.get("confirmation_status") or "unknown",
        "evidence_refs": [],
        "note": "Template only; confirm physical stock, unit, lot and replenishment path before execution.",
    } for resource in resources if resource.get("stock_quantity") is not None]
    return {
        "spec_version": "operations-risk-storyboard/1.0",
        "case_id": case_identifier(case),
        "plan_label": "AGENT-AUTHORED RELATIVE-TIME RUNBOOK",
        "candidate_selection": None,
        "selected_parameters": {name: None for name in parameter_domains(case)},
        "planning": {
            "time_origin": "relative_minute_0_not_a_date_or_reservation",
            "deadline_days": deadline,
            "budget_cap": budget,
            "currency": limits["currency"],
            "availability_windows": planning.get("availability_windows", []),
            "availability_note": "Relative-minute intervals only. Empty list means unspecified/unbounded for planning, not confirmed 24/7 availability.",
        },
        "hypotheses": [],
        "variables": [],
        "controls": [],
        "resources": resources,
        "tasks": [],
        "parameter_decisions": [],
        "evidence": [],
        "inventory": inventory,
        "acceptance_criteria": [],
        "risks": [],
        "disruptions": [],
        "sources": sources,
        "uncertainty": ["Agent must replace this template with source-grounded scientific content; blank arrays are incomplete."],
        "change_log": [],
        "confirmation_items": [],
        "authoring_notes": [
            "Do not convert est_days into task duration_minutes. Supply each DAG task's own Decimal/integer duration_minutes.",
            "Only resources copied from resource_contract have origin=resource_contract. Add proposed/unknown resources with explicit provenance and confirmation items; never invent models, prices, or availability.",
            "Each task needs id, dependencies, duration_minutes, incremental_cost, parameters, records, equipment_id/operator_id (or null), handoff_minutes and handoff metadata.",
            "Each task also needs preconditions, an ordered procedure, postconditions, safety_controls, duration_basis, owner_role and evidence_refs so the plan is executable rather than a generic outline.",
            "For every selected parameter, author parameter_decisions with unit, rationale, basis_type, evidence_refs, alternatives_considered, tradeoff, failure_mode and confirmation_status.",
            "Build an evidence ledger with exact source_path/sha256/locator/quote and bidirectional claim_refs/evidence_refs. JSON pointers cite case.json; 1-based line ranges cite task/material text.",
            "Declare consumable inventory and per-task consumptions with exact units; never infer stock, price, compatibility or safety from a resource name.",
            "A disruption is prospective what-if input, not measured performance.",
        ],
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--case", default="/input/case.json", help="Organizer case.json (override for local use)")
    parser.add_argument("--task", default="/input/task.md", help="Original task.md")
    parser.add_argument("--materials", action="append", default=None,
                        help="Material file/directory; repeat for multiple roots. Default: /input/materials or /input")
    parser.add_argument("--work", default="/app/work")
    parser.add_argument("--output", default="/app/output")
    parser.add_argument("--spec-out", default=None, help="Runbook template path; default WORK/schedule_spec.json")
    args = parser.parse_args(argv)
    case_path, task_path = Path(args.case), Path(args.task)
    work, output = Path(args.work), Path(args.output)
    work.mkdir(parents=True, exist_ok=True)
    output.mkdir(parents=True, exist_ok=True)
    try:
        return execute(args, case_path, task_path, work, output)
    except (OSError, ValueError, TypeError, decimal.InvalidOperation) as exc:
        try:
            failed_case = read_json(case_path)
            if not isinstance(failed_case, dict):
                failed_case = {"case_id": "unknown_case"}
        except Exception:
            failed_case = {"case_id": "unknown_case"}
        result = write_blocked_result(output, failed_case, "bootstrap", exc)
        print(json.dumps({"status": "blocked", "case_id": result["case_id"], "error": str(exc)}, ensure_ascii=False))
        return 2


def execute(args: argparse.Namespace, case_path: Path, task_path: Path, work: Path, output: Path) -> int:
    case = read_json(case_path)
    if not isinstance(case, dict):
        raise ValueError("case.json must contain an object")
    task_text = task_path.read_text(encoding="utf-8")
    (work / "task_readback.md").write_text(task_text, encoding="utf-8")
    materials, material_limits = material_sources(args.materials, work)
    sources = [file_source(case_path, "case_json"), file_source(task_path, "task_markdown"), *materials]
    assessment = audit_candidates(case)
    write_json(output / "candidate_assessment.json", assessment)
    spec = spec_template(case, sources)
    spec_path = Path(args.spec_out) if args.spec_out else work / "schedule_spec.json"
    write_json(spec_path, spec)
    uncertainty: list[Any] = [
        {"item": "Scientific runbook and DAG not yet authored", "status": "open",
         "action": "Edit the generated schedule_spec.json, then run compile_runbook.py."},
        *[{"item": item, "status": "open"} for item in material_limits],
        *assessment.get("limitations", []),
    ]
    changes = [{"event": "bootstrap",
                 "detail": "Read case/task/material bytes; audited candidate plans without repairing them; emitted an incomplete authoring template."}]
    confirmations = [{"item": "Equipment/operator availability and booking slots require human/resource-owner confirmation before any real reservation.",
                      "reason": "All scheduler times are relative planning minutes.", "status": "open"}]
    result = build_result(
        case, status="partial",
        artifacts={"candidate_assessment": rel_artifact("candidate_assessment.json"),
                   "schedule_spec_template": {"path": str(spec_path), "status": "template_only"}},
        candidate_assessment=assessment, sources=sources, uncertainty=uncertainty,
        change_log=changes, confirmation_items=confirmations, spec=None)
    result["bootstrap"] = {
        "candidate_plans_audited": assessment["audited_plan_count"],
        "material_files_seen": len(materials),
        "material_limitations": material_limits,
        "schedule_spec_template": str(spec_path),
        "next_command": f"python3 /skills/weekly-skill/scripts/compile_runbook.py --case {case_path} --task {task_path} --spec {spec_path} --work {work} --output {output}",
    }
    write_json(output / "result.json", result)
    (output / "BOOTSTRAP_PARTIAL.md").write_text(
        "# Early partial result\n\nBootstrap has read the supplied inputs and audited candidates. "
        "The scientific plan and schedule are **not complete**. Edit the generated runbook spec and compile it. "
        "No candidate values, resource facts, reservations, or PDF contents have been invented.\n", encoding="utf-8")
    print(json.dumps({"status": "partial", "case_id": case_identifier(case), "spec": str(spec_path),
                      "candidates": assessment["audited_plan_count"], "materials": len(materials)}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
