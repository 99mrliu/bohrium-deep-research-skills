# Native parsing methods and decision boundaries

## Source identity and raw spans

The CLI recursively examines case references and actual input files, including extensionless `%PDF-` files. Document IDs derive from source-byte SHA-256. Each page is extracted with `page.get_text("rawdict", flags=fitz.TEXTFLAGS_RAWDICT)`. Raw characters are concatenated without Unicode normalization, hyphen repair, glyph substitution, or LaTeX conversion. Font, size, flags, color, origin, line direction, native indices, and page/bbox provenance are retained.

`blocks.jsonl` includes excluded running matter and table-associated content. Structural newlines are not claimed source glyphs. Character conservation is calculated on raw spans before those separators are added.

## Running matter, front matter, and sections

Blocks near page margins become running headers/footers only when their detection key repeats on at least two pages and at least half the document; standalone folios are also marked. Raw variants remain in block output.

Title selection uses strong first-page font evidence rather than simply the topmost bold line. Adjacent same-style title blocks can become `title_continuation`. Bounded candidates between the title and the first abstract/confident section can become `authors` or `affiliation`; bold bylines are not allowed to become section boundaries. Inline `Abstract`/`摘要` and `Keywords`/`关键词` prefixes receive explicit roles. After reading-order construction, reference entries remain within the References range and are not promoted to sections; Appendix/Supplementary or a new confident section ends that range. These are deterministic structural candidates, not semantic identification.

Each section additionally accumulates the native content blocks assigned to it in reading order: `content_block_ids`, the subset with paragraph role (`paragraph_block_ids`), the last page reached (`page_end`), and the summed native character count of those content blocks (`character_count`, excluding the heading block itself). `document_outline.md` renders the front matter and this numbered hierarchy with page ranges and stable section/block IDs. This is organizational metadata over unchanged native blocks; no text is merged, rewritten, or inferred.

## Reading order

Headers, footers, empty blocks, and native table blocks are removed from narrative ordering; tables re-enter as structured entries with their captions. Entries wider than 52% of the page and tables spanning the central gutter become geometric barriers. Titles, abstract headings, and level-1 sections also become barriers; subsections require geometric support.

Within a band, persistent vertical whitespace gutters define two to four columns. Entries are assigned by maximum horizontal overlap, then emitted left to right and top to bottom. A narrow entry entirely inside a gutter receives a disclosed nearest-column fallback instead of being appended silently at the end. `document.json` stores bands, barriers, column assignments, and final order. Floating sidebars, overlapping text, vertical writing, and merged native blocks can remain ambiguous and require preview inspection.

## Native tables and continuations

The parser calls `page.find_tables()` first and uses `find_tables(strategy="text")` only when no default table exists. Each table records the actual strategy. The cell grid is read from `table.rows[r].cells`, the authoritative row-major structure that matches `extract()`; the flat `table.cells` list is not row-major when merged cells are present and is used only as a fallback. A reconstructed cell matrix uses native spans whose centers lie within cell boxes; PyMuPDF's original `extract()` is retained separately.

Merged cells are detected geometrically: PyMuPDF marks merged-away grid slots as `None`, so each master cell's `row_span`/`col_span` is measured from its bbox against the grid boundaries, and `None` slots receive `merged_into` pointing at the covering master. Uniform tables keep span 1 and are unchanged. Non-empty table-region spans not assigned to a cell generate a warning and prevent a clean parse status.

Header correspondence is structural, not verified semantics. `header_row_candidates` is row 0, plus row 1 when row 0 carries a merged (multi-layer) header cell. Each data cell gets a `header_context` with the deepest column-header candidate and a column-0 row-label candidate, each carrying its source cell ID; `column_headers` lists the per-column header. `html` renders header rows as `<th>` and merged cells with `rowspan`/`colspan`. `fill_ratio` (non-empty cells over grid size) and `structure_confidence` flag low-fill text-strategy candidates (`text_fallback_low_fill`) so a columnar body text misread as a table is disclosed rather than trusted; this is metadata, not a rejection gate, and does not change parse status.

Adjacent-page fragments are grouped only when all conditions hold:

- previous fragment is in the lower half of its page and the next fragment starts in the upper half of the next page;
- column counts and relative x-grid positions match within tolerance;
- the first rows match exactly after detection-only whitespace/case normalization, or the next caption explicitly says continued/续表.

The logical `continuation_groups[]` view retains fragment provenance. Only an exact repeated header is omitted from that view, and the omission is recorded. Explicit continuation without a repeated header preserves every row. Original `tables[]`, cells, spans, and reading-order fragments are never rewritten. Matching schemas alone are insufficient.

## Figure and formula geometry

`figures.json` records embedded raster images and vector-path clusters; table-interior paths are excluded. Nearby captions are linked by block ID in both directions: the figure carries `caption_text`/`caption_page`, and the caption block carries `figure_ids` and `caption_for`. `reading_order.md` emits an inline `<!-- figure: ... -->` comment at the caption and a per-page figure index. These are geometric candidates, not semantic figure recognition.

A native line becomes a formula candidate when it contains Greek/math Unicode, a superscript, or a trailing equation number. Entire raw lines, character bboxes/origins, fonts, flags, codepoints, and superscript evidence are retained. Plain text such as `mc2` must be read together with the separate superscript span. No mathematical semantics are inferred.

Script structure is disclosed geometrically relative to the character-weighted modal baseline of the line: each span gets a `baseline_offset`, `size_ratio`, and a `script_candidate` of `superscript_candidate` (native superscript flag, or raised origin with smaller size) or `subscript_candidate` (lowered origin with non-larger size); `script_structure` lists those spans, and each raw character also carries its `baseline_offset`. A trailing equation number additionally gets `equation_number_bbox` and `equation_number_char_range` located from the native character boxes. A document-level `symbol_inventory` aggregates Greek/math/special characters with codepoint, Unicode name, count, pages, and formula IDs. These are formatting candidates, not LaTeX or mathematical interpretation.

## Conservation and task finalization

Every raw span receives one disposition: `reading_order`, `header`, `footer`, `table_region`, `table_caption`, `empty_span`, or `other_excluded`. Counts, source/partition SHA-256 streams, duplicate assignments, and serialized text hashes are checked. Non-empty table-cell orphans are separately visible. Conservation cannot detect incorrect publisher encoding or wrong-but-character-preserving reading order.

The same dispositions are also aggregated per page: `audit.json -> documents[].pages[]` records each page's native character count, span count, per-disposition character counts, reading-order vs excluded characters, a page-level source-stream SHA-256, and a per-page conservation pass. `audit_report.md` renders this as a human-readable per-page table together with structure counts, front matter, orphans, global checks, warnings, and limitations. `result.json` carries `page_provenance` (per-page counts and preview paths) and `document_index` (front-matter text plus the section outline) so the main result is itself complete and reviewable.

The parser's clean result is `parse_status=success` with task `status=partial`. The agent must complete the original contract and run `scripts/finalize_result.py`. That gate checks case identity, contract field presence/types, adaptation state, and evidence ID/page/bbox consistency. It is a structural final check, not proof of scientific correctness.
