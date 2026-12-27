# Deep quality, evidence and optimization contract

This reference defines the additional bar used by `operations-risk-storyboard/2.0`. It is a planning and review contract, not scientific, safety, ethics or reservation approval.

## 1. Author in this order

1. Run `bootstrap.py`; read the actual case, task and extracted material text.
2. Audit all three candidates. Select one explicitly only when its values, arithmetic and contract checks support the choice; never repair a failed candidate silently.
3. Write falsifiable hypotheses, operational variables, controls and acceptance criteria.
4. For every canonical parameter, write a `parameter_decisions` row before finalizing task parameters.
5. Build the `evidence` ledger from exact source slices, then add bidirectional `evidence_refs`/`claim_refs`.
6. Write executable tasks, resources, consumable inventory and risks.
7. Compile; fix every `scientific_errors` item before treating the runbook as executable.
8. Read `optimization_report.json`; use probes as review questions, not automatic edits.

## 2. Parameter decisions

`parameter_decisions` must cover exactly the keys in `parameter_domains`:

```json
{
  "parameter": "replicates",
  "selected_value": 3,
  "unit": "count",
  "rationale": "State the source-backed reason and what is not known.",
  "basis_type": "source_backed",
  "evidence_refs": ["EV-DOMAIN", "EV-CANDIDATE"],
  "alternatives_considered": ["2 replicates", "4 replicates"],
  "tradeoff": "Precision versus reader time, consumables and budget.",
  "failure_mode": "Too few replicates may be uninterpretable; too many may exceed capacity.",
  "confirmation_status": "open_until_owner_confirms"
}
```

Allowed `basis_type` values are `source_backed`, `pre_experiment`, `expert_assumption` and `contract_constraint`. An assumption still needs an evidence link to the source that exposes the gap. Domain validity is necessary but not sufficient: explain why the selected value is preferable under the stated constraints and what evidence would change the decision.

## 3. Evidence ledger and backlinks

Each evidence row has:

- `id`: stable unique id.
- `source_path`: actual case/task/material path used in this run.
- `sha256`: hash of the current source bytes.
- `locator`: either `{"json_pointer":"/candidate_plans/1"}` or `{"line_start":3,"line_end":3}`. Text line numbers refer to the UTF-8 source or the recorded PDF text extract.
- `quote`: an exact substring of the resolved source slice. Do not paraphrase inside `quote`.
- `claim_refs`: ids of hypotheses, variables, controls, acceptance criteria, risks, tasks, or `PD:<parameter>` decisions supported by the slice.
- `evidence_type`: e.g. `device_manual`, `literature`, `historical_record`, `contract`, `synthetic_material`.
- `limitations`: what the slice does not establish.

Every cited claim must carry `evidence_refs`, and every evidence row must list the claim in `claim_refs`. The compiler checks both directions. Unknown claim ids, stale hashes, unreadable extracts, invalid pointers and quote mismatches block the result.

Good claims are narrow: “the supplied contract makes the reader available from minute 120” is checkable; “the reader is reliable” is not supported by a calendar line.

## 4. Executable tasks

Each task requires:

- `owner_role`: accountable role, not a vague team name.
- `duration_basis`: source, pre-experiment, historical record or explicit assumption behind the duration.
- `preconditions`: nonempty list of observable entry conditions.
- `procedure`: ordered nonempty list of actionable steps.
- `safety_controls`: nonempty list of controls and stop conditions.
- `postconditions`: nonempty list of observable exit conditions.
- `records`: nonempty list of retained outputs.
- `evidence_refs`: links supporting the procedure, duration or boundary.
- `consumptions`: zero or more `{resource_id, quantity, unit}` rows for exact consumable demand.

The generated `execution_checklist.md` turns these fields into a reviewable checklist. It does not authorize execution.

## 5. Resource and inventory controls

Resources retain their original provenance and add:

- `criticality`: what fails if this resource is unavailable.
- `substitute_ids`: declared alternatives; empty means none supplied.
- `qualification_required`: whether method transfer, calibration or operator qualification is needed.

Inventory rows require `resource_id`, `available_quantity`, `unit`, `reorder_point`, `lead_time_minutes`, `confirmation_status` and optional `evidence_refs`. Task consumption units must match exactly. Demand and stock subtraction use exact rational arithmetic. A shortage blocks; reaching the reorder point creates an explicit recommendation.

## 6. Risk controls

Each risk requires `observable_trigger`, `stop_rule`, `contingency`, `owner`, `detection_stage`, `severity`, `recovery_time_minutes`, `escalation` and `evidence_refs`. A risk without an observable trigger or accountable owner is not actionable.

## 7. Optimization report

`optimization_report.json` contains:

- exact deadline slack and budget headroom;
- resource occupancy bottlenecks, explicitly not proven critical resources;
- parameter alternatives and tradeoffs;
- risk actions with owners and escalation;
- deterministic hypothetical probes for duration changes and declared equipment substitutes;
- ranked recommendations with evidence links, risks and verification steps.

Probes modify a deep copy, rerun the scheduler and report the delta. They never modify the baseline, never invent cost savings and never establish scientific validity. If no improving probe is found, the report says so rather than claiming optimality.

## 8. Determinism and failure behavior

Generated JSON/Markdown/SVG/PNG do not include wall-clock timestamps. Repeated compile runs with the same input bytes and paths should be byte-identical. Missing inputs, stale sources, invalid evidence, infeasible DAGs, resource conflicts and inventory shortages write reviewable blocked artifacts and return exit code 2 whenever possible.
