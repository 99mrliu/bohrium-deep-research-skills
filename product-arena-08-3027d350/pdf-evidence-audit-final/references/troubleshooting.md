# Troubleshooting and honest recovery

## Missing or malformed case JSON

The CLI exits `2`, writes `result.json` with `status=input_error` when the output directory is usable, and records the parsing error. A syntactically unreadable case has no recoverable original `case_id` or contract, so those cannot be invented. Correct the input rather than creating a replacement case.

## Valid case but no PDF

Discovery checks actual references, suffixes, and magic bytes. If none exists, the original case ID and contract placeholders remain, status is `input_error`, and the error states that no actual PDF was found. Do not use the synthetic fixture as a substitute.

## Encrypted, corrupt, or zero-page PDF

No password guessing or repair-by-conversion is attempted. A single unreadable required input is `input_error`; with multiple PDFs, successfully parsed documents may support `partial`, with the failed source named. Preserve the error and source path for manual handoff.

## Image-only pages or scanned PDF

This skill never invokes OCR. Pages with very little native text and embedded images are listed as possible scanned pages, and status normally becomes `partial`. A PDF can also contain important image figures on otherwise native pages; that alone is not a failure. If a required answer exists only in pixels, report that it cannot be read by this skill.

## Reading order looks wrong

Open the affected `*_layout.png` and its `*_source.png`. Compare `document.json -> page_layouts` with `reading_order.md`. Check whether a wide sidebar became a cross-column barrier, whether a gutter was too narrow, or whether native text boxes overlap. Cite block IDs and state the ambiguity. Do not reorder text in a way that breaks the raw character audit; if manually interpreting a different order, describe it as an agent correction in change records.

## Header/footer removed incorrectly

All excluded text remains in `blocks.jsonl` with role and exclusion reason. Repeated margin detection uses whitespace/number normalization only for matching. Recover a needed quote from the raw block and disclose the false-positive heuristic. Do not copy running matter into the main reading order without explaining the correction.

## Heading hierarchy looks wrong

Font size and numbering are heuristic evidence, especially with custom publisher styles. Verify against the layout preview. If the case requires a corrected hierarchy, retain original block IDs and record agent changes; never alter raw span text to make a title look cleaner.

## Missing table or implausible cells

Check whether the table is an image: this parser cannot recognize it. For a native borderless table, text-strategy fallback may be uncertain. Compare `data`, `pymupdf_extract`, cell bboxes, non-empty orphan span IDs, and source preview. Check `structure_confidence`: `text_fallback_low_fill` (low `fill_ratio`) means the candidate may be columnar body text misread as a table — verify against the layout preview before quoting it. Use `header_context`, `header_row_candidates`, and `column_headers` to relate data cells to header candidates; these are structural, not verified semantics. Cross-page groups require adjacent-page grid agreement plus repeated-header or explicit-continuation evidence. Inspect `continuation_groups` and fragment provenance; do not manually merge same-shaped independent tables. Mark unresolved headers or continuations as uncertain rather than padding cells.

## Decimal points or symbols appear out of order in PyMuPDF extraction

The raw-span cell matrix and `pymupdf_extract` are deliberately separate. Native character geometry can produce a different order from a library's cell extraction. Use raw spans and preview together; quote only what is supported, and note the discrepancy. Do not normalize `1.0` to `1` or infer a missing decimal.

## Formula looks flattened

Plain line text does not encode baseline shifts. Inspect `script_structure`, `raw_spans[].superscript_flag`, `raw_spans[].script_candidate`, `baseline_offset` (per span and per character), `size_ratio`, span origins, character bboxes, Greek codepoints, and source PNG. `subscript_candidate`/`superscript_candidate` are geometric candidates relative to the line's dominant baseline, not confirmed semantics. Preserve raw spans in the answer evidence. Do not invent braces, LaTeX commands, or mathematical interpretation.

## Section outline or per-page report looks wrong

`document_outline.md` and `audit_report.md` are organizational/review surfaces over unchanged native blocks. If a section's `content_block_ids`, `page_end`, or character count looks wrong, check the heading hierarchy and reading order first (the outline inherits them); correct the underlying role/order with disclosed agent change records rather than editing the outline text. If a per-page conservation row fails, treat it as `partial` and investigate the span dispositions before answering. Figure caption back-links (`figure_ids`, `caption_text`, and the `<!-- figure: ... -->` comments) are geometric proximity candidates; verify against the preview when a caption could belong to a nearby panel.

## Character conservation fails

Treat this as `partial` and investigate before answering. Check `unaccounted_character_count`, `duplicate_span_assignment_count`, `span_text_mismatch_ids`, and stream hashes. Conservation can fail because of an implementation/serialization problem; it must not be bypassed by editing the audit to `true`.

## Replacement or garbled characters

The audit counts U+FFFD but cannot repair a broken publisher font map. Quote raw text only if appropriate, inspect the source preview, and mark affected readings uncertain. No OCR fallback or language-model glyph guessing is allowed.

## Contract remains empty after parser success

That is expected before agent adaptation. `parse_status=success` covers native extraction only and task `status` stays `partial`. Read the original question, select targeted evidence, fill every original field, update result scope and adaptation status, and append a change record. Run `scripts/finalize_result.py`; it rejects premature success and invalid evidence references without changing the result. Returning the entire `reading_order.md` is not contract completion.
