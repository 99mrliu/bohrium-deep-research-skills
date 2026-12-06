---
name: resource-constraint-planner
description: Audit versioned experimental plans with verified local citations, Decimal resource arithmetic, finite parameter checks, nested output contracts, and deterministic DAG/resource-calendar scheduling; use when downstream equipment, materials, samples, budget, procurement, approvals, bookings, or deadlines determine whether a plan can start.
---

# Resource Constraint Planner

## Purpose and trigger

Use this Skill to decide whether each **actual supplied plan version** can start under explicit downstream constraints. It recomputes quantities and costs, checks finite parameter domains and equipment capabilities, schedules nonpreemptive DAG steps around releases/bookings, and turns unresolved conditions into owned, testable corrections. It also requires all seven scientific review categories; quantitative passage is not scientific validation or ethics approval.

Do not use it to invent an experimental design where none exists, predict measured biological responses, certify safety, obtain approval, promise a supplier's performance, or claim a globally optimal schedule. Scenario prices, lead times, bookings, and approvals are scenario contracts only—not real vendor quotations, reservations, authorizations, or future results.

## Runtime interface

No installation or third-party package is needed. Use Python 3 standard library. The installed script is `/skills/weekly-skill/scripts/resource_audit.py`; actual case input is `/input/case.json`, task/materials are under `/input`, work files go under `/app/work`, and final artifacts go under `/app/output`.

Run from any working directory:

```bash
python3 /skills/weekly-skill/scripts/resource_audit.py init \
  --case /input/case.json --output-dir /app/output

python3 /skills/weekly-skill/scripts/resource_audit.py finalize \
  --case /input/case.json --review /app/work/normalized_review.json \
  --input-root /app/work/evidence-root --output-dir /app/output
```

`init` immediately creates an honest partial `result.json` with the original contract fields. `finalize` validates the normalized review, verifies every citation below `--input-root`, performs all arithmetic/scheduling, and writes `resource_ledger.md`, `schedule.csv`, `calculations.json`, `feasibility_report.md`, and final `result.json`. Invalid input returns nonzero and leaves a partial result with an explicit error rather than pretending success. Omitting `--input-root` is retained only for backward compatibility; the formal workflow always supplies it.

Read [references/normalized-schema.md](references/normalized-schema.md) before constructing the review and [references/algorithms-and-conventions.md](references/algorithms-and-conventions.md) before interpreting results. The files in `examples/` are synthetic interface examples only; never substitute them for the actual case.

## 900-second / 64-request workflow

Budget approximately 10% for discovery and partial output, 35% for source-grounded normalization, 30% for arithmetic/scheduling and qualitative review, 15% for finalization, and 10% for verification. Use parallel local reads where useful, avoid repeated full-document reads, and preserve enough requests for one correction/finalization cycle.

1. **Read the real task and case; stage evidence.** Read `/input/task.md`, `/input/case.json`, all actual materials, and the original `output_contract`. Identify each version separately, source pages/tables/rows, requested version comparison, deadlines, and available evidence. Do not rely on labels or filenames as facts. Copy the actual cited materials into `/app/work/evidence-root` while preserving relative paths; never write into `/input`. For a PDF, actually extract its text into a UTF-8 text file below that root with page markers, retain the original PDF, cite the extracted `path`, and put the original page in `locator` (for example `protocol.pdf#page=3`). Do not cite unextracted PDF bytes or invent page text.
2. **Initialize before detailed analysis.** Run `init`. Confirm `/app/output/result.json` exists and contains `case_id`, `status: partial`, sources, uncertainty, change record, and every contract field.
3. **Create one unit ledger.** Normalize every quantity to an explicitly declared symbol. Declare `hour` and every scientific/currency unit in review `units`. Do not convert an unrecognized unit; request clarification or retain unknown. Record any source-supported conversion in the change record instead of hiding it.
4. **Normalize each version independently.** Copy no stock, calendar, approval, model, or parameter across versions without evidence. Build `parameters`, coupled constraints, resources/specifications, four-state material supplies, samples, costs/budget, approvals, and DAG steps exactly as specified in the schema. Approval/procurement can be steps or release constraints. A duration without approval/procurement evidence remains unknown; never replace it with zero.
5. **Recompute before interpreting the schedule.** Check allowed membership and bounds, tolerance sources, cross-parameter units, exact model and numeric capability, demand minus availability, material lead times, sample reserve or attrition ceiling, technical replicates, per-sample consumable, and every cost line. Use `reserve_rate` alone for the original ceiling rule, or `attrition_rate` alone for `ceil(base/(1-rate))`; never supply both. Distinguish `on_hand`, `external`, `purchase`, and `unavailable`. Explicit sample/material/supply/cost quantities must be nonnegative. Missing pages, prices, budgets, lead times, and specifications stay missing/unknown.
6. **Schedule and explain.** Use releases, predecessors, resource availability windows, existing bookings, and integer capacity. Preserve deterministic start/end and wait reasons. Compare actual makespan with the separate duration-only DAG critical path. State calendar delay and deadline slack; never describe the serial SGS result as globally optimal.
7. **Complete all seven qualitative categories.** For each version provide `assumptions_variables`, `controls`, `equipment_materials`, `time_cost`, `parameter_ranges`, `risks_anomalies`, and `ethics_safety`. Every entry needs `status`, `finding`, `evidence`, and `condition`. Include assumptions/variables, controls, risks/anomaly handling, and ethics/safety even when arithmetic passes. Every citation object—review source, version citation, or dict/list qualitative evidence—requires `source`, root-relative `path`, `locator`, and verbatim `quote`; the engine checks quote text, rejects root escape, and records SHA256.
8. **Fill exact contract values.** Put actual case-derived values in top-level `contract_results` using exact original field names and JSON types, including nested objects/arrays, enum values, and finite numbers. Explicit values take precedence over safe automatic mappings; do not supply the runtime-reserved `case_id`, `status`, `sources`, `uncertainty`, or `change_record`, because final actual values replace them. Add review-level `sources`, `uncertainty`, and `change_record`. Optional fields may remain absent and explicit nullable fields may be null. A required unknown remains an honest null/structural placeholder with its full path in `missing_contract_fields`; never invent a scalar to reach success. If comparison is requested, use only `case.comparison_priority` or the documented lexicographic default—feasibility, hard failures, deadline slack, cost, version id—with unknowns last and no subjective score.
9. **Finalize with evidence verification.** Run the command above with `--input-root /app/work/evidence-root`. Inspect nonzero exits, correct malformed normalized data or invalid citations, and rerun. Do not convert a real hard violation into a schema error or hide it to obtain a passing result. Version `infeasible` does not by itself make the run partial.
10. **Self-check the artifacts.** Confirm every case roster version has a feasibility status and actionable conditions with `action`, `owner`, `acceptance_criterion`, and `due_hours`; schedule rows reconcile with calculations; costs and sample gaps reconcile with the ledger; all seven categories and verified citations are retained; required contract paths are present. Automatic computed values in `result.json` must be JSON numbers, while `calculations.json` retains exact Decimal strings. Missing required values keep run status partial; only a complete contract, complete version roster, and requested evidence verification permit success.

## Decision and reporting rules

- **Infeasible:** any explicit hard violation, including parameter domain, safety/ethics denial, equipment capability/model mismatch, sample hard gap, residual material gap, budget overrun, impossible resource window, or missed deadline.
- **Conditionally feasible:** no hard violation, but missing/unknown information, procurement, approval, external confirmation, or another correctable condition remains while timing is schedulable.
- **Undetermined:** unknown core timing/calendar prevents an actual complete schedule and there is no hard failure.
- **Feasible:** every numerical and start condition passes with no unresolved condition. This is not a claim of scientific effectiveness or formal ethical approval.

Keep run `status` (`success` or `partial`) separate from feasibility. Validation failures remain `partial` and carry an `error` field. Every corrective condition must identify an owner and an acceptance criterion that can be rechecked. Use a declared due hour or null; do not invent a deadline. When every version is infeasible or undetermined, retain their diagnostic ordering but set `selected_version` to null rather than recommending a start.

## Failure handling

- **Cycle, unknown predecessor/resource, negative duration or explicit quantity, overlapping availability windows, unit mismatch, unknown unit, wrong contract type/enum:** stop finalization with nonzero, preserve the error, fix the normalized representation, and rerun.
- **Citation missing path, quote mismatch, unreadable non-UTF-8 text, or path escape:** stop with nonzero and partial status; fix the actual evidence reference rather than weakening verification.
- **Missing material page or source:** record missing evidence and its affected line; do not infer content from another version.
- **Unknown equipment specification/model:** mark unknown or exact mismatch; never assume different models are equivalent.
- **Unknown procurement lead time or approval:** create a condition and preserve unknown timing; never assume immediate delivery/approval.
- **Missing cost or budget:** leave total incomplete or budget unknown; do not estimate to fill blanks.
- **No feasible window:** name the step/resource/window and require a real calendar/resource change. Do not silently preempt, overlap, or shorten a step.
- **Service/runtime failure:** preserve the early partial result and describe the limitation in uncertainty/change record.

Never fabricate equipment state, inventory, sample response, prices, citations, supplier commitments, or approvals. Never claim a formal benchmark score or that an official case has been run. The only authoritative result is the one recomputed from the actual supplied case and materials.
