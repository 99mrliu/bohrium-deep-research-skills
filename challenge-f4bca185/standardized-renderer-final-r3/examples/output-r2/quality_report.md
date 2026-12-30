# Transactional quality report

- case_id: `synthetic-standardized-renderer-r2`
- status: **success**
- rows: 12; changes: 32; unresolved review items: 7
- notice: Synthetic regression fixture only; not a real paper or official answer.

## Machine-readable postcondition gates

| Gate | Status | Checked / errors |
|---|---|---|
| row_conservation | pass | checked=12; errors=[] |
| raw_immutable | pass | checked=12; errors=[] |
| conversion_recompute | pass | checked=8; errors=[] |
| no_cross_context_merge | pass | checked=see quality_gates.json; errors=[] |
| csv_json_consistency | pass | checked=12; errors=[] |
| output_contract_coverage | pass | checked=see quality_gates.json; errors=[] |
| rulebook_integrity | pass | checked=see quality_gates.json; errors=[] |
| source_coverage | pass | checked=see quality_gates.json; errors=[] |
| artifact_hash | pass | checked=see quality_gates.json; errors=[] |

Artifact hashes are recorded in result.json for every listed artifact except result.json itself (self-hash is impossible).
The artifact_hash gate also fixes hashes for the four core data artifacts in quality_gates.json.

## Cleaned rows (same final row object as CSV/JSON)

| row_id | entity | property | raw value | value | min | max | unit | numeric status | duplicate status | anomalies |
|---|---|---|---|---:|---:|---:|---|---|---|---|
| R000001 | Synthetic solution | concentration | 2 μg/L | 0.002 |  |  | mg/L | converted | exact_group_representative | [] |
| R000002 | Synthetic catalyst | molar_energy | 1.5 kJ mol⁻¹ | 1.5 |  |  | kJ/mol | converted | unique | [] |
| R000003 | Synthetic alloy | temperature | -20–-10 °C |  | 253.15 | 263.15 | K | converted_interval | unique | [] |
| R000004 | Synthetic assay | status | PASSED |  |  |  |  | typed_categorical | unique | [] |
| R000005 | Synthetic assay | status | rejected |  |  |  |  | typed_categorical | unique | [] |
| R000006 | Synthetic assay | status | maybe |  |  |  |  | missing_value | unique | ["INVALID_BOOLEAN","INVALID_ALLOWED_VALUE"] |
| R000007 | Synthetic sample | mass | 250 mg | 0.00025 |  |  | kg | converted | unique | [] |
| R000008 | Synthetic check | validated | yes |  |  |  |  | typed_boolean | unique | [] |
| R000009 | Synthetic solution | concentration | 0.002 mg/L | 0.002 |  |  | mg/L | converted | exact_duplicate_candidate | [] |
| R000010 | Synthetic solution | concentration | 3 mg/L | 3 |  |  | mg/L | converted | unique | [] |
| R000011 | Synthetic reaction | yield | 120 % | 1.2 |  |  | fraction | converted | unique | ["OUT_OF_RANGE"] |
| R000012 | Synthetic measurement | temperature | ≈25 °C | 298.15 |  |  | K | converted | unique | ["QUALIFIED_VALUE"] |

## Unresolved review queue

| review_id | row_id | code | field | message |
|---|---|---|---|---|
| Q000001 | R000006 | INVALID_BOOLEAN | verified | Boolean spelling is outside the configured true/false tokens; value is null. |
| Q000002 | R000006 | INVALID_ALLOWED_VALUE | value | Value is outside the declared allowed-value/boolean set; raw value is retained. |
| Q000003 | R000011 | OUT_OF_RANGE | value | Converted endpoint outside configured range [0, 1]; value retained and flagged. |
| Q000004 | R000012 | QUALIFIED_VALUE | value | Numeric qualifier '≈' is retained; it is not an exact point estimate. |
| Q000005 | R000009 | EXACT_DUPLICATE_CANDIDATE | duplicate_status | Same normalized core and full context. Row is retained; this is a candidate, not a merge. |
| Q000006 | R000004 | VALUE_CONFLICT_SAME_CONTEXT | value | Same source/property/context contains different values; retained for scientific review without adjudication. |
| Q000007 | R000005 | VALUE_CONFLICT_SAME_CONTEXT | value | Same source/property/context contains different values; retained for scientific review without adjudication. |

## Source and rule coverage

- rows: 12; covered: 12; files: 1; rows without source_id: 0
- numeric statuses: `{"converted":7,"converted_interval":1,"missing_value":1,"typed_boolean":1,"typed_categorical":2}`
- data types: `{"boolean":1,"categorical":3,"number":8}`
- `/Users/liuhengshen/Desktop/bhr_product/5th/reading/f4bca185__final-r3/skill/examples/input/r2/case.json`: rows=12, encoding=utf-8, sha256=`906566374bdb48721eca1e7ae18e096cfbd34af95274c71cafa51ae74729756b`

No duplicate candidate is merged or deleted. Unknown units/fields and missing values remain reviewable.
