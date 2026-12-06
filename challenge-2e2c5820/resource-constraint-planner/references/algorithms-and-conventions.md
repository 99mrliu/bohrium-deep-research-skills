# Algorithms, units, status, and failure conventions

## Decimal and unit rules

The loader parses JSON floating-point tokens as `decimal.Decimal`; decimal strings and integers are also accepted. Booleans, non-finite values, malformed numbers, negative durations, and negative explicit sample/material/cost quantities are rejected. Signed equipment specifications and required values remain valid when the physical quantity permits them (for example, sub-zero temperatures). Sums and products use `Decimal`; sample reserve/attrition rounding alone uses `ROUND_CEILING`. There is no binary-float accumulation and no tolerance-based comparison hidden in the engine. Only final `result.json` serialization converts computed Decimals to JSON integers or finite floats, rejecting non-finite overflow; `calculations.json` retains Decimal strings for the exact audit ledger.

Units form an explicit symbol-to-dimension dictionary supplied by case/review. The engine checks membership and exact symbol equality for comparisons. It does not infer that `mL` and `L` are convertible, does not convert currencies, and rejects unknown symbols. Hours are a deliberate schema convention: all `_hours` fields use declared unit `hour`. Scientific response magnitudes and unprovided units are never guessed.

## Arithmetic identities

For each material, the four states remain distinct:

- `available = on_hand + external`
- `demand_minus_available = demand - available` (signed balance; a negative value indicates surplus)
- `gap_before_purchase = max(0, demand_minus_available)`
- `gap_after_purchase = max(0, gap_before_purchase - purchase)`

`unavailable` never increases availability. Purchase does not erase the original gap or prove receipt. A residual positive gap is infeasible; a purchase-covered gap is conditional and still needs quantity/lead-time/receipt confirmation.

For each sample set:

- `base = groups × samples_per_group`
- Reserve path (unchanged): `required = ceil(base × (1 + reserve_rate))`
- Alternative attrition path: `required = ceil(base / (1 - attrition_rate))`, with `0 <= attrition_rate < 1`; reserve and attrition are mutually exclusive.
- `consumable = required × technical_replicates × per_sample_usage`, with positive integer replicates defaulting to 1.
- `sample_gap = max(0, required - available_samples)`
- `consumable_gap = max(0, consumable - available_consumable)`

Both gaps must be zero. Group and per-group counts are nonnegative integers. A declared reserve rate of `0.25` means 25%; the Agent must document any normalization from a source percentage. Technical replicates multiply consumable use, not the eligible biological-sample requirement.

Each complete cost line is `quantity × unit_price + fixed_cost`. The total is a Decimal sum of complete lines only and is labelled incomplete if any operand is missing. A complete total is compared to a same-currency budget. Because all cost amounts are nonnegative, the sum of known complete lines is also a lower bound: if that lower bound already exceeds budget, the engine records a hard overrun even when another line is incomplete. No estimated price or fixed fee is used to fill an empty field.

Used resources carry an explicit `on_hand`/`external`/`purchase`/`unavailable`/`unknown` state; missing state is unknown and never defaults to on-hand. Equipment comparisons are explicit numeric relations (`actual specification operator required value`). Model names are compared exactly where required; different model names are not silently treated as equivalent.

## DAG validation and theoretical critical path

Step ids must be unique and every predecessor must exist. Depth-first validation detects cycles before scheduling. The theoretical critical path uses only duration and dependencies: release constraints, resource calendars, bookings, and resource capacity are excluded. Its path is retained in `calculations.json`. Unknown durations make the theoretical result unknown.

This separation lets the report distinguish unavoidable DAG duration from actual release/calendar/capacity delay. `actual_makespan - theoretical_critical_path` is not called an optimal resource delay; it is only the difference between these two defined computations.

## Deterministic nonpreemptive serial schedule generation

1. Validate the DAG, durations, releases, resources, intervals, and positive integer capacities.
2. Establish a deterministic priority by release time, original step order, and id while preserving predecessor-before-successor order.
3. Visit steps in that priority order. The base start is the maximum of the step release and all predecessor ends.
4. A step occupies each requested resource for one continuous half-open interval `[start, end)`. It cannot cross an availability-window boundary or any full-resource booking.
5. Existing scheduled intervals consume their requested units. At every relevant interval boundary, existing units plus the candidate units must not exceed capacity. Capacity defaults to 1.
6. Candidate starts are the base time, availability-window starts, booking ends, and already scheduled interval ends at or after the base. Select the earliest candidate satisfying all resources. Ties and iteration order are deterministic.
7. Record start/end and wait reasons: release/approval window, predecessor completion, and/or named resource calendar/capacity. A step with no feasible continuous window identifies the resource(s) and step in a hard finding.

This is greedy serial schedule generation, not a proof of globally minimum makespan. It does not enumerate every topological priority or consider preemption. A different valid schedule could be shorter. The output therefore never claims optimal scheduling.

A null/omitted resource calendar is unknown. An explicitly empty calendar or one with no suitable continuous window is infeasible for the requiring step. Unknown timing prevents dependent scheduling and remains visible as null start/end rather than a fabricated timestamp.

## Deadline and feasibility

`makespan` is the maximum scheduled end; `deadline_slack = deadline - makespan`. Negative slack is a hard failure. If scheduling is incomplete, slack remains null.

Per-version feasibility uses no composite score:

- `infeasible`: at least one explicit hard violation, including parameter domain, safety/ethics denial or hard failure, equipment capability/model mismatch, sample/consumable shortage, residual material shortage, budget overrun, impossible resource window, or missed deadline.
- `conditionally_feasible`: no hard failure, but missing/unknown information, pending approval, procurement, external confirmation, qualitative condition, or another executable correction remains; enough timing exists to produce a schedule.
- `undetermined`: no hard failure, but unknown core timing/calendar prevents a complete actual schedule.
- `feasible`: all numeric checks and start conditions pass with no unresolved generated/manual condition. This still does not assert scientific effectiveness or substitute for formal approval.

Overall `feasibility` is the best version by the fixed severity order `feasible < conditionally_feasible < undetermined < infeasible`; it is not an average. Version selection, if requested, uses the case's transparent lexicographic priority among startable (`feasible` or `conditionally_feasible`) versions. Unknown comparison values sort last. The full ordering is retained for diagnosis; the first startable version is selected even if an earlier ordered version is infeasible. Only when no startable version exists does `selected_version` remain null. There is no subjective weighted score and no fabricated global optimum.

## Executable corrections and evidence

Every generated finding carries `action`, `owner`, `acceptance_criterion`, and `due_hours`. The action names the exact resource/parameter/step and the acceptance criterion is recheckable. Due hours come from a declared release, required-by, approval, or deadline value when available; otherwise null is retained.

Reports preserve citations with source, locator, and verbatim quote. In the formal workflow, every citation also names a UTF-8 `path` below `/app/work/evidence-root`; finalization resolves the path without allowing root escape, checks the quote after consecutive-whitespace normalization, and records the file SHA256 in `result.sources`. PDFs must first undergo real text extraction to page-marked UTF-8 text, with original page numbers retained in locators. Missing paths, false quotes, and escapes are validation errors. Materials missing pages, unknown lead times, missing budgets, and unclear equipment specifications remain separate `missing`/`unknown` conditions. `result.json.status` records contract/roster/evidence completeness independently of version feasibility.

## Validation errors versus audit findings

Malformed normalized input returns nonzero: unknown units, unit mismatches, cyclic DAG, unknown predecessor/resource, duplicate ids, negative durations/releases or explicit quantities, invalid intervals, overlapping availability windows, unsupported comparison, wrong contract value types/enums, or failed citation verification. `init` writes a partial result early; a failed finalization leaves/updates `result.json` with `status: partial` and an error message. Do not present artifacts from a failed run as a completed audit. Missing required contract data is different: valid arithmetic may finish with exit zero, honest placeholders, full missing paths, and `status: partial`.

Validly encoded scientific/resource failures return a completed audit with `infeasible` or another honest feasibility status. This distinction lets the caller fix data/schema errors without hiding genuine hard-constraint violations.

## Output set

`finalize` writes:

- `resource_ledger.md`: parameter, material, sample, equipment, and cost arithmetic;
- `schedule.csv`: one row per version/step with starts, ends, resources, and wait reasons;
- `calculations.json`: complete machine-readable arithmetic, calendars, critical path, citations, and schedule;
- `feasibility_report.md`: version statuses, critical-path comparison, executable corrections, and citations;
- `result.json`: case id, all original output-contract fields, sources, uncertainty, change record, run status, and separate feasibility.
