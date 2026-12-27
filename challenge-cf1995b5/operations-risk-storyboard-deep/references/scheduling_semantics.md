# Scheduling semantics and review checklist

## Deterministic order and feasibility

1. Validate unique task/resource ids, dependencies, numeric fields and resource kinds.
2. Use Kahn topological sort. The ready queue and successor traversal are lexically ordered.
3. Visit tasks in that order. For each task calculate its release as the maximum of scenario fixed delay and every scheduled predecessor's `end + handoff_minutes`.
4. Start with `[0, 1000000000)` planning minutes. For working tasks intersect global availability if supplied. For every assigned resource, intersect availability if supplied, intersect the union of booking slots if supplied, subtract scenario downtime, then subtract existing reservations.
5. Choose the first interval that can contain the full continuous duration at or after release. Reserve that interval on every assigned resource.

This is a deterministic serial schedule-generation scheme with lexical-topological priority, not an optimizer. A different valid priority could have a shorter makespan. The implementation never claims otherwise. The finite `[0, 1000000000)` search horizon is an implementation boundary; a task beyond it is reported unscheduled rather than dropped.

## Time and intervals

- Intervals are half-open `[start, end)`, so one task may start exactly when another ends.
- Endpoints and durations use `Decimal`; drawing converts to floats only for pixel/SVG coordinates after scheduling.
- A working task cannot span a global/resource calendar gap. An elapsed task can span a global work gap but cannot span downtime, resource unavailability or an assigned booking gap.
- Multiple resource calendars are intersected. Existing reservations on every resource are subtracted, providing exclusivity.
- Empty availability/booking lists impose no scheduler restriction; this is not confirmation of actual availability.
- `deadline_days * 1440` is a separate exact deadline calculation. Candidate `est_days` is never a task duration source.
- Canonical `resource_contract.deadline_days/budget_cap` are hard upper bounds. An authored stricter cap is allowed; an authored looser value emits `CONTRACT_DEADLINE_RELAXED` or `CONTRACT_BUDGET_RELAXED`, applies the stricter contract value, and blocks rather than silently relaxing the contract.

## Costs and disruption

`total_incremental_cost = sum(task.incremental_cost)` over authored DAG tasks. Products, totals, budget/deadline arithmetic, and scenario cost deltas use exact rational arithmetic converted back to finite Decimals, so a 40-digit display context cannot change feasibility. Two-decimal currency is display-only. The scheduler does not silently reuse a candidate total and does not invent downtime charges. Scenario cost therefore equals baseline for downtime/delay-only disruptions. Budget exceedance is a validation error and produces partial rather than being hidden.

Consumable demand is audited separately from exclusive resource occupancy. Each task's `consumptions` are summed exactly by resource and compared with `inventory.available_quantity`; units must match. A shortage is a hard `RESOURCE_SHORTAGE` error. Projected stock at or below `reorder_point` creates a warning and an optimization recommendation. Replenishment lead time is compared with first use when stock is insufficient.

Each scenario starts from the original tasks and reservations, applies the specified downtime and fixed delays, and performs a fresh deterministic schedule. It is a prospective what-if, not a measured response.

## Criticality

`dependency_critical_path` is the longest DAG path using task durations plus predecessor handoffs, independent of resource queues. `schedule_chain` backtracks from the makespan through latest-ending dependencies/shared-resource predecessors with deterministic ties. The latter is explicitly an approximation: resource-constrained criticality and global optimality are not proven.

## Optimization probes

The optimizer reports constraint headroom, resource occupancy, parameter tradeoffs and risk actions. It may rerun a deep-copied spec with a 10% duration reduction on a critical/chain task or with a declared equipment substitute. Each improving probe records exact makespan/cost deltas, remaining errors, evidence links, risk and verification. Probes are hypothetical and never mutate the baseline.

## Determinism

Compile outputs omit wall-clock timestamps. With identical input bytes, spec and paths, repeated runs should produce byte-identical JSON, Markdown, SVG and PNG artifacts.

## Negative conditions to inspect

- `UNKNOWN_DEPENDENCY`, `DUPLICATE_TASK_ID`, `CYCLE_DETECTED`: fix the DAG.
- `UNKNOWN_RESOURCE`, `RESOURCE_KIND_MISMATCH`, `RESOURCE_PROVENANCE_REQUIRED`: define/correct the resource and its provenance.
- `NO_FEASIBLE_SLOT`, `PREDECESSOR_UNSCHEDULED`: inspect `unscheduled_tasks`, add/adjust real or clearly proposed relative-time capacity, or revise dependencies/durations.
- `RESOURCE_OVERLAP`, `DEPENDENCY_OVERLAP`: internal safety checks failed; do not execute the schedule.
- `DEADLINE_EXCEEDED`, `BUDGET_EXCEEDED`: revise scope/capacity or negotiate the constraint; do not hide the conflict.

A compile may return 0 for partial deadline/budget artifacts, so read status and validation. Blocked compilation returns 2 after writing reviewable artifacts whenever possible.
