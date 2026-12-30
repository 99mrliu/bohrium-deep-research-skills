# Transactional quality report

- case_id: `synthetic-standardized-renderer-r4`
- status: **success**
- rows: 8; changes: 24; unresolved review items: 1
- notice: Synthetic R4 regression fixture only; not a real paper or official answer.

## Machine-readable postcondition gates

| Gate | Status | Checked / errors |
|---|---|---|
| row_conservation | pass | checked=8; errors=[] |
| raw_immutable | pass | checked=8; errors=[] |
| conversion_recompute | pass | checked=8; errors=[] |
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
| R000001 | A | time | 1 ks | 1000 |  |  | s | converted | unique | [] |
| R000002 | B | time | 2 min | 120 |  |  | s | converted | unique | [] |
| R000003 |  | band_gap | 0.05 | 50 |  |  | J | converted | unique | [] |
| R000004 |  | band_gap | 1 eV | 1.602176634e-19 |  |  | J | converted | unique | [] |
| R000005 |  | time | 250 ms | 0.25 |  |  | s | converted | unique | [] |
| R000006 |  | pressure | 2 MPa | 2000000 |  |  | Pa | converted | unique | [] |
| R000007 | A | temperature | 25 °C | 298.15 |  |  | K | converted | exact_group_representative | [] |
| R000008 | A | temperature | 298.15 K | 298.15 |  |  | K | converted | exact_duplicate_candidate | [] |

## Unresolved review queue

| review_id | row_id | code | field | message |
|---|---|---|---|---|
| Q000001 | R000008 | EXACT_DUPLICATE_CANDIDATE | duplicate_status | Same normalized core and full context. Row is retained; this is a candidate, not a merge. |

## Source and rule coverage

- rows: 8; covered: 8; files: 3; rows without source_id: 6
- numeric statuses: `{"converted":8}`
- data types: `{"number":8}`
- `/Users/liuhengshen/Desktop/bhr_product/5th/reading/f4bca185__final-r4/skill/examples/r4-input/a.csv`: rows=1, encoding=utf-8-sig, sha256=`401f35e9bffb1c5c1413ebc1983b057d0f963beee99a321095cb34c6d69c38dd`
- `/Users/liuhengshen/Desktop/bhr_product/5th/reading/f4bca185__final-r4/skill/examples/r4-input/b.csv`: rows=1, encoding=utf-8-sig, sha256=`eb50716d0289554e08957eeae05ff8e4ae01ee02a8e0132e09d5b60e30d11685`
- `/Users/liuhengshen/Desktop/bhr_product/5th/reading/f4bca185__final-r4/skill/examples/r4-input/case.json`: rows=6, encoding=utf-8, sha256=`7ab64a75ea588dde32d22fb9cd8e100be34e2adc734546407a97b1b974bd925a`

No duplicate candidate is merged or deleted. Unknown units/fields and missing values remain reviewable.
