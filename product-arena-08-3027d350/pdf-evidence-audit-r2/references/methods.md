# Native parsing methods and decision boundaries

## Source identity and raw spans

The CLI recursively examines case references and actual input files, including extensionless `%PDF-` files. Document IDs derive from source-byte SHA-256. Each page is extracted with `page.get_text("rawdict", flags=fitz.TEXTFLAGS_RAWDICT)`. Raw characters are concatenated without Unicode normalization, hyphen repair, glyph substitution, or LaTeX conversion. Font, size, flags, color, origin, line direction, native indices, and page/bbox provenance are retained.

`blocks.jsonl` includes excluded running matter and table-associated content. Structural newlines are not claimed source glyphs. Character conservation is calculated on raw spans before those separators are added.

## Running matter, front matter, and sections

Blocks near page margins become running headers/footers only when their detection key repeats on at least two pages and at least half the document; standalone folios are also marked. Raw variants remain in block output.

Title selection uses strong first-page font evidence rather than simply the topmost bold line. Adjacent same-style title blocks can become `title_continuation`. Bounded candidates between the title and the first abstract/confident section can become `authors` or `affiliation`; bold bylines are not allowed to become section boundaries. Inline `Abstract`/`摘要` and `Keywords`/`关键词` prefixes receive explicit roles. After reading-order construction, reference entries remain within the References range and are not promoted to sections; Appendix/Supplementary or a new confident section ends that range. These are deterministic structural candidates, not semantic identification.

## Reading order

Headers, footers, empty blocks, and native table blocks are removed from narrative ordering; tables re-enter as structured entries with their captions. Entries wider than 52% of the page and tables spanning the central gutter become geometric barriers. Titles, abstract headings, and level-1 sections also become barriers; subsections require geometric support.

Within a band, persistent vertical whitespace gutters define two to four columns. Entries are assigned by maximum horizontal overlap, then emitted left to right and top to bottom. A narrow entry entirely inside a gutter receives a disclosed nearest-column fallback instead of being appended silently at the end. `document.json` stores bands, barriers, column assignments, and final order. Floating sidebars, overlapping text, vertical writing, and merged native blocks can remain ambiguous and require preview inspection.

## Native tables and continuations

The parser calls `page.find_tables()` first and uses `find_tables(strategy="text")` only when no default table exists. Each table records the actual strategy. Cells are read through row-major `Table.rows` because PyMuPDF 1.x `Table.cells` is column-major; a geometry-sorted fallback is explicitly labeled. A reconstructed cell matrix uses native spans whose centers lie within cell boxes; PyMuPDF's original `extract()` is retained separately. Text fallback ignores whitespace-only cells and requires nearly all rows and columns to be occupied, preventing sparse aligned prose from becoming a table. Repeated cell rectangles produce `merged_into`, `row_span`, and `col_span`. Non-empty table-region spans not assigned to a cell generate a warning and prevent a clean parse status.

Adjacent-page fragments are grouped only when all conditions hold:

- previous fragment is in the lower half of its page and the next fragment starts in the upper half of the next page;
- column counts and relative x-grid positions match within tolerance;
- the first rows match exactly after detection-only whitespace/case normalization, or the next caption explicitly says continued/续表.

The logical `continuation_groups[]` view retains fragment provenance. Only an exact repeated header is omitted from that view, and the omission is recorded. Explicit continuation without a repeated header preserves every row. Original `tables[]`, cells, spans, and reading-order fragments are never rewritten. Matching schemas alone are insufficient.

## Figure and formula geometry

`figures.json` records embedded raster images and vector-path clusters; table-interior paths are excluded. Nearby captions are linked by block ID. These are geometric candidates, not semantic figure recognition.

A native line becomes a formula candidate when it contains Greek/math Unicode, a superscript, or a trailing equation number. Entire raw lines, character bboxes/origins, fonts, flags, codepoints, and superscript evidence are retained. Plain text such as `mc2` must be read together with the separate superscript span. No mathematical semantics are inferred.

## Conservation and task finalization

Every raw span receives one disposition: `reading_order`, `header`, `footer`, `table_region`, `table_caption`, `empty_span`, or `other_excluded`. Counts, source/partition SHA-256 streams, duplicate assignments, and serialized text hashes are checked. Non-empty table-cell orphans are separately visible. Conservation cannot detect incorrect publisher encoding or wrong-but-character-preserving reading order.

The parser's clean result is `parse_status=success` with task `status=partial`. The agent must complete the original contract and run `scripts/finalize_result.py`. That gate rejects null for non-nullable types and checks case identity, contract field presence/types, adaptation state, evidence ID/page/bbox consistency, and exact quote substrings against cited source text. Artifact timestamps use `SOURCE_DATE_EPOCH` (default `0`) for reproducibility. It is a structural final check, not proof of scientific correctness.
