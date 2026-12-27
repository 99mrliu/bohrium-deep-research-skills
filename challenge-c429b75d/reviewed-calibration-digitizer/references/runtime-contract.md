# Runtime and output contract

## Required invocation

```bash
python3 /skills/weekly-skill/digitize.py IMAGE META.json OUTPUT_DIR
```

The root file delegates to `scripts/digitize.py`; both paths accept exactly three positional arguments. The platform adapter is:

```bash
python3 /skills/weekly-skill/scripts/run_case.py \
  --case /input/case.json --input-dir /input \
  --work /app/work --out /app/output
```

## Input discovery

The supplied meta path is authoritative for axes and series. The digitizer also checks its directory for `case.json` and `output_contract.json`, and reads a referenced contract file relative to that directory. `DIGITIZE_CALIBRATION` may point to a reviewed calibration file. No sibling truth/answer file is read.

## Reviewed calibration

```json
{
  "image_sha256": "required hex SHA-256 of the exact input image",
  "plot_box": [80, 40, 600, 420],
  "x_ticks": [[0, 80], [5, 340], [10, 600]],
  "y_ticks": [[0, 420], [5, 230], [10, 40]],
  "legend_boxes": [[90, 50, 210, 100]]
}

```

Coordinates are absolute image pixels, origin at the upper-left. Tick pairs are `[data_value, pixel_coordinate]`. At least two distinct values are required. The image hash prevents silently reusing a calibration for another chart. A hash mismatch is fatal, not a warning.

## Outputs

- `data.csv`: exact header `series,x,y`; one row per visible line column or bar.
- `figure.svg`: live text, unique IDs, one group per series, real path/rect/line vectors, no image element.
- `result.json`: exact case ID plus recognized fields from the raw `output_contract`.
- `calibration.json`, `recovery_qc.json`, `uncertainty.json`, `style.json`, `svg_manifest.json`: machine-readable evidence.

Known contract names are mapped by meaning (`data_csv`/`csv`, `figure_svg`/`svg`, `calibration`, `uncertainty`, `quality_report`, `artifacts`). JSON Schema `properties`+`required`, `fields` lists/maps, simple maps and required-name lists are accepted. Unknown required fields remain unpopulated and force `partial`; the Agent can supply their actual values in `result_fields.json` to `finalize_result.py`.

Exit codes: `0` complete, `2` usable partial, `3` fatal. A fatal run writes `result.json` with `status=failed` whenever the output directory is writable.
