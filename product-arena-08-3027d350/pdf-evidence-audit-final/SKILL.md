---
name: pdf-evidence-audit
description: Parse born-digital scientific PDFs into evidence-addressable native text, column-aware reading order, front matter, a section/paragraph outline, native tables with cell-to-header context and evidence-gated cross-page continuations, figure geometry with caption back-links, and raw formula spans with sub/superscript structure; use for PDF extraction, scientific QA, translation, and structured field completion with per-page character-conservation reports, page/bbox provenance, and contract/citation finalization. No OCR.
---

# PDF Evidence Audit

Use this skill for a scientific PDF with a native text layer when the answer must be checked against the source. The independent Python 3 + PyMuPDF 2.x workflow performs no OCR, network access, or scientific inference. Version 1.2 adds reviewable content surfaces (section outline, table header context, formula script structure, figure caption back-links, per-page conservation report) without changing the raw text or adding any rejection gate.

## Non-negotiable evidence rules

1. Read `/input/case.json`, the actual task, every supplied PDF, and every `output_contract` field. Never answer from a filename, domain label, or synthetic example.
2. The parser creates evidence artifacts, **not the case answer**. Select the relevant blocks, table cells, formula spans, or figure regions and complete the actual contract; do not return generic full text as the main result.
3. Preserve original `case_id`, contract field names, and JSON types. Address every field explicitly, including justified `not_reported`, empty, conflicting, or unreadable outcomes.
4. Attach page, bbox, and a stable block/table/cell/formula/figure ID to every material claim. Preserve raw text and symbols; never guess missing content or silently convert notation to LaTeX.
5. `parse_status=success` covers native parsing only. Top-level task `status` remains `partial` until contract adaptation and final validation. Do not mark success merely because the PDF opened.

## 1. Run the parser

Dependencies are Python 3 and PyMuPDF 2.x (tested with 2.1); all other imports are standard library. In the evaluation image the skill is normally `/skills/weekly-skill`:

```bash
python3 /skills/weekly-skill/scripts/pdf_audit.py \
  --case /input/case.json --input-dir /input \
  --work /app/work --output /app/output
```

All paths are explicit. Discovery handles case-referenced PDFs, case-insensitive suffixes, extensionless `%PDF-` files, and multiple documents. The script writes an honest partial `result.json` before discovery and updates it after parsing. Exit `0` means a usable parse or partial result; exit `2` means input failure. Neither exit code means the scientific task is complete.

## 2. Inspect and answer the actual case

1. Read `audit.json`, `audit_report.md`, and `document.json`. Check source hashes, page counts, per-page character conservation, table-cell orphans, warnings, front-matter roles, sections, and layout bands. `document_outline.md` gives the front matter and a numbered section/paragraph outline with page ranges and character counts. Inspect source and annotated PNGs in `/app/work/previews` whenever order, cells, or symbols affect the answer.
2. Use `blocks.jsonl` and `reading_order.md` for targeted reading. Level-1 sections and geometric cross-column entries are reading barriers; columns use horizontal-overlap assignment with disclosed gutter fallback. Running headers/footers remain available as excluded raw blocks. Figure captions carry inline `<!-- figure: ... -->` back-links and a per-page figure index.
3. Use `tables.json` for cell-level evidence. Each data cell has a structural `header_context` (column header and row label candidates with cell IDs); `header_row_candidates`, `column_headers`, `fill_ratio`, and `structure_confidence` disclose header layers and low-fill text-fallback candidates. Span-aware `html` renders `<th>` and merged-cell `rowspan`/`colspan`. Original fragments stay unchanged. `continuation_groups[]` is a separate logical view created only for adjacent pages with compatible grids and either an exact repeated header or an explicit continued caption. Repeated headers are removed only from that grouped view, never from source fragments. Do not merge same-shaped independent tables yourself.
4. Use `figures.json` for raster/vector geometry (with `caption_text` and caption back-links) and `formulas.json` for raw spans, character coordinates, Greek codepoints, `script_structure` sub/superscript candidates, per-span/per-char `baseline_offset`, equation-number candidates with `equation_number_bbox`, and a document `symbol_inventory`. Geometry and detection do not establish scientific meaning.
5. Complete `/app/output/result.json`. Set `result_scope` to the actual case task, set `task_adaptation_required=false` only when all fields are addressed, retain relevant warnings, and append an adaptation change record. An example evidence object is:

   ```json
   {"id": "doc_...:p0003:b0012", "kind": "block", "page": 3,
    "bbox": [55.0, 120.0, 270.0, 181.0], "quote": "exact native text"}
   ```

## 3. Finalize (mandatory)

```bash
python3 /skills/weekly-skill/scripts/finalize_result.py \
  --case /input/case.json --output /app/output --status success
```

Use `--status partial`, `insufficient_evidence`, or `input_error` when truthful. Success requires completed task scope, `task_adaptation_required=false`, and an adaptation record. The gate checks original `case_id`, contract presence/types, evidence IDs, and cited page/bbox values against actual artifacts. It writes `delivery_audit.json`; rejection leaves `result.json` unchanged. Passing does **not** prove semantic correctness.

## Outputs

| Artifact | Purpose |
|---|---|
| `result.json` | Original contract, sources, uncertainty, `status`, `parse_status`, artifacts, change records, plus `document_index` (front matter + outline) and `page_provenance` |
| `blocks.jsonl` | Every native block/line/span, including running matter, front-matter roles, references, caption back-links, and excluded content |
| `reading_order.md` | Ordered narrative with stable page/bbox/ID comments, table captions grouped with tables, and figure caption back-links |
| `tables.json` | Original cell geometry with header context, span-aware HTML, fill/confidence flags, conservative `continuation_groups`, and per-fragment provenance |
| `formulas.json` | Raw formula/symbol candidates with script structure and baseline offsets, plus a `symbol_inventory`; no semantic conversion |
| `figures.json` | Embedded-raster and clustered-vector candidates with caption text and back-links |
| `document.json` | Front matter, sections (with content/paragraph block IDs, page ranges, character counts), repeated margins, layouts, continuation links, counts, and preview index |
| `document_outline.md` | Human-readable front matter and numbered section/paragraph outline with page/bbox/ID comments |
| `audit.json` | Per-document and per-page character dispositions/hashes, non-empty table-cell orphans, warnings, and checks |
| `audit_report.md` | Human-readable per-page character-provenance and conservation report with structure counts and limitations |
| `delivery_audit.json` | Final contract/citation validation result, written only by the finalizer |
| `previews/` | Source and annotated page PNGs under work, not the Skill bundle |

Page numbers are one-based. Bboxes are PDF points in PyMuPDF's top-left coordinate system; rotation is recorded separately. IDs incorporate the source hash and native indices.

## Failure behavior and limits

- Missing/malformed inputs, encryption, corrupt PDFs, and unreadable files produce `input_error` with diagnostic artifacts.
- No OCR is attempted. Image-only/low-text pages and broken publisher encodings remain explicit uncertainty.
- Column, title, author, affiliation, abstract, and section roles are deterministic candidates; inspect unusual layouts. Subsections are not forced to be full-width barriers unless geometry supports it.
- Borderless/image tables and logical header semantics can remain ambiguous. Cross-page grouping is deliberately conservative.
- Formula records are not LaTeX or mathematical interpretations. Character conservation proves serialization coverage, not correct publisher glyph mapping.

## Synthetic verification

`examples/minimal/` contains only UTF-8 text/code and clearly synthetic fixtures. `generate_example.py` creates a deterministic two-page, two-column PDF; `regression_upgrade.py` tests split titles, authors, affiliation, abstract, references, repeated-header continuations, explicit continuations, and independent-table rejection; `regression_content.py` tests the 1.2 content surfaces (section/paragraph outline, layered table header context and span-aware HTML, sub/superscript script structure, symbol inventory, figure caption back-links, per-page conservation report, and the result `document_index`/`page_provenance`). Generated PDFs/PNGs stay outside the Skill. The adapted example result is not an official case answer or benchmark result.
