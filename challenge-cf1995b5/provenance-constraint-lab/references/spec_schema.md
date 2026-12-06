# plan_spec.json authoring contract

The spec is an agent-authored scientific plan, not a case answer preloaded in the Skill. Use the generated `plan_spec.template.json`, actual extracted materials, and the canonical case. Every string below is required unless marked optional. Arrays must be nonempty where the compiler says so.

## Top level

```json
{
  "schema_version": "1.0",
  "plan_id": "unique plan version",
  "title": "plan title",
  "research_goal": {"statement": "...", "evidence": ["..."]},
  "selected_parameters": {"declared_parameter_name": "value"},
  "scientific_plan": {},
  "total_cost": "exact Decimal string",
  "est_days": "exact Decimal string, serial sum of steps",
  "sources": [
    {"source_id": "SRC_FROM_CATALOG", "role": "external_material", "evidence_ids": ["Q_UNIQUE"], "note": "actual source description"},
    {"source_id": "case.json", "role": "case_contract_only", "evidence_ids": ["C_UNIQUE"], "note": "not external scientific evidence"},
    {"source_id": "assumption_registry", "role": "explicit_assumption", "evidence_ids": ["A_UNIQUE"], "note": "unconfirmed"}
  ],
  "evidence": {},
  "candidate_revision_decisions": [],
  "uncertainty": [],
  "change_log": [],
  "confirmation_items": []
}
```

`selected_parameters` must contain every canonical `parameter_domains` key and no unknown key. Range values must be finite Decimal-compatible values exactly on `min+n*step`; enum values must be members of `values`. Preserve the case unit in prose/artifacts.

`sources`, `uncertainty`, and `change_log` must be nonempty arrays. Source records are compact groups: every evidence ID must occur exactly once, its role must match its evidence type, and an `external_material` record's `source_id` must equal the catalog ID of all quotes in that group. Case sources use `case_contract_only`; assumptions use `explicit_assumption`. These records make the agent's source inventory explicit while the evidence registry carries actual verification details.

## Scientific plan sections

### Hypotheses

Each item needs `id`, `statement`, `falsification`, `evidence`. A falsification is an observable future result that would reject the hypothesis, not “if the experiment fails”. Do not write a predicted response as measured.

### Variables

`variables.independent`, `.dependent`, and `.controlled` are each nonempty arrays. Each variable requires:

- `name`: machine- or record-stable name;
- `operational_definition`: exactly how the condition/value or derived response is defined;
- `measurement`: instrument/log/calculation and where the observation is recorded;
- `unit`: real declared unit, `category`, or an honestly instrument-defined unit;
- `evidence`: admitted IDs.

A controlled variable should explain the fixed condition. If lot, calibration, operator, environment, or batch behavior is unknown, state the control as an assumption and request confirmation instead of claiming it was controlled.

### Controls and confounders

Each control requires `id/type/purpose/confounders_excluded/procedure/evidence`. `confounders_excluded` must be a nonempty list. Use controls that match the claim (blank, positive/negative process, fixed-setting, dose/reference as relevant); do not invent a positive control that has no resource or basis.

Each confounder requires `name/effect/excluded_by/evidence`. `excluded_by` must name a declared control. “Excluded” is a design intention, not proof that an effect size was measured.

### Steps and exact plan accounting

Each step requires:

```json
{
  "id": "S1",
  "action": "observable operation",
  "resources": ["declared equipment_materials ID"],
  "parameters": {"parameter": "value"},
  "duration_days": "0.02",
  "cost_items": [
    {"item": "allocation name", "unit_price": "10", "quantity": "1", "subtotal": "10", "unit": "contract currency"}
  ],
  "records": ["run_log.field"],
  "evidence": ["..."]
}
```

All resources must be declared in `equipment_materials`. Each step's parameters override the same-named selected parameters, and the effective settings must also satisfy every canonical domain. Every item subtotal must equal the exact Decimal product. The compiler sums corrected step products and durations; `spec.total_cost` and `spec.est_days` must equal those sums. It checks the revised plan against `resource_contract.budget_cap/deadline_days`. This is deliberately a serial accounting model, not a scheduler, queue model, booking, Gantt chart, or scientific time prediction.

### Equipment and materials

Each item requires `id/kind/name/specification/replaceability/evidence`:

```json
{
  "replaceability": {
    "replaceable": false,
    "constraints": "what must be demonstrated before substitution",
    "alternatives": []
  },
  "contract_resource_id": "optional actual case resource ID"
}
```

If `contract_resource_id` is present, it must resolve to an `id` in `resource_contract.equipment`, `.reagents`, or `.resources`. Specifications must be supported by a material quote or exact pointer; otherwise they are assumptions. Unknown model/range/lot/calibration/safety information stays unknown.

### Acceptance and risks

Acceptance criteria require `id/metric/operator/threshold/unit/measurement/evidence`. The threshold must be explicitly sourced or labeled as an assumption; do not manufacture a literature limit.

Risks require `id/risk/observable_trigger/stop_condition/revision/evidence`. The trigger must be observable in a named record or review, the stop must prevent silent continuation, and the revision must preserve the failed record.

## Evidence registry

### Material quote

```json
{
  "id": "Q_UNIQUE",
  "source_id": "SRC_FROM_CATALOG",
  "claim": "only what this exact text supports",
  "quote": "verbatim text; whitespace may differ"
}
```

Both source and quote are normalized as `re.sub(r"\s+", " ", text).strip()`. Matching remains verbatim: no paraphrase, punctuation change, translation, or numeric alteration. All matches are reported. Raw offsets are zero-based and `raw_end` exclusive. Lines are one-based. PDF `page_*_if_formfeed_delimited` counts form feeds in `pdftotext` output, not publisher page labels.

### Case JSON pointer

```json
{
  "id": "C_UNIQUE",
  "pointer": "/candidate_plans/0/total_cost",
  "expected": "15",
  "claim": "original candidate declared total"
}
```

`expected` is mandatory and may be null only when null is expected. Objects/arrays are compared recursively with strict JSON types; booleans never equal numbers. Pointers establish case/contract provenance, not independent scientific validation.

### Assumption and confirmation

```json
{
  "id": "A_UNIQUE",
  "statement": "explicit unsupported planning assumption",
  "rationale": "why needed and what is unknown",
  "confirmation_item": "CI_EXISTING"
}
```

Every assumption must point to a confirmation item. Confirmation items require unique `id`, plus `owner/item/reason`. Assumptions are admitted only as labeled unconfirmed content, never as verified quotes.

## Candidate revision decisions

One decision per valid candidate `version` is required:

```json
{
  "candidate_version": "C1",
  "action": "exact_arithmetic_correction",
  "rationale": "what changes and what remains unresolved",
  "changes": [
    {"case_pointer": "/candidate_plans/0/total_cost", "from": "15", "to": "16.4", "kind": "exact_arithmetic_correction"}
  ],
  "evidence": ["C_RELEVANT_POINTER"]
}
```

Allowed actions:

- `retain`: no candidate issues;
- `exact_arithmetic_correction`: arithmetic findings only;
- `nearest_valid_grid_repair`: parameter-domain findings only;
- `mixed_exact_and_grid_repair`: arithmetic plus domain findings, with no blocking budget/deadline violation;
- `reject`: required for malformed candidates and all over-budget/over-deadline candidates; also permitted for other flawed candidates.

The compiler-generated `candidate_audit.json` is the authoritative mechanical proposal. For a mechanical action, author `changes` must cover exactly every applicable deterministic correction/repair, including matching `case_pointer/from/to`; extra or omitted changes fail. `reject` and `retain` leave `changes` empty while retaining every original and recomputed violation.

## Result semantics

The compiler maps common required fields (`revised_plan`, `candidate_assessment`, `validation`, `status`, `uncertainty`, `sources`, `change_log`, `confirmation_items`, etc.) to real artifacts. An unrecognized organizer field remains present with `partial=true` and a reason. A complete result requires:

1. no validation errors;
2. all required dynamic fields mapped;
3. complete scientific sections and decisions;
4. real PNG plus SVG rendering.

No outcome status grants scientific or safety approval.
