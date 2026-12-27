# Source-fidelity quality report

Status and counts are computed from the emitted artifacts of this run, not typed by hand.

- Status: partial
- Input rows: 12
- Blank records skipped (all cells empty): 0
- Cleaned rows: 11
- Redundant duplicate rows archived: 1
- Normalized duplicate groups: 0
- Conflict groups retained for review: 1
- Rows retained for missing dedupe key: 0
- Unresolved cell/group reviews: 1
- Unconfigured source columns preserved verbatim: 3

| Field | Missing | LOD | Invalid | QC flagged | Converted | Review |
|---|---:|---:|---:|---:|---:|---:|
| sample_id | 0 | 0 | 0 | 0 | 0 | 0 |
| analyte | 0 | 0 | 0 | 0 | 0 | 0 |
| value | 2 | 2 | 0 | 2 | 1 | 0 |
| temp | 0 | 0 | 0 | 0 | 12 | 0 |
| temp_range | 0 | 0 | 0 | 0 | 12 | 0 |
| temp_error | 0 | 0 | 0 | 0 | 12 | 0 |

No missing or invalid source value was imputed. Original columns and source_cells.jsonl retain the literal inputs.
QC flags are annotations, not automatic deletion or capping.
