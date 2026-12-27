# Normalized review schema

## 1. Files and boundaries

- `case.json` is the organizer's actual case. Read `case_id`, `output_contract`, optional `deadline_hours`, `units`, `compare_versions`, `comparison_priority`, and the actual task/material files. Do not infer a fact from a filename.
- The Agent writes one normalized review JSON from the actual materials. It is not a place to paste invented lab state, prices, approvals, or measured responses.
- `init` requires only the case and output directory. `finalize` requires the case, normalized review, and output directory; the formal workflow also always passes `--input-root /app/work/evidence-root` for citation verification. Actual materials are copied there without writing to `/input`.
- Every version is independent. Never reuse a predecessor's calendar, stock, sample count, approval, or parameter silently.
- All numbers must be JSON numbers or decimal strings. JSON floats are parsed directly as `Decimal`; binary floating-point summation is not used. `NaN` and infinities are rejected.

## 2. Top-level case fields

```json
{
  "case_id": "required string",
  "deadline_hours": "optional decimal",
  "units": {"hour": "time", "mL": "volume"},
  "compare_versions": true,
  "comparison_priority": ["feasibility", "hard_failures", "deadline_slack", "cost", "version_id"],
  "output_contract": {}
}
```

`comparison_priority` also accepts `{ "field": "cost", "direction": "asc" }` entries. Supported fields are `feasibility`, `hard_failures`, `deadline_slack`, `cost`, and `version_id`. Comparison runs only when `compare_versions` is true. Unknown values sort last. Diagnostic ordering is retained, but selection is the first **startable** (`feasible` or `conditionally_feasible`) version in that ordering; an infeasible version is never recommended merely because a custom priority puts it first.

## 3. Top-level normalized review fields

```json
{
  "case_id": "must exactly match case",
  "units": {"hour": "time", "sample": "count", "mL": "volume", "USD": "currency"},
  "contract_results": {"exact_output_field": "exactly typed value"},
  "sources": [{"source": "document id", "path": "materials/document.txt", "locator": "page/table/row", "quote": "verbatim text"}],
  "uncertainty": ["explicit unresolved limitation"],
  "change_record": [{"action": "normalize", "detail": "what changed and why"}],
  "versions": []
}
```

Every unit used anywhere must be declared in `case.units` or review `units`. Conflicting declarations and undeclared units are hard input errors. There is no automatic unit conversion. `hour` is mandatory because fields ending `_hours` and calendar endpoints are explicitly hours. Quantities compared with each other must use the identical unit symbol. A currency is also declared as a unit; mixed currencies are rejected rather than converted.

Every citation object requires non-empty `source`, `locator`, and `quote`; with `--input-root` it also requires `path`. Resolve `path` below the supplied root (absolute paths must also remain inside it), read strict UTF-8 text, and match the verbatim quote after normalizing consecutive whitespace. Missing paths, files, quote mismatches, and root escapes are validation errors. Verified `result.sources` entries retain `path` and gain `sha256`. Keep page, table, row, section, or cell locators precise. For PDFs, perform actual text extraction first, save page-marked UTF-8 text below the evidence root, cite that extracted path, and record the original page in `locator`; never claim a quote from unextracted PDF bytes. Scenario documents establish only scenario contracts: they are not represented as actual vendor quotations, equipment reservations, regulatory approvals, or measured future responses.

## 4. One independent version

```json
{
  "version_id": "unique string",
  "deadline_hours": "optional override",
  "qualitative_review": {},
  "citations": [{"source": "...", "path": "materials/document.txt", "locator": "...", "quote": "..."}],
  "parameters": [],
  "parameter_constraints": [],
  "resources": [],
  "equipment_requirements": [],
  "materials": [],
  "samples": [],
  "costs": [],
  "budget": {"amount": "1000", "currency": "USD"},
  "approvals": [],
  "steps": [],
  "corrections": []
}
```

The list fields may be empty only when that is the truthful normalized state. Missing core structures, malformed references, unknown units, negative durations/releases/explicit quantities, and cyclic DAGs are validation errors. A known quantitative violation is an audit finding, not a JSON syntax failure.

### 4.1 Seven-category qualitative review

`qualitative_review` must contain all seven keys, each mapped to a list:

1. `assumptions_variables`
2. `controls`
3. `equipment_materials`
4. `time_cost`
5. `parameter_ranges`
6. `risks_anomalies`
7. `ethics_safety`

Each entry requires non-empty `status`, `finding`, `evidence`, and `condition`. `evidence` may be a citation object or a non-empty citation list; explanatory text is accepted only as an unverified condition and cannot satisfy located-evidence coverage. Empty category lists create missing-content conditions. `hard_fail` creates a hard failure; `fail`, `rejected`, or `denied` in `ethics_safety` is also a hard failure. `unknown`, `missing`, `conditional`, `pending`, and other-category `fail` create conditions. Quantitative passage never converts these entries to scientific validity or ethical approval. `qualitative_coverage` records entry and located-citation counts for every category.

### 4.2 Finite parameter domains and coupled constraints

```json
{
  "name": "temperature",
  "proposed_value": "37",
  "unit": "degC",
  "allowed": ["35", "37", "39"],
  "min": "35",
  "max": "39",
  "tolerance": {"value": "0.5", "unit": "degC", "source": "SOP-7 table 2"}
}
```

`allowed`, `min`, and `max` are optional but, when supplied by the case, must be normalized and enforced. `allowed` values use the parameter unit. Tolerance requires a source and the same unit; its origin is not inferred. A missing proposed value is unknown. Allowed-set or bound violation is a hard failure.

Cross-parameter constraints are deliberately simple and explicit:

```json
{"left": "temperature", "operator": "<=", "right": "maximum_temperature",
 "multiplier": "1", "offset": "0"}
```

Alternatively use `right_value` and optional `right_unit` instead of `right`. Operators are `<`, `<=`, `==`, `>=`, `>`. The comparison is `left operator (right × multiplier + offset)`. Both sides must use the same unit. False is a hard failure; an unavailable operand is unknown. More complex expressions must be decomposed and explained by the Agent, not evaluated as arbitrary code.

### 4.3 Resources and equipment capability

```json
{
  "id": "incubator-1",
  "kind": "equipment",
  "status": "on_hand",
  "model": "Model-X",
  "capacity": 1,
  "available_from_hours": "0",
  "availability_windows": [["0", "40"]],
  "booked_intervals": [["8", "10"]],
  "specifications": {
    "maximum_temperature": {"value": "50", "unit": "degC"}
  }
}
```

- `status` is `on_hand`, `external`, `purchase`, `unavailable`, or `unknown`; omission means `unknown`, never assumed on-hand. For a used resource, unavailable is a hard failure, purchase remains a procurement condition, external without `evidence` is a condition, and unknown is a condition.
- `available_from_hours` is an optional nonnegative release floor. It is required for a used external/purchase resource; missing release timing is a condition. The scheduler never starts a requiring step before this floor.
- `capacity` is a positive integer and defaults to 1. A booking blocks the whole resource.
- Availability windows and bookings are half-open `[start_hours, end_hours)`, with finite nonnegative starts and positive lengths.
- `availability_windows: null` or omission means unknown calendar. An explicit empty list means no availability. Overlapping availability windows are validation errors, not silently merged data.
- Booked intervals may overlap; their union effectively blocks capacity. Calendar/booking facts require source support in the Agent's review evidence.

```json
{
  "step_id": "incubate",
  "resource_id": "incubator-1",
  "required_model": "Model-X",
  "capability": "maximum_temperature",
  "value": "37",
  "unit": "degC",
  "comparison": ">="
}
```

The resource specification must be `{value, unit}` under the named capability. Numeric comparison uses the same operator set as parameters. A failed capability is a hard failure; an absent specification is unknown. A different model never defaults to equivalent. Exact model matching is supported; equivalence requires a separate explicit decision and evidence, not an assumed match.

### 4.4 Material demand, supply state, lead time, and consuming steps

```json
{
  "id": "reagent-A",
  "demand": {"value": "6", "unit": "mL"},
  "required_by_hours": "6",
  "required_for_steps": ["prepare"],
  "supplies": [
    {"status": "on_hand", "value": "4", "unit": "mL"},
    {"status": "external", "value": "0", "unit": "mL", "evidence": "facility commitment F-2"},
    {"status": "purchase", "value": "2", "unit": "mL", "lead_time_hours": "5"},
    {"status": "unavailable", "value": "0", "unit": "mL"}
  ]
}
```

Supply status is exactly `on_hand`, `external`, `purchase`, or `unavailable`; the four totals remain separate. Explicit demand and supply quantities must be nonnegative. `available = on_hand + external`, the signed `demand_minus_available = demand - available` is retained, `gap_before_purchase = max(0, demand_minus_available)`, and `gap_after_purchase = max(0, gap_before_purchase - purchase)`. These identities apply only where the relevant quantities are complete: an unknown on-hand/external quantity makes availability and demand balance unknown, and an unknown purchase quantity makes the post-purchase residual unknown unless the pre-purchase gap is already zero. Missing quantities are never silently treated as zero and cannot by themselves prove a hard shortage. A determined positive residual gap is a hard material shortage. A gap covered only by known purchase quantity creates a procurement condition. External quantity without evidence creates a condition. Purchase lead time is not zero by implication: missing lead time is unknown, and a lead beyond `required_by_hours` is reported for rescheduling and subsequent deadline checking. Do not represent planned purchase as on-hand stock.

`required_for_steps` lists the actual consuming step ids. When purchase is needed, its lead time becomes a release floor for those steps. A needed positive external supply uses `available_from_hours` as its release floor. The floor is combined with step release, predecessor completion, resource calendars, bookings, and capacity. Timed supply without consuming-step links leaves the schedule unknown; unknown required release leaves the linked steps unscheduled. Unneeded purchase/external quantity does not delay the plan.

`required_by_hours` is the latest permitted start of each linked consuming step. After scheduling, any actual linked start later than this value is a hard `material_required_by_missed` finding. An explicit required-by value without consuming-step links cannot be verified and leaves the schedule unknown.

### 4.5 Samples, reserve or attrition, replicates, and consumable

Reserve-based synthetic schema example:

```json
{
  "id": "primary-sample-set",
  "groups": 2,
  "samples_per_group": 4,
  "reserve_rate": "0.25",
  "technical_replicates": 1,
  "sample_unit": "sample",
  "per_sample_usage": {"value": "2", "unit": "mL"},
  "available_samples": {"value": "10", "unit": "sample"},
  "available_consumable": {"value": "22", "unit": "mL"}
}
```

- `base_samples = groups × samples_per_group`.
- Original behavior is unchanged: `required_samples = ceil(base_samples × (1 + reserve_rate))`; reserve defaults to zero and must be nonnegative. A rate is a fraction, not a percentage unless the Agent first normalizes an explicitly sourced percentage.
- Alternatively, supply `attrition_rate` with `0 <= rate < 1` and no `reserve_rate`: `required_samples = ceil(base_samples / (1 - attrition_rate))`. The two rate fields are mutually exclusive.
- Optional `technical_replicates` is a positive integer and defaults to 1. It does not multiply the eligible sample count; `consumable_required = required_samples × technical_replicates × per_sample_usage`.
- Sample and consumable gaps are separately `max(0, required - available)` in their own declared units. Group counts, available quantities, and per-sample usage must be nonnegative.
- Every determined positive sample or consumable gap is independently a hard failure; an unknown other operand never downgrades that known shortage. Missing operands additionally remain unknown and are never replaced with an estimate.

### 4.6 Cost and budget

```json
{
  "id": "reagent-A-order",
  "quantity": "2",
  "unit_price": "40",
  "fixed_cost": "20",
  "currency": "USD",
  "source": "Scenario procurement table, row 3"
}
```

Every line requires explicit nonnegative `quantity`, `unit_price`, and `fixed_cost` (use an explicit zero only when the scenario says there is no fixed fee). Negative amounts are validation errors. `line_total = quantity × unit_price + fixed_cost`; totals are Decimal sums. Missing operands remain unknown and make the total incomplete; no estimate is inserted. `budget` requires a nonnegative `amount` and `currency`. Missing budget is a condition. A complete total above budget is a hard failure. Because all cost amounts are nonnegative, known complete lines are a lower bound: if that lower bound already exceeds budget, the overrun is hard even when another line is incomplete. Different currencies are rejected.

### 4.7 Approvals, procurement, and steps

`approvals` entries contain `id`, `status`, optional `evidence`, and optional `due_hours`. `approved` without evidence is still a condition. `denied`, `rejected`, `expired`, and `failed` are hard failures. Pending, missing, or unknown approval is a condition. No wording in this Skill constitutes approval.

```json
{
  "id": "assay",
  "kind": "work",
  "duration_hours": "4",
  "predecessors": ["prepare"],
  "release_hours": "5",
  "resources": [{"resource_id": "reader-1", "units": 1}],
  "evidence": "optional source locator"
}
```

Steps form a DAG. `predecessors` defaults to empty; `release_hours` defaults to zero for ordinary work; `resources` defaults to empty. Duration must be nonnegative and is measured in hours. Approval or procurement steps with a numeric duration but no `evidence` remain timing-unknown conditions; they are never automatically made zero. Procurement/approvals may instead be represented by `release_hours` when the actual materials support that constraint. Preserve the connection in narrative evidence. A zero-duration step does not require an unknown resource calendar.

### 4.8 Agent-supplied corrections

Optional `corrections` require non-empty string `action`, `owner`, and `acceptance_criterion`, plus `due_hours`, with optional `code`, `message`, and `severity`. `severity` must be exactly `condition` or `hard_fail`; any other value is a validation error, never silently ignored. The engine also generates these fields for its own findings. `due_hours` may be null when no defensible due time exists; null is preferable to an invented date.

## 5. Output contract normalization

`contract_results` keys must exactly match the original `output_contract`; unknown keys are rejected rather than silently ignored. Supported contract shapes:

- list of names or `{name, type, required}` objects;
- object with JSON-Schema-like `properties` and `required`;
- object with `fields` as a list or mapping;
- object with `outputs` as a list or mapping;
- direct field-to-specification mapping.

Supported types are `string`, `number`, `integer`, `boolean`, `array`, `object`, `null`, or a list of these. Validation recurses through object `properties`/`required` and array `items`, and enforces `enum` and finite common JSON types. A nullable null requires `type` containing `null`, `nullable: true`, `type: null`, or an enum containing null. Supplied values of the wrong type fail finalization with nonzero. Missing optional (`required: false` or omitted from a JSON-Schema-style required list) fields remain null without making the run partial. A missing required nested field gets an honest null/object/array placeholder as appropriate, its complete path (for example `contract_results.review.rows[0].ratio`) is listed in `missing_contract_fields`, and run status is partial. Unknown scalar values are never replaced with invented numbers or text.

Explicit `contract_results` values take precedence over automatic mappings, except that runtime-reserved `case_id`, `status`, `sources`, `uncertainty`, and `change_record` always come from the actual run and never enter the missing list. After recursive validation, flattened top-level contract fields retain those same validated values; diagnostic `feasibility`, `version_assessments`, `selected_version`, `comparison`, `artifacts`, and `missing_contract_fields` are added only when they are not contract fields, so diagnostics cannot overwrite an explicit or automatically mapped contract value. The usual nested `contract_results` mirror is retained for compatibility; if that name is contractual, the internal mirror adds leading underscores until it is unique. Failure diagnostics likewise preserve a contractual `error` field by placing the actual runtime error under the first unused underscore-prefixed key. Safe automatic mappings include:

- `feasibility`, `versions`, `version_assessments`, `selected_version`, `selected_plan_id`, `recommended_version`, `recommendation`, and `comparison`;
- `plan_verdicts`, `verdicts`, and `feasibility_by_version` as version-id-to-status objects;
- `conditions`, `start_conditions`, and `confirmation_items` as actual issue lists with `version_id` attached;
- `summary`, `review_summary`, and `feasibility_summary` as deterministic status text;
- `review_complete` as a boolean reflecting contract completeness;
- `resource_ledger`, `schedule`, `calculations`, and `feasibility_report` as their output filenames.

Automatic mapped numbers in `result.json` are JSON integers or finite floats, never Decimal strings. Exact arithmetic remains Decimal and `calculations.json` intentionally retains Decimal strings as its exact ledger. All original contract fields are flattened into `result.json`; the original contract is retained as `output_contract`.

Run `status` (`success` or `partial`) describes execution/completeness only. Success requires a complete contract, a complete actual case version roster, and every requested citation verification; an infeasible version can still belong to a successful run. A validation failure remains `partial` and includes an error field. `feasibility` and each version's `feasibility` are separate scientific-resource audit outcomes. If every version is infeasible or undetermined, selection/recommendation stays null and diagnostic ordering is retained; an infeasible version is never recommended.
