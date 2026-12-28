---
name: pdf-evidence-audit
description: Parse born-digital scientific PDFs into evidence-addressable native text, column-aware reading order, front matter, sections, native tables with evidence-gated cross-page continuations, figure geometry, and raw formula spans; use for PDF extraction, scientific QA, translation, and structured field completion with page/bbox provenance, strict non-null contract validation, exact-quote citation checks, and reproducible artifacts. No OCR.
---

# PDF Evidence Audit

Use this skill for a scientific PDF with a native text layer when the answer must be checked against the source. The independent Python 3 + PyMuPDF 2.x workflow performs no OCR, network access, or scientific inference.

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

1. Read `audit.json` and `document.json`. Check source hashes, page counts, character conservation, table-cell orphans, warnings, front-matter roles, sections, and layout bands. Inspect source and annotated PNGs in `/app/work/previews` whenever order, cells, or symbols affect the answer.
2. Use `blocks.jsonl` and `reading_order.md` for targeted reading. Level-1 sections and geometric cross-column entries are reading barriers; columns use horizontal-overlap assignment with disclosed gutter fallback. Running headers/footers remain available as excluded raw blocks.
3. Use `tables.json` for cell-level evidence. Original fragments stay unchanged. `continuation_groups[]` is a separate logical view created only for adjacent pages with compatible grids and either an exact repeated header or an explicit continued caption. Repeated headers are removed only from that grouped view, never from source fragments. Do not merge same-shaped independent tables yourself.
4. Use `figures.json` for raster/vector geometry and `formulas.json` for raw spans, character coordinates, Greek codepoints, superscript flags, and equation-number candidates. Geometry and detection do not establish scientific meaning.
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

Use `--status partial`, `insufficient_evidence`, or `input_error` when truthful. Success requires completed task scope, `task_adaptation_required=false`, and an adaptation record. The gate checks original `case_id`, contract presence/types, evidence IDs, and cited page/bbox values against actual artifacts. Version 1.3 rejects `null` for non-nullable contract types and verifies that every supplied evidence `quote` is an exact substring of the cited block/line/span/table-cell/formula text. Boolean and numeric placeholders retain their contracted JSON types. Table cells use row-major `Table.rows`, with a disclosed geometry-sorted fallback, so PyMuPDF 1.x column-major `Table.cells` cannot transpose rows and columns. It writes `delivery_audit.json`; rejection leaves `result.json` unchanged. Passing does **not** prove semantic correctness.

## Outputs

| Artifact | Purpose |
|---|---|
| `result.json` | Original contract, sources, uncertainty, `status`, `parse_status`, artifacts, and change records |
| `blocks.jsonl` | Every native block/line/span, including running matter, front-matter roles, references, and excluded content |
| `reading_order.md` | Ordered narrative with stable page/bbox/ID comments and table captions grouped with tables |
| `tables.json` | Original cell geometry plus conservative `continuation_groups` and per-fragment provenance |
| `formulas.json` | Raw formula/symbol candidates without semantic conversion |
| `figures.json` | Embedded-raster and clustered-vector candidates with caption links |
| `document.json` | Front matter, sections, repeated margins, layouts, continuation links, counts, and preview index |
| `audit.json` | Character dispositions/hashes, non-empty table-cell orphans, warnings, and checks |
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

`examples/minimal/` contains only UTF-8 text/code and clearly synthetic fixtures. `generate_example.py` creates a deterministic two-page, two-column PDF; `regression_upgrade.py` tests split titles, authors, affiliation, abstract, references, repeated-header continuations, explicit continuations, and independent-table rejection. Generated PDFs/PNGs stay outside the Skill. The adapted example result is not an official case answer or benchmark result.

Run `python3 -B examples/minimal/release_gate.py --work /tmp/pdf-release-gate` for repeat-run byte determinism, strict null/boolean checks, fabricated-quote rejection, and a complete adapted-result finalization. Artifact timestamps use `SOURCE_DATE_EPOCH` (default `0`) rather than wall-clock time; this policy is recorded in `audit.json`.
