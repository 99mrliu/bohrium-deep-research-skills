# Source provenance audit

- Case: `SYNTHETIC-PROVENANCE-001`
- Status: **partial**
- Scope: numeric transcription provenance against the supplied original source(s), not encoding forensics or semantic cleaning QC.
- Table SHA-256: `12329b890d9aa66cd5d9f41c96d8eb43b31ce54df45ac965632048442af45289`
- Method: exact Decimal equality after numeric-literal normalization; no float comparison, imputation, unit conversion, or population-statistic inference.
- Interpretation: a numeric match supports source traceability but does not by itself prove the row/column semantic mapping.

## Inputs and extraction

| Source | Kind | Pages | Numeric tokens | SHA-256 |
|---|---|---:|---:|---|
| source_1: synthetic_source.txt | text | 1 | 2 | `d7a843462fa4f59568544d9167971486881a19d3d12ab731143e66a2dfcb0b5f` |

## Cell accounting

- Data rows: 4
- Numeric cells: 3
- Originally matched: 1
- Originally unmatched: 2
- Approved corrections applied: 1
- Unresolved unmatched cells left unchanged: 1

Full page, line, source-token, row-anchor, column, and row-context evidence is in `source_crosswalk.json`; every cell is accounted for in `cell_ledger.json`.

## Source-match context

- `row_and_column`: at least one nonnumeric row-context value occurs on the source line and the column name occurs on that source page.
- `row_only`: a nonnumeric row-context value occurs on the source line, but the column name was not found on that source page.
- `value_only`: no nonnumeric row-context value occurs on the source line. No row alignment is claimed, even if a column name occurs on the page.

| Cell | Source evidence | Row-context values on line | Column name on page | Evidence strength |
|---|---|---|---|---|
| r0001c0002 | source_1 p.1 l.3 token `12.50` | SYN-001 | yes | `row_and_column` |

## Approved corrections

| Cell | Table row anchor | Source row anchors | Column | Old | New | Source evidence | Rationale |
|---|---|---|---|---:|---:|---|---|
| r0002c0002 | row:2 | SYN-002 | yield_mg | 7.20 | 7.25 | source_1 p.1 l.4 token `7.25` | Synthetic source line explicitly gives 7.25 for SYN-002; replace only the demonstrated transcription mismatch. |

## Unresolved unmatched numeric cells

| Cell | Row anchor | Column | Original value | Action |
|---|---|---|---:|---|
| r0004c0002 | row:4 | yield_mg | 8888 | unchanged |

These values remain in `recovered_table.csv` unchanged. Their absence from the supplied text is recorded as uncertainty, not proof that they are wrong.
