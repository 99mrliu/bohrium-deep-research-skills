---
name: chart-evidence
description: Build and quality-gate evidence-complete scientific figure/table/caption readings with panel-legend-series binding, explicit missing-material dispositions, claim-strength limits, and source locators. Trigger for questions that ask what a supplied scientific figure and its tables/captions support, require complete panel or evidence coverage, or need numeric claims audited against figure/table/caption provenance. Do not trigger for raster curve digitization, pixel-to-axis calibration, generic image captioning, or a literature summary with no supplied figure/table evidence.
---

# Chart Evidence

## Purpose and boundary

Use this Skill to answer **what the supplied figure, every supplied original table, and the captions actually support**. It is an evidence-inventory and claim-quality workflow, not a raster digitizer and not an axis-calibration method. It never turns an unlabeled visual height into a direct reading, fills an unreported cell, or invents pixels for a figure mentioned only in a caption.

The final gate checks structure and representable consistency. It cannot prove transcription accuracy, scientific correctness, causal interpretation, or statistical validity.

## Trigger and nearby non-trigger

**Trigger examples**

- “Read this one figure and all original tables; inventory every panel and series, then list which claims are direct, estimated, inferred, or not determinable.”
- “Check whether the caption, table cells, units, statistics, and panel labels support these conclusions; identify missing or conflicting evidence.”
- “Produce an auditable result with figure/panel/table/cell locators and explicit not-visible/not-reported dispositions.”

**Nearby non-triggers**

- “Digitize this raster curve into a dense XY CSV” or “calibrate log-axis pixels” without a figure/table/caption evidence-coverage question.
- “Describe this image” with no scientific evidence ledger or claim audit.
- “Summarize the paper” when no supplied figure/table evidence must be reconciled.

For a mixed request, use another appropriate tool for image processing if available, but keep this Skill’s provenance and claim gate. Do not silently convert the task into digitization.

## Runtime contract

The official evaluator installs this bundle as the Skill and supplies:

- `/input/case.json`, including the original `case_id` and `output_contract`;
- `/input/task.md`;
- exactly one original image and all original tables, plus any supplied captions or companion material.

Work under `/app/work`; write final `result.json` and `audit.md` under `/app/output`. Only Python 3 standard library is required. No network, credentials, package installation, or fixture answer is needed. The synthetic example is a structural test, never a source of answers for an official case.

`result.json` must contain the unchanged original `case_id`, an `output_contract` value exactly equal to the original, and **every field named by the original `output_contract` at top level**. Canonical evidence fields may themselves satisfy matching contract fields. Add contract-specific content rather than dropping a requested field. See `references/result.schema.json` for field shapes and `scripts/validate_result.py` for enforced cross-field rules.

## Procedure

### 1. Preserve the contract and save honest partial early

Run:

```bash
python3 /skills/weekly-skill/scripts/scaffold.py \
  --input-dir /input --work-dir /app/work --output-dir /app/output
```

This creates `/app/work/result.draft.json` and an early `/app/output/result.json` with `status=partial`, source inventory, pending dispositions, and pending work. If strict JSON, the task, the case ID/contract, or the one-image input requirement fails, it records `input_error` instead of inventing content. Existing destinations are protected unless `--force` is deliberately appropriate.

Read the actual `case.json`, `task.md`, image, every table, and captions. Do not infer content from a filename or domain label. Keep the draft as the working ledger. If time or material becomes limiting, finalize the valid partial rather than claiming completion.

### 2. Build the source registry and explicit material gaps

Register every supplied file with a stable `source_id`, kind, relative path, SHA-256, and supplied flag. Use `original_figure` only for the actual supplied image and `original_table` for every supplied original table. Caption text receives its own source and exact-quote locators. Scaffold kinds are extension-based initial hypotheses: inspect every file and correct the registry without dropping unrecognized files.

For each caption-mentioned figure, set `mentions[].pixels_supplied` accurately. If pixels are absent:

1. add a `caption_mentioned_figure` requirement;
2. disposition it `missing_material`;
3. add an explicit `missing_material` gap linked to that requirement;
4. use `not_determinable` for any requested content claim.

Normally this gap is `blocks_success=false` because caption-only figures are not hidden tasks. Never construct a substitute image, manufacture observations, or silently omit the mention. Missing the **required original image** is an input error, not a nonblocking caption gap.

### 3. Make a complete, task-derived element inventory

Add one `required_elements` entry for every applicable task/material element before recording its disposition. Cover the supplied figure; each panel; applicable axes only for semantic unit/label context; legends; each series and its `legend_label`; data marks; error bars; significance annotations; scale bars where applicable; every table; requested rows/columns/cells; captions; and caption-mentioned figures. Add task-specific requirements rather than assuming the scaffold’s baseline is complete.

Every requirement must have exactly one `element_dispositions` entry:

- `observed`: present and inspected;
- `not_visible`: sought in supplied visible material but not visible;
- `not_reported`: a value, statistic, or annotation is explicitly absent from reporting;
- `not_applicable`: the element class does not apply, with a reason;
- `unreadable`: present but not legible, with uncertainty;
- `conflicting`: sources or readings conflict, with uncertainty and a conflict record;
- `missing_material`: required source material is absent, with a gap;
- `pending`: inspection remains, so final success is forbidden.

Omission is never a substitute for `not_visible`, `not_reported`, or `not_applicable`. Use concrete details and source IDs for every disposition.

### 4. Bind panel, legend, series, table, and caption provenance

Use stable `figure_id`, `panel_id`, `series_id`, `table_id`, and cell `{row,column}` locators. A series observation must identify figure, panel, series, and exact legend label and must have a matching series requirement. Figure locators must match the registry; table observations must locate the exact cell. Caption claims need verbatim quotes.

Do not transfer a legend label, statistic, group, unit, or result across panels unless the materials establish that binding. A caption can clarify a panel but cannot supply unseen pixels or overwrite a conflicting visible value without an explicit conflict record.

### 5. Separate numeric, unit, statistical, and claim semantics

Classify each observation and claim as exactly one of:

- `direct`: explicitly printed in a table/caption or printed as a figure value, with a direct locator;
- `estimate`: visually or geometrically approximated, with explicit uncertainty and granularity;
- `inference`: derived comparison, arithmetic, interpretation, or explanation supported by cited observations;
- `not_determinable`: material is missing, unreadable, conflicting, or insufficient, with explicit uncertainty and no asserted factual value.

Every numeric value requires a nonempty unit; use `1` for dimensionless counts/ratios. Preserve prefixes and scales exactly. Record the statistic (`mean`, `SD`, `SE`, `CI`, `n`, median, etc.) when applicable; do not treat SD, SE, CI, and error bars as interchangeable. `n` is not an error estimate. An arithmetic difference is an inference, not a significance result. Absence of a significance mark is not evidence of nonsignificance.

A direct claim may cite only direct observations. An estimate claim needs estimate/direct evidence and uncertainty. An inference must cite supporting observations and cannot rest only on not-determinable entries. Direct/estimated numeric claim values and units must match a supporting observation. The validator checks these representable rules, not whether the scientific reasoning is right.

### 6. Handle conflict, unreadability, and missing material honestly

Create a conflict with at least two observation IDs, reciprocal observation references, and `resolved` or `unresolved` status. A resolution needs its basis. Never average conflicting values to make them disappear. Estimated, conflicting, unreadable, and not-determinable content requires uncertainty records with observation/claim backlinks.

Use `partial` for valid unfinished supplied-material work and identify blockers in `pending_work`, gaps, or conflicts. Use `input_error` for a broken runtime/input contract. Do not put placeholders or invented values into output-contract fields to reach success.

### 7. Finalize through the gate and audit

Validate the working draft, optionally verifying every registered source hash:

```bash
python3 /skills/weekly-skill/scripts/validate_result.py \
  --result /app/work/result.draft.json \
  --case /input/case.json --material-root /input
```

After corrections, finalize:

```bash
python3 /skills/weekly-skill/scripts/validate_result.py \
  --result /app/work/result.draft.json \
  --case /input/case.json --material-root /input \
  --finalize --output-dir /app/output
```

Finalization writes only after validation passes, then reads the JSON back. `audit.md` summarizes sources, dispositions, values, locators, claims, uncertainties, gaps, pending work, and change records. A `success` result cannot contain pending work, blocking gaps, unresolved conflicts, pending/unreadable/conflicting required dispositions, or null contract fields. A nonblocking caption-only gap remains visible in both outputs.

Append deterministic, ordered `change_records` for material inventory, substantive corrections, conflict handling, and finalization. Do not invent timestamps, tool executions, model versions, or benchmark results.

## Self-check and maintenance

Run the offline synthetic workflow and tests from the bundle root:

```bash
python3 scripts/run_synthetic_example.py --output-dir /app/work/synthetic-example
python3 scripts/test_validator.py
```

The fixture is entirely text and explicitly synthetic. Follow `references/review-protocol.md` for independent source-to-ledger review. Keep all bundle resources UTF-8 text, update schema and docs together when fields change, and rerun both the valid example and negative control after modifying the gate.
