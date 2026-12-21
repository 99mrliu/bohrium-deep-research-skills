---
name: bilingual-text-audit
description: Repair and re-layout scientific figure labels in Chinese, English, or bilingual form from the case's authoritative text; actually invoke the provided image generation/edit model for constrained local edits, preserve every non-target graphic and relationship, and independently audit exact glyphs and the case output_contract.
---

# Bilingual scientific label repair

Produce the corrected figure, a label audit, and the case-specific `result.json`. This is an execution workflow, not prompt advice.

## Non-negotiable rules

1. **The case is the label authority.** Use the exact replacement strings and approved Chinese–English mappings in `/input/case.json` and `/input/task.md`. Never improve, translate, transliterate, abbreviate, or complete a term from memory. Never remove or weaken qualifiers such as *untreated*, *lipopolysaccharide-stimulated*, *recombinant*, *human*, *C-terminal*, *n = …*, or *mean ± SD*. If the supplied text seems wrong, preserve it and record the concern.
2. **Match code points, not approximate words.** Preserve case, spaces, punctuation, Greek letters, accents, hyphens/minus signs, subscripts, superscripts, units, digits, and `±`. Do not Unicode-normalize a mismatch away. A line break may change only when the case permits reflow; it must not delete a word separator or introduce hyphenation.
3. **Obey the requested language exactly.** `zh`, `en`, and `bilingual` are different deliverables. Do not infer language from the prompt's language. Do not add an unrequested translation or produce an extra language version. In bilingual mode, include both approved counterparts with their original association; in monolingual mode, do not retain source-language copies unless the authoritative target explicitly contains them or they are non-target labels required to remain.
4. **Edit only target label regions.** Preserve all non-target text, marks, geometries, colors, legends, axes, arrows, connectors, and object-to-label relationships. Never regenerate the whole figure when a local edit is possible. A prettier or more plausible redesign is a failure.
5. **Actually call the image model.** Locate the image generation/edit tool exposed by the runtime and invoke it with the source image and a constrained local mask/crop. Merely writing a prompt, describing an edit, or running the synthetic example does **not** satisfy a real case. Record the actual tool/model name and each request/result in an edit manifest. If no image edit model is available, do not pretend otherwise: retain any useful partial artifact, mark the run partial/failed, and state the limitation.
6. **Audit the delivered image independently.** Reopen the final file, use OCR and/or a separate visual inspection pass, and compare observed text with the authoritative ledger. An edit prompt, an OCR suggestion, or a self-declared success is not proof. Do not report a pixel-perfect match or OCR coverage that was not measured.

## 1. Intake and contract first

Work under `/app/work`; deliver under `/app/output` (or the paths explicitly supplied by the runtime). Read all of:

- `/input/case.json`: `case_id`, source figure(s), target labels and locations/objects, approved mappings, requested language, font requirements, and `output_contract`;
- `/input/task.md`: additional constraints;
- `environment/resources.yaml` when present: available fonts, image tools/models, OCR, and other resources.

Inspect image dimensions and format before editing. Resolve the output contract **before** choosing filenames. Do not assume that a generic name such as `corrected.png` overrides a required case filename. Read [references/output_contract.md](references/output_contract.md) for the dynamic fallback.

Immediately create an honest intake result (the default is `partial`; a nonzero exit is expected while values remain unresolved):

```bash
mkdir -p /app/work /app/output
python3 /skills/weekly-skill/scripts/build_result.py \
  --case /input/case.json --output-dir /app/output
```

Re-read this file to confirm the verbatim `case_id` and all discoverable contract keys. If the contract shape is unsupported, manually create a contract-shaped partial from the raw case rather than silently using the fallback.

Create `/app/work/label_ledger.json` containing **every visible authoritative label**, including unchanged non-target labels, with stable IDs, exact target strings, language, pair/group association, and target/unchanged status. Use [references/label_ledger.md](references/label_ledger.md). If the source contains text not accounted for by the case, preserve it and include it as unchanged rather than silently deleting it. If target identity, language, or approved text is ambiguous, do not invent a resolution; record it and produce an honest partial result.

## 2. Plan the smallest safe edit

For each target label, record its source bounding region, associated object, replacement ID(s), and whether the background is flat, textured, or intersects graphics.

- Expand the mask only enough to remove old ink and antialiasing. Protect nearby arrows, rules, symbols, and neighboring labels with the mask or explicit protected regions.
- Prefer independent local edits over one large mask. Never let a later edit overwrite an earlier accepted label or a non-target region.
- Estimate the longest line using the required font. Reflow at existing word boundaries; for Chinese, break between characters without inserting spaces. Keep a scientific term, number, and unit together where feasible. Do not insert a hyphen that is absent from the target.
- Fit by reflow, modest font-size adjustment, and movement within the target label's free space—in that order. Keep font hierarchy and baseline alignment consistent. Never solve overflow by truncating, paraphrasing, reducing to an acronym, or covering a graphic.
- For bilingual labels, use the case's requested order and separator. If none is specified, keep each pair adjacent, normally Chinese above English, with consistent leading and a visually subordinate but legible second line. This is a layout default, not permission to alter text.

See [references/editing_audit.md](references/editing_audit.md) for layout and preservation checks.

## 3. Invoke constrained generative editing

Use the actual available image-generation/edit tool; adapt its API parameters rather than inventing a tool name. Supply the source image, local mask/crop, and a complete prompt from [references/prompt_templates.md](references/prompt_templates.md). A useful division of labor is:

1. invoke the edit model to remove/reconstruct only the target text background and, when reliable, place the exact target text;
2. if exact text rendering needs a deterministic overlay, preserve the model-reconstructed local background and typeset the authoritative string without changing any other region;
3. invoke the edit model again only for a failed local region, using the latest accepted image and a fresh constrained mask.

Even for an editable vector source, invoke the provided image edit model when the runtime supplies one; keep the vector/text overlay deterministic if that gives better glyph fidelity. Do not claim that an SVG-only or Pillow-only path exercised the model.

After every call, save the actual returned image and record request number, tool/model, input, mask/crop, target IDs, output, and failures. Do not log credentials. Reject whole-canvas drift immediately. Budget calls for verification and repair rather than spending all calls on initial generation.

## 4. Independent text and visual audit

On the **final candidate**, not an intermediate:

1. Run an available OCR engine and/or an independent visual model pass without giving it permission to paraphrase. Inspect difficult glyphs at high zoom. OCR output is evidence, not authority; manually resolve low-confidence Greek letters, signs, subscripts, superscripts, and units.
2. Create `label_observed.json` with one entry per ledger ID, exact observed logical text or rendered lines, method (`ocr`, `visual`, `svg_dom`, or a combination), bounding box when available, and uncertainty. Do not copy expected text into observations without inspecting the artifact.
3. Run exact validation:

```bash
python /skills/weekly-skill/scripts/validate_labels.py \
  --ledger /app/work/label_ledger.json \
  --observed /app/work/label_observed.json \
  --report /app/output/label_audit.json
```

A zero exit status means the encoded comparisons passed; it does not prove visual quality or OCR completeness. Nonzero means missing/mismatched labels, invalid layout boxes, or structural language errors. Read the report, repair only failed targets, and rerun the full audit.

4. Compare source and final outside the union of target masks. For raster images, inspect an aligned difference image and quantitative changed-pixel bounds where tools permit; for vectors, compare non-target DOM/geometry. Confirm canvas size, connector endpoints, z-order, color, and all unchanged labels. A model call count or a clean OCR report cannot substitute for this check.
5. Check requested language, text completeness, collisions, clipping, contrast, and association at 100% zoom and at the delivered resolution. If any required item cannot be checked, list it as an uncertainty instead of marking it verified.

The audit JSON should distinguish `expected`, `observed`, `comparison`, `method`, and `limitations`; do not turn an unchecked field into `pass`.

## 5. Deliver exactly the requested artifacts

Place the actual requested language version and label audit in `/app/output`. Generate `result.json` from the case, not from a hard-coded schema:

```bash
python /skills/weekly-skill/scripts/build_result.py \
  --case /input/case.json \
  --output-dir /app/output \
  --image /app/output/<actual-corrected-image> \
  --audit /app/output/label_audit.json \
  --candidate /app/work/result_values.json \
  --status success
```

The script recognizes common JSON-Schema-style contracts, fills only evidenced values, includes all required keys it can discover, and writes unresolved required keys as explicit null/empty placeholders with a non-success status and limitations. Supply case-specific values through the candidate JSON; never invent a measurement or path to make the script exit successfully. Verify required filenames, JSON types, and artifact existence against the raw contract afterward.

If editing or verification is incomplete, still write `result.json` from intake with the real `case_id`, a non-success status where the contract allows it, existing artifact paths only, and concrete limitations. Do not label a partial result `success`.

## Final release checklist

- [ ] The real image edit model was invoked and its actual returned artifact was used, or the result is explicitly partial/failed.
- [ ] Every authoritative string and qualifier is present exactly; no self-approved translation or abbreviation exists.
- [ ] The output language and number of language versions match the case.
- [ ] No clipping, overlap, unreadably small type, or obscured graphic remains.
- [ ] Every non-target graphic, unchanged label, and relationship is preserved.
- [ ] Final-artifact OCR/visual evidence and exact ledger validation are recorded; uncertainties remain visible.
- [ ] Only requested artifacts are delivered, with the required names.
- [ ] `result.json` contains `case_id`, satisfies every raw `output_contract` requirement, and honestly reflects partial work.

## Offline example (not a model test)

From the local competition directory containing `skill/` and `outputs/`, run:

```bash
PYTHONDONTWRITEBYTECODE=1 python skill/scripts/run_synthetic_example.py
```

It uses an editable SVG plus a deterministic Pillow drawing backend to create `outputs/example/corrected.svg`, `corrected.png`, `label_audit.json`, and `result.json`. It is entirely synthetic and offline. It tests ledger/reflow/result plumbing and targeted SVG editing; it **does not call or evaluate an image generation model, OCR engine, or real scientific figure**. See [examples/minimal/README.md](examples/minimal/README.md).
