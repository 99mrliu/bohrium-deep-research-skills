# Normalized review schema

## 1. Files and boundaries

- `case.json` is the organizer's actual case. Read `case_id`, `output_contract`, optional `deadline_hours`, `units`, `compare_versions`, `comparison_priority`, and the actual task/material files. Do not infer a fact from a filename.
- The Agent writes one normalized review JSON from the actual materials. It is not a place to paste invented lab state, prices, approvals, or measured responses.
- `init` requires only the case and output directory. `finalize` requires the case, normalized review, and output directory.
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

`comparison_priority` also accepts `{ "field": "cost", "direction": "asc" }` entries. Supported fields are `feasibility`, `hard_failures`, `deadline_slack`, `cost`, and `version_id`. Comparison runs only when `compare_versions` is true. Unknown values sort last and the final `version_id` rule is a deterministic tie-breaker, not scientific preference.

## 3. Top-level normalized review fields

```json
{
  "case_id": "must exactly match case",
  "units": {"hour": "time", "sample": "count", "mL": "volume", "USD": "currency"},
  "contract_results": {"exact_output_field": "exactly typed value"},
  "sources": [{"source": "document id", "locator": "page/table/row", "quote": "verbatim text"}],
  "uncertainty": ["explicit unresolved limitation"],
  "change_record": [{"action": "normalize", "detail": "what changed and why"}],
  "versions": []
}
```

Every unit used anywhere must be declared in `case.units` or review `units`. Conflicting declarations and undeclared units are hard input errors. There is no automatic unit conversion. `hour` is mandatory because fields ending `_hours` and calendar endpoints are explicitly hours. Quantities compared with each other must use the identical unit symbol. A currency is also declared as a unit; mixed currencies are rejected rather than converted.

Every citation object requires non-empty `source`, `locator`, and `quote`. Keep page, table, row, section, or cell locators precise. Scenario documents establish only scenario contracts: they are not represented as actual vendor quotations, equipment reservations, regulatory approvals, or measured future results.

## 4. One independent version

```json
{
  "version_id": "unique string",
  "deadline_hours": "optional override",
  "qualitative_review": {},
  "citations": [{"source": "...", "locator": "...", "quote": "..."}],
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

The list fields may be empty only when that is the truthful normalized state. Missing core structures, malformed references, unknown units, negative durations, and cyclic DAGs are validation errors. A known quantitative violation is an audit finding, not a JSON syntax failure.

### 4.1 Seven-category qualitative review

`qualitative_review` must contain all seven keys, each mapped to a list:

1. `assumptions_variables`
2. `controls`
3. `equipment_materials`
4. `time_cost`
5. `parameter_ranges`
6. `risks_anomalies`
7. `ethics_safety`

Each entry requires `status`, `finding`, `evidence`, and `condition`. `finding` is non-empty text. `evidence` may be explanatory text, one citation object, or a list of citation objects. Empty category lists create missing-content conditions. `hard_fail` creates a hard failure; `fail`, `rejected`, or `denied` in `ethics_safety` is also a hard failure. `unknown`, `missing`, `conditional`, `pending`, and other-category `fail` create conditions. Quantitative passage never converts these entries to scientific validity or ethical approval.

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
  "availability_windows": [["0", "40"]],
  "booked_intervals": [["8", "10"]],
  "specifications": {
    "maximum_temperature": {"value": "50", "unit": "degC"}
  }
}
```

- `status` is `on_hand`, `external`, `purchase`, `unavailable`, or `unknown`; omission means `unknown`, never assumed on-hand. For a used resource, unavailable is a hard failure, purchase remains a procurement condition, external without `evidence` is a condition, and unknown is a condition.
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

### 4.4 Material demand, supply state, and lead time

```json
{
  "id": "reagent-A",
  "demand": {"value": "6", "unit": "mL"},
  "required_by_hours": "6",
  "supplies": [
    {"status": "on_hand", "value": "4", "unit": "mL"},
    {"status": "external", "value": "0", "unit": "mL", "evidence": "facility commitment F-2"},
    {"status": "purchase", "value": "2", "unit": "mL", "lead_time_hours": "5"},
    {"status": "unavailable", "value": "0", "unit": "mL"}
  ]
}
```

Supply status is exactly `on_hand`, `external`, `purchase`, or `unavailable`; the four totals remain separate. `available = on_hand + external`, the signed `demand_minus_available = demand - available` is retained, `gap_before_purchase = max(0, demand_minus_available)`, and `gap_after_purchase = max(0, gap_before_purchase - purchase)`. A positive residual gap is a hard material shortage. A gap covered only by purchase creates a procurement condition. External quantity without evidence creates a condition. Purchase lead time is not zero by implication: missing lead time is unknown, and a lead beyond `required_by_hours` is reported for rescheduling and subsequent deadline checking. Do not represent planned purchase as on-hand stock.

### 4.5 Samples, reserve, and per-sample consumable

```json
{
  "id": "primary-sample-set",
  "groups": 2,
  "samples_per_group": 4,
  "reserve_rate": "0.25",
  "sample_unit": "sample",
  "per_sample_usage": {"value": "2", "unit": "mL"},
  "available_samples": {"value": "10", "unit": "sample"},
  "available_consumable": {"value": "22", "unit": "mL"}
}
```

- `base_samples = groups × samples_per_group`.
- `required_samples = ceil(base_samples × (1 + reserve_rate))`; reserve rate is a fraction, not a percentage unless the Agent first normalizes an explicitly sourced percentage to a fraction.
- `consumable_required = required_samples × per_sample_usage`.
- Sample and consumable gaps are separately `max(0, required - available)` in their own declared units.
- A positive sample or consumable gap is a hard failure. Missing operands are unknown and never replaced with an estimate.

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

Every line requires explicit `quantity`, `unit_price`, and `fixed_cost` (use an explicit zero only when the scenario says there is no fixed fee). `line_total = quantity × unit_price + fixed_cost`; totals are Decimal sums. Missing operands remain unknown and make the total incomplete; no estimate is inserted. `budget` requires `amount` and `currency`. Missing budget is a condition. A complete total above budget is a hard failure. Different currencies are rejected.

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

Steps form a DAG. `predecessors` defaults to empty; `release_hours` defaults to zero for ordinary work; `resources` defaults to empty. Duration must be nonnegative and is measured in hours. Approval or procurement steps with a numeric duration but no `evidence` remain timing-unknown conditions; they are never automatically made zero. Procurement/approvals may instead be represented by `release_hours` when the actual materials support that constraint. Preserve the connection in narrative evidence.

### 4.8 Agent-supplied corrections

Optional `corrections` require `action`, `owner`, `acceptance_criterion`, and `due_hours`, with optional `code`, `message`, and `severity`. The engine also generates these fields for its own findings. `due_hours` may be null when no defensible due time exists; null is preferable to an invented date.

## 5. Output contract normalization

`contract_results` keys must exactly match the original `output_contract`. Supported contract shapes:

- list of names or `{name, type, required}` objects;
- object with JSON-Schema-like `properties` and `required`;
- object with `fields` as a list or mapping;
- object with `outputs` as a list or mapping;
- direct field-to-specification mapping.

Supported types are `string`, `number`, `integer`, `boolean`, `array`, `object`, `null`, or a list of these. Supplied values of the wrong type fail finalization. Missing values remain JSON `null`, are listed in `missing_contract_fields`, and make run `status` = `partial`. Common fields (`feasibility`, `versions`, `version_assessments`, `selected_version`, `recommendation`, `comparison`) can be mapped from computed results when not explicitly supplied. All original fields are also flattened into `result.json`; the original contract is retained as `output_contract`.

Run `status` (`success` or `partial`) describes execution/completeness only. A validation failure remains `partial` and includes an `error` field. `feasibility` and each version's `feasibility` are separate scientific-resource audit outcomes. If every version is infeasible or undetermined, `selected_version` is null even though diagnostic ordering is retained.
