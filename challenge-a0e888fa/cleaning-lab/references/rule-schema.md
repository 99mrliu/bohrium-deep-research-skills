# Explicit generic rule schema

Rules are external JSON. JSON object insertion order is significant for `columns`; names alone never supply semantics. The cleaner and independent verifier reject omitted, contradictory, or unsupported executable semantics rather than infer them.

## `columns`

`columns` is a nonempty object. Its keys must exactly equal the arbitrary CSV header in the same order. Each value declares `type: "string"`, `"decimal"`, or `"datetime"`. No `role` member or role/name equality is required. String and datetime specifications contain only `type`; decimal specifications contain `type` plus any of the following optional members.

Source names may not collide with `row_id`, `normalized_key`, `duplicate_status`, or any generated decimal status/conversion/QC column.

### Decimal `missing_tokens`

An optional object maps exact, case-sensitive tokens to arbitrary nonempty reason strings. Matching is against the decimal cell after surrounding whitespace is stripped. Token keys are inherently disjoint within a column; separate columns have independent vocabularies. The empty token may be declared explicitly. An undeclared blank is not silently treated as missing and therefore fails decimal parsing.

A matched cell has an empty cleaned decimal value, its exact reason in `<column>__status`, `not_applicable` conversion/QC states, and no conversion or range test. Different tokens may share a reason. Zero has no special missing meaning unless token `"0"` is explicitly declared; otherwise every finite numeric zero is observed.

### Decimal `conversion`

Optional form:

```json
{
  "from_unit": "arbitrary source label",
  "to_unit": "arbitrary target label",
  "multiplier": "0.001",
  "unit_column": "optional declared string column"
}
```

`from_unit`, `to_unit`, and decimal-string `multiplier` are required. The multiplier must be finite. Arithmetic uses `Decimal` with enough precision for the exact significant-digit product; fixed-point output preserves exact trailing zeros and performs no rounding call.

- Without `unit_column`, every observed value is multiplied. `from_unit`/`to_unit` remain explicit rule metadata; no unit cell is changed.
- With `unit_column`, a raw unit exactly equal to `from_unit` is multiplied and the cleaned unit becomes `to_unit`; a raw unit exactly equal to `to_unit` is accepted without multiplication. Other units on observed cells fail. Unit matching is exact and is not trimmed or casefolded.
- Missing cells are never converted and leave unit cells unchanged.
- Multiple decimal columns may have independent conversions. A shared unit column is supported only when all conversions applicable to a row agree on one target.

`__conversion` is `converted`, `unchanged` (already target), `not_configured` (observed with no conversion object), or `not_applicable` (missing).

### Decimal `ranges`

Optional form; either range and either bound may be omitted:

```json
{
  "physical": {"min": "0", "max": "100"},
  "qc": {"min": "0"}
}
```

All bounds are finite decimal strings. If both are present, `min <= max`. Bounds are inclusive and evaluated on the converted observed decimal. Strictly outside adds `physical_out_of_range` or `qc_out_of_range`. `<column>__qc` joins flags in physical-then-QC order, is `pass` for an unflagged observed value, and is `not_applicable` for missing. No unit or bound is hardcoded.

## `duplicates`

The object must contain exactly:

```json
{
  "key_columns": ["any declared column"],
  "payload_columns": ["any declared column"],
  "normalization": ["trim", "NFKC", "casefold"],
  "keep": "earliest_source_row",
  "exact_payload": "archive",
  "conflicting": "quarantine_retain_all"
}
```

Both column arrays are nonempty, have no duplicate entries, and reference declared columns. Key normalization is exactly trim → NFKC → casefold. `normalized_key` is the compact JSON array of those normalized components, avoiding delimiter ambiguity. Payload equality compares original raw strings, not cleaned values.

Statuses are `unique` for a singleton, `kept` for the earliest member of an all-exact multirow group, `exact_duplicate_archived` for each redundant member, and `conflict_quarantined` for every member of a mixed-payload group. Archived rows are excluded from cleaned. All conflict rows remain in cleaned and are copied to quarantine.

## Generated columns and ledgers

The output CSV header is all source columns, then `row_id`, `normalized_key`, `duplicate_status`, then `<decimal>__status`, `<decimal>__conversion`, `<decimal>__qc` for each decimal column in rules order. `row_id` is `r000001`, etc., in input data order; ledger `source_row_number` includes the header, so the first data row is line 2.

There is one cell event per original source cell in row/column order. Decimal actions are `missing:<reason>`, `unit_conversion`, or `decimal_normalization`. A changed unit cell has `unit_conversion`; unchanged key columns have `key_normalized_separately`; other unchanged cells have `unchanged`. Events include before/after values, status, conversion, QC flags, normalized key for key columns, and final duplicate status. Thus all measurement columns and archived rows remain auditable even though archived rows are not in cleaned.

## Case, hash, and output contract

The optional case is an object with nonempty `case_id`, optional 64-hex `input_sha256`, and `output_contract` (default `{}`). Supported contract examples are equivalent ways to request fields:

```json
{"cleaned_csv": {"default": null}, "unknown_x": {"default": null}}
{"fields": ["cleaned_csv", "unknown_x"]}
{"fields": [{"field": "cleaned_csv", "default": null}, {"field": "unknown_x"}]}
{"properties": {"cleaned_csv": {"default": null}, "unknown_x": {}}}
```

A direct single `{ "field": "cleaned_csv", "default": null }` and list entries using `name` instead of `field` are also accepted. Map keys are field names; an entry's explicit `field`/`name`, when present, takes precedence. Duplicate names and ambiguous simultaneous `fields` + `properties` fail.

Known mappings are `cleaned_csv`, `cell_ledger`, `row_ledger`, `duplicate_archive`, `quarantine`, `quality_report_json`, `quality_report_md`, `run_manifest`, `result`, and `verification` to their corresponding filenames. Requested known fields appear at top level in early/final `result.json`; unknown fields are `null` and listed in `unmapped_output_contract_fields`. Defaults never supply artifact paths or make an unknown field non-null. Operational status and case ID remain runtime-controlled.

## Result evidence and status

`result.json` retains `sources`, `uncertainty`, `changes`, `artifact_sha256`, `review_items`, and the raw `output_contract`. `run_manifest.json` retains the same source/change/uncertainty evidence and hashes the seven data/report artifacts; `result.json` additionally hashes the manifest. Result and verification cannot be included in the manifest's pre-verification hash set without self-reference.

`success` means no unresolved conflict rows, QC-flagged cells, or unmapped fields. `partial` means usable outputs have any such review item. `failed` means a processing error or any independent-verifier mismatch. Exact duplicate archiving alone does not force partial.
