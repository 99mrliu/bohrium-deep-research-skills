# Native parsing methods and decision boundaries

## 1. Source identity and discovery

The CLI accepts only explicit case/input/work/output paths. It recursively examines case JSON values for existing PDF references, recursively enumerates the input directory for case-insensitive `.pdf` files, and checks other files for the `%PDF-` signature. Duplicates are removed by resolved path; case-referenced files have priority. Each document ID begins with the first 16 hexadecimal characters of the source bytes' SHA-256. The full hash is retained in `document.json`, `audit.json`, and `result.sources`.

A source-byte hash makes identifiers reproducible for identical bytes. It is not a DOI and must not be presented as one. Different PDF encodings of the same paper receive different document IDs.

## 2. Native raw-span extraction

Each page is extracted with `page.get_text("rawdict", flags=fitz.TEXTFLAGS_RAWDICT)`. For every native span, the parser reconstructs text by concatenating the raw character `c` values without NFC/NFKD normalization, case folding, whitespace collapse, hyphen repair, glyph substitution, or LaTeX conversion. Font, size, flags, color, origin, span bbox, line direction, source indices, and a text hash are retained.

`blocks.jsonl` includes all native text blocks, not just accepted narrative. Running matter and table regions therefore remain auditable even though they are excluded from `reading_order.md`. Newlines between native lines are structural separators, not claimed source glyphs; character conservation is calculated on raw span text before those separators are added.

Coordinates are floating-point PDF points rounded to three decimals in PyMuPDF's top-left page coordinate system; rotation is recorded separately. Page numbers are one-based. A block/line/span ID contains document, page, and native extraction indices.

## 3. Running headers and footers

Blocks in the top 12% or bottom 12% of a page are candidates. A detection-only key trims and collapses whitespace, case-folds, and replaces digit runs with a number wildcard. A candidate is repeated running matter when its key occurs on at least two distinct pages and on at least half of all pages (ceiling). Standalone page-number blocks near the top/bottom are also marked.

These normalizations affect detection only. Raw variants and all original characters remain in `blocks.jsonl`. A unique first-page title is not removed merely because it is near the top. A repeated body block in the central 76% is not treated as a running header/footer. Repeated table rows can still be ambiguous; check their table assignments and preview.

## 4. Tables

The parser calls native `page.find_tables()` first. If no table is found, it tries `find_tables(strategy="text")` and retains only candidates with at least two rows, two columns, and a minimum amount of nonempty text. Overlapping duplicate table detections are suppressed. Failures are warnings rather than silently successful empty results.

For each table, the parser records table/page bboxes, strategy, row/column counts, PyMuPDF's own `extract()` result, and a cell matrix reconstructed from native spans whose centers lie inside cell bboxes. Native line order is retained inside a cell. Repeated cell rectangles are represented with a master cell plus `merged_into`, `row_span`, and `col_span`; this is geometric merge recovery, not semantic header classification.

`data`, Markdown, and HTML use the raw-span cell reconstruction. `pymupdf_extract` is retained separately so discrepancies can be reviewed rather than hidden. `source_span_ids` and `unassigned_table_span_ids` support coverage checks. Captions are linked to nearby native `Table ...` caption blocks when available.

No automatic cross-page stitching, image-table recognition, header promotion, unit inference, or numeric normalization is performed. A first Markdown row is only a display convention, not a claim that it is the logical header.

## 5. Reading order

Headers, footers, empty blocks, and table-native blocks are removed from narrative ordering; tables re-enter as single structured entries. Entries wider than 52% of the page become potential cross-column barriers. Between barriers, the parser constructs horizontal line-coverage intervals and searches for persistent vertical whitespace gutters. Valid cuts must produce two to four nonempty columns of nontrivial width. Columns are emitted left to right and top to bottom within each column. Without a valid gutter, entries are emitted top to bottom and left to right.

`document.json` stores each band, gutter, column range, cross-column flag, and final order. Annotated layout previews show order numbers and table/running-matter boxes. The method is intentionally deterministic and inspectable. Floating sidebars, overlapping text, unusual rotation, and vertical writing can defeat the heuristics; use the preview and report uncertainty instead of forcing a confident order.

## 6. Sections and semantic roles

Body font size is estimated from the character-weighted native size distribution. Numbered headings, known scientific labels, sufficiently large text, and bold short blocks become heading candidates. Numeric dot depth supplies section levels; known unnumbered headings default to level one; a large first-page heading can become the title. Caption and footnote candidates use conservative text/position/font rules.

The final section path is assigned in reading order, not native PDF object order. A section record contains title, number, level, parent, page, bbox, and block ID. These are structural hypotheses. Font-encoded documents may require manual confirmation.

## 7. Figure and graphic geometry

`figures.json` records embedded raster images from `page.get_image_info()` and candidate vector regions formed by clustering touching or nearby paths from `page.get_drawings()`. Paths inside detected table boxes are excluded so cell rulings do not become figure candidates. Nearby `Figure`/`Scheme` captions are linked by block ID. Raster dimensions, vector path counts, page and bbox are retained. These are geometric candidates, not semantic figure recognition; decorative rules and non-figure vector art can remain, and the preview is the review surface.

## 8. Formula and special-symbol candidates

A native line becomes a candidate if it contains Greek, mathematical Unicode, a Unicode superscript, a PyMuPDF superscript span flag, or a trailing equation-number pattern. The entire line is retained, including non-candidate spans, so notation remains in context. Character-level bbox/origin, Unicode codepoint/name, span font/size/flags, and superscript flags are included.

A plain concatenation such as `mc2` does not mean the visual superscript was lost: inspect the separate span's `superscript_flag` and origins. Conversely, a candidate label does not prove that the line is an equation. No mathematical semantics or LaTeX are generated.

## 9. Character-conservation audit

Every raw span receives exactly one disposition: `reading_order`, `header`, `footer`, `table_region`, `empty_span`, or `other_excluded`. The audit sums raw Python character counts by disposition and checks:

- accounted characters equal all native characters;
- all native spans appear once in the disposition partition;
- serialized block spans have identical raw text hashes;
- no native span is lost or duplicated during block serialization;
- the SHA-256 of the unmodified source-order character stream equals the partitioned source-order stream.

This detects extraction-to-output loss and silent text mutation. It cannot detect a publisher's broken font encoding, visually missing glyphs, incorrect scientific meaning, or a wrong but character-conserving reading order. Replacement characters are counted and surfaced. Table orphan spans are listed by table.
