#!/usr/bin/env python3
"""Deterministic, evidence-aware optimization suggestions with explicit what-if probes."""
from __future__ import annotations

import copy
from decimal import Decimal
from typing import Any

from common import ZERO, dec, dstr, exact_product, exact_sum, money
from scheduler import run_schedule


def _task_rows(schedule: dict[str, Any]) -> dict[str, dict[str, Any]]:
    return {str(row["task_id"]): row for row in schedule.get("tasks", [])}


def _bottlenecks(spec: dict[str, Any], baseline: dict[str, Any]) -> list[dict[str, Any]]:
    makespan = dec(baseline.get("makespan_minutes", "0"))
    rows = list(baseline.get("tasks", []))
    resources = {str(row.get("id")): row for row in spec.get("resources", []) if isinstance(row, dict)}
    result: list[dict[str, Any]] = []
    for rid in sorted({rid for row in rows for rid in row.get("resource_ids", [])}):
        occupied = [row for row in rows if rid in row.get("resource_ids", [])]
        busy = exact_sum([dec(row["duration_minutes"]) for row in occupied])
        utilization = busy / makespan if makespan > 0 else ZERO
        result.append({
            "resource_id": rid,
            "resource_name": resources.get(rid, {}).get("name", rid),
            "busy_minutes": dstr(busy),
            "makespan_minutes": dstr(makespan),
            "utilization_ratio": dstr(utilization),
            "task_ids": sorted(str(row["task_id"]) for row in occupied),
            "interpretation": "High occupancy identifies where duration reduction, qualification of a substitute, or calendar expansion may help; it is not proof of a critical resource.",
        })
    result.sort(key=lambda item: (-dec(item["utilization_ratio"]), -dec(item["busy_minutes"]), item["resource_id"]))
    return result


def _probe(spec: dict[str, Any], baseline: dict[str, Any], limits: dict[str, Any], probe_id: str,
           action: str, mutate, risk: str, evidence_refs: list[str] | None = None) -> dict[str, Any] | None:
    candidate = copy.deepcopy(spec)
    mutate(candidate)
    scenario = run_schedule(candidate, scenario_id=probe_id, contract_limits=limits)
    before = dec(baseline.get("makespan_minutes", "0"))
    after = dec(scenario.get("makespan_minutes", "0"))
    saved = exact_sum([before, exact_product(Decimal("-1"), after)])
    if saved <= 0:
        return None
    cost_before = dec(baseline.get("total_incremental_cost_exact", baseline.get("total_incremental_cost", "0")))
    cost_after = dec(scenario.get("total_incremental_cost_exact", scenario.get("total_incremental_cost", "0")))
    cost_delta = exact_sum([cost_after, exact_product(Decimal("-1"), cost_before)])
    return {
        "probe_id": probe_id,
        "hypothetical": True,
        "action": action,
        "baseline_makespan_minutes": dstr(before),
        "probe_makespan_minutes": dstr(after),
        "makespan_saved_minutes": dstr(saved),
        "baseline_cost": money(cost_before),
        "probe_cost": money(cost_after),
        "cost_delta_exact": dstr(cost_delta),
        "probe_status": scenario.get("status"),
        "remaining_errors": scenario.get("errors", []),
        "risk": risk,
        "evidence_refs": evidence_refs or [],
        "verification": "Re-author the affected task/resource/parameter with source-backed justification, rerun bootstrap and compile, and obtain the named owner’s confirmation before execution.",
    }


def analyze_optimizations(spec: dict[str, Any], baseline: dict[str, Any], scenarios: list[dict[str, Any]],
                          limits: dict[str, Any]) -> dict[str, Any]:
    bottlenecks = _bottlenecks(spec, baseline)
    probes: list[dict[str, Any]] = []
    tasks = spec.get("tasks", []) if isinstance(spec.get("tasks"), list) else []
    by_id = {str(task.get("id")): task for task in tasks if isinstance(task, dict)}
    critical_ids = baseline.get("dependency_critical_path", {}).get("task_ids", [])
    chain_ids = baseline.get("schedule_chain", {}).get("task_ids", [])
    priority_ids = list(dict.fromkeys([*map(str, critical_ids), *map(str, chain_ids)]))
    if not priority_ids and bottlenecks:
        priority_ids = list(bottlenecks[0]["task_ids"])
    for tid in priority_ids:
        task = by_id.get(tid)
        if not task:
            continue
        duration = dec(task.get("duration_minutes"), f"task {tid}.duration_minutes")
        if duration <= 0:
            continue
        reduced = exact_product(duration, Decimal("0.9"))
        if reduced <= 0:
            continue
        refs = task.get("evidence_refs", []) if isinstance(task.get("evidence_refs"), list) else []
        probe = _probe(
            spec, baseline, limits, f"duration_minus_10pct__{tid}",
            f"Propose a source-verified 10% duration reduction for {tid}; do not apply it without a validated procedure change.",
            lambda candidate, task_id=tid, value=reduced: next(
                row for row in candidate["tasks"] if str(row.get("id")) == task_id
            ).__setitem__("duration_minutes", dstr(value)),
            "A shorter duration can compromise completeness, safety controls or measurement quality; the probe changes time only and does not prove scientific validity.",
            refs,
        )
        if probe:
            probes.append(probe)
    resources = {str(row.get("id")): row for row in spec.get("resources", []) if isinstance(row, dict)}
    for task in tasks:
        if not isinstance(task, dict):
            continue
        equipment_id = task.get("equipment_id")
        resource = resources.get(str(equipment_id), {})
        substitutes = resource.get("substitute_ids", [])
        if not isinstance(substitutes, list):
            continue
        for substitute in substitutes:
            substitute_id = str(substitute)
            if substitute_id not in resources or resources[substitute_id].get("kind") != "equipment":
                continue
            tid = str(task.get("id"))
            refs = task.get("evidence_refs", []) if isinstance(task.get("evidence_refs"), list) else []
            probe = _probe(
                spec, baseline, limits, f"substitute__{tid}__{equipment_id}__{substitute_id}",
                f"Probe reassigning {tid} from {equipment_id} to qualified substitute {substitute_id}.",
                lambda candidate, task_id=tid, value=substitute_id: next(
                    row for row in candidate["tasks"] if str(row.get("id")) == task_id
                ).__setitem__("equipment_id", value),
                "Substitute equipment may change calibration, range, throughput or validation status; qualification and method transfer are mandatory.",
                refs,
            )
            if probe:
                probes.append(probe)
    probes.sort(key=lambda item: (-dec(item["makespan_saved_minutes"]), dec(item["cost_delta_exact"]), item["probe_id"]))
    probes = probes[:8]
    makespan = dec(baseline.get("makespan_minutes", "0"))
    deadline_raw = baseline.get("deadline_minutes")
    deadline = dec(deadline_raw) if deadline_raw is not None else None
    cost = dec(baseline.get("total_incremental_cost_exact", baseline.get("total_incremental_cost", "0")))
    budget_raw = baseline.get("budget_cap_exact", baseline.get("budget_cap"))
    budget = dec(budget_raw) if budget_raw is not None else None
    headroom = {
        "deadline_slack_minutes": dstr(exact_sum([deadline, exact_product(Decimal("-1"), makespan)])) if deadline is not None else None,
        "budget_headroom_exact": dstr(exact_sum([budget, exact_product(Decimal("-1"), cost)])) if budget is not None else None,
        "deadline_source": "strictest authored/contract deadline applied by scheduler",
        "budget_source": "strictest authored/contract budget applied by scheduler",
    }
    recommendations: list[dict[str, Any]] = []
    for index, probe in enumerate(probes[:5], start=1):
        recommendations.append({
            "priority": index,
            "action": probe["action"],
            "expected_benefit": f"Deterministic probe saves {probe['makespan_saved_minutes']} relative planning minutes.",
            "evidence_refs": probe["evidence_refs"],
            "risk": probe["risk"],
            "verification": probe["verification"],
            "probe_id": probe["probe_id"],
        })
    if headroom["deadline_slack_minutes"] is not None and dec(headroom["deadline_slack_minutes"]) < 0:
        recommendations.insert(0, {
            "priority": 0,
            "action": "Resolve the deadline breach before execution: reduce validated task duration, qualify added capacity, or renegotiate the deadline.",
            "expected_benefit": "Removes a hard planning conflict; no scientific shortcut is authorized.",
            "evidence_refs": [],
            "risk": "Do not hide the breach by changing deadline_days or est_days.",
            "verification": "Rerun compile and require no DEADLINE_EXCEEDED error.",
            "probe_id": None,
        })
    inventory = baseline.get("inventory_audit", {})
    for row in inventory.get("items", []):
        if row.get("status") in ("shortage", "unknown", "reorder"):
            recommendations.append({
                "priority": 0,
                "action": row.get("recommendation", "Confirm inventory before execution."),
                "expected_benefit": "Prevents a consumable shortage from invalidating the run.",
                "evidence_refs": row.get("evidence_refs", []),
                "risk": "Do not substitute reagents or consumables without compatibility and safety review.",
                "verification": "Record confirmed stock, unit, lot and replenishment path, then rerun compile.",
                "probe_id": None,
            })
    recommendations.sort(key=lambda row: row["priority"])
    risk_actions = [{
        "risk_id": risk.get("id"),
        "owner": risk.get("owner"),
        "trigger": risk.get("observable_trigger"),
        "stop_rule": risk.get("stop_rule"),
        "contingency": risk.get("contingency"),
        "escalation": risk.get("escalation"),
        "evidence_refs": risk.get("evidence_refs", []),
    } for risk in spec.get("risks", []) if isinstance(risk, dict)]
    parameter_tradeoffs = [{
        "parameter": row.get("parameter"),
        "selected_value": row.get("selected_value"),
        "basis_type": row.get("basis_type"),
        "alternatives_considered": row.get("alternatives_considered"),
        "tradeoff": row.get("tradeoff"),
        "failure_mode": row.get("failure_mode"),
        "confirmation_status": row.get("confirmation_status"),
        "evidence_refs": row.get("evidence_refs", []),
    } for row in spec.get("parameter_decisions", []) if isinstance(row, dict)]
    return {
        "status": "complete",
        "scope": "Deterministic planning suggestions only. Probes are hypothetical, are not applied to the baseline, and do not establish scientific validity, safety, or global optimality.",
        "constraint_headroom": headroom,
        "bottlenecks": bottlenecks,
        "probes": probes,
        "recommendations": recommendations,
        "parameter_tradeoffs": parameter_tradeoffs,
        "risk_actions": risk_actions,
        "scenario_summaries": [{
            "scenario_id": scenario.get("scenario_id"),
            "status": scenario.get("status"),
            "makespan_minutes": scenario.get("makespan_minutes"),
            "total_incremental_cost": scenario.get("total_incremental_cost"),
            "unscheduled_task_count": len(scenario.get("unscheduled_tasks", [])),
        } for scenario in scenarios],
        "selection_note": "Candidate selection remains an explicit author decision; failed candidate audits are evidence against selection, not something the optimizer repairs.",
    }
