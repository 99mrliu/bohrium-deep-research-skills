# Agent-authored runbook JSON schema (operations-risk-storyboard/2.0)

This is an authoring contract, not permission to invent scientific or resource facts. Use JSON strings for non-integer decimals to preserve exactness. All intervals and times are relative planning minutes, never timestamps.

## Top level

Required:

- `case_id`: must exactly match the actual case.
- `planning`: `deadline_days`, `budget_cap`, optional `currency`, optional `availability_windows`. Canonical resource-contract caps are authoritative; authored values may be stricter but not looser.
- `selected_parameters`: an object covering every canonical `parameter_domains` key and no unknown key. Values must satisfy exact range/`step` or enum/`values`; matching task-level parameter values are checked independently.
- `parameter_decisions`: one row per canonical parameter with `parameter`, `selected_value`, `unit`, `rationale`, `basis_type`, `evidence_refs`, `alternatives_considered`, `tradeoff`, `failure_mode`, `confirmation_status`.
- `evidence`: nonempty ledger of exact source slices with `id`, `source_path`, `sha256`, `locator`, `quote`, `claim_refs`, `evidence_type`, `limitations`.
- `inventory`: exact consumable stock rows with `resource_id`, `available_quantity`, `unit`, `reorder_point`, `lead_time_minutes`, `confirmation_status`, optional `evidence_refs`.
- `hypotheses`: nonempty `{id, statement, falsification_criterion}` objects.
- `variables`: nonempty `{id, name, role, operational_definition, measurement, unit, range_or_enum}`. Roles normally include independent, dependent and confounder variables.
- `controls`: nonempty `{id, type, purpose, confounders}`. Every confounder must match a declared variable id/name.
- `resources`: resource objects below.
- `tasks`: nonempty DAG below.
- `acceptance_criteria`: nonempty `{id, observable, comparator, threshold, unit}`. Comparator examples: `<=`, `>=`, `==`, `between`; state the observable and units rather than “works”.
- `risks`: nonempty `{id, observable_trigger, stop_rule, contingency}`. A trigger must be observable; a stop must be actionable; a contingency must not silently repeat failed work.
- `sources`: actual case/task/material source records copied from bootstrap (path, status and SHA-256). Compile checks each record against the catalog and current file bytes. Unknown, stale, missing, or unread material sources block evidence use; after any input change, rerun bootstrap instead of editing a hash to match.
- `uncertainty`, `change_log`, `confirmation_items`: all nonempty. Use explicit open items when facts are unavailable.
- `disruptions`: zero or more what-if objects. At least one is recommended for operational review.

Every hypothesis, variable, control, acceptance criterion, risk, task and parameter decision must carry `evidence_refs`. Every evidence row's `claim_refs` must point back to those same ids (`PD:<parameter>` for a parameter decision).

`candidate_selection` may identify a candidate by its supplied id, but selection does not repair failed audits or replace exact task costs with candidate totals.

## Resources

```json
{
  "id": "EQ-EXAMPLE",
  "kind": "equipment",
  "name": "Contract-supplied name",
  "model": null,
  "availability_windows": [[60, 600]],
  "booking_slots": [[60, 240], [300, 600]],
  "criticality": "high",
  "substitute_ids": [],
  "qualification_required": true,
  "provenance": {
    "origin": "resource_contract",
    "source_ref": "$.resource_contract.resources[0]",
    "label": "contract_supplied_planning_data_not_a_real_reservation"
  }
}
```

`kind` is `equipment` or `operator` for fields consumed by `equipment_id`/`operator_id`. Other resources can be used through `resource_ids`.

Provenance is mandatory and must be one of:

- `resource_contract`: id actually occurs in canonical `resource_contract.equipment`, `.reagents`, or the generic `.resources` compatibility array; preserve its exact section/index source reference and supplied values.
- `proposed`: an explicitly proposed planning resource, not a supplied fact.
- `unknown`: placeholder needed to expose a gap; not a confirmed device/person/calendar.

Never manufacture a model, unit price, availability window, booking slot or named operator. Empty windows mean no scheduler restriction was supplied, not confirmed round-the-clock access.

## Tasks

Every task requires:

```json
{
  "id": "READ-A",
  "name": "Human-readable step name",
  "dependencies": ["CONDITION-A"],
  "duration_minutes": "90",
  "time_mode": "working",
  "equipment_id": "EQ-EXAMPLE",
  "operator_id": "OP-EXAMPLE",
  "resource_ids": [],
  "incremental_cost": "45.00",
  "parameters": {"synthetic_temperature_C": 20, "parameter_source": "case domain"},
  "records": ["reader_output_A", "operator_log_A"],
  "handoff_minutes": "0",
  "handoff": {"artifact": "raw_A", "recipient": "ANALYZE", "acceptance": "record present"}
}
```

- Ids are unique. Every dependency id exists; the graph is acyclic.
- `duration_minutes` is a finite integer/Decimal **greater than zero**. `incremental_cost` and `handoff_minutes` are finite Decimals **at least zero**.
- `equipment_id` and `operator_id` may be null or omitted when unused. `resource_ids` optionally adds exclusive resources.
- `parameters` is an object with values, units and source notes appropriate to the science; `records` is a nonempty list of observable outputs.
- `owner_role` and `duration_basis` are required nonempty strings.
- `preconditions`, `procedure`, `safety_controls` and `postconditions` are required nonempty arrays. `procedure` is ordered.
- `evidence_refs` is a nonempty list of evidence ids.
- `consumptions` is an array of `{resource_id, quantity, unit}`; quantity is positive and the unit must match inventory exactly.
- `handoff_minutes` belongs to the predecessor. It delays every successor after that predecessor ends, consumes no resource and adds no automatic cost. `handoff` describes what is transferred and its acceptance.
- `time_mode=working`: global and resource calendars constrain the entire occupancy. `time_mode=elapsed`: the occupancy is continuous and can cross global work gaps, but assigned-resource availability, bookings and exclusivity still constrain the entire occupancy.

Do not derive these durations by multiplying candidate `est_days` by 1440. Each step needs its own stated duration and uncertainty/source basis.

## Evidence locators

```json
{
  "id": "EV-READER-CALENDAR",
  "source_path": "/input/materials/reader_contract.txt",
  "sha256": "<current source hash>",
  "locator": {"line_start": 12, "line_end": 14},
  "quote": "exact substring from lines 12-14",
  "claim_refs": ["READ-A", "RISK-READER-DOWN"],
  "evidence_type": "contract",
  "limitations": "Planning calendar only; not a reservation."
}
```

For JSON sources, replace the line locator with `{"json_pointer":"/resource_contract/equipment/1"}`. The quote must be an exact substring of the resolved value. See `quality_and_optimization.md` for the full deep-quality contract.

## Disruptions

```json
{
  "id": "reader_downtime",
  "description": "Prospective synthetic reader outage",
  "resource_unavailable": [
    {"resource_id": "EQ-EXAMPLE", "start_minute": 180, "end_minute": 240}
  ],
  "task_delays": [
    {"task_id": "PREP-A", "delay_minutes": "15"}
  ]
}
```

Either list may be empty. Resource downtime is subtracted from availability/booking intervals before all tasks are rescheduled. Task delay is added to that task's dependency release, not its duration. The baseline remains unchanged. Costs change only if the authored task definitions themselves change; downtime alone has no invented penalty cost.
