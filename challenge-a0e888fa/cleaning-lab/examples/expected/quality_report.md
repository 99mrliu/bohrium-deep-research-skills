# Quality report

- Case: `synthetic-renamed-schema-001`
- Input SHA-256: `007fee8370754e5e19c495507513c64398dd064cb60c92984fee3783e5cf5a3a`
- Row conservation: `input_rows = cleaned_rows + duplicate_archive_rows` — PASS
- Quarantine is a non-additive subset of cleaned: PASS

## Global and duplicate metrics

| Metric | Count |
|---|---:|
| input_rows | 7 |
| cleaned_rows | 6 |
| duplicate_archive_rows | 1 |
| quarantine_rows | 2 |
| unique_rows | 3 |
| kept_rows | 1 |
| exact_duplicate_rows | 1 |
| exact_duplicate_groups | 1 |
| conflicting_duplicate_rows | 2 |
| quarantine_groups | 1 |
| qc_flagged_cells | 1 |

## Decimal field: concentration

| Category | Metric | Count |
|---|---|---:|
| field | observed | 5 |
| field | missing_total | 2 |
| missing reason | below_detection_limit | 1 |
| missing reason | not_recorded | 1 |
| field | observed_zero | 2 |
| conversion | converted | 2 |
| conversion | unchanged | 3 |
| conversion | not_configured | 0 |
| conversion | not_applicable | 2 |
| range/QC | physical_out_of_range | 0 |
| range/QC | qc_out_of_range | 1 |
| range/QC | flagged_cells | 1 |
| range/QC | pass | 4 |
| range/QC | not_applicable | 2 |

## Interpretation

- Canonical field metrics count cleaned plus archived rows exactly once; quarantine is a non-additive subset of cleaned.
- Observed zero is not missing. Missing tokens acquire only their explicitly declared reason.
- Ranges are inclusive and evaluated after conversion; flags never remove rows.
- Exact duplicates are excluded from cleaned.csv and archived; conflicting duplicates remain in cleaned.csv and are copied to quarantine.csv.
