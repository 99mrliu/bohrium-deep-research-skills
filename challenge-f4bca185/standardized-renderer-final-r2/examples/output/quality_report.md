# Transactional quality report

- case_id: `synthetic-standardized-renderer-v1`
- status: **success**
- rows: 8; changes: 34; unresolved review items: 8
- notice: 合成示例，非官方答案

## Machine-readable postcondition gates

| Gate | Status | Checked / errors |
|---|---|---|
| row_conservation | pass | checked=8; errors=[] |
| raw_immutable | pass | checked=8; errors=[] |
| conversion_recompute | pass | checked=6; errors=[] |
| no_cross_context_merge | pass | checked=see quality_gates.json; errors=[] |
| csv_json_consistency | pass | checked=8; errors=[] |
| output_contract_coverage | pass | checked=see quality_gates.json; errors=[] |
| rulebook_integrity | pass | checked=see quality_gates.json; errors=[] |
| source_coverage | pass | checked=see quality_gates.json; errors=[] |
| artifact_hash | pass | checked=see quality_gates.json; errors=[] |

Artifact hashes are recorded in result.json for every listed artifact except result.json itself (self-hash is impossible).
The artifact_hash gate also fixes hashes for the four core data artifacts in quality_gates.json.

## Cleaned rows (same final row object as CSV/JSON)

| row_id | entity | property | raw value | value | min | max | unit | numeric status | duplicate status | anomalies |
|---|---|---|---|---:|---:|---:|---|---|---|---|
| R000001 | Alloy A | temperature | 25 °C | 298.15 |  |  | K | converted | exact_group_representative;same_core_different_context | [] |
| R000002 | Alloy A | temperature | 298.15 K | 298.15 |  |  | K | converted | exact_duplicate_candidate;same_core_different_context | [] |
| R000003 | Alloy A | temperature | 25 °C | 298.15 |  |  | K | converted | same_core_different_context | [] |
| R000004 | Alloy B | temperature | 20–30 °C |  | 293.15 | 303.15 | K | converted_interval | unique | [] |
| R000005 | Catalyst C | yield | N/A |  |  |  | % | missing | unique | [] |
| R000006 | Sample D | ratio | 12 furlong |  |  |  | furlong | unknown_unit | unique | ["UNKNOWN_UNIT"] |
| R000007 | Sample E | ratio | 5 % | 0.05 |  |  | fraction | converted | unique | [] |
| R000008 | Catalyst F | yield | 120 % | 1.2 |  |  | fraction | converted | unique | ["OUT_OF_RANGE"] |

## Unresolved review queue

| review_id | row_id | code | field | message |
|---|---|---|---|---|
| Q000001 | R000005 | MISSING_VALUE | value | Missing value remains null; no zero, midpoint, or imputation was introduced. |
| Q000002 | R000006 | UNKNOWN_UNIT | unit | Unit is not in rules.json; no conversion or numeric target value is asserted. |
| Q000003 | R000007 | UNMAPPED_FIELD | mystery_column | Field is retained in raw_input and unmapped_fields; no semantic mapping was invented. |
| Q000004 | R000008 | OUT_OF_RANGE | value | Converted endpoint outside configured range [0, 1]; value retained and flagged. |
| Q000005 | R000002 | EXACT_DUPLICATE_CANDIDATE | duplicate_status | Same normalized core and full context. Row is retained; this is a candidate, not a merge. |
| Q000006 | R000001 | SAME_CORE_DIFFERENT_CONTEXT | context | Same normalized core but different source/condition/method/locator context; rows must remain separate. |
| Q000007 | R000002 | SAME_CORE_DIFFERENT_CONTEXT | context | Same normalized core but different source/condition/method/locator context; rows must remain separate. |
| Q000008 | R000003 | SAME_CORE_DIFFERENT_CONTEXT | context | Same normalized core but different source/condition/method/locator context; rows must remain separate. |

## Source and rule coverage

- rows: 8; covered: 8; files: 3; rows without source_id: 0
- numeric statuses: `{"converted":5,"converted_interval":1,"missing":1,"unknown_unit":1}`
- data types: `{"number":8}`
- `/Users/liuhengshen/Desktop/bhr_product/5th/reading/f4bca185__final-r2/skill/examples/input/case.json`: rows=6, encoding=utf-8, sha256=`6b52ecd281fbb987963e06650e56c38a0f0a3afa97d979cb58d17fadd30860d5`
- `/Users/liuhengshen/Desktop/bhr_product/5th/reading/f4bca185__final-r2/skill/examples/input/material.csv`: rows=1, encoding=utf-8-sig, sha256=`33ddb7932d888f926be4d47947221a9d56a4e6d0907b01bfa0ad34cbfa6f1b83`
- `/Users/liuhengshen/Desktop/bhr_product/5th/reading/f4bca185__final-r2/skill/examples/input/material.txt`: rows=1, encoding=utf-8-sig, sha256=`2f652b13583a34b96cae46698e441086ae2c85ae444e76e17203c58a1f0eb3f8`

No duplicate candidate is merged or deleted. Unknown units/fields and missing values remain reviewable.
