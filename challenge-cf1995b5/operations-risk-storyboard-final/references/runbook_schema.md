# Agent-authored runbook JSON schema (operations-risk-storyboard/1.0)

This is an authoring contract, not permission to invent scientific or resource facts. Use JSON strings for non-integer decimals to preserve exactness. All intervals and times are relative planning minutes, never timestamps.

## Top level

Required:

- `case_id`: must exactly match the actual case.
- `planning`: `deadline_days`, `budget_cap`, optional `currency`, optional `availability_windows`. Canonical resource-contract caps are authoritative; authored values may be stricter but not looser.
- `selected_parameters`: an object covering every canonical `parameter_domains` key and no unknown key. Values must satisfy exact range/`step` or enum/`values`; matching task-level parameter values are checked independently.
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

`candidate_selection` may identify a candidate by its supplied id. If supplied, that candidate must exist and pass the current independent audit; selection never repairs failed audits or replaces exact task costs with candidate totals. Leave it null and explain the gap when no candidate passes.

## Bounded optimization review

Do not add a separate optimizer or report schema. Record source-grounded proposed changes in the existing `change_log`, unresolved decisions in `confirmation_items`, and their assumptions in `uncertainty`. At most five highest-priority recommendations are enough. Each recommendation must name the constraint/risk, the proposed action, what must be confirmed, and which existing criterion would be rechecked. Keep all parameter choices inside canonical domains, preserve controls and acceptance criteria, and recompile after any revision. The generated `runbook.md` Optimization review summarizes these existing facts and is not an automatic decision.

## Resources

```json
{
  "id": "EQ-EXAMPLE",
  "kind": "equipment",
  "name": "Contract-supplied name",
  "model": null,
  "availability_windows": [[60, 600]],
  "booking_slots": [[60, 240], [300, 600]],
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
- `procedure` is a nonempty executable-action string or an ordered nonempty list of nonempty action strings. State what the operator actually does, in order; a task name or generic phrase such as “perform experiment” is insufficient. Stop/exception behavior belongs in the linked risk and acceptance criteria.
- `handoff_minutes` belongs to the predecessor. It delays every successor after that predecessor ends, consumes no resource and adds no automatic cost. `handoff` describes what is transferred and its acceptance.
- `time_mode=working`: global and resource calendars constrain the entire occupancy. `time_mode=elapsed`: the occupancy is continuous and can cross global work gaps, but assigned-resource availability, bookings and exclusivity still constrain the entire occupancy.

Do not derive these durations by multiplying candidate `est_days` by 1440. Each step needs its own stated duration and uncertainty/source basis.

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
