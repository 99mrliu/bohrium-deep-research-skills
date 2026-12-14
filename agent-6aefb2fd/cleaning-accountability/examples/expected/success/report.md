# Cleaning accountability report

- Case ID: `SYNTHETIC-CLEANING-001`
- Cleaning status: **success**
- Input rows: **12**
- Kept rows: **8**
- Dropped rows: **4**
- Cell changes: **3**

## Input and configuration evidence

| Role | Path | SHA-256 |
|---|---|---|
| case | `examples/SYNTHETIC_case.json` | `49cac2f5ef4e8711d7c0db6cb5fe4dfc3fd45b624d52f99bd005256b6cde8ac9` |
| task | `examples/SYNTHETIC_task.md` | `29f29af4cb50b46b5436d4ad1604dc26334278a5be0537f190303908ca85de69` |
| input | `examples/SYNTHETIC_data.csv` | `fab418e0ea6246bafbc3b01d51c36947bac8c3d157fa20b9c43178bcd51b319a` |
| config | `examples/SYNTHETIC_config.json` | `d3371a06788c6e2b6ecb8a69d3270b88830f4f7a78a10c7a5d2dcfc747f912a6` |

The rule list is the execution priority. Every mutating rule carries a user-supplied
task/data-dictionary source locator and justification; the engine does not infer those.

## Ordered rules and row accounting

| Position | Rule | Type | Action | rows_in | rows_out | affected | dropped | cells_changed |
|---:|---|---|---|---:|---:|---:|---:|---:|
| 1 | `normalize_group` | normalize | mutate | 12 | 12 | 1 | 0 | 1 |
| 2 | `deduplicate_measurement` | duplicates | drop | 12 | 10 | 2 | 2 | 0 |
| 3 | `drop_missing_value` | missing | drop | 10 | 8 | 2 | 2 | 0 |
| 4 | `clip_declared_range` | outliers | clip | 8 | 8 | 2 | 0 | 2 |

For every rule: `rows_out = rows_in - dropped`. `affected` is the number of
matched rows (including non-destructive flags), not the number of changed cells.
Globally: `input_rows = kept_rows + dropped_rows`, or `12 = 8 + 4`.

## Missingness by column

| Column | Missing before | Missing after | Numeric count after |
|---|---:|---:|---:|
| `sample_id` | 0 | 0 | 0 |
| `group` | 0 | 0 | 0 |
| `replicate` | 0 | 0 | 8 |
| `value` | 2 | 0 | 8 |
| `unit` | 0 | 0 | 0 |
| `note` | 0 | 0 | 0 |

## Reversibility and verification

`audit/cell_changes.csv` stores type-preserving JSON old/new values. The engine reversed
every change in reverse sequence order and compared each restored row with its original
row hash. Verified rows: **12**.

Run `python3 cleaning_accountability.py verify --run-dir <output>` to recheck core file
hashes and reverse replay, or `restore --run-dir <output> --output restored.csv` to write
the logically restored source table. SQLite restoration is a typed logical table, not a
recreated database file; NULL and empty strings can look identical in CSV.

## Outputs and limits

- `cleaned.csv`: surviving rows, original column schema and order.
- `audit/row_fate.csv`: every input row, terminal fate, output position and full rule trace.
- `audit/row_states.jsonl`: typed final/drop-time states needed for reverse replay.
- `statistics.json`: before/after missingness and numeric summaries from the same rows.
- `cleaning_impact.svg`: row counts after each rule; not a distributional scientific plot.

No additional engine-level uncertainty was recorded.

This report covers cleaning accountability only; it does not establish source truth,
perform inferential tests, or justify scientific conclusions.
