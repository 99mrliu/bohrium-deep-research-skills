# Output fields and evidence selection

All JSON is UTF-8. JSON booleans/null are standard JSON values; IDs and bboxes are never substituted with made-up values.

## `result.json`

The parser preserves the original `case_id` and creates a type-shaped placeholder for each top-level `output_contract` field. Object/list/string fields begin as `{}`, `[]`, and `""`; integer/number/boolean placeholders are `0`, `0.0`, and `false`, explicitly not task answers. A `default` supplied by the contract is respected. If a runtime bookkeeping value would conflict with a contracted field's type, the parser uses a `parse_...` bookkeeping field instead of destroying the contract type. Finalization rejects `null` unless the contract permits it.

Runtime fields:

- `status`: task status, initially `partial` (or `input_error`); it does not become `success` from parsing alone.
- `parse_status`: native extraction status, independent of task completion.
- `result_scope`: initially `native_pdf_parse_only`; change it when an agent has performed the actual requested task.
- `task_adaptation_required`: initially `true`; set to `false` only after every contract field is addressed.
- `sources`: source path relative to the input directory where possible, full SHA-256, page count, and preview files.
- `uncertainty`: current parser/task limitations. Keep unresolved items; remove only a warning actually resolved with evidence.
- `errors`: fatal input/document errors.
- `artifacts`: absolute paths to the generated machine-readable artifacts and preview directory.
- `parse_summary`: counts and audit outcome, not an answer-quality score.
- `change_records`: early partial write, discovery, parse completion, and subsequent agent adaptations.

An empty contracted answer after parsing is intentional. It prevents a generic parse from masquerading as the requested answer. The agent must fill it from the actual materials.

## `blocks.jsonl`

One JSON object per native text block. Important fields:

- `block_id`, `document_id`, `source_pdf`, `page`, `page_index`, `bbox`;
- `role`, `exclusion_reason`, `in_reading_order`, and `reading_order`;
- `section_id` and `section_path` when available;
- `table_id` for table-associated blocks;
- `text`: native lines joined by structural newlines;
- `raw_char_count`: sum of native span character counts, excluding structural newlines;
- `lines[]`: line bbox, direction, raw line text, and spans;
- `lines[].spans[]`: exact raw text, bbox, origin, font, size, flags, color, source order, character count, text hash, and final disposition.

Excluded spans are evidence too. Do not infer that `in_reading_order=false` means text was not extracted.

## `reading_order.md`

HTML comments carry stable IDs, pages, roles, and bboxes. Tables appear once as Markdown rather than once as table text and again as narrative. The file is a review surface, not a substitute for raw span JSON. Plain concatenation cannot visually encode every baseline shift; use `formulas.json` for superscript geometry.

## `tables.json`

Top-level `tables[]` and `continuation_groups[]`. Each table has `table_id`, source/page/bbox, actual detection strategy, dimensions, `data`, `cells`, `source_span_ids`, `unassigned_table_span_ids`, `unassigned_nonempty_span_ids`, `pymupdf_extract`, optional `caption_block_id`, Markdown, HTML, and continuation links. A continuation group contains its fragment IDs/pages, logical rows/Markdown, per-fragment row provenance, and any repeated headers removed only from the grouped view.

A cell has zero-based `row`/`column`, one-based page provenance at table/cell level, `row_span`, `col_span`, bbox, exact native text, and source spans. Continuation coordinates of a merged geometric cell have `merged_into` and empty text; read the master coordinate for its content. Empty does not automatically mean zero or not measured.

## `figures.json`

Top-level `figures[]`. Each candidate has a figure ID, document/page, bbox, kind, optional caption block, and geometry-only interpretation. Raster records include xref and pixel dimensions; vector records include the clustered path count. A candidate region is not a semantic classification, and table-interior paths are excluded.

## `formulas.json`

Top-level `formulas[]`. Each record has formula ID, source page/bbox, block/line ID, candidate kind, exact line text, optional trailing equation number, all raw line spans, candidate span IDs, and special-symbol codepoints. `raw_spans[].chars` preserves individual characters and geometry. `superscript_flag` is native formatting evidence. `interpretation` explicitly disclaims semantic math conversion.

## `document.json`

Document metadata and source hashes, parser/PyMuPDF versions, coordinate system, front-matter block IDs, section list, table continuation groups, repeated margin elements, warnings, summaries, preview index, and page layouts. `page_layouts[].reading_order` includes barriers and column assignments for targeted evidence lookup.

## `audit.json`

Per-document raw counts, disposition counts, unaccounted/duplicate/mismatch checks, source and partition hashes, replacement characters, and table orphan IDs. Global checks cover conservation, source hashes, preview completeness, and the explicit absence of OCR/external pipelines. Warnings and limitations remain even when status is `success`; success is not a guarantee of scientific correctness.

## `delivery_audit.json`

Written by `scripts/finalize_result.py` after the original case ID, non-null contract types, adaptation state, evidence IDs/pages/bboxes, and exact source quote substrings pass. The audit explicitly sets `semantic_correctness_proven` to false. Rejection leaves the delivered `result.json` unchanged.

## Evidence item pattern for agent adaptation

The contract may define its own evidence schema. Otherwise, use objects like:

```json
{
  "id": "doc_...:p0002:t000:r001c002",
  "kind": "table_cell",
  "page": 2,
  "bbox": [310.0, 416.0, 336.5, 442.0],
  "quote": "4.0"
}
```

For a formula, cite its formula ID and the relevant raw span IDs. For conflicting passages, cite both and describe the conflict. For unreported content, state the sections/tables searched and avoid assigning an evidence quote that does not exist.
