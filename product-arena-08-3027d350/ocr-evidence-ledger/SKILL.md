---
name: ocr-evidence-ledger
description: Recover scanned, weak, absent, or garbled scientific PDF text with selective Poppler rendering, dual-pass Tesseract OCR, word confidence, cross-pass consensus, numeric/symbol review gates, exact-quote evidence validation, and image-hash-bound visual review receipts. Use for OCR transcription, scientific QA, translation, and structured extraction when native text is unreliable; no table or mathematical reconstruction.
---

# OCR Evidence Ledger

Use this Skill when pixels, not a trustworthy native text layer, are the source of scientific evidence. The runtime is Python 3 standard library plus Poppler `pdftotext`/`pdftoppm` and Tesseract. It performs no network access, spelling repair, numeric guessing, table reconstruction, or semantic inference.

## Required workflow

1. Read `/input/case.json` and the actual task. Discover real PDFs; never infer content from filenames or domain labels.
2. Run the extractor:

```bash
python3 /skills/weekly-skill/scripts/scan_ocr_guard.py \
  --case /input/case.json --input-dir /input \
  --work /app/work --output /app/output
```

The CLI writes an early honest `partial` result with the original `case_id` and every `output_contract` field. It does not answer the case.

3. Read `audit.json`, `ocr_text.md`, `blocks.jsonl`, per-page JSON/TSV, and `review_queue.json`. Healthy native pages bypass OCR by default; weak, garbled, absent, or explicitly forced pages are rendered at 200 DPI.
4. Each OCR page is independently recognized with Tesseract PSM 3 and PSM 6. The raw primary transcript is never rewritten. Every line records its best secondary-pass text, `consensus_score`, status, and review reasons. A score is agreement evidence, not correctness proof.
5. Inspect every queued item against its `rendered_image` and pixel `bbox`. Give special attention to digits, decimal points, minus signs, units, names, mixed alphanumeric identifiers, and scientific symbols. High confidence does not waive this check.
6. Complete the actual `output_contract`. Cite OCR evidence as:

```json
{"block_id": "doc-001-p0001-l0003", "page": 1,
 "bbox": [110, 180, 900, 48], "quote": "exact OCR line text"}
```

`bbox` is `[left, top, width, height]` in rendered pixels. A supplied quote must be an exact substring of the cited block. Keep raw OCR unchanged; put any visually supported correction in the task answer with an explicit uncertainty note.

7. For a nonempty review queue, write `review_resolutions.json` in the output directory. It must contain one object per queued `review_id`, with `action` (`accept`, `correct`, or `unreadable`), a nonempty inspection `note`, and `image_sha256` matching the current rendered PNG. Missing, duplicate, unknown, or stale-hash receipts are rejected.
8. Finalize:

```bash
python3 /skills/weekly-skill/scripts/finalize_result.py \
  --case /input/case.json --output /app/output --status success --reviews-resolved
```

Omit `--reviews-resolved` only when the queue is empty. Use `partial`, `insufficient_evidence`, `failed`, or `input_error` when truthful. Success requires `task_adaptation_required=false`, a case-specific `result_scope`, all contract fields with compatible non-null types, valid exact-quote citations, and all reviews resolved.

## Outputs

| Artifact | Purpose |
|---|---|
| `result.json` | Original contract, honest extraction/task status, sources, uncertainty, change records |
| `blocks.jsonl` | Native page blocks or OCR line evidence with IDs, page, pixel bbox, confidence, consensus, review reasons |
| `pages/` | Per-page selected text plus raw OCR JSON/TSV, including dual-pass evidence |
| `ocr_text.md` | Page-labelled native/OCR/fallback transcript |
| `review_queue.json` | Stable review IDs and exact rendered-image references |
| `review_resolutions.json` | Agent-written, image-hash-bound inspection receipts |
| `audit.json` | Tool/runtime configuration, page-state routing, OCR attempts, warnings, failures |
| `manifest.json` | Deterministic output file sizes and SHA-256 hashes |
| `delivery_audit.json` | Final structural validation result; semantic correctness is not proven |

Rendered PNGs stay under `/app/work/rendered`, not in the submission Skill. Runtime artifacts may be binary; the Skill itself is UTF-8 text only.

## Options and limits

- `--force` OCRs healthy pages for explicit comparison; it is not the default.
- `--dpi` defaults to 200; `--language` defaults to `eng`; installed Tesseract language data is required.
- `--review-threshold` defaults to `0.80`. Numeric tokens also trigger review below `0.95` confidence or `0.98` consensus.
- Common OCR confusables are suggestions only. The pipeline never converts `0/O`, `1/l/I`, `5/S`, or hyphen variants automatically.
- Missing Poppler/Tesseract, unsupported languages, encryption, corrupt PDFs, render failures, timeouts, blank pages, and empty OCR remain explicit failures or review items.
- OCR line order is observation order, not reconstructed multi-column reading order. Borderless tables, equations, handwriting, rotated pages, and degraded scans may remain ambiguous.
- Artifact timestamps use `SOURCE_DATE_EPOCH` (default `0`) for reproducibility. Absolute runtime paths remain diagnostic fields; rerun in the same paths for byte-identical output.

## Synthetic verification

`examples/minimal/` is explicitly synthetic. `make_synthetic_fixture.py` creates an image-only PDF at test time. `run_example.py --work /tmp/ocr-example --record-reviewed` reproduces five exact OCR lines, dual-pass consensus, five heightened-threshold reviews, image-bound resolutions, and successful finalization. Pass `--record-reviewed` only after actually inspecting the generated PNG. `failure_reproduction.py` checks determinism, text-only packaging, consensus presence, strict types, and fabricated-quote rejection; `regression.py` checks healthy-page bypass, forced OCR, corrupt/missing inputs, and stale review-image hashes. Generated PDFs/PNGs are not bundled.
