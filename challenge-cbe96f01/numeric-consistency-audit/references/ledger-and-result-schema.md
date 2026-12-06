# Ledger and result schema

All files are UTF-8 JSON with one-based locations. The synthetic ledger is a complete working example.

## Evidence object

```json
{
  "source_id": "manuscript",
  "quote": "the exact verbatim source text",
  "locator": {
    "line_start": 6,
    "line_end": 6,
    "column_start": 1,
    "column_end": 58,
    "page": 1,
    "section": "Abstract"
  }
}
```

`source_id`, `quote`, and `locator` are required. For extracted text, `line_start` and `line_end` are required. Columns are optional as a pair and inclusive; when omitted, validation checks that the quote occurs within the selected line range. `page` and `section` are optional human locators. For PDF evidence without registered text, `page` is recommended and verification remains unresolved.

## Ledger top level

```json
{
  "schema_version": "1.0",
  "case_id": "matching case.json case_id",
  "measurements": [],
  "significance_assertions": [],
  "intervals": [],
  "sum_checks": [],
  "other_findings": [],
  "coverage": {},
  "uncertainties": [],
  "unchecked_items": [],
  "change_records": [],
  "recommendations": []
}
```

Optional custom top-level keys named by `case.output_contract`, such as `executive_summary` or `reviewer_note`, are carried into the result. Built-in result fields cannot be overridden by inconsistent ledger values.

## Measurement

```json
{
  "id": "response_abstract",
  "metric": "response_rate",
  "population": "analysis_population",
  "timepoint": "end_of_treatment",
  "location": "abstract",
  "value": 33.3,
  "unit": "percent",
  "reported_decimals": 1,
  "numerator": 30,
  "denominator": 90,
  "tolerance": {
    "absolute": 0.05,
    "unit": "percent",
    "rationale": "optional tightening only"
  },
  "evidence": {"source_id": "manuscript", "quote": "...", "locator": {"line_start": 6, "line_end": 6}}
}
```

Required: `id`, `metric`, `population`, `location`, numeric `value`, `unit`, nonnegative integer `reported_decimals`, and `evidence`. `timepoint` defaults to an empty string. `numerator` and `denominator` are optional together and trigger a derived percentage/proportion check. Explicit tolerance is optional and cannot exceed the default half-ULP tolerance.

Every pair sharing `(metric, population, timepoint)` receives a cross-location check after unit normalization. Keep semantically different quantities separate.

## Significance assertion

```json
{
  "id": "primary_significance",
  "metric": "improvement",
  "p_value": 0.08,
  "p_relation": "=",
  "alpha": 0.05,
  "claim": "significant",
  "evidence": {"source_id": "manuscript", "quote": "...", "locator": {"line_start": 7, "line_end": 7}}
}
```

`p_relation` is one of `=`, `<`, `<=`, `>`, `>=`. `claim` is `significant`, `not_significant`, or `indeterminate`. The result stores the logically expected claim and the exact comparison convention.

## Interval

```json
{
  "id": "response_ci",
  "metric": "response_rate",
  "estimate": 33.3,
  "lower": 35.0,
  "upper": 45.0,
  "unit": "percent",
  "confidence_level": 0.95,
  "reported_decimals": {"estimate": 1, "lower": 1, "upper": 1},
  "evidence": {"source_id": "manuscript", "quote": "...", "locator": {"line_start": 17, "line_end": 17}}
}
```

All three values use the same unit. `confidence_level` is optional metadata. `reported_decimals` may be one nonnegative integer applied to all three or an object with all three keys.

## Sum check

```json
{
  "id": "adverse_event_sum",
  "metric": "adverse_event_count",
  "unit": "events",
  "total": {"id": "ae_total", "value": 11, "reported_decimals": 0, "evidence": {}},
  "components": [
    {"id": "ae_mild", "value": 4, "reported_decimals": 0, "evidence": {}},
    {"id": "ae_moderate", "value": 6, "reported_decimals": 0, "evidence": {}}
  ],
  "tolerance": {"absolute": 0, "unit": "events", "rationale": "optional tightening"}
}
```

Each component and the total require IDs, numeric values, decimals, and evidence. Units are inherited from `unit`. Participant/event/count sums use exact zero default tolerance; continuous sums use accumulated half-ULP budgets. A check-level explicit tolerance may only tighten the applicable default budget.

## Other finding

```json
{
  "id": "F-AGENT-001",
  "facet": "methods_design",
  "issue_type": "factual_error",
  "severity": "major",
  "title": "Allocation description conflicts with randomization claim",
  "description": "Explain the issue without asserting unverified semantics.",
  "suggestion": "State the concrete correction or additional evidence required.",
  "dedupe_key": "method:allocation:alternation",
  "evidence": []
}
```

Allowed severity: `critical`, `major`, `minor`, `info`. `issue_type` is one of `factual_error`, `insufficient_evidence`, `normative_issue`, or `advisory`; `suggestion` is mandatory and must be specific to the finding. `other_findings` may use any of the six facets, but must not be used to bypass deterministic numeric checks.

## Coverage

```json
{
  "coverage": {
    "fact_checking": {"status": "covered", "rationale": "...", "source_ids": ["manuscript"]},
    "citation_support": {"status": "covered", "rationale": "...", "source_ids": ["manuscript"]},
    "methods_design": {"status": "covered", "rationale": "...", "source_ids": ["manuscript"]},
    "statistical_reporting": {"status": "covered", "rationale": "...", "source_ids": ["manuscript"]},
    "argument_chain": {"status": "covered", "rationale": "...", "source_ids": ["manuscript"]},
    "academic_integrity": {"status": "covered", "rationale": "...", "source_ids": ["manuscript"]}
  }
}
```

Allowed statuses are `covered`, `partial`, `unchecked`, and `not_applicable`. `not_applicable` needs a substantive rationale. The result augments each entry with executed-check and finding IDs.

## Result and dynamic output contract

`result.json` includes:

- `schema_version`, `case_id`, `status`, and original `output_contract`.
- Every field named by the original `case.output_contract`, dynamically preserved from the ledger or safely filled by type/default.
- `findings`, `sources`, `uncertainties`, `unchecked_items`, `coverage`, `change_records`, `run_log`, and `qc`.
- `numeric_recompute` with counts and every check, including `formula`, `inputs`, `tolerance`, and `rounding`.
- `executive_summary`, `recommendations`, and deterministic summary counts.

A contract entry may be a schema-like object with `type` (`string`, `array`, `object`, `boolean`, `number`, or `null`) and optional `default`, or a shorthand type string. Custom missing fields use the declared default; otherwise arrays/objects/strings receive empty values, booleans false, and numbers/null `null`. This is a completeness aid, not permission to leave required analytical content empty: QC still checks the standard audit fields.

`qc.json` contains gate results, duplicates, hard errors, and unverified evidence. `status` is `complete` only when all QC gates pass. `report.md` renders the same findings and recomputation traces; it is not a substitute for machine-readable results.
