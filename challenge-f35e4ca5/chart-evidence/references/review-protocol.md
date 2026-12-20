# Source-to-claim review protocol

Use this protocol after the agent has completed the working ledger and before final success. A second reviewer is preferable; self-review must still reopen the original materials rather than rereading only the JSON.

## 1. Freeze identity and scope

1. Confirm `case_id` and `output_contract` against the original `/input/case.json` byte-parsed as strict JSON.
2. Check that every original contract field is present at result top level and contains task-relevant content, not a placeholder.
3. Re-list `/input`: one actual original image and every original table must be registered. Include task, captions, and companion material in the registry where used.
4. Verify source paths and SHA-256 with `--material-root /input`. Do not treat a filename, label, or caption as supplied pixels. This option also enables the exact caption and table-content checks below.
5. Review every caption mention. Pixel-absent figures must have a requirement, `missing_material` disposition, and explicit gap. They are not hidden construction tasks.

## 2. Reconcile the element inventory

For the supplied figure, make a checklist of every panel, visible label, legend, series, data mark, statistical annotation, error bar, scale bar where applicable, and relevant axis label/unit context. For each original table, check every requested row, column, and cell. For captions, check provenance and figure mentions.

For each `required_elements` row:

- Is the requirement genuinely task/material-derived rather than added to make the ledger look complete?
- Is its figure/panel/table/cell scope specific enough to revisit?
- Is its one disposition supported by the cited source?
- Does a negative disposition distinguish `not_visible`, `not_reported`, and `not_applicable` rather than using them interchangeably?
- Is `unreadable` or `conflicting` tied to uncertainty, and `missing_material` tied to a gap?
- Is anything omitted because it is awkward, illegible, or absent? If so, add the requirement and a truthful disposition.

## 3. Replay every observation from source

Review **all**, not a sample, of the observations used by claims:

1. Open the registered source and locator.
2. For a figure, confirm figure ID, panel ID, region, series ID, and exact legend label. Check that no group or statistic migrated from another panel.
3. For a table, confirm table ID, row, and column; reread the full cell and header, including footnotes that change units or statistics.
4. For a caption, confirm the quote is verbatim and supports only what the observation states.
5. For a number, verify sign, prefix, scale, unit, and statistic. Use `1` only for genuinely dimensionless values. Distinguish mean/median, SD/SE/CI, n, and error bars.
6. Confirm the reading class. A printed table/caption/figure value can be direct; an unlabeled geometric height is an estimate; arithmetic or interpretation is inference; missing/unreadable/insufficient material is not determinable.
7. Confirm estimates expose reading method, granularity or interval where possible, and uncertainty. Do not infer precision from extra decimal places.

Any correction must update the observation, dependent claims/dispositions, uncertainties or conflicts, and `change_records` together.

### Exact automated source-content scope

When and only when `--material-root` is supplied and the registered source file resolves:

- **Captions:** every nonempty caption-locator `quote` must be an exact, case- and whitespace-sensitive substring of that same registered caption source decoded as UTF-8. A different source cannot satisfy the check. A mismatch is `E_CAPTION_QUOTE_MISMATCH`; a caption that cannot be read as UTF-8 is `E_CAPTION_SOURCE_READ`.
- **Tables:** only `direct` observations with a numeric `value` and an `original_table` source whose registered path ends in `.csv` or `.tsv` receive cell-content verification. The `csv` module uses comma for CSV and tab for TSV. The first row is the header; subsequent rows are data. A string `cell.row` must uniquely match the complete first-column cell text, while an integer is a 1-based data-row index (data row 1 follows the header). A string `cell.column` must uniquely match the complete header cell, while an integer is a 1-based column index. Bad or ambiguous row/column references produce `E_TABLE_ROW_LOCATOR` or `E_TABLE_COLUMN_LOCATOR`; missing tabular structure produces `E_TABLE_STRUCTURE`; read/parse failures produce `E_TABLE_SOURCE_READ`.
- **Numbers:** the resolved cell must consist only of optional surrounding whitespace and one signed or unsigned decimal/scientific number (for example `8`, `8.0`, `.5`, or `6e-1`). Its `Decimal` value must equal the observation number or validation reports `E_TABLE_VALUE_MISMATCH`. Other cells—including values with prefixes, inequalities, units, thousands separators, or multiple values—produce `E_TABLE_CELL_NUMERIC`; they are not parsed or silently treated as verified.
- **Units:** a nonempty unit in the header's final parenthetical or square-bracket suffix, such as `Mean response (mg/L)` or `SD [mg/L]`, must exactly match the observation unit. With no such suffix the observation unit must be `1` for a dimensionless simple numeric cell. Differences produce `E_TABLE_UNIT_MISMATCH`. Unit spelling and case are not normalized and units are not converted.

Without `--material-root`, these source-content comparisons do not run. Estimates, inferences, nonnumeric observations, non-CSV/TSV tables, complex cells, figures, and scientific meaning remain outside this gate; their locators still receive the ordinary structural checks. A content match proves only exact quote presence or equality with one resolved simple cell and its declared header unit—not that the observation interprets the source correctly.

## 4. Audit every claim

- Trace every observation ID and read its source evidence again.
- A `direct` claim must not contain estimated or inferred content.
- An `estimate` claim must carry its uncertainty and numeric value/unit from supporting evidence.
- An `inference` must be logically supported and cannot become a significance or causal finding without appropriate evidence.
- A `not_determinable` claim must not assert a factual value and must explain why.
- Comparisons must preserve groups, panels, units, and statistics. A difference in means is not a test of significance.
- If evidence conflicts, record the alternatives and resolution basis; do not silently select, average, or delete an inconvenient source.

## 5. Exercise failure handling

Test honest partial by leaving a real pending item: final success must fail. Test input error separately from missing scientific content. Verify that caption-only gaps remain visible even when `blocks_success=false` because the required supplied-material task is complete.

Run:

```bash
python3 scripts/test_validator.py
python3 scripts/validate_result.py --result WORKING_RESULT --case /input/case.json --material-root /input
python3 scripts/validate_result.py --result WORKING_RESULT --case /input/case.json --material-root /input --finalize --output-dir /app/output
```

Read back `/app/output/result.json` and `/app/output/audit.md`. Confirm the audit shows sources, all dispositions, observation and claim ledgers, uncertainty, gaps, pending/input errors, and changes. Ensure no working placeholder or synthetic fixture value entered the official answer.

## 6. Sign-off boundary

The gate supports completeness, auditability, and only the exact source-content comparisons explicitly scoped above. It does **not** establish that the transcribed source is scientifically correct, that an estimate is accurate, that an inference is causally justified, or that statistical analyses are valid. Record remaining scientific review needs as uncertainty or pending work; never convert a validation pass into a general correctness guarantee.
