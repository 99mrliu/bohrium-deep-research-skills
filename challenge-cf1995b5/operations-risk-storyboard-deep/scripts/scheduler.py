#!/usr/bin/env python3
"""Deterministic, serial-SGS resource-constrained relative-time scheduler."""
from __future__ import annotations

from collections import defaultdict
from decimal import Decimal
from typing import Any

from common import ZERO, dec, dstr, exact_product, exact_sum, money

INF = Decimal("1000000000")
MINUTES_PER_DAY = Decimal("1440")


def interval(value: Any, field: str) -> tuple[Decimal, Decimal]:
    if isinstance(value, dict):
        start = value.get("start_minute", value.get("start"))
        end = value.get("end_minute", value.get("end"))
    elif isinstance(value, (list, tuple)) and len(value) == 2:
        start, end = value
    else:
        raise ValueError(f"{field}: expected [start_minute, end_minute] or an object with those keys")
    start_d = dec(start, field + ".start", minimum=ZERO)
    end_d = dec(end, field + ".end", minimum=ZERO)
    if end_d <= start_d:
        raise ValueError(f"{field}: end must be greater than start")
    return start_d, end_d


def merge(intervals: list[tuple[Decimal, Decimal]]) -> list[tuple[Decimal, Decimal]]:
    result: list[tuple[Decimal, Decimal]] = []
    for start, end in sorted(intervals):
        if not result or start > result[-1][1]:
            result.append((start, end))
        elif end > result[-1][1]:
            result[-1] = (result[-1][0], max(end, result[-1][1]))
    return result


def intersect(a: list[tuple[Decimal, Decimal]], b: list[tuple[Decimal, Decimal]]) -> list[tuple[Decimal, Decimal]]:
    result: list[tuple[Decimal, Decimal]] = []
    for left in a:
        for right in b:
            start, end = max(left[0], right[0]), min(left[1], right[1])
            if start < end:
                result.append((start, end))
    return merge(result)


def subtract(intervals: list[tuple[Decimal, Decimal]], blocks: list[tuple[Decimal, Decimal]]) -> list[tuple[Decimal, Decimal]]:
    result = intervals
    for block_start, block_end in merge(blocks):
        next_result: list[tuple[Decimal, Decimal]] = []
        for start, end in result:
            if block_end <= start or block_start >= end:
                next_result.append((start, end))
                continue
            if start < block_start:
                next_result.append((start, min(end, block_start)))
            if end > block_end:
                next_result.append((max(start, block_end), end))
        result = next_result
    return merge(result)


def resource_map(spec: dict[str, Any]) -> tuple[dict[str, dict[str, Any]], list[dict[str, Any]]]:
    resources: dict[str, dict[str, Any]] = {}
    errors: list[dict[str, Any]] = []
    for index, resource in enumerate(spec.get("resources", [])):
        if not isinstance(resource, dict):
            errors.append({"code": "INVALID_RESOURCE", "message": f"resources[{index}] must be an object."})
            continue
        rid = str(resource.get("id", ""))
        if not rid:
            errors.append({"code": "INVALID_RESOURCE", "message": f"resources[{index}] has no id."})
        elif rid in resources:
            errors.append({"code": "DUPLICATE_RESOURCE", "resource_id": rid, "message": f"Resource {rid} is duplicated."})
        else:
            resources[rid] = resource
    return resources, errors


def topology(tasks: list[dict[str, Any]]) -> tuple[list[str], dict[str, dict[str, Any]], list[dict[str, Any]]]:
    by_id: dict[str, dict[str, Any]] = {}
    errors: list[dict[str, Any]] = []
    for index, task in enumerate(tasks):
        if not isinstance(task, dict):
            errors.append({"code": "INVALID_TASK", "message": f"tasks[{index}] must be an object."})
            continue
        tid = str(task.get("id", ""))
        if not tid:
            errors.append({"code": "INVALID_TASK", "message": f"tasks[{index}] has no id."})
        elif tid in by_id:
            errors.append({"code": "DUPLICATE_TASK_ID", "task_id": tid, "message": f"Task id {tid} is duplicated."})
        else:
            by_id[tid] = task
    indegree = {tid: 0 for tid in by_id}
    successors: dict[str, list[str]] = defaultdict(list)
    for tid, task in by_id.items():
        deps = task.get("dependencies", [])
        if not isinstance(deps, list):
            errors.append({"code": "INVALID_DEPENDENCIES", "task_id": tid, "message": "dependencies must be a list."})
            continue
        if len(set(map(str, deps))) != len(deps):
            errors.append({"code": "DUPLICATE_DEPENDENCY", "task_id": tid, "message": "Duplicate dependency ids are not allowed."})
        for dep_raw in deps:
            dep = str(dep_raw)
            if dep not in by_id:
                errors.append({"code": "UNKNOWN_DEPENDENCY", "task_id": tid, "dependency": dep,
                               "message": f"Task {tid} depends on unknown task {dep}; add it or correct the id."})
            else:
                indegree[tid] += 1
                successors[dep].append(tid)
    ready = sorted(tid for tid, degree in indegree.items() if degree == 0)
    order: list[str] = []
    while ready:
        tid = ready.pop(0)
        order.append(tid)
        for child in sorted(successors[tid]):
            indegree[child] -= 1
            if indegree[child] == 0:
                ready.append(child)
                ready.sort()
    cyclic = sorted(tid for tid, degree in indegree.items() if degree > 0)
    if cyclic:
        errors.append({"code": "CYCLE_DETECTED", "task_ids": cyclic,
                       "message": "Dependency cycle detected: " + ", ".join(cyclic) + ". Break the cycle before scheduling."})
    return order, by_id, errors


def _resource_intervals(resource: dict[str, Any], key: str, rid: str) -> list[tuple[Decimal, Decimal]]:
    raw = resource.get(key, [])
    if raw in (None, []):
        return []
    if not isinstance(raw, list):
        raise ValueError(f"resource {rid} {key} must be a list of relative-minute intervals")
    return merge([interval(value, f"resource {rid} {key}[{i}]") for i, value in enumerate(raw)])


def dependency_critical_path(order: list[str], by_id: dict[str, dict[str, Any]],
                             durations: dict[str, Decimal], handoffs: dict[str, Decimal]) -> dict[str, Any]:
    distance: dict[str, Decimal] = {}
    predecessor: dict[str, str | None] = {}
    for tid in order:
        best = ZERO
        best_dep: str | None = None
        for dep in sorted(map(str, by_id[tid].get("dependencies", []))):
            if dep not in distance:
                continue
            candidate = distance[dep] + handoffs[dep]
            if candidate > best or (candidate == best and best_dep is not None and dep < best_dep):
                best, best_dep = candidate, dep
        distance[tid] = best + durations[tid]
        predecessor[tid] = best_dep
    if not distance:
        return {"task_ids": [], "duration_minutes": "0", "method": "dependency_only_longest_path"}
    end = min((tid for tid in distance if distance[tid] == max(distance.values())), default=None)
    path: list[str] = []
    while end is not None:
        path.append(end)
        end = predecessor[end]
    path.reverse()
    return {
        "task_ids": path,
        "duration_minutes": dstr(max(distance.values())),
        "method": "dependency_only_longest_path_including_predecessor_handoff_minutes",
        "limitation": "This is the DAG critical path, not a proof of resource-constrained criticality or optimality.",
    }


def schedule_chain_approximation(scheduled: dict[str, dict[str, Any]], by_id: dict[str, dict[str, Any]]) -> dict[str, Any]:
    if not scheduled:
        return {"task_ids": [], "label": "schedule_chain_approximation"}
    end_id = min(tid for tid, row in scheduled.items() if row["end"] == max(x["end"] for x in scheduled.values()))
    chain = [end_id]
    seen = {end_id}
    current = end_id
    while True:
        task = by_id[current]
        start = scheduled[current]["start"]
        candidates: list[tuple[Decimal, int, str]] = []
        for dep in map(str, task.get("dependencies", [])):
            if dep in scheduled and scheduled[dep]["end"] <= start:
                candidates.append((scheduled[dep]["end"], 1, dep))
        for rid in scheduled[current]["resource_ids"]:
            for other, row in scheduled.items():
                if other != current and other not in seen and rid in row["resource_ids"] and row["end"] <= start:
                    candidates.append((row["end"], 0, other))
        if not candidates:
            break
        # Prefer a dependency at equal finish time, then lexical id for determinism.
        candidates.sort(key=lambda x: (x[0], x[1], x[2]), reverse=True)
        previous = candidates[0][2]
        if previous in seen:
            break
        chain.append(previous)
        seen.add(previous)
        current = previous
    chain.reverse()
    return {
        "task_ids": chain,
        "label": "schedule_chain_approximation_not_true_resource_critical_path",
        "method": "Backtrack from makespan through the latest-ending dependency or shared-resource predecessor; deterministic tie-breaks.",
    }


def validate_schedule_rows(scheduled: dict[str, dict[str, Any]], by_id: dict[str, dict[str, Any]],
                            handoffs: dict[str, Decimal]) -> list[dict[str, Any]]:
    errors: list[dict[str, Any]] = []
    for tid, task in by_id.items():
        if tid not in scheduled:
            continue
        row = scheduled[tid]
        for dep in map(str, task.get("dependencies", [])):
            if dep in scheduled:
                required = scheduled[dep]["end"] + handoffs[dep]
                if row["start"] < required:
                    errors.append({"code": "DEPENDENCY_OVERLAP", "task_id": tid, "dependency": dep,
                                   "message": f"{tid} starts before dependency finish plus handoff ({dstr(required)})."})
    resource_rows: dict[str, list[tuple[str, dict[str, Any]]]] = defaultdict(list)
    for tid, row in scheduled.items():
        for rid in row["resource_ids"]:
            resource_rows[rid].append((tid, row))
    for rid, rows in sorted(resource_rows.items()):
        rows.sort(key=lambda item: (item[1]["start"], item[1]["end"], item[0]))
        maximum_end: Decimal | None = None
        maximum_owner: str | None = None
        for task_id, row in rows:
            if maximum_end is not None and row["start"] < maximum_end:
                errors.append({"code": "RESOURCE_OVERLAP", "resource_id": rid, "task_ids": [maximum_owner, task_id],
                               "message": f"Resource {rid} overlaps between {maximum_owner} and {task_id}."})
            if maximum_end is None or row["end"] > maximum_end:
                maximum_end, maximum_owner = row["end"], task_id
    return errors


def audit_inventory(spec: dict[str, Any], resources: dict[str, dict[str, Any]],
                    scheduled: dict[str, dict[str, Any]]) -> tuple[list[dict[str, Any]], list[dict[str, Any]], dict[str, Any]]:
    """Audit exact consumable demand against explicitly declared stock and units."""
    errors: list[dict[str, Any]] = []
    warnings: list[dict[str, Any]] = []
    raw_inventory = spec.get("inventory", [])
    if raw_inventory is None:
        raw_inventory = []
    if not isinstance(raw_inventory, list):
        errors.append({"code": "INVALID_INVENTORY", "message": "inventory must be an array."})
        raw_inventory = []
    inventory: dict[str, dict[str, Any]] = {}
    for index, row in enumerate(raw_inventory):
        if not isinstance(row, dict) or not row.get("resource_id"):
            errors.append({"code": "INVALID_INVENTORY", "message": f"inventory[{index}] must be an object with resource_id.", "index": index})
            continue
        rid = str(row["resource_id"])
        if rid in inventory:
            errors.append({"code": "DUPLICATE_INVENTORY", "resource_id": rid, "message": f"Duplicate inventory row for {rid}."})
            continue
        if rid not in resources:
            errors.append({"code": "UNKNOWN_INVENTORY_RESOURCE", "resource_id": rid, "message": f"Inventory resource {rid} is not declared in resources."})
            continue
        inventory[rid] = row
        try:
            available = dec(row.get("available_quantity"), f"inventory.{rid}.available_quantity", minimum=ZERO)
            reorder = dec(row.get("reorder_point", "0"), f"inventory.{rid}.reorder_point", minimum=ZERO)
            dec(row.get("lead_time_minutes", "0"), f"inventory.{rid}.lead_time_minutes", minimum=ZERO)
            if reorder > available:
                warnings.append({"code": "REORDER_POINT_ABOVE_STOCK", "resource_id": rid,
                                 "message": f"{rid} reorder_point exceeds available_quantity; confirm the inventory policy."})
        except ValueError as exc:
            errors.append({"code": "INVALID_INVENTORY", "resource_id": rid, "message": str(exc)})
        if not row.get("unit"):
            errors.append({"code": "INVENTORY_UNIT_REQUIRED", "resource_id": rid, "message": f"Inventory {rid} needs an explicit unit."})
        if row.get("confirmation_status") not in ("confirmed", "proposed", "unknown", "synthetic"):
            errors.append({"code": "INVENTORY_CONFIRMATION_REQUIRED", "resource_id": rid,
                           "message": f"Inventory {rid} needs confirmation_status=confirmed/proposed/unknown/synthetic."})
    demand: dict[str, Decimal] = {}
    first_use: dict[str, Decimal] = {}
    consumers: dict[str, list[str]] = {}
    for task in spec.get("tasks", []) if isinstance(spec.get("tasks"), list) else []:
        if not isinstance(task, dict):
            continue
        tid = str(task.get("id", "unknown"))
        consumptions = task.get("consumptions", [])
        if consumptions is None:
            consumptions = []
        if not isinstance(consumptions, list):
            errors.append({"code": "INVALID_CONSUMPTION", "task_id": tid, "message": f"Task {tid} consumptions must be an array."})
            continue
        for index, row in enumerate(consumptions):
            if not isinstance(row, dict) or not row.get("resource_id"):
                errors.append({"code": "INVALID_CONSUMPTION", "task_id": tid, "index": index,
                               "message": "Each consumption needs resource_id, quantity and unit."})
                continue
            rid = str(row["resource_id"])
            if rid not in resources:
                errors.append({"code": "UNKNOWN_CONSUMPTION_RESOURCE", "task_id": tid, "resource_id": rid,
                               "message": f"Task {tid} consumes undeclared resource {rid}."})
                continue
            try:
                quantity = dec(row.get("quantity"), f"task {tid}.consumptions[{index}].quantity", minimum=ZERO)
                if quantity <= 0:
                    raise ValueError("quantity must be > 0")
            except ValueError as exc:
                errors.append({"code": "INVALID_CONSUMPTION", "task_id": tid, "resource_id": rid, "message": str(exc)})
                continue
            if rid in inventory and row.get("unit") != inventory[rid].get("unit"):
                errors.append({"code": "CONSUMPTION_UNIT_MISMATCH", "task_id": tid, "resource_id": rid,
                               "message": f"Consumption unit {row.get('unit')!r} must match inventory unit {inventory[rid].get('unit')!r}."})
            demand[rid] = exact_sum([demand.get(rid, ZERO), quantity])
            consumers.setdefault(rid, []).append(tid)
            if tid in scheduled:
                start = scheduled[tid]["start"]
                first_use[rid] = min(first_use.get(rid, start), start)
    for rid in sorted(demand):
        if rid not in inventory:
            errors.append({"code": "INVENTORY_REQUIRED", "resource_id": rid,
                           "message": f"Resource {rid} is consumed but has no inventory row; stock cannot be assumed."})
            continue
        row = inventory[rid]
        try:
            available = dec(row.get("available_quantity"), f"inventory.{rid}.available_quantity", minimum=ZERO)
            required = demand[rid]
            remaining = exact_sum([available, exact_product(Decimal("-1"), required)])
            reorder = dec(row.get("reorder_point", "0"), f"inventory.{rid}.reorder_point", minimum=ZERO)
            if remaining < 0:
                errors.append({"code": "RESOURCE_SHORTAGE", "resource_id": rid,
                               "message": f"Exact demand {dstr(required)} {row.get('unit')} exceeds available {dstr(available)} {row.get('unit')} by {dstr(exact_product(Decimal('-1'), remaining))}.",
                               "required_quantity": dstr(required), "available_quantity": dstr(available),
                               "shortage_quantity": dstr(exact_product(Decimal("-1"), remaining)),
                               "action": "Reduce validated consumption, confirm replenishment before first use, or author a compatible substitute with evidence and approval."})
            elif remaining <= reorder:
                warnings.append({"code": "REORDER_POINT_REACHED", "resource_id": rid,
                                 "message": f"Projected stock {dstr(remaining)} {row.get('unit')} is at or below reorder_point {dstr(reorder)}."})
            lead_time = dec(row.get("lead_time_minutes", "0"), f"inventory.{rid}.lead_time_minutes", minimum=ZERO)
            if rid in first_use and remaining < 0 and first_use[rid] < lead_time:
                warnings.append({"code": "REPLENISHMENT_LEAD_TIME_CONFLICT", "resource_id": rid,
                                 "message": f"First use at minute {dstr(first_use[rid])} precedes the {dstr(lead_time)}-minute replenishment lead time."})
        except ValueError as exc:
            errors.append({"code": "INVALID_INVENTORY", "resource_id": rid, "message": str(exc)})
    items: list[dict[str, Any]] = []
    for rid in sorted(set(inventory) | set(demand)):
        row = inventory.get(rid, {})
        try:
            available = dec(row.get("available_quantity", "0"), f"inventory.{rid}.available_quantity", minimum=ZERO)
            required = demand.get(rid, ZERO)
            remaining = exact_sum([available, exact_product(Decimal("-1"), required)])
            reorder_point = dec(row.get("reorder_point", "0"), f"inventory.{rid}.reorder_point", minimum=ZERO)
            status = "unknown" if rid not in inventory else ("shortage" if remaining < 0 else ("reorder" if remaining <= reorder_point else "ok"))
            items.append({
                "resource_id": rid,
                "unit": row.get("unit"),
                "available_quantity": dstr(available) if rid in inventory else None,
                "required_quantity": dstr(required),
                "projected_remaining": dstr(remaining) if rid in inventory else None,
                "consumer_task_ids": sorted(set(consumers.get(rid, []))),
                "first_use_minute": dstr(first_use[rid]) if rid in first_use else None,
                "lead_time_minutes": row.get("lead_time_minutes"),
                "confirmation_status": row.get("confirmation_status", "unknown"),
                "evidence_refs": row.get("evidence_refs", []),
                "status": status,
                "recommendation": ("Confirm replenishment before projected stock crosses the reorder point." if status == "reorder" else
                                   "Confirm stock and replenishment path before execution." if status != "ok" else
                                   "No inventory shortage in the authored plan; confirm lot and availability before execution."),
            })
        except ValueError:
            items.append({"resource_id": rid, "status": "unknown", "required_quantity": dstr(demand.get(rid, ZERO)),
                          "recommendation": "Correct invalid inventory values and rerun compile."})
    return errors, warnings, {
        "status": "fail" if errors else ("warning" if warnings else "pass"),
        "items": items,
        "arithmetic": "Exact rational demand and stock subtraction; units must match exactly.",
        "limitation": "Stock values are planning inputs, not a physical inventory count or compatibility approval.",
    }


def run_schedule(spec: dict[str, Any], disruption: dict[str, Any] | None = None,
                 scenario_id: str = "baseline", contract_limits: dict[str, Any] | None = None) -> dict[str, Any]:
    errors: list[dict[str, Any]] = []
    warnings: list[dict[str, Any]] = []
    raw_tasks = spec.get("tasks", [])
    if not isinstance(raw_tasks, list) or not raw_tasks:
        return {"scenario_id": scenario_id, "status": "blocked", "tasks": [],
                "errors": [{"code": "NO_TASKS", "message": "Provide at least one task."}],
                "unscheduled_tasks": [], "total_incremental_cost": "0"}
    order, by_id, structural_errors = topology(raw_tasks)
    errors.extend(structural_errors)
    resources, resource_errors = resource_map(spec)
    errors.extend(resource_errors)
    durations: dict[str, Decimal] = {}
    costs: dict[str, Decimal] = {}
    handoffs: dict[str, Decimal] = {}
    task_resources: dict[str, list[str]] = {}
    for tid, task in by_id.items():
        try:
            duration = dec(task.get("duration_minutes"), f"task {tid}.duration_minutes", minimum=ZERO)
            if duration <= 0:
                raise ValueError(f"task {tid}.duration_minutes must be > 0")
            durations[tid] = duration
            costs[tid] = dec(task.get("incremental_cost"), f"task {tid}.incremental_cost", minimum=ZERO)
            handoff = task.get("handoff_minutes", 0)
            handoffs[tid] = dec(handoff, f"task {tid}.handoff_minutes", minimum=ZERO)
            mode = task.get("time_mode", "working")
            if mode not in ("working", "elapsed"):
                raise ValueError(f"task {tid}.time_mode must be 'working' or 'elapsed'")
            assignments: list[str] = []
            for key, expected_kind in (("equipment_id", "equipment"), ("operator_id", "operator")):
                value = task.get(key)
                if value is not None:
                    rid = str(value)
                    if rid not in resources:
                        errors.append({"code": "UNKNOWN_RESOURCE", "task_id": tid, "resource_id": rid,
                                       "message": f"Task {tid} references undefined {key} {rid}; define it with explicit provenance."})
                    elif resources[rid].get("kind") != expected_kind:
                        errors.append({"code": "RESOURCE_KIND_MISMATCH", "task_id": tid, "resource_id": rid,
                                       "message": f"{rid} must have kind={expected_kind}."})
                    assignments.append(rid)
            extra = task.get("resource_ids", [])
            if not isinstance(extra, list):
                raise ValueError(f"task {tid}.resource_ids must be a list")
            for value in extra:
                rid = str(value)
                if rid not in resources:
                    errors.append({"code": "UNKNOWN_RESOURCE", "task_id": tid, "resource_id": rid,
                                   "message": f"Task {tid} references undefined resource {rid}."})
                assignments.append(rid)
            task_resources[tid] = sorted(set(assignments))
        except ValueError as exc:
            errors.append({"code": "INVALID_TASK_NUMERIC", "task_id": tid, "message": str(exc)})
    planning = spec.get("planning", {}) if isinstance(spec.get("planning"), dict) else {}
    try:
        global_windows = _resource_intervals({"availability_windows": planning.get("availability_windows", [])},
                                             "availability_windows", "__global__")
    except ValueError as exc:
        errors.append({"code": "INVALID_AVAILABILITY", "message": str(exc)})
        global_windows = []
    resource_windows: dict[str, list[tuple[Decimal, Decimal]]] = {}
    resource_slots: dict[str, list[tuple[Decimal, Decimal]]] = {}
    for rid, resource in resources.items():
        try:
            resource_windows[rid] = _resource_intervals(resource, "availability_windows", rid)
            resource_slots[rid] = _resource_intervals(resource, "booking_slots", rid)
        except ValueError as exc:
            errors.append({"code": "INVALID_RESOURCE_INTERVAL", "resource_id": rid, "message": str(exc)})
            resource_windows[rid], resource_slots[rid] = [], []
    downtime: dict[str, list[tuple[Decimal, Decimal]]] = defaultdict(list)
    delays: dict[str, Decimal] = {}
    if disruption is not None and not isinstance(disruption, dict):
        errors.append({"code": "INVALID_DISRUPTION", "message": "A disruption must be an object with resource_unavailable/task_delays arrays."})
        disruption = {"id": scenario_id, "description": "Invalid disruption; scheduling blocked", "resource_unavailable": [], "task_delays": []}
    if disruption:
        if not isinstance(disruption.get("resource_unavailable", []), list) or not isinstance(disruption.get("task_delays", []), list):
            errors.append({"code": "INVALID_DISRUPTION", "message": "resource_unavailable and task_delays must be arrays."})
            disruption = {**disruption, "resource_unavailable": [], "task_delays": []}
        for index, item in enumerate(disruption.get("resource_unavailable", [])):
            try:
                if not isinstance(item, dict):
                    raise ValueError(f"resource_unavailable[{index}] must be an object")
                rid = str(item.get("resource_id"))
                if rid not in resources:
                    raise ValueError(f"unknown disrupted resource {rid}")
                downtime[rid].append(interval(item, f"disruption.resource_unavailable[{index}]"))
            except ValueError as exc:
                errors.append({"code": "INVALID_DISRUPTION", "message": str(exc)})
        for index, item in enumerate(disruption.get("task_delays", [])):
            try:
                if not isinstance(item, dict):
                    raise ValueError(f"task_delays[{index}] must be an object")
                tid = str(item.get("task_id"))
                if tid not in by_id:
                    raise ValueError(f"unknown delayed task {tid}")
                delays[tid] = delays.get(tid, ZERO) + dec(item.get("delay_minutes"), "task delay", minimum=ZERO)
            except ValueError as exc:
                errors.append({"code": "INVALID_DISRUPTION", "message": str(exc)})
    reservations: dict[str, list[tuple[Decimal, Decimal, str]]] = defaultdict(list)
    scheduled: dict[str, dict[str, Any]] = {}
    unscheduled: list[dict[str, Any]] = []
    if errors:
        for tid in sorted(by_id):
            unscheduled.append({"task_id": tid, "reason": "Scheduling stopped because DAG, task, resource, calendar, or disruption declarations contain errors."})
    else:
        for tid in order:
            if tid not in durations or tid not in costs or tid not in task_resources:
                unscheduled.append({"task_id": tid, "reason": "Invalid task numeric/resource fields."})
                continue
            task = by_id[tid]
            release = delays.get(tid, ZERO)
            missing_dep = False
            for dep in sorted(map(str, task.get("dependencies", []))):
                if dep not in scheduled:
                    missing_dep = True
                else:
                    release = max(release, scheduled[dep]["end"] + handoffs[dep])
            if missing_dep:
                unscheduled.append({"task_id": tid, "reason": "A predecessor was unscheduled; this task cannot be scheduled safely."})
                errors.append({"code": "PREDECESSOR_UNSCHEDULED", "task_id": tid,
                               "message": "Resolve the predecessor error; the task was not dropped."})
                continue
            possible = [(ZERO, INF)]
            if task.get("time_mode", "working") == "working" and global_windows:
                possible = intersect(possible, global_windows)
            for rid in task_resources[tid]:
                if resource_windows[rid]:
                    possible = intersect(possible, resource_windows[rid])
                if resource_slots[rid]:
                    possible = intersect(possible, resource_slots[rid])
                if downtime[rid]:
                    possible = subtract(possible, downtime[rid])
                occupied = [(start, end) for start, end, _ in reservations[rid]]
                possible = subtract(possible, occupied)
            chosen: tuple[Decimal, Decimal] | None = None
            for start, end in possible:
                candidate = max(release, start)
                if candidate + durations[tid] <= end:
                    chosen = (candidate, candidate + durations[tid])
                    break
            if chosen is None:
                reason = "No finite interval satisfies dependencies, duration, availability, booking, downtime, and existing exclusive reservations."
                unscheduled.append({"task_id": tid, "reason": reason, "release_minute": dstr(release),
                                    "required_resources": task_resources[tid]})
                errors.append({"code": "NO_FEASIBLE_SLOT", "task_id": tid,
                               "message": f"{tid}: {reason} Add/adjust a relative-time window or resource assignment; no task was silently dropped."})
                continue
            start, end = chosen
            scheduled[tid] = {"start": start, "end": end, "resource_ids": task_resources[tid]}
            for rid in task_resources[tid]:
                reservations[rid].append((start, end, tid))
                reservations[rid].sort()
    errors.extend(validate_schedule_rows(scheduled, by_id, handoffs))
    inventory_errors, inventory_warnings, inventory_audit = audit_inventory(spec, resources, scheduled)
    errors.extend(inventory_errors)
    warnings.extend(inventory_warnings)
    total_cost = exact_sum(costs.values())
    makespan = max((row["end"] for row in scheduled.values()), default=ZERO)
    contract_limits = contract_limits or {}
    authored_deadline_raw = planning.get("deadline_days", spec.get("deadline_days"))
    contract_deadline_raw = contract_limits.get("deadline_days")
    deadline_values: list[Decimal] = []
    for label, raw in (("authored deadline_days", authored_deadline_raw), ("contract deadline_days", contract_deadline_raw)):
        if raw is not None:
            try:
                deadline_values.append(dec(raw, label, minimum=ZERO))
            except ValueError as exc:
                errors.append({"code": "INVALID_DEADLINE", "message": str(exc)})
    deadline_minutes: Decimal | None = None
    if deadline_values:
        deadline_days = min(deadline_values)
        deadline_minutes = exact_product(deadline_days, MINUTES_PER_DAY)
        if len(deadline_values) == 2 and deadline_values[0] > deadline_values[1]:
            errors.append({"code": "CONTRACT_DEADLINE_RELAXED",
                           "message": "Authored deadline exceeds the resource_contract cap; the stricter contract cap is applied and the conflict is exposed."})
        if not unscheduled and makespan > deadline_minutes:
            errors.append({"code": "DEADLINE_EXCEEDED", "message": f"Makespan {dstr(makespan)} exceeds deadline {dstr(deadline_minutes)} minutes.",
                           "action": "Shorten/parallelize tasks or negotiate the planning deadline; est_days was not used as a duration substitute."})
    authored_budget_raw = planning.get("budget_cap", spec.get("budget_cap"))
    contract_budget_raw = contract_limits.get("budget_cap")
    budget_values: list[Decimal] = []
    for label, raw in (("authored budget_cap", authored_budget_raw), ("contract budget_cap", contract_budget_raw)):
        if raw is not None:
            try:
                budget_values.append(dec(raw, label, minimum=ZERO))
            except ValueError as exc:
                errors.append({"code": "INVALID_BUDGET", "message": str(exc)})
    budget_raw = None
    if budget_values:
        budget = min(budget_values)
        budget_raw = budget
        if len(budget_values) == 2 and budget_values[0] > budget_values[1]:
            errors.append({"code": "CONTRACT_BUDGET_RELAXED",
                           "message": "Authored budget exceeds the resource_contract cap; the stricter contract cap is applied and the conflict is exposed."})
        if total_cost > budget:
            errors.append({"code": "BUDGET_EXCEEDED", "message": f"Exact incremental cost {money(total_cost)} exceeds budget_cap {money(budget)}.",
                           "action": "Revise task scope or budget; do not hide unpriced work."})
    if unscheduled and not any(e.get("code") == "NO_FEASIBLE_SLOT" for e in errors):
        errors.append({"code": "UNSCHEDULED_TASKS", "message": "Some tasks are unscheduled; inspect unscheduled_tasks and DAG errors."})
    rows: list[dict[str, Any]] = []
    for index, tid in enumerate(order):
        if tid not in scheduled:
            continue
        task = by_id[tid]
        row = scheduled[tid]
        rows.append({
            "task_id": tid,
            "name": task.get("name", tid),
            "start_minute": dstr(row["start"]), "end_minute": dstr(row["end"]),
            "duration_minutes": dstr(durations[tid]), "time_mode": task.get("time_mode", "working"),
            "equipment_id": task.get("equipment_id"), "operator_id": task.get("operator_id"),
            "resource_ids": row["resource_ids"],
            "incremental_cost": money(costs[tid]), "incremental_cost_exact": dstr(costs[tid]),
            "dependencies": list(map(str, task.get("dependencies", []))),
            "handoff_minutes": dstr(handoffs[tid]), "handoff": task.get("handoff"),
            "topological_index": index,
        })
    hard_errors = [e for e in errors if e.get("code") not in ("DEADLINE_EXCEEDED", "BUDGET_EXCEEDED")]
    status = "blocked" if unscheduled or hard_errors else ("partial" if errors else "complete")
    critical = dependency_critical_path(order, by_id, durations, handoffs) if not structural_errors and len(durations) == len(by_id) else {
        "task_ids": [], "method": "unavailable_due_to_dag_or_task_numeric_errors"}
    return {
        "scenario_id": scenario_id,
        "description": disruption.get("description") if disruption else "Baseline resource-constrained plan",
        "disruption": disruption,
        "status": status,
        "scheduling_method": "Deterministic lexical-topological serial schedule generation; each task is placed at its earliest feasible continuous interval after higher-priority tasks.",
        "optimality_claim": "None. Resource-constrained makespan is not claimed globally optimal.",
        "tasks": rows,
        "unscheduled_tasks": unscheduled,
        "makespan_minutes": dstr(makespan),
        "deadline_minutes": dstr(deadline_minutes) if deadline_minutes is not None else None,
        "contract_deadline_days": dstr(dec(contract_deadline_raw)) if contract_deadline_raw is not None and _is_decimal(contract_deadline_raw) else contract_deadline_raw,
        "contract_budget_cap": dstr(dec(contract_budget_raw)) if contract_budget_raw is not None and _is_decimal(contract_budget_raw) else contract_budget_raw,
        "deadline_exceeded": deadline_minutes is not None and makespan > deadline_minutes,
        "total_incremental_cost": money(total_cost),
        "total_incremental_cost_exact": dstr(total_cost),
        "budget_cap": money(dec(budget_raw)) if budget_raw is not None and _is_decimal(budget_raw) else budget_raw,
        "budget_cap_exact": dstr(dec(budget_raw)) if budget_raw is not None and _is_decimal(budget_raw) else budget_raw,
        "dependency_critical_path": critical,
        "schedule_chain": schedule_chain_approximation(scheduled, by_id),
        "inventory_audit": inventory_audit,
        "errors": errors,
        "warnings": warnings,
        "calendar_semantics": {
            "working": "Occupancy must fit global working windows (when supplied) plus every assigned resource's availability and booking windows.",
            "elapsed": "Once started, duration is continuous and may cross global working windows; assigned resource availability/booking and exclusivity still apply throughout occupancy.",
            "handoff": "A successor starts no earlier than predecessor end + predecessor handoff_minutes; handoffs do not occupy resources or add incremental cost.",
        },
    }


def _is_decimal(value: Any) -> bool:
    try:
        dec(value)
        return True
    except (ValueError, TypeError):
        return False


def compare_schedules(baseline: dict[str, Any], scenario: dict[str, Any]) -> dict[str, Any]:
    base = {row["task_id"]: row for row in baseline.get("tasks", [])}
    other = {row["task_id"]: row for row in scenario.get("tasks", [])}
    changes: list[dict[str, Any]] = []
    for tid in sorted(set(base) | set(other)):
        left, right = base.get(tid), other.get(tid)
        changes.append({
            "task_id": tid,
            "baseline_start_minute": left.get("start_minute") if left else None,
            "scenario_start_minute": right.get("start_minute") if right else None,
            "baseline_end_minute": left.get("end_minute") if left else None,
            "scenario_end_minute": right.get("end_minute") if right else None,
            "start_delta_minutes": dstr(dec(right["start_minute"]) - dec(left["start_minute"])) if left and right else None,
            "baseline_status": "scheduled" if left else "unscheduled",
            "scenario_status": "scheduled" if right else "unscheduled",
        })
    delta = dec(scenario.get("makespan_minutes", "0")) - dec(baseline.get("makespan_minutes", "0"))
    scenario_cost = dec(scenario.get("total_incremental_cost_exact", scenario.get("total_incremental_cost", "0")))
    baseline_cost = dec(baseline.get("total_incremental_cost_exact", baseline.get("total_incremental_cost", "0")))
    exact_cost_delta = exact_sum([scenario_cost, exact_product(Decimal("-1"), baseline_cost)])
    return {
        "scenario_id": scenario.get("scenario_id"),
        "makespan_delta_minutes": dstr(delta),
        "baseline_makespan_minutes": baseline.get("makespan_minutes"),
        "scenario_makespan_minutes": scenario.get("makespan_minutes"),
        "baseline_cost": baseline.get("total_incremental_cost"),
        "scenario_cost": scenario.get("total_incremental_cost"),
        "cost_delta": money(exact_cost_delta),
        "cost_delta_exact": dstr(exact_cost_delta),
        "task_changes": changes,
        "interpretation": "Prospective deterministic what-if rescheduling only; not measured laboratory performance or a real booking change.",
    }
