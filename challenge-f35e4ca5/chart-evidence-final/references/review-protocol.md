# Source-to-claim review protocol

Use this protocol after the agent has completed the working ledger and before final success. A second reviewer is preferable; self-review must still reopen the original materials rather than rereading only the JSON.

## 1. Freeze identity and scope

1. Confirm `case_id` and `output_contract` against the original `/input/case.json` byte-parsed as strict JSON.
2. Check that every original contract field is present at result top level and contains task-relevant content, not a placeholder.
3. Re-list `/input`: one actual original image and every original table must be registered. Include task, captions, and companion material in the registry where used.
4. Verify source paths and SHA-256 with `--material-root /input`. Do not treat a filename, label, or caption as supplied pixels.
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
8. For a tool-calibrated figure value, reopen the axis plan and actual image. Verify tick pixels/values, unit/prefix, linear versus log transform, pixel direction, panel/series binding, and the reported reading granularity. Re-run the helper and compare its JSON/CSV with the observation. Tool arithmetic does not validate the Agent's pixel transcription.
9. For a table-backed value, rerun the exact CSV/TSV lookup when available. Confirm row/column spelling, raw cell text, header/footnote units, statistic, line number, and source hash; a parsed numeric value must not hide a blank, inequality, or compound expression.
10. For a caption locator, reopen the cited line and confirm the quote is verbatim and the figure/panel/series binding is local to that sentence. For a figure/table reconciliation, confirm like units and statistics; preserve both values and do not turn a discrepancy into an automatic conflict or significance claim.

Any correction must update the observation, dependent claims/dispositions, uncertainties or conflicts, and `change_records` together.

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

The structural gate supports completeness and auditability only. It does **not** establish that the transcribed source is scientifically correct, that an estimate is accurate, that an inference is causally justified, or that statistical analyses are valid. Record remaining scientific review needs as uncertainty or pending work; never convert a structural pass into a correctness guarantee.
