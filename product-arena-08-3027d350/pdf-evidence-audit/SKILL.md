---
name: pdf-evidence-audit
description: Parse born-digital scientific PDFs into evidence-addressable native text, multi-column reading order, sections, PyMuPDF tables, figure geometry, and raw formula/symbol spans; use for PDF extraction, evidence-grounded scientific QA, translation, and structured field completion with page/bbox provenance and character-conservation audits. No OCR.
---

# PDF Evidence Audit

Use this skill when the input contains a scientific PDF with a native text layer and the requested result must be checked against the paper. The parser is an independent Python 3 + PyMuPDF 2.x workflow. It does not call another extraction pipeline, perform OCR, access the network, or infer scientific content.

## Non-negotiable evidence rules

1. Read the actual `/input/case.json`, its task, and every `output_contract` field before interpreting the parse. Never answer from a filename, domain label, or synthetic example.
2. The parser creates evidence artifacts, **not the answer to the case question**. Select the blocks, table cells, or formula spans relevant to that question and adapt `result.json` to the actual contract. Do not return generic full text as the main result.
3. Preserve the original `case_id`, all original contract field names, and their expected JSON types. Parser placeholders are deliberately empty; replace them with supported content during task adaptation.
4. Attach page number, bbox, and stable block/table/formula ID to every material claim. Quote raw text when exact wording or symbols matter.
5. Report not reported, unreadable, conflicting, and uncertain content explicitly. Never fill missing text or table cells by guessing. Do not silently repair Unicode, turn formulas into LaTeX, or normalize away raw-span differences.
6. `success` means the stated scope succeeded. The parser's `result_scope` is initially `native_pdf_parse_only`; after answering the case, update the scope and keep `status` honest about both parsing and task completion.

## Run

Dependencies are Python 3 and PyMuPDF 2.x (tested with 2.1); all other imports are from the standard library. Invoke the script by its installed path. In the evaluation image the skill is normally `/skills/weekly-skill`:

```bash
python3 /skills/weekly-skill/scripts/pdf_audit.py \
  --case /input/case.json \
  --input-dir /input \
  --work /app/work \
  --output /app/output
```

All four options are required and explicit. Discovery checks case-referenced PDF paths, recursive case-insensitive `.pdf` suffixes, and `%PDF-` magic for extensionless files. Multiple distinct PDFs are parsed separately. No filename or paper title is assumed.

The CLI writes an honest partial `/app/output/result.json` immediately after reading the case, before PDF discovery and parsing. This early file already contains the original `case_id` and type-shaped placeholders for every known contract field. It is updated again after discovery and after parsing. Exit code `0` means `success` or usable `partial`; `2` means `input_error`.

## Adapt the parse to the case

1. **Check coverage first.** Read `audit.json` and `document.json`. Confirm source SHA-256, page count, character conservation, possible scanned pages, warnings, and preview paths. Inspect the source and annotated layout PNGs when reading order, table geometry, or symbols affect the answer.
2. **Locate, do not dump.** Use `document.json` section titles and page layouts to find candidate sections. Read the corresponding entries in `blocks.jsonl` and `reading_order.md`. For QA, use only passages needed for the question; for translation, preserve the requested scope rather than translating running headers or excluded table text twice.
3. **Use structured cells for table questions.** `tables.json` contains `data`, cell-level provenance, merged-cell links, Markdown/HTML, source span IDs, and PyMuPDF's original extraction for comparison. Check the table caption and preview. Do not treat a text-strategy fallback as proof of logical headers, and do not stitch pages without explicit evidence.
4. **Locate graphics and notation structurally.** `figures.json` contains raster-image boxes and clustered vector-path candidates with linked captions; inspect the preview before treating a candidate as a figure. `formulas.json` preserves line text, individual spans, character bboxes/origins, fonts, flags, Greek/math codepoints, superscript flags, and equation-number candidates. The plain line `mc2` can coexist with a separate superscript `2` span; consult `raw_spans` before describing the notation. Never claim semantic figure or formula understanding from geometry alone.
5. **Complete the actual contract.** Replace empty contracted fields with the requested answer, extraction, translation, or knowledge structure. Add an evidence item for each key conclusion, for example:

   ```json
   {"block_id": "doc_...:p0003:b0012", "page": 3, "bbox": [55.0, 120.0, 270.0, 181.0], "supports": "exact quoted native text"}
   ```

   Keep parser warnings that remain relevant, add task-specific uncertainty, set `task_adaptation_required` to `false` only when every requested field is addressed, and append a change record describing the adaptation. Do not delete source hashes or audit paths.
6. **Final self-check.** Validate `result.json` as JSON; compare its keys with the original contract; verify cited IDs exist and page/bbox values match; check that repeated headers/footers were not used as conclusions; and confirm `status` is `success`, `partial`, or `input_error` for a truthful reason.

For detailed decision rules and field semantics, read `references/methods.md`, `references/output-schema.md`, and `references/troubleshooting.md` as needed.

## Outputs

| Artifact | Location | Purpose |
|---|---|---|
| `result.json` | output | Original contract plus sources, uncertainty, status, artifact paths, and change records; requires case-specific adaptation |
| `blocks.jsonl` | output | Every native text block and every raw span, including excluded running matter and table text |
| `reading_order.md` | output | Ordered narrative with inline page/bbox/ID comments and table placeholders rendered as Markdown |
| `tables.json` | output | `find_tables` geometry, exact native cell text, merged-cell mapping, and provenance |
| `formulas.json` | output | Formula/symbol candidates with unmodified raw spans and character geometry |
| `figures.json` | output | Embedded-raster and clustered-vector geometry with optional caption links |
| `document.json` | output | Document/page metadata, section hierarchy, repeated margins, layouts, counts, and preview index |
| `audit.json` | output | Character counts/hashes, span dispositions, table orphans, warnings, and global checks |
| `previews/` | work | Per-page source PNGs and annotated reading-order/table/running-matter PNGs |
| `run.json` | work | Actual runtime and input-path record |

Page numbers are one-based; `page_index` is zero-based. Bounding boxes are PDF points in PyMuPDF's top-left page coordinate system; page rotation is recorded separately. IDs incorporate the source-byte hash and stable native object indices.

## Failure behavior and limits

- Missing/malformed case input, no actual PDF, an unreadable PDF, or a password-protected PDF without credentials produces `input_error`; available error details remain in `result.json`.
- No OCR is attempted. Image-only or very low-text pages with embedded images produce warnings and normally `partial`; an entirely unreadable input can be `input_error`.
- Multi-column ordering uses cross-column barriers and vertical whitespace gutters, not a learned layout model. Inspect unusual floating figures, sidebars, vertical text, and overlapping blocks.
- Heading levels are inferred from numbering, font size, boldness, and known scientific section labels. They are candidates until checked against the preview.
- Tables use native `page.find_tables()` with a conservative text-strategy fallback. Image tables are not recognized, borderless tables can be ambiguous, and cross-page continuation tables are not automatically merged.
- Formula detection identifies native symbol/superscript candidates; it does not produce LaTeX, parse mathematics, or recover symbols absent from the text layer.
- Character conservation proves that extracted raw native spans were serialized and assigned exactly once; it does not prove that the PDF publisher encoded the visually correct glyphs.

## Synthetic example

`examples/minimal/` contains only UTF-8 text/code. Its generator creates a two-page, two-column digital PDF at runtime with a cross-column heading, table, real Greek and superscript spans, repeated header/footer, and figure caption. The included adapted `result.json` is clearly synthetic and is not an official answer or benchmark result. Follow `examples/minimal/README.md`; keep generated PDF/PNG files outside the skill directory.
