---
name: masked-label-typesetter
description: >-
  Downstream raster label replacement and Chinese/English/bilingual typesetting.
  Use when exact supplied Unicode text must replace old raster labels while an
  image model reconstructs only authorized target regions and every pixel outside
  those masks must remain identical. Provides deterministic Pillow layout,
  collision/contrast checks, scientific-token-safe wrapping, audits, and dynamic
  output_contract/result.json handling.
---

# Masked Label Typesetter

Produce the corrected raster, a label audit, a strict pixel-preservation report,
and `/app/output/result.json`. This is a **downstream raster engineering** skill,
not a translation service and not a prompt-only image-generation workflow.

## Non-negotiable rules

1. Copy the supplied target strings exactly. Do not translate, normalize, correct,
   abbreviate, remove qualifiers, or invent units. Do not infer language from the
   user's prose: use `case.json` (`zh`, `en`, or `bilingual`) only.
2. Use an image edit/generation model **only to remove old ink and reconstruct
   background**. Never accept model-drawn final letters, numbers, or symbols.
   Deterministically draw final text with Pillow and the audited fonts.
3. When old labels cover textured, graduated, illustrated, or otherwise unknown
   background, the runtime agent **must actually invoke the provided image-edit
   tool** before running the deterministic pipeline. Follow
   [references/model_reconstruction.md](references/model_reconstruction.md).
   A textual promise to call it, an unedited source, or a newly generated full
   figure is not reconstruction. If no required model call can be made, emit an
   honest partial result.
4. A known uniform target patch may use `background.strategy: solid`; a blank
   target patch with no old ink may explicitly use `original`. Do not use these
   exemptions to avoid a necessary reconstruction call.
5. Only each label's authorized binary mask may change. Model pixels, plates, and
   glyph pixels are clipped to that mask; source pixels are restored everywhere
   else. `outside_changed_pixels` must be zero.
6. Never split a scientific/non-CJK whitespace-delimited token, shrink below the
   minimum font size, overflow target bounds, clip a glyph, cover a protected
   object, overlap another label, or accept insufficient contrast. Change the
   reviewed geometry or fail honestly; do not weaken checks to obtain `complete`.
7. Treat explicit fonts as authoritative. A supplied `font_paths` list is the
   complete ordered fallback set; missing files or missing glyphs fail honestly
   instead of silently substituting an unlisted system font. `font_indexes` must
   match the resolved paths exactly.

## Runtime procedure

### 1. Read and inventory

Read `/input/case.json`, the case task, the supplied source image, target strings,
language mode, target regions, protected objects, font requirements, and the full
`output_contract`. Work only in `/app/work`; deliver only in `/app/output`.
Check source dimensions/mode and visually identify every old-label region and
nearby scientific mark that must survive.

The supported source modes are RGB and RGBA. Masks are full-canvas, 8-bit binary
(0 or 255), with 255 authorizing change. The plan schema and a complete template
are in [references/plan_schema.md](references/plan_schema.md).

Before editing, run the intake form of `contract.py` with `--partial` and no artifact arguments. It writes `/app/output/result.json` with the real `case_id`, all discoverable contract fields, and explicit missing-artifact errors; its nonzero status is expected at intake. If the raw contract shape is unsupported, manually write a contract-shaped partial rather than relying on the generic fallback.

```bash
python3 /skills/weekly-skill/scripts/contract.py /input/case.json \
  --output-dir /app/output --partial
```

### 2. Author reviewed masks and `plan.json`

Create `/app/work/plan.json` using the exact case text. Give every label a stable
ID, an authorized mask, permissible target bounds, exact `text.zh`/`text.en`, a
background strategy, alignment, and font-size limits. Record plot lines, arrows,
legends, scale bars, and other non-target objects as protected rectangles.

Use `mask_rect` for a reviewed rectangle. For polygons/unions/dilation, run:

```bash
python /skills/weekly-skill/scripts/make_masks.py /app/work/mask_spec.json \
  --output-dir /app/work/masks
```

Inspect the masks against the source. A mask must cover all old ink to be removed
and the complete permitted text/plate area, but no protected object. Do not use a
whole-figure mask. Masks of different labels may not overlap.

### 3. Reconstruct old-label background when needed

For each nontrivial old-label background, call the environment's provided image
edit/generation tool with the source (and mask guidance if supported). Ask only
for old-label removal and background reconstruction, with **no replacement
text**. Save the returned full-canvas image as `/app/work/reconstructed.png`, and
set `reconstructed_image` in the plan or label background rule. Record the actual
tool/model and request information in the plan's `reconstruction_provenance`.

Inspect the reconstruction inside the masks. Retry if old ink remains or the
background is implausible. Outside-model drift is not accepted as final output:
the compositor uses model pixels only inside the authorized masks. If the model
returns a different size/mode, do not resize it silently; fix the reconstruction
or return partial.

### 4. Lay out, composite, and audit offline

Use Python 3 with Pillow. No network, OCR, NumPy, fontTools, or external renderer
is required. The scripts include a Unicode SFNT cmap reader to reject missing
glyphs and `.notdef` substitution.

```bash
export PYTHONDONTWRITEBYTECODE=1
python /skills/weekly-skill/scripts/run_case.py \
  --case /input/case.json \
  --plan /app/work/plan.json \
  --work-dir /app/work \
  --output-dir /app/output
```

The runner performs these separate, inspectable stages:

- `label_layout.py`: selects only the required language strings; wraps explicit
  paragraphs and CJK text while preserving non-CJK scientific tokens; stores the
  exact whitespace replaced by each soft break; tries descending font sizes and
  preferred/grid/obstacle-edge candidate positions; measures actual glyph alpha
  including italic overhang; enforces bounds, minimum size, label/protected-object
  collisions, mask coverage, glyph coverage, and contrast. Opening punctuation is
  kept with the following content and closing punctuation with its preceding
  indivisible token without changing the reconstructed input string.
- `mask_compose.py`: composites original/reconstructed/solid background only
  through each binary mask, adds only authorized opaque plates, and draws exact
  baseline-aligned fallback-font runs with Pillow. It also saves `pretext.png`
  for an independent contrast audit.
- `audit_labels.py`: reconstructs the draw string from line records and soft-break
  separators, compares SHA-256 and every codepoint, checks actual ink bounds and
  clipping, conservative-box and actual-ink collisions, font size, glyph coverage
  and contrast, and compares all decoded source/final pixels outside the mask union.
- `contract.py`: reads the case's dynamic `output_contract`, copies only real
  artifacts to declared safe output paths, includes `case_id` and every required
  field, and writes `result.json`. Missing mandatory artifacts/unknown required
  mappings produce `status: partial` with explicit errors, never placeholder
  images or fabricated checks.
- `editable_svg.py`: when the contract declares an `.svg` image, emits the
  unchanged pre-text raster plus editable `<text>`/`<tspan>` nodes at the audited
  baselines. Each run records its audited font path/index and the remaining
  explicit fallback order. Cross-machine font substitution remains an explicit
  limitation.

To run stages separately, see [references/runtime_contract.md](references/runtime_contract.md).

### 5. Visually inspect and deliver

Open the corrected image at 100% or greater. Compare it with the source and check
all scientific tokens, superscripts/subscripts, Greek letters, punctuation,
language order, line breaks, old-ink removal, contrast, protected geometry, and
label alignment. Read both JSON audits. The deterministic text audit is a draw
record/codepoint check, **not an OCR claim**; visual inspection remains required.

If anything fails, revise only the masks, reconstruction, bounds, position, or
font choice and rerun. Do not edit protected pixels to make room. A complete
result requires both audits to pass and all mandatory contract outputs to exist.
Otherwise preserve any real audits and deliver `result.json` with `partial` and
specific limitations.

## Limitations

- No scientific translation or terminology inference is performed.
- Leading/trailing whitespace in a label paragraph is rejected as ambiguous;
  carriage returns and NUL are unsupported. Explicit newlines are preserved.
- A single indivisible token wider than the authorized bounds at minimum font
  size cannot be solved by this renderer; it returns partial rather than splitting.
- Protected objects use reviewed bounding boxes. Highly irregular protected
  geometry may need a more conservative box or a different authorized region.
- Contrast is a conservative pixel minimum over the text block (or an opaque
  plate), not an accessibility certification.
- Only local Unicode TTF/OTF/TTC fonts with supported cmap formats are used;
  missing glyphs fail instead of displaying tofu.
- Editable SVG output preserves text nodes and positions but cannot guarantee
  identical metrics on a machine without the audited fonts.

## Synthetic verification

`scripts/make_example.py` generates an explicitly synthetic source and runs the
full offline pipeline. `scripts/self_test.py` executes the actual regression
suite. See [examples/README.md](examples/README.md). The example uses exact solid
background reconstruction and therefore does not claim an image-model test.
