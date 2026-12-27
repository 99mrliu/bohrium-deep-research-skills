# Executable numeric reading, table recheck, and caption location

These standard-library helpers reduce arithmetic and transcription mistakes. They do not inspect images, perform OCR, detect curves, choose legends, or infer units. The Agent must read the actual materials and remain responsible for every transcribed pixel, label, and interpretation.

## Axis plan

Save one plan per axis under `/app/work`. Required fields:

| Field | Meaning |
|---|---|
| `axis_id`, `figure_id`, `panel_id` | Stable evidence bindings; every measurement must stay in this panel |
| `axis` | `x` or `y`; run separately for each data axis |
| `type` | `linear` or `log`; do not guess when labels are absent |
| `unit` | Exact displayed data unit, including prefix/scale |
| `ticks` | At least two `{pixel, value}` pairs; pixels and values must be distinct |
| `pixel_sigma` | Nonnegative approximate position uncertainty in image pixels |
| `source_id`, `region` | Match the result source registry and make the tick location revisitable |
| `measurements` | Mark positions `{pixel:{x,y}, series_id?, legend_label?, statistic?, region?}` |

`reading` is always `estimate`; explicitly requesting `direct` is rejected. Linear calibration fits `value = intercept + slope*pixel`. Log calibration fits `log10(value) = intercept + slope*pixel`, requires positive ticks, and returns data-space values. Pixel direction is learned from the tick order, not assumed. The reported plus/minus propagates `pixel_sigma` through the fit and adds maximum tick residual; it excludes image resolution, wrong-label, and panel-boundary uncertainty. Preserve a sensible reading granularity rather than exposing floating-point digits.

```bash
python3 scripts/reading_tools.py axis /app/work/axis-plan.json \
  --csv /app/work/figure-readings.csv > /app/work/figure-readings.json
```

For two-dimensional points, calibrate x and y independently and join by `point_id`; each row already preserves raw pixel coordinates and panel/series locators. A dual-axis figure needs two separate plans for the same panel. A broken, symlog, categorical, or otherwise nonlinear axis is outside this helper: explain the limitation rather than fitting an inappropriate line.

## Exact original-table lookup

```bash
python3 scripts/reading_tools.py table /input/table.csv \
  --row Treated --column "Mean response (mg/L)" --source-id src-0004 \
  > /app/work/table-lookup.json
```

Options `--row` and `--column` may be repeated. `--row-key` defaults to the first header. Matching is exact and case-sensitive. The output includes raw text, numeric value only when the whole cell is numeric, header-derived unit/statistic when recognizable, line number, and SHA-256. Override `--unit` or `--statistic` only when the actual header/footnote establishes it. Missing rows/columns, duplicate headers/row keys, malformed rows, blanks, and compound values are not imputed. XLSX/ODS and PDF tables require a real conversion step first; retain the original source and record the conversion.

## Caption and subfigure locators

```bash
python3 scripts/reading_tools.py caption /input/caption.txt \
  --quote "Panel B shows an unlabeled Treated bar" \
  --figure "Figure 1" --panel "B" --series "Treated" \
  > /app/work/caption-locators.json
```

Omitting `--quote` inventories explicit Figure/Panel mentions and line numbers. The exact quote must occur verbatim. The helper checks that requested labels are mentioned, but cannot establish scientific support; review the whole caption sentence and footnote. A caption-only figure still needs the baseline `missing_material` disposition and gap.

## Figure/table reconciliation

```bash
python3 scripts/reading_tools.py reconcile \
  --direct-value 12.0 --estimated-value 12.5 --estimated-plus-minus 0.2 \
  --unit mg/L --statistic mean --figure-unit mg/L --figure-statistic mean \
  > /app/work/figure-table-reconciliation.json
```

Use only after confirming both values represent the same quantity. Different units or statistics are rejected. The output preserves both values and their difference. `review_discrepancy_preserve_both` means inspect the source; it does not automatically create a conflict, discard the estimate, or replace a direct table-backed answer. It is never a significance test.

## Synthetic checks

`examples/numeric-reading/failure-reproduction.md` records the pre-implementation gaps. `examples/numeric-reading/axis-plan.json` calibrates the entirely synthetic SVG fixture to 12.5 mg/L. `scripts/test_reading.py` covers linear/log arithmetic, reversed pixels, invalid ticks, panel binding, CSV/TSV lookup, exact caption quotes, mismatch rejection, and determinism. `scripts/run_synthetic_example.py` executes all four helpers and reads back their JSON/CSV artifacts.
