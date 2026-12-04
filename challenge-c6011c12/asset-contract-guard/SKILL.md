---
name: asset-contract-guard
description: Freeze scientific-figure semantics and supplied asset identity, direct reference-grounded image editing, and audit editable SVG deliveries for exact text, topology, orientation, asset counts and hashes, ledger evidence, and dynamic output contracts.
---

# Asset Contract Guard

Use this Skill to unify a series of scientific figures **without allowing style work to rewrite scientific content**. The primary artifact is an evidence-backed contract and auditable editable SVG, not a generic restyled raster.

## Non-negotiable truth rules

1. Read `/input/case.json` and `/input/task.md`; copy `case_id` verbatim. Actual case files and output fields are dynamic. Never assume a public manifest contains the case itself.
2. Inventory before editing. Preserve all source text exactly, explicit node/edge identities and counts, directed endpoints, annotated orientation, and required supplied assets. Do not infer a scientific role from appearance or invent missing topology.
3. Use every required supplied asset as that exact asset, at its exact count. A similar redraw is a substitution. The audit requires the original SVG bytes and SHA-256 for every instance.
4. For a real case, call the available image generation/editing tool (for example `generate_image` in edit mode) using the source figure, required assets, and available style references. A packet is not a model call; a model proposal is not an editable deliverable; metadata is not visual proof.
5. Deliver actual editable SVG, required PNG previews, reusable asset-stage mapping and style configuration, a placement/change ledger, `result.json`, and an audit report under `/app/output`. Keep intermediates in `/app/work`.
6. If a model, renderer, required input, or visual inspection is unavailable, disclose the limitation and leave an honest partial/failed status. Never fabricate a call, preview, review, or successful check.

## Workflow

### 1. Establish semantic and asset identity

Inspect each source and supplied SVG, the raw style configuration, and the asset map. Resolve their actual paths from case/task materials. Create `/app/work/agent_annotations.json` following `references/contract-and-ledger.md` and the synthetic example.

The agent must explicitly supply each figure's protected topology: `orientation`, unique node IDs, and directed edges with stable edge IDs. Record the basis for this annotation. If topology is ambiguous, request clarification or report a limitation; do not manufacture IDs and call them source facts. List each supplied asset and per-figure exact counts. Freeze with:

```bash
python3 /skills/weekly-skill/scripts/freeze.py \
  --case /input/case.json --task /input/task.md \
  --annotations /app/work/agent_annotations.json \
  --output /app/work/frozen_contract.json
```

Freezing records original file SHA-256, viewBox, dimensions, exact ordered `<text>` strings, source IDs and element counts, output-contract fields, and agent-supplied protected topology. A changed source after freezing must cause a new review and a new contract; do not silently update hashes.

### 2. Generate reference-complete model instruction packets

```bash
python3 /skills/weekly-skill/scripts/packets.py \
  --contract /app/work/frozen_contract.json \
  --output-dir /app/work/instruction_packets
```

For every figure, read its packet. In edit mode, pass the current source figure and all required supplied asset images as `reference_images`, plus available style-reference images. Use the packet prompt and style/asset configuration. If the tool limits reference count, make sequential edits that retain the current proposal and cover every reference; record all calls. If an SVG reference is unsupported, render a working PNG reference in `/app/work`, include it, and still use the original SVG bytes for final asset placement. Never omit a required asset because of a tooling limit.

Save each actual model proposal under `/app/work/proposals/`. Record the real operation, reference paths, and proposal path in the ledger. If no call succeeds, set model status to `failed` or `not_run`; do not substitute the demo and claim model generation.

### 3. Reconstruct an editable, auditable SVG

Use the proposal for visual styling, but reconstruct or carefully edit SVG so protected content remains addressable:

- retain every source `<text>` string in original order, with no translation, spelling correction, addition, deletion, or path conversion;
- put `data-node-id`, `data-cx`, and `data-cy` on each protected node group;
- put `data-edge-id`, `data-edge-source`, and `data-edge-target` on each protected connector;
- set root `data-orientation` to the frozen annotation and keep node-center ordering consistent with it;
- embed each required asset instance using its **original unmodified SVG byte stream** as `data:image/svg+xml;base64,...` on an `<image>`; set `data-asset-id`, `data-asset-sha256`, and a unique `data-asset-instance`;
- apply shared typography, palette, connector, spacing, and panel rules around—not inside—the protected asset bytes.

Do not rasterize the full figure and wrap it in SVG. Do not trace labels to paths. Do not redraw a supplied asset and attach its original hash. Keep a per-figure changes array and actual asset-instance ledger.

Write a reusable `/app/output/asset_stage_map.json` and `/app/output/style_config.json` (or the case-required filenames), retaining source hashes and stage/count mappings. Add new rules without weakening frozen semantics.

### 4. Initialize every dynamic result field

```bash
python3 /skills/weekly-skill/scripts/result.py template \
  --case /input/case.json --output /app/output/result.json
python3 /skills/weekly-skill/scripts/result.py set \
  --case /input/case.json --result /app/output/result.json \
  --field status --value pending_validation
```

Populate every declared field, including fields marked optional, with real paths/values. Paths should normally be relative to `/app/output`. Use `result.py set --value-json '["a.svg"]'` for arrays. Do not add placeholder strings for unavailable outputs.

### 5. Render, inspect, audit, and repair

Render each SVG with an existing local backend:

```bash
python3 /skills/weekly-skill/scripts/render.py \
  --input /app/output/FIGURE.svg --output /app/output/FIGURE.png
```

Inspect the actual PNGs using an image-reading tool. Compare source and delivered figures for scientific meaning, object identity/count, orientation, connector endpoints, legibility, clipping, and style consistency. Record each figure in `/app/work/visual_review.json` as described in the reference. Machine audit and visual inspection are separate gates.

```bash
python3 /skills/weekly-skill/scripts/audit.py \
  --contract /app/work/frozen_contract.json \
  --ledger /app/output/placement_ledger.json \
  --result /app/output/result.json --output-dir /app/output \
  --visual-review /app/work/visual_review.json \
  --report /app/output/audit_report.json
```

On failure, repair the SVG/ledger/result and repeat rendering, inspection, and audit. Prefer deterministic SVG repair for missing text, wrong IDs/endpoints, wrong counts, or changed asset bytes. Re-run reference-grounded editing only for visual problems, then repeat all checks. A nonzero audit means incomplete delivery. Set `status` to `complete` only after strict overall `passed`; otherwise use a truthful partial/failed status and retain the report.

## Local synthetic verification only

`scripts/run_example.sh` runs an original deterministic model-free fixture. It is explicitly **not** a model invocation or a benchmark result. It writes SVG/PNG outputs outside the bundle. See `SUBMISSION.md` for executed checks and limitations.
