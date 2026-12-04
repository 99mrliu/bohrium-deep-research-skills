---
name: series-style-compiler
description: Compile a frozen scientific-figure style into deterministic design tokens, editable semantic SVGs, reusable asset/stage bindings, real PNG previews, and incremental add/replace regression checks; use image generation or editing with references only for objects that deterministic SVG transforms cannot faithfully normalize.
---

# Series Style Compiler

Use this Skill to unify an existing scientific figure series **without redrawing its scientific content**. The primary operation is downstream style compilation: semantic roles -> frozen tokens/CSS -> editable SVG -> asset resolution -> audits -> PNG rendering. It is not an evidence-ledger workflow and does not invent data.

## Non-negotiable invariants

1. Preserve every source label, number, term, canvas orientation, geometric coordinate, and original node count. A replacement panel may intentionally differ only because its supplied replacement source differs.
2. Use the specified assets at the specified stages and counts. Never substitute a visually similar object for a required asset.
3. Treat approved output as read-only. Add/replace work goes to a new directory; unchanged approved SVGs must be reused byte-for-byte under the same frozen style hash.
4. Deliver actual editable SVG files, not advice, screenshots with an `.svg` suffix, or raster images merely embedded and claimed to be vector art. Deliver real PNG previews when the case asks for them.
5. Never claim that deterministic code can restyle arbitrary raster artwork. Never claim a model call, render, or validation that did not occur.
6. If full fidelity or a backend is unavailable, preserve content, deliver what is real, and mark the run partial with explicit errors.

## Runtime layout

At evaluation time the installed Skill is `/skills/weekly-skill`; inputs are `/input/case.json` and the runtime `task.md`; use `/app/work` for working copies and `/app/output` for deliverables. Do not write generated figures into the installed Skill. Read both input files and the actual case's `output_contract`; public manifest filenames are examples, not a fixed runtime schema.

All commands below use explicit paths. Run from any directory.

## 1. Inventory and make working copies

Copy the supplied SVGs, style, asset map, assets, and any term table into `/app/work/input`. Keep originals untouched. Record panel IDs and output names in a `/app/work/series.json` using `references/asset-and-style-schema.md`.

Inspect `/input/case.json` recursively for file lists and requirements; also read runtime `task.md`. Paths may be relative to `/input` or to a case-specific directory. Confirm that each resolved input exists. For every panel, inventory:

- source path, canvas `width`/`height`/`viewBox`, and orientation;
- all scientific text and numeric labels, including a supplied `terms.csv` (terms are exact strings, not suggestions);
- node/object counts and required asset identities/counts;
- connectors and marker semantics (arrow versus plain line);
- existing `symbol`, `use`, `href`, and `xlink:href` references;
- required SVG/PNG outputs and every dynamic contract field.

If the supplied style is not `series-style/v1`, translate it explicitly into `/app/work/style.json`. Preserve specified colors, font sizes, weights, strokes, and marker choices; do not silently substitute a preferred theme.

## 2. Annotate semantics before styling

The compiler intentionally fails on an unannotated visible leaf or an unknown role. In **working copies only**, add `data-role` to visible `rect`, `circle`, `ellipse`, `line`, `polyline`, `polygon`, `path`, `text`, `use`, and `image` elements. A `role-*` class is also recognized. Roles describe function, not appearance: `title`, `label`, `axis`, `connector`, `node`, `bar`, `asset`, and asset-internal roles are examples; the actual style's role map is authoritative.

Do not move, rotate, retype, translate, or delete anything during annotation. Do not infer a scientific category merely from color. Use task text, supplied mappings, labels, and visual context. `tspan` inherits its parent text role. `foreignObject` is unsupported. See `references/semantic-contract.md`.

For each required asset, bind a specific `<use id="..." data-asset="...">` placeholder in the manifest's asset map. The placeholder's `x`, `y`, `width`, `height`, and `transform` are protected. Convert a supplied asset map to `asset-stage/v1` without dropping any required stage/count relationship.

## 3. Freeze tokens and compile editable SVG

Compile the initial series:

```bash
python3 /skills/weekly-skill/scripts/style_compiler.py compile \
  --manifest /app/work/series.json \
  --style /app/work/style.json \
  --output-dir /app/output/series
```

This writes real SVGs plus `style_tokens.json`, `style.css`, `asset_registry.json`, `audit.json`, `series_manifest.json`, and `incremental_report.json`. Registered source assets are copied to output-local `assets/` and hash-checked so the registry remains portable. The same resolved presentation values appear as semantic CSS rules and SVG presentation attributes, so the files remain editable even in tools with limited CSS-variable support.

The compiler:

- resolves token references deterministically and rejects cycles/unknown tokens;
- normalizes font family/size/weight, fill/color, stroke width/dashes/caps/joins, opacity, and markers by role;
- replaces superseded source CSS and inline presentation overrides, while retaining protected geometry/content attributes;
- preserves original non-generated nodes, text, and canvas orientation;
- creates common marker definitions and stable `ssc role-*` classes;
- resolves registered SVG assets into local prefixed `symbol` IDs and fixes `href`/`xlink:href` references;
- rejects dangling or unregistered external `<use>` references rather than dropping icons;
- writes source/output SHA-256 hashes and per-panel preservation evidence.

An unknown role, visible unmapped leaf, protected-content change, invalid asset binding, or dangling symbol is a hard failure with exit code 2. Fix the working annotation/specification; never bypass the error by deleting content.

## 4. Use image generation/editing only where deterministic styling is insufficient

Deterministic transforms are appropriate for annotated vector primitives, text, markers, and supplied SVG symbols. They cannot faithfully convert a photograph, textured raster, freehand bitmap, or a semantically different object into a specified editable vector asset.

**For such an object, use the available `generate_image` image generation/editing capability with reference images.** For an edit, include the current panel/object image and every required asset/style reference in `reference_images`. For a reconstruction, include the source panel and specified assets as references. Give one complete prompt that:

- identifies the exact object and stage to replace or normalize;
- requires the supplied asset/object identity and exact object/node count;
- requires original scientific text/numbers, orientation, relative geometry, connectors, and panel boundaries to remain unchanged;
- provides the frozen colors, font treatment, stroke, and marker appearance;
- forbids new labels, data, decorations, panels, or scientific claims;
- requests a clean editable-vector-friendly rendering, while acknowledging that the returned file may still be raster.

Save model results only under `/app/work`. Inspect them. If the result is raster, **do not rename it to SVG**. Either (a) faithfully reconstruct the affected object as editable SVG paths/text using the model result only as a visual reference, or (b) retain the original object and report the unresolved style normalization. If a raster must be retained to avoid scientific-content loss, disclose that the affected object is not vector-editable. Do not trace automatically when tracing would change meaning.

Bring every accepted reconstructed object back through the same `data-role`, frozen-token, asset-binding, preservation, and audit pipeline. A model result is not exempt from verification. Keep a short `/app/work/model_interventions.json` listing actual calls/references used, or an empty list; never include fabricated calls in metadata.

## 5. Render and visually inspect real previews

Try the local backend automatically:

```bash
python3 /skills/weekly-skill/scripts/render_png.py /app/output/series/*.svg \
  --output-dir /app/output/series --backend auto --scale 2
```

Supported local backends are `rsvg-convert`, Inkscape, Chrome/Chromium (`CHROME_BIN` can override discovery), macOS `sips`, and an already-installed working CairoSVG. The script installs nothing. It validates the PNG signature/IHDR and writes `render_report.json`. Renderer support for SVG features can differ; inspect the actual PNGs with the image-reading tool for missing icons/markers, clipping, overlap, orientation changes, and text legibility. Prefer a vector-native backend or Chrome when markers/symbols are important.

If no renderer works, use `--allow-missing` only to continue an honest best-effort run. The report becomes `status: partial`, no placeholder PNG is written, and the final run must remain partial when previews are required. Without `--allow-missing`, rendering failure exits 3.

## 6. Add or replace a panel with frozen-token regression

Keep the approved series, its source snapshot, `audit.json`, and frozen style in a separate directory such as `/app/work/approved`. Update a **new** manifest: an added panel gets a new ID/output; a replacement keeps the same panel ID/output but points to the supplied replacement source. Add its asset bindings and roles. Do not edit the approved SVGs or frozen style.

Compile into a new directory:

```bash
python3 /skills/weekly-skill/scripts/style_compiler.py compile \
  --manifest /app/work/series_updated.json \
  --style /app/work/style.json \
  --output-dir /app/output/series_updated \
  --approved-dir /app/work/approved
python3 /skills/weekly-skill/scripts/style_compiler.py verify \
  --manifest /app/work/series_updated.json \
  --style /app/work/style.json \
  --output-dir /app/output/series_updated
```

When source hash, panel ID/output, and style hash match, the approved SVG is copied byte-for-byte. New/replaced panels alone are compiled. `incremental_report.json` names both sets. Verify that every unchanged panel's hash matches the approved audit and that all roots and `style_tokens.json` share the same `style_sha256`. A changed style invalidates reuse; recompile a new full series while leaving the approved baseline untouched.

Render only the required new output previews (or all outputs if the contract requires fresh previews), then inspect them. A successful audit proves token/property/content preservation, not aesthetic quality or scientific truth.

## 7. Verify, package, and finalize the dynamic contract

Run `verify` after any manual SVG edit. It checks output hashes, exact frozen role properties, semantic classes, embedded CSS, text, protected geometry/content attributes, canvas orientation, node counts, local symbols, and asset targets. Font/size drift and unmapped roles fail nonzero. See `references/validation-and-limitations.md`.

Create `/app/work/result_values.json` keyed by the **actual** dynamic `output_contract` field names. Use paths relative to `/app/output`; mark file-valued fields with `artifacts: true` in the contract descriptor so the finalizer checks existence/nonemptiness and prevents path escape. Then run:

```bash
python3 /skills/weekly-skill/scripts/finalize_result.py \
  --case /input/case.json \
  --values /app/work/result_values.json \
  --output /app/output/result.json \
  --output-root /app/output
```

The finalizer supports dict/JSON-Schema-like and list contract forms. It copies `case_id` verbatim, emits every discovered dynamic field, checks declared types/artifacts, and derives `status` from actual errors. Missing required values produce `status: partial` and exit 2 after writing the result. Use `--allow-missing` only when delivering an unavoidable honest partial; it changes the exit behavior, not the reported errors. Do not manually retype the case ID or omit unknown fields.

Before finishing, read `result.json`, all audits, and the renderer report back; open the SVGs to confirm they contain vector elements and editable text; inspect final PNGs. Report generated paths, backend, checks, model interventions (if any), and every unresolved limitation.

## Local synthetic example

`examples/input` contains an original, explicitly synthetic, intentionally inconsistent three-panel series, three SVG assets, an added panel, and a replacement panel. It is a **deterministic model-free compiler fixture: no image-model calls are made**.

```bash
bash /skills/weekly-skill/examples/run_example.sh /app/work/synthetic-example-output
```

The script requires Python stdlib plus an available local renderer. It runs baseline and incremental compilation, real PNG rendering, independent verification, byte-identity checks, expected-failure tests, dynamic dict/list finalization, and missing-backend partial reporting. Generated files stay outside the bundle. See `SUBMISSION.md` for the checks actually run during development.
