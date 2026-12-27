# Source-fidelity quality report

Synthetic/local status is determined by the input case; this report is computed from emitted artifacts.

- Input rows: 11
- Cleaned rows: 10
- Redundant duplicate rows archived: 1
- Normalized duplicate groups: 0
- Conflict groups retained for review: 1
- Rows retained for missing dedupe key: 0
- Unresolved cell/group reviews: 1

| Field | Missing | LOD | Invalid | QC flagged | Converted | Review |
|---|---:|---:|---:|---:|---:|---:|
| sample_id | 0 | 0 | 0 | 0 | 0 | 0 |
| analyte | 0 | 0 | 0 | 0 | 0 | 0 |
| value | 2 | 1 | 0 | 2 | 1 | 0 |
| temp | 0 | 0 | 0 | 0 | 11 | 0 |
| temp_range | 0 | 0 | 0 | 0 | 11 | 0 |
| temp_error | 0 | 0 | 0 | 0 | 11 | 0 |

No missing or invalid source value was imputed. Original columns and source_cells.jsonl retain the literal inputs.
QC flags are annotations, not automatic deletion or capping.
