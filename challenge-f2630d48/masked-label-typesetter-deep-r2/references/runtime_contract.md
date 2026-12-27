# Offline commands, audits, and dynamic result contract

## Separate stages

The high-level runner is preferred, but each deterministic stage is independently
runnable for debugging:

```bash
export PYTHONDONTWRITEBYTECODE=1
python /skills/weekly-skill/scripts/label_layout.py /app/work/plan.json \
  --output /app/work/plan.rendered.json \
  --background-output /app/work/layout_background.png

python /skills/weekly-skill/scripts/mask_compose.py /app/work/plan.rendered.json \
  --output /app/work/corrected.png \
  --pretext-output /app/work/pretext.png

python /skills/weekly-skill/scripts/audit_labels.py /app/work/plan.rendered.json \
  /app/work/corrected.png /app/work/pretext.png \
  --label-output /app/work/label_audit.json \
  --pixel-output /app/work/pixel_preservation.json

python /skills/weekly-skill/scripts/contract.py /input/case.json \
  --output-dir /app/output \
  --image /app/work/corrected.png \
  --label-audit /app/work/label_audit.json \
  --pixel-preservation /app/work/pixel_preservation.json \
  --plan /app/work/plan.rendered.json \
  --pretext /app/work/pretext.png
```

A layout/composition error exits 2. An audit that completes but finds a violation
exits 3. Do not treat a zero exit from a standalone composition command as an
audit pass. The high-level runner writes a partial `result.json` on a handled
failure and exits 2.

## Audit interpretation

`label_audit.json` reports, for every label:

- exact reconstruction from deterministic draw records, SHA-256, and codepoints;
- selected languages and bilingual order;
- actual/minimum font sizes and missing-glyph list;
- text block and actual ink bounds;
- any ink outside the authorized mask;
- conservative-box and actual-ink label/protected-object collisions; and
- conservative contrast, its exact sampled region, and its basis.

This proves what the deterministic renderer was instructed to draw, not what an
OCR engine inferred. The agent must still inspect the pixels visually.

`pixel_preservation.json` compares decoded RGB/RGBA tuples at every canvas pixel.
Its union mask is the pixelwise union of all authorized binary masks. Required
success values are:

```json
{
  "passed": true,
  "outside_changed_pixels": 0,
  "max_outside_channel_difference": 0,
  "outside_difference_examples": []
}
```

`inside_mask_changed_pixels` is informational; changes inside are not
automatically correct. Review reconstruction and final text there as well.

## `output_contract` adaptation

`contract.py` reads the actual `/input/case.json`; no fixed hidden-case field name
is assumed. It recognizes these common contract forms:

1. direct filename maps, for example
   `{"corrected_image":"corrected.png","label_audit":"audit.json"}`;
2. `required_outputs`, `outputs`, `files`, or `artifacts` lists/maps containing
   `name`/`id`/`key` and `path`/`filename`/`file`; and
3. JSON-Schema-like `properties` plus `required`, including status enums and
   `additionalProperties: false`.

Semantic role inference handles corrected image, label audit, pixel preservation,
rendered plan, case ID, status/success, and errors/limitations. Actual files are
copied to declared paths below `/app/output`; absolute declared paths are reduced
to their basename and parent traversal is rejected. The result value is the
contract-declared path string. `case_id` is always included.

When the declared image path ends in `.jpg`, `.jpeg`, `.webp`, `.tif`, or `.tiff`,
the PNG artifact is genuinely re-encoded in that format. A declared `.svg` image
is generated from the rendered plan and pre-text raster as editable SVG text over
an embedded unchanged raster; it requires both `--plan` and `--pretext`. SVG font
substitution on another machine is a known limitation, not a pixel-identity claim.
Every editable run records its audited font path/index and the remaining explicit
fallback paths; the SVG font-family list follows that order before generic
`sans-serif`.

Example result:

```json
{
  "corrected_image": "corrected.png",
  "label_audit": "label_audit.json",
  "pixel_preservation": "pixel_preservation.json",
  "case_id": "case-from-input",
  "status": "complete",
  "errors": []
}
```

## Honest partial behavior

Partial means the runtime could not truthfully satisfy all checks or required
outputs. The writer still creates `/app/output/result.json`, preserves any real
artifacts/audits, populates all recognized mandatory fields, and gives specific
errors. Missing string paths become `""`; other missing/unmapped values become
`null`. It never creates a blank PNG, copies the source as a claimed correction,
invents an audit, or fills an unknown mandatory field with fabricated content.

An unknown required semantic field forces partial even when known artifacts
exist. The agent should read that error and implement a case-specific truthful
mapping if the contract legitimately requires another artifact, then rerun.
Status enums are honored where possible. With `additionalProperties: false`,
auxiliary fields not declared by the schema are removed (except the
challenge-mandatory `case_id`).

If `case.json` itself cannot be read, a case-specific result cannot be derived;
fix input access rather than fabricating a contract.
