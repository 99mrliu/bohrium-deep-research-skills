# Practical image-edit and audit prompt templates

These are payloads for **actual calls** to the runtime's image generation/edit tool. Replace bracketed fields with exact intake values, attach the referenced image/mask/crop, and save the returned artifact. Do not output a template as if it were an edited image. Do not ask the model to decide translations.

## 1. Local background reconstruction plus exact target text

Use when the edit model reliably renders text:

> Edit only the masked region in the attached source figure. Target label ID: [ID]. Replace the old label with exactly this authoritative text, preserving every character: "[TARGET]". Requested language: [zh|en|bilingual]. Use [FONT/WEIGHT/SIZE] and [ALIGNMENT]. Legal rendered lines, if needed: [LINES]. Reconstruct the original local background and preserve the original label's association with [OBJECT]. Keep canvas dimensions, all unmasked pixels, non-target text, graphical geometry, colors, arrows, and relationships unchanged. Do not translate, shorten, autocomplete, restyle, or add any text. Do not delete qualifiers, punctuation, Greek letters, signs, subscripts, superscripts, spaces, or units. Do not regenerate the full figure.

Inspect the returned image for both exact text and unmasked drift. If the tool accepts separate protected masks, attach them.

## 2. Local text removal/background reconstruction for deterministic typesetting

Use when exact glyph placement will be overlaid after the model call:

> Inpaint only the masked old-label ink in the attached image. Reconstruct the local background consistent with its immediate surroundings. Do not generate any letters, numbers, symbols, logos, or new graphics. Preserve every unmasked pixel and all protected lines, arrows, marks, colors, and neighboring labels. Return the original canvas/crop registration without resizing or global enhancement. Target IDs: [IDS].

Then overlay only the authoritative string using the required font. The model call reconstructs the background; it is not evidence that the final overlaid text is correct. Audit the final composite.

## 3. Long bilingual scientific label

> Perform a local edit of [ID/REGION] only. Use the approved pair verbatim: Chinese "[ZH_TARGET]"; English "[EN_TARGET]". Order and separator: [CASE_ORDER_SEPARATOR]. Keep both lines adjacent and associated with [OBJECT]. Use this exact reflow if supplied: [ZH_LINES] and [EN_LINES]. Maintain all qualifiers and scientific notation; never substitute an acronym or shorter synonym. Fit through legal line wrapping, spacing, and modest size adjustment without touching [PROTECTED_GRAPHICS]. Add no third language, caption, punctuation, or explanation.

If no order/separator was specified, say so in the manifest and use the Skill's layout default rather than claiming it was required by the case.

## 4. Focused repair after an audit failure

> The previous local edit failed this concrete check: [EXACT_MISMATCH_OR_COLLISION]. Edit only [FAILED_ID] within the attached new mask. The required text is exactly "[TARGET]". Correct [WRONG_GLYPH/LINE_BREAK/POSITION] while retaining all other already accepted labels and every unmasked graphic. Do not paraphrase or normalize the target. Return the full canvas with unchanged registration.

Use the latest accepted image, not the original that still contains other errors. Re-audit the entire figure afterward.

## 5. Independent visual/OCR review prompt

Use a separate visual review call where available; this does not replace the initial image-edit call:

> Inspect the attached final figure only. Transcribe the visible text in each numbered region verbatim, preserving line breaks, case, punctuation, Greek letters, signs, superscripts, subscripts, and units. Report clipping, overlap, old text residue, unreadable text, and any connector/object association problem. Do not propose translations or scientifically improved wording. Mark uncertain glyphs explicitly rather than guessing. Regions: [IDS_AND_BOXES].

Compare the response with the authoritative ledger yourself. A visual reviewer can err, especially on `μ/µ`, `−/-`, and superscripts; retain uncertainty when evidence is inconclusive.

## Manifest entry per real call

```json
{
  "request": 1,
  "tool_or_model": "actual exposed name",
  "operation": "masked_edit",
  "input": "/app/work/accepted.png",
  "mask": "/app/work/mask_001.png",
  "target_ids": ["dose_en"],
  "returned_output": "/app/work/edit_001.png",
  "accepted": false,
  "reason": "Unmasked connector changed; rejected"
}
```

Record actual names and paths only. Never include API keys, account details, or fabricated call IDs.
