---
name: trace-calibrated-digitizer
description: Recover evidence-traced data from PNG/JPG scientific line or bar charts with meta.json, calibrate linear/log/normalized axes from real tick pixels, separate colored series, quantify trace quality, and redraw editable SVG. Use for chart digitization, raster-curve data recovery, or 科研曲线图片数据恢复; not for redrawing data already supplied as tables, arbitrary image vectorization, or claiming original measurements.
---

# Trace-Calibrated Digitizer

Treat the raster as the only visual evidence and `meta.json` as the coordinate/series contract. The result is an estimate of visible marks, never the lost raw measurements. The main engineering objective is **defensible upstream recovery**: explicit calibration, color ownership, continuous path evidence, and honest QC precede rendering.

## Required inputs and non-negotiable rules

- Input is one PNG/JPG plus `meta.json` declaring axis labels, scale/ticks, and each series name, color, and line/bar type.
- Preserve `case_id` verbatim and populate every dynamic `output_contract` field. Never hard-code a public example's schema onto a new case.
- Read the actual image and metadata before execution. If supplied pixel ticks or `plot_box` exist, use them; otherwise detect the frame and tick marks. Do not assume categorical ticks lie on frame corners.
- Never infer a series from legend text alone, merge same-color series, or invent points through long occlusions. Report those conditions as partial.
- Do not embed the source raster in SVG, convert labels to outlines, smooth away extrema, or tune output toward an assumed scientific result.

## Standalone execution

Resolve `SKILL_DIR` to this loaded Skill directory, then run exactly:

```bash
python3 "$SKILL_DIR/scripts/digitize.py" IMAGE.png META.json OUTPUT_DIR
```

Runtime dependencies are Python 3, NumPy, Pillow, and Matplotlib. The script returns 0 for complete, 2 for usable partial output, and 3 for fatal input/processing failure. A nonzero code does not erase the checkpointed `result.json`.

## Platform execution (`/input`, `/app/work`, `/app/output`)

For a case with `/input/case.json`, use the adapter so merged metadata and dynamic result fields are handled:

```bash
python3 /skills/weekly-skill/scripts/run_case.py \
  --case /input/case.json --input-dir /input \
  --work /app/work --out /app/output
```

If the Skill is mounted elsewhere, replace `/skills/weekly-skill` with its actual directory. The adapter resolves referenced image/metadata paths, writes input provenance and merged metadata under `/app/work`, and creates an early partial `/app/output/result.json` before digitization. All final artifacts stay in `/app/output`; do not write caches into the Skill.

`result.json` always contains `case_id` and all recognized `output_contract` fields, including optional containers. Known fields receive relative artifact paths. Unknown required fields remain empty and force `partial`; they must not be filled with plausible-looking placeholders.

## Recovery procedure

1. **Parse without losing meaning.** Support nested/direct axis declarations, numeric or categorical ticks, percent labels, explicit ranges, pixel ticks, hex/named/`tab:*`/RGB colors, and per-series line/bar settings. Log unsupported declarations rather than silently changing them.
2. **Calibrate from evidence.** Detect long neutral spines for the plot frame, then measure tick centers immediately outside the bottom/left spines. Fit pixel-to-value maps in linear or log10 space. Inspect `calibration.json`; a frame fallback or tick residual above one pixel requires visual review and may force partial.
3. **Separate color evidence.** Estimate antialiased color coverage along the white-to-target color ray, assign pixels to the nearest declared color, and reject neutral grid contamination for chromatic series. Explicit legend locations are masked. Same-color indistinguishable series are outside automatic recovery.
4. **Trace curves.** Build weighted vertical candidates per pixel column and use dynamic programming with gap and curvature costs to select a full-span path. Simplify only at subpixel tolerance. Dashed gaps may be traversed; long unsupported spans remain weak evidence and are examined in QC.
5. **Read bars.** Group supported columns, reject candidates not anchored to the declared/visible baseline, read the value-bearing top/bottom edge, and retain measured bar width. This removes legend keys without shifting bar centers.
6. **Redraw and verify.** Matplotlib writes `figure.svg` with live text and vector paths/patches. Read `data.csv`, check exact header `series,x,y`, inspect the SVG source for no `<image>`, and render it with an available backend for visual comparison. Machine checks and visual inspection are separate gates.

Detailed decision rules and equations are in `references/calibration-and-qc.md`.

## Outputs

- `data.csv`: fixed `series,x,y` header; numeric pixel-derived estimates.
- `figure.svg`: editable vector reconstruction with text objects and no embedded raster.
- `result.json`: case identity, dynamic output fields, and complete/partial/failed status.
- `calibration.json`: frame, tick pixels, fitted mappings, and tick residuals.
- `recovery_qc.json`: per-series support, span, point/bar counts, rejected candidates, failures, and limitations.

Status is `complete` only when every declared series has usable objects, the frame is reliable, and required contract fields are populated. Missing image/metadata is `failed`; recoverable subsets and uncertain fallback calibration are `partial`.

## Synthetic example and boundary

```bash
sh "$SKILL_DIR/examples/run_example.sh" /tmp/trace-digitizer-example
python3 "$SKILL_DIR/scripts/self_check.py"
```

The example generator creates an **original synthetic** three-series log-y chart and private truth outside the bundle, executes the real platform adapter, and independently checks interpolation error and SVG structure. It is not an official benchmark case. Measured authoring-time results and additional bar cross-checks are recorded in `SUBMISSION.md`.

Automatic recovery is not reliable for white-on-white series, indistinguishable duplicate colors, heavily occluded curves, perspective distortion, 3D plots, dual axes, stacked/floating bars without a visible baseline, or images whose coordinate metadata conflicts with the pixels. Do not silently extrapolate these cases.
