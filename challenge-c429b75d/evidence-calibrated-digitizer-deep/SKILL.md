---
name: evidence-calibrated-digitizer-deep
description: Recover visible data from PNG/JPG scientific line and bar charts using meta.json, with tick-pixel calibration for linear/log/normalized axes, multi-path color separation, error-bar recovery, uncertainty reporting, CSV export and editable semantic SVG. Use for 科研曲线图片数据恢复、图表数字化或可编辑重绘; not for inventing original measurements, raster-wrapped SVG, 3D/perspective charts or indistinguishable heavily occluded marks.
---

# Evidence-Calibrated Digitizer (Deep)

Treat the raster as the only visual evidence and `meta.json` as the coordinate and series contract. Recovered values are **pixel estimates of visible marks**, not the lost experimental records. The implementation prioritizes upstream calibration and extraction; SVG compilation is deterministic and uses only Python 3, NumPy and Pillow. Matplotlib, SciPy and OpenCV are not required.

## Inputs and non-negotiable rules

- Input: one PNG/JPG chart and `meta.json` declaring axis labels, scales/ticks/limits and series names, colors and line/bar types.
- Preserve `case_id` exactly and populate recognized dynamic `output_contract` fields. Unknown required fields remain unpopulated and force `partial`; never invent plausible values.
- Prefer explicit `plot_box`/`pixel_ticks`; otherwise detect long neutral spines and tick centers outside the axes. Log axes are calibrated in `log10` space. `normalized`, `fraction` and `percent` y axes use linear 0–1/0–100 coordinates.
- Never embed the source bitmap in SVG, convert labels to outlines, connect long unsupported gaps, or claim original measurements.
- Same-color lines are separated only when distinct paths/line styles are visually recoverable. Severe occlusion, white-on-white marks, duplicate indistinguishable series, dual axes, 3D/perspective plots and stacked/floating bars without a visible baseline require manual input or `partial`.

## Required standalone command

```bash
python3 "$SKILL_DIR/scripts/digitize.py" IMAGE.png META.json OUTPUT_DIR
```

Exit codes: `0` complete, `2` usable partial output, `3` fatal failure. A fatal run still writes `result.json` with `status=failed` when the output path is writable.

## Platform command

For `/input/case.json`, use the adapter so referenced paths, merged metadata and `/app/work` provenance are handled:

```bash
python3 /skills/weekly-skill/scripts/run_case.py \
  --case /input/case.json --input-dir /input \
  --work /app/work --out /app/output
```

Replace `/skills/weekly-skill` with the actual mounted Skill directory. The adapter writes an early partial `result.json`, resolves explicit image/meta references, and never converts an exception into success.

## Recovery procedure

1. **Normalize metadata.** Accept direct/nested axes, numeric/categorical tick objects, percentages, explicit limits, pixel ticks, hex/named/`tab:*`/RGB colors and per-series styles.
2. **Detect the frame.** Use explicit pixel/normalized boxes first; otherwise score long neutral horizontal/vertical runs by length and darkness. Do not use arbitrary image fractions unless forced, and mark that fallback uncertain.
3. **Calibrate from tick evidence.** Read tick centers immediately outside the bottom/left spines. Match extra minor ticks to metadata-predicted linear/log positions, then least-squares fit `value = slope*pixel + intercept` or `log10(value) = slope*pixel + intercept`.
4. **Separate color evidence.** Project antialiased pixels onto the white-to-target color ray, reject residual/neutral contamination, and allow equal-distance ownership for duplicate declared colors. Mask declared opaque legends; frameless legends use component-level key removal.
5. **Recover error bars before curves.** Detect vertical stems at least 12 pixels long with horizontal caps, refine endpoints to cap centers, remove those pixels from the curve plane, and attach stems to the nearest recovered path. Short marker-like stems are rejected.
6. **Trace one or multiple paths.** Build weighted vertical candidates per column and run dynamic programming with gap, slope and curvature costs. Duplicate-color groups use multiple left-edge seeds plus residual tracing; paths are assigned by line-style continuity. Preserve dashed gaps as separate SVG path segments and simplify only at subpixel tolerance.
7. **Read bars.** Group colored columns, retain baseline-anchored bands, choose the value edge farther from the baseline (so negative bars work), and preserve measured pixel width.
8. **Export and audit.** Write exact `series,x,y` CSV, live-text semantic SVG, calibration, per-point/error-bar uncertainty, QC, style and manifest. Run `audit_output.py`; machine audit and visual inspection are separate gates.

See `references/calibration-and-uncertainty.md` and `references/recovery-and-svg.md` for equations and decision rules.

## Outputs

- `data.csv`: exact header `series,x,y`; one row per recovered visible point/bar.
- `figure.svg`: live `<text>`, per-series `<g>`, real `<path>`/`<rect>`/`<line>` vectors, stable IDs and no `<image>`.
- `calibration.json`: frame, tick pixels, mappings, residuals and confidence.
- `uncertainty.json`: half-pixel local calibration envelope for every point and explicit lower/upper values for detected error bars.
- `recovery_qc.json`, `svg_manifest.json`, `style.json`, `svg_audit.json`, `UNCERTAINTY.md`: evidence, limits and structural checks.
- `result.json`: case identity, dynamic contract fields and honest status.

## Runnable example and validation

```bash
sh "$SKILL_DIR/examples/run_example.sh" /tmp/c429b75d-deep-example
python3 "$SKILL_DIR/scripts/self_check.py"
python3 "$SKILL_DIR/scripts/audit_output.py" /tmp/c429b75d-deep-example/output/log_lines
python3 "$SKILL_DIR/scripts/validate_bundle.py" "$SKILL_DIR"
```

The example generates seven original synthetic cases: linear lines with error bars, log lines, normalized lines, negative/positive bars, JPEG markers, nonuniform log ticks and same-color solid/dashed lines. Truth is generated separately from the digitizer. These are local synthetic checks, not official benchmark results.
