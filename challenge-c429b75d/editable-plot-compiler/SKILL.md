---
name: editable-plot-compiler
description: Compile PNG/JPG scientific line and bar charts with meta.json into data-bound, semantically grouped editable SVG, style tokens, element manifests, and SVG↔CSV audits. Use when raster chart digitization must produce editor-friendly vector objects, 可编辑科研重绘, or semantic SVG reconstruction; not for raster-wrapped SVG, text-to-path conversion, arbitrary illustrations, or fabricating invisible data.
---

# Editable Plot Compiler

This Skill treats digitization as an **object compilation problem**. Pixel recovery is deliberately lightweight; the downstream contract is exact: every recovered row must account for a real SVG path segment or bar rectangle, every object needs a stable ID and series binding, labels remain text, and style is externalized into reusable tokens. No source bitmap is accepted as a substitute for vector reconstruction.

## Inputs and truth rules

- Require one PNG/JPG chart and `meta.json` with axis ticks/labels/scales and series names/colors/types. Data recovered from pixels are estimates, not original measurements.
- Preserve `case_id` exactly and populate every dynamic `output_contract` field. Unknown required fields stay empty and force `partial`.
- Do not draw labels as paths, insert `<image>`, create one undifferentiated path for all series, or add data objects not represented in `data.csv`.
- Preserve long gaps as separate paths. Do not connect occluded regions merely to obtain a visually continuous curve.
- Do not claim visual inspection or an audit that was not actually run.

## Required standalone command

Set `SKILL_DIR` to the loaded Skill directory:

```bash
python3 "$SKILL_DIR/scripts/digitize.py" IMAGE.jpg META.json OUTPUT_DIR
```

Runtime requires Python 3, NumPy, and Pillow; SVG compilation and auditing use the standard library. Matplotlib is needed only to generate the local synthetic fixture. Exit codes are 0 complete, 2 partial, and 3 failed. A failed run still checkpoints `result.json` when metadata can be read.

## Platform contract

With `/input/case.json`, run:

```bash
python3 /skills/weekly-skill/scripts/run_case.py \
  --case /input/case.json --input-dir /input \
  --work /app/work --out /app/output
```

Replace `/skills/weekly-skill` when mounted elsewhere. `/app/work` receives resolved input provenance and merged runtime metadata. `/app/output` receives final artifacts. The adapter writes an early partial `result.json`, then invokes the real digitizer; it never converts an exception into success.

## Compilation stages

1. **Normalize metadata.** Accept direct/nested axes, numeric/categorical ticks, percentages, explicit limits, pixel ticks, common color formats, and per-series line/bar properties. Detect the plot frame and measure tick marks outside the spines; categorical tick positions must not default to frame corners.
2. **Recover visible objects.** Separate nearest-color antialiased evidence, mask declared legends, suppress short horizontal legend keys in upper corners, and read weighted column centers. Only short dash gaps are bridged. Standard bars must reach the visible baseline and retain measured width.
3. **Calibrate coordinates.** Fit linear axes as value/pixel maps and log y axes in log10 space. Explicit ranges locate interior ticks when pixel detection is unavailable. Unreliable frame fallback yields partial.
4. **Compile semantic SVG.** `plot_svg.py` writes `<g id="series-NNN" data-series="…">`, separate `<path>` objects for supported segments, individual `<rect>` objects for bars, live `<text>` ticks/labels/legend, stable object IDs, `data-x`/`data-y` bar bindings, and `data-rows` path accounting. The source image is never embedded.
5. **Externalize style.** `style.json` records palette, font, axes, series element IDs, line style, and markers. Edit colors/font through tokens or SVG classes; edit values jointly in CSV and object attributes/coordinates.
6. **Audit round-trip accounting.** `audit_svg.py` reparses CSV and XML, checks exact header, numeric rows, unique IDs, no raster, live text, series identity, and exact SVG-object/CSV-row accounting. An audit failure prevents complete status.
7. **Render and inspect.** Use an available SVG renderer and compare against the source for axis direction, categorical positions, bar widths, line gaps, crossings, labels, legend, and clipping. Record only inspections actually performed.

See `references/svg-object-contract.md` for editing invariants.

## Outputs

- `data.csv`: exact `series,x,y` columns.
- `figure.svg`: semantic text/path/rect objects; no raster wrapper.
- `style.json`: reusable visual tokens and series IDs.
- `svg_manifest.json`: object inventory, row counts, coordinate calibration, recovery QC, and problems.
- `svg_audit.json`: independent structural and row-accounting checks.
- `result.json`: verbatim case ID, every declared output field, and complete/partial/failed status.

## Runnable synthetic example

```bash
sh "$SKILL_DIR/examples/run_example.sh" /tmp/editable-plot-example
python3 "$SKILL_DIR/scripts/self_check.py"
python3 "$SKILL_DIR/scripts/audit_svg.py" /tmp/editable-plot-example/output
```

The grouped-bar fixture is generated locally and is explicitly **synthetic**, with private truth and numerical/editability assertions. It is not official benchmark data. `SUBMISSION.md` records actual measured results, a separate log-line cross-check, and visual review.

Automatic extraction is bounded by legible pixels and distinct colors. White-on-white marks, duplicate indistinguishable colors, severe occlusion, dual/3D axes, perspective transforms, and stacked/floating bars require manual specification or partial delivery. The semantic compiler must not invent vector detail beyond that evidence.
