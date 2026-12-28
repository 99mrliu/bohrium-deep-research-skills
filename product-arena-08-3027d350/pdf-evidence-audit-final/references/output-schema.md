# Output fields and evidence selection

All JSON is UTF-8. JSON booleans/null are standard JSON values; IDs and bboxes are never substituted with made-up values.

## `result.json`

The parser preserves the original `case_id` and creates a placeholder for each top-level `output_contract` field. Object/list/string fields begin as `{}`, `[]`, and `""`; unknown numeric/boolean values begin as `null` rather than a fabricated number or factual falsehood. A `default` explicitly supplied by the contract is respected. If a runtime bookkeeping value would conflict with a contracted field's type, the parser uses a `parse_...` bookkeeping field instead of destroying the contract type.

Runtime fields:

- `status`: task status, initially `partial` (or `input_error`); it does not become `success` from parsing alone.
- `parse_status`: native extraction status, independent of task completion.
- `result_scope`: initially `native_pdf_parse_only`; change it when an agent has performed the actual requested task.
- `task_adaptation_required`: initially `true`; set to `false` only after every contract field is addressed.
- `sources`: source path relative to the input directory where possible, full SHA-256, page count, and preview files.
- `uncertainty`: current parser/task limitations. Keep unresolved items; remove only a warning actually resolved with evidence.
- `errors`: fatal input/document errors.
- `artifacts`: absolute paths to the generated machine-readable artifacts and preview directory.
- `parse_summary`: counts and audit outcome, not an answer-quality score; includes `symbol_inventory_count`.
- `document_index`: per document, the source/hash/page count, `front_matter` text and block IDs (title/authors/affiliation/abstract/keywords), an `outline` of sections (id/title/level/number/page/page_end/character_count), and structure `counts`.
- `page_provenance`: per page, native and reading-order character counts, block/table/figure/formula counts, and source/layout preview paths.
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

Top-level `tables[]` and `continuation_groups[]`. Each table has `table_id`, source/page/bbox, actual detection strategy, dimensions, `header_row_candidates`, `column_headers`, `fill_ratio`, `structure_confidence`, `data`, `cells`, `source_span_ids`, `unassigned_table_span_ids`, `unassigned_nonempty_span_ids`, `pymupdf_extract`, optional `caption_block_id`/`caption_text`, Markdown, span-aware HTML, and continuation links. A continuation group contains its fragment IDs/pages, logical rows/Markdown, per-fragment row provenance, and any repeated headers removed only from the grouped view.

A cell has zero-based `row`/`column`, one-based page provenance at table/cell level, `row_span`, `col_span`, bbox, exact native text, and source spans. Continuation coordinates of a merged geometric cell have `merged_into` and empty text; read the master coordinate for its content. Data cells (below the header rows) additionally carry `header_context` with `column_header` and `row_label` candidates (each `{cell_id,row,text}`) and `header_semantics="structural_candidate_not_verified"`. `html` renders header rows as `<th>` and merged masters with `rowspan`/`colspan`. `structure_confidence="text_fallback_low_fill"` marks a low-fill text-strategy candidate that may be columnar body text rather than a real table. Empty does not automatically mean zero or not measured.

## `figures.json`

Top-level `figures[]`. Each candidate has a figure ID, document/page, bbox, kind, optional `caption_block_id`/`caption_text`/`caption_page`, and geometry-only interpretation. Raster records include xref and pixel dimensions; vector records include the clustered path count. The linked caption block carries `figure_ids` and `caption_for="figure"` as a back-link. A candidate region is not a semantic classification, and table-interior paths are excluded.

## `formulas.json`

Top-level `formulas[]` and `symbol_inventory`. Each record has formula ID, source page/bbox, block/line ID, candidate kind, exact line text, optional trailing equation number with `equation_number_bbox`/`equation_number_char_range`, `dominant_baseline`/`dominant_size`, all raw line spans, candidate span IDs, special-symbol codepoints, and `script_structure`. `raw_spans[]` carries `baseline_offset`, `size_ratio`, and `script_candidate` (`superscript_candidate`/`subscript_candidate`); `raw_spans[].chars` preserves individual characters, geometry, and per-char `baseline_offset`. `superscript_flag` is native formatting evidence. `symbol_inventory[]` aggregates each special character with codepoint, Unicode name, count, pages, and formula IDs. `interpretation` explicitly disclaims semantic math conversion.

## `document.json`

Document metadata and source hashes, parser/PyMuPDF versions, coordinate system, front-matter block IDs, section list (each with `content_block_ids`, `paragraph_block_ids`, `page_end`, `character_count`), table continuation groups, repeated margin elements, warnings, summaries, preview index, and page layouts. `page_layouts[].reading_order` includes barriers and column assignments for targeted evidence lookup. The `artifacts` map also names `document_outline.md` and `audit_report.md`.

## `document_outline.md`

Human-readable front matter (title/authors/affiliation/abstract) and a numbered, indented section outline. Each section line gives the native title, page range, and content character count, followed by an HTML comment with the stable section/block ID and bbox. Organizational only; native text is unchanged.

## `audit.json`

Per-document raw counts, disposition counts, unaccounted/duplicate/mismatch checks, source and partition hashes, replacement characters, and table orphan IDs. `documents[].pages[]` adds per-page native/span counts, per-disposition character counts, reading-order vs excluded characters, a page-level source-stream hash, and a per-page conservation pass. Global checks cover conservation, source hashes, preview completeness, and the explicit absence of OCR/external pipelines. Warnings and limitations remain even when status is `success`; success is not a guarantee of scientific correctness.

## `audit_report.md`

Human-readable rendering of the audit: per-document source/hash/page count, total and per-page character provenance table (reading order, tables, captions, headers, footers, other excluded, empty, conservation), structure counts, front-matter title, non-empty table-cell orphans, global checks, warnings, and limitations. Contains no timestamps so repeated runs are byte-identical.

## `delivery_audit.json`

Written by `scripts/finalize_result.py` after the original case ID, contract fields/types, adaptation state, and evidence citations pass. The audit explicitly sets `semantic_correctness_proven` to false. Rejection leaves the delivered `result.json` unchanged.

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
