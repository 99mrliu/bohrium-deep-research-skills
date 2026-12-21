# Artifact contract

All JSON is UTF-8. Paths in `result.json` are relative to `--output`; rendered-image references point into `--work`.

## `result.json`

Created early and replaced after extraction. `case_id` is copied unchanged. `sources` records each discovered document's ID, path, SHA-256 and processing status (or uses `extraction_sources` if a contract reserves a different `sources` type). Every key in the original `output_contract` is present with its declared default, an empty array/object where appropriate, or `null`. Top-level `status` remains `partial` when extraction is ready but task fields are unanswered, and becomes `failed` on fatal input failure. The `_scan_ocr_guard` object describes extraction status separately so an unfinished task is not mistaken for a completed scientific answer. The agent must populate the original fields and update status/uncertainty after evidence review, then use `scripts/finalize_result.py` to check contract presence and cited block IDs and refresh manifest hashes.

Supported contract shapes are an object mapping field names to schemas/defaults, an object with a `fields` object, or a list of field-name strings/objects with `name`.

## `pages/doc-NNN/page-NNNN.txt`

Selected text for each page. Healthy pages use native Poppler text. OCR pages use line text when available. If OCR fails but native text exists, the text is retained and the audit labels the source `pdftotext_fallback`.

## `pages/doc-NNN/page-NNNN.json` and `.tsv`

Written for each attempted OCR page, including empty results. JSON fields include `image_width`, `image_height`, `backend`, `native_state`, `native_text`, `render_dpi`, and `lines`. Each line has:

- `text`, `bbox`, `bbox_normalized`, and `confidence`;
- `tokens`, each with text, boxes, confidence, and (where applicable) `confidence_basis`.

`bbox` is `[left, top, width, height]` in rendered pixels from the top left. `bbox_normalized` uses the same order in page-image-relative coordinates. TSV has the header:

```
level	page	block	paragraph	line	word	left	top	width	height	confidence	text
```

`level` is `line` or `token`. Vision tokens inherit line-candidate confidence; Tesseract token confidence is word confidence. Empty OCR pages contain a valid header and no rows.

## `blocks.jsonl`

One JSON object per native page block or OCR line. Every object has `document`, `page`, `bbox`, `confidence`, and `backend`. OCR lines also have normalized boxes, token counts/minimum token confidence, stable `block_id`, and rendered-image path. Native blocks have null boxes/confidence because this pipeline does not invent unavailable geometry or scores.

## `ocr_text.md`

A page-labelled transcript combining native, OCR, and explicitly labeled fallback text. `[No readable text recovered.]` is a status marker, not source text.

## `review_queue.json`

Contains the active threshold and items for missing inputs, document/render/OCR errors, no recovered text, and low-confidence lines. `low_confidence_tokens` identifies token text, confidence, and boxes. `blocking` means extraction could not perform a required action; `review` means visual checking is needed.

## `audit.json`

Records configuration, tool paths/selection, input hashes, native metrics and routing per page, OCR attempt/source/confidence summaries, warnings, and document errors. This is the first place to diagnose encrypted or malformed PDFs and unavailable dependencies.

## `manifest.json`

Lists output file sizes and SHA-256 hashes (excluding the manifest itself), plus the work location of rendered PNGs. Rendered images are intentionally not copied to output or bundled with the Skill.
