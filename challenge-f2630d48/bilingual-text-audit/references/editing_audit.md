# Constrained editing, layout, and verification checklist

## Target-region plan

Create a table in the edit manifest with `label_id`, source box, replacement box, mask/crop path, associated graphical object, and protected nearby objects. Use the smallest mask that fully covers old glyphs and antialiasing. Keep old label pixels from leaking through, but do not erase a connector to make text fit.

For each edit call, use the latest accepted canvas and only the current target mask. Save returned outputs separately so a failed call cannot destroy the last accepted version. Reject an output if dimensions, crop registration, unrelated colors, shapes, or unchanged text drift.

## Layout order

1. Preserve the authoritative string and required language/order.
2. Try line wrapping at legal boundaries; keep number–unit and scientific modifier–head relationships readable.
3. Adjust line spacing and alignment; maintain a consistent bilingual pairing style.
4. Reduce font size modestly within the case's font rules and the figure's hierarchy.
5. Move the complete label only within free space without changing its association or covering marks.
6. If it still does not fit, record the constraint and request a localized repair; never truncate or translate your way out.

Do not insert spaces between Chinese characters, add a hyphen at a wrap, replace minus with hyphen, flatten superscripts, or turn scientific notation into plain text. Avoid all-capital restyling and arbitrary punctuation between bilingual counterparts. Respect requested font family, weight, size, and text order.

## Independent audit sequence

- Reopen the actual final PNG/JPEG/SVG; check that it is nonempty and has the intended canvas.
- OCR the full canvas to detect missing/unexpected text, then inspect each target region at high zoom. Full-canvas OCR alone can miss small labels; cropped OCR alone can detect no accidental extra text.
- Use a separate visual pass for line breaks, clipping, contrast, and object association. OCR confidence is not glyph correctness.
- Build observations from the final artifact and run `validate_labels.py`. Investigate every error rather than editing the expected ledger to match output.
- For raster output, align source/final and inspect differences outside the union of target masks. Antialiasing or resampling may create benign differences; report the metric and threshold used rather than claiming zero change without evidence.
- For vector output, compare non-target DOM nodes and geometry. Also rasterize/inspect if possible, because valid XML can still have overlapping text.
- After any repair, rerun all labels and preservation checks: a local repair can damage a previously accepted label.

## Release checklist

### Authority and language

- [ ] Every case-supplied target has a ledger ID; unchanged visible labels are also listed.
- [ ] Chinese–English pairs match the supplied mapping and remain attached to the same object.
- [ ] No qualifier, unit, digit, sign, Greek letter, accent, subscript, superscript, or punctuation was dropped or substituted.
- [ ] The delivered language mode and requested font rules are exact; no unrequested version was added.

### Visual layout

- [ ] All lines are complete, legible at delivery size, and inside the canvas.
- [ ] No text–text overlap, clipping, old-ink residue, or accidental hyphenation exists.
- [ ] Labels do not cover key marks; alignment, hierarchy, leading, and contrast are consistent.
- [ ] Arrows/connectors still identify the same objects.

### Preservation and evidence

- [ ] The real model call(s), inputs, masks, returned files, and failures are in the edit manifest.
- [ ] Only target regions changed; unchanged text and non-target graphics were checked.
- [ ] Observations came from the final artifact and audit limitations are explicit.
- [ ] `result.json` matches the raw contract, all declared files exist, and partial work is not called success.

If a check cannot be performed with available tools, mark it `not_checked` with a reason. Never convert missing evidence into a pass.
