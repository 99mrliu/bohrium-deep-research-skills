---
name: axis-digitizer
description: Calibrate and digitize supplied raster XY line/scatter charts with agent-read ticks, linear/log10 axes, primary or secondary y mapping, explicit gaps, source locators, reading uncertainty, CSV/JSON/QA, and an inspection overlay. Trigger for requests to extract curve coordinates or numeric series from an actual chart image. Nearby non-trigger: do not use for bar/pie charts, microscopy, vector-only extraction, table-only questions, or figures mentioned in captions but lacking pixels.
---

# Axis Digitizer

Turn **actual raster pixels** into reviewable XY columns. The agent reads the chart and writes the calibration plan; the engine performs repeatable color selection and pixel-to-data mapping. This is not universal OCR, automatic legend recognition, or a substitute for visual inspection.

## Runtime and dependencies

Use Python 3 with NumPy and Pillow, all expected to be preinstalled. Matplotlib is permitted only for synthetic generation or visual QA; the engine does not require it. Do not install packages or access the network. Bundle scripts use only explicit CLI arguments, return nonzero on invalid input/calibration/I/O failures, and write deterministic content for fixed inputs and paths.

Key resources, relative to this Skill directory:

- `scripts/digitize.py`: calibration, extraction, uncertainty, CSV/JSON, audit, QA, overlay.
- `scripts/finalize_result.py`: early partial and final `result.json` scaffolds.
- `scripts/generate_example.py` and `scripts/run_example.py`: synthetic-only functional example.
- `references/plan-schema.md`: exact plan fields and pixel conventions.
- `references/calibration-and-error.md`: residuals, mapping, gaps, and uncertainty semantics.
- `references/example-usage.md`: runnable local example and negative tests.

## Trigger boundary

Use when a supplied raster XY line or scatter chart has readable tick anchors and the user needs digitized coordinates, units, or a reproducible extraction trail. Linear x/y, log10 x/y, and an independent `y2` axis are supported.

Do not force this workflow onto unavailable caption-only figures, charts without usable tick anchors, bar/pie/microscopy images, or questions answerable directly from original tables. For those, report the boundary and use the original evidence instead. A nearby request to summarize a curve without numeric extraction may need visual reading only, not this engine.

## Official runtime procedure

### 1. Inventory actual evidence and save an honest partial immediately

Read `/input/case.json` and the supplied `task.md` (normally `/input/task.md`; use the actual supplied location). Work only in `/app/work`; put final results and editable artifacts in `/app/output`.

Inspect the **actual one original image** and **all original tables** supplied for the case. Do not infer their contents from filenames, domain labels, captions, or this Skill. Record each image/table locator in `sources`. Read table values directly when they answer a requested field; do not redigitize a table from a picture.

If a caption or metadata mentions any other figure but its pixels were not supplied, explicitly add its identifier and source locator to `missing_figures` (or the corresponding original contract field), with `status: missing_pixels` and a reason. **Never construct, approximate, or hallucinate that figure.** Missing material, unreadable evidence, and processing failure are different states.

Before expensive extraction, create a contract-preserving partial result:

```bash
python3 /skills/weekly-skill/scripts/finalize_result.py \
  --case /input/case.json \
  --output /app/output/result.json \
  --status partial \
  --note "Inventory started; unavailable fields remain null pending actual image and table inspection."
```

If the installed Skill path differs, replace `/skills/weekly-skill` with the actual directory. Preserve the original `case_id` and every original top-level `output_contract` field. Do not rename inconvenient fields.

### 2. Visually author a plan from the real image

Copy the plan skeleton in `references/plan-schema.md` to `/app/work/plan.json`; set `image` to the actual raster path. Inspect the image at useful zoom and record:

- two or more genuine **tick** pixel/value anchors for x and each used y axis;
- `linear` or `log10` scale, exact displayed units, and any unit prefixes or scientific notation;
- independent `y2` calibration and each series' actual `y`/`y2` assignment;
- series RGB and tolerance sampled from the trace, plus a tight ROI excluding legends, labels, grid-only regions, and unrelated panels;
- pixel reading tolerances and gap policy.

Use zero-based top-left pixel coordinates and half-open ROIs. Do not use arbitrary curve points as tick anchors. For log axes, anchor values must be positive and spaced by their displayed values, not by log-transformed labels. Set a strict `residual_max_px`; reject and repair inconsistent anchors rather than hiding residuals. See the schema reference for all options.

### 3. Run the engine and inspect the overlay

```bash
python3 /skills/weekly-skill/scripts/digitize.py \
  --plan /app/work/plan.json \
  --output-dir /app/output/digitization
```

Expected artifacts:

- `points.csv`: one row per eligible x column and series, including missing/interpolated status;
- `digitized.json`: points, raw calibration anchors, fit coefficients, residuals, gaps, source hashes and locators;
- `audit.json` and `qa.md`: validation and coverage checks;
- `overlay.png`: selected centers, interpolation marks, ROIs, and tick anchor positions.

Open `overlay.png` and compare it with the original. Verify tick direction, log decades, units, series-to-axis mapping, ROI boundaries, color confusion, trace continuity, gaps, and implausible jumps. Also reconcile the results with every original table where they overlap. If visual QA fails, revise the plan and rerun; record the correction in `change_records`. Do not manually smooth away scientific features or silently fill gaps.

An extraction with fewer than two observed columns for any series is written as `partial`; inspect its audit rather than presenting it as complete. Invalid plans, nonpositive log ticks, degenerate calibrations, and residuals above the limit return nonzero.

### 4. Preserve the contract and report limits

Fill each original contract field from actual results. For structured fields, write UTF-8 JSON values under `/app/work` and pass them as repeatable `--field-json FIELD=PATH` arguments:

```bash
python3 /skills/weekly-skill/scripts/finalize_result.py \
  --case /input/case.json \
  --output /app/output/result.json \
  --status success \
  --digitized /app/output/digitization/digitized.json \
  --field-json points=/app/work/points-field.json \
  --field-json axis_summary=/app/work/axis-field.json \
  --field-json missing_figures=/app/work/missing-figures.json \
  --source "/input/task.md" \
  --source "/input/original-table-1.csv" \
  --note "Overlay checked against original pixels; gaps and uncertain readings retained."
```

Replace the example field names with the case's real `output_contract` names. The finalizer accepts plain field-mapping contracts, `fields`, `properties`, and list forms. It refuses `success` while any contract field is null; use `partial` and explain why when evidence is incomplete. A partial digitization automatically downgrades a requested final success.

Every final result must contain:

- original `case_id` and every original `output_contract` field;
- honest `status` (`success`, `partial`, `failed`, or `unable_to_determine`);
- `sources` with image/table/task locators and point-level locators retained in digitized output;
- `uncertainty` covering pixel limits, ambiguous readings, missing pixels, and conflicts;
- `change_records` describing scaffold creation, reruns, manual plan corrections, and remaining limitations.

Do not claim accuracy finer than the raster supports. The numeric intervals are deterministic local reading estimates from tick spacing and pixel tolerance, not confidence intervals or instrument error. Do not invent benchmark results, missing values, table entries, units, or captions.

## Scope limits

One y center is extracted per x column per series. Vertical replicates, error bars, overlapping same-color traces, dashed lines with large gaps, heavily compressed images, and ambiguous legends require manual review or another method. Interpolation is off unless explicitly enabled; interpolated values are always marked and are not direct observations. Calibration outside the anchor envelope is off by default.
