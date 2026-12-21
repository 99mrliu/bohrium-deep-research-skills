---
name: scan-ocr-guard
description: Recover scanned, weak, absent, or garbled PDF text with selective page rendering, Tesseract or macOS Vision OCR, line/token confidence, visual review gates, and auditable evidence artifacts. Use for scientific PDF reading, extraction, translation, or question answering when the native text layer may be incomplete or unreliable.
---

# Scan OCR Guard

Use this Skill to recover evidence from scientific PDFs without guessing unreadable content. It deliberately does **not** reconstruct native table geometry, formulas, or column structure. Its scope is page-state detection, selective OCR, confidence reporting, and reviewable extraction.

## Required workflow

1. Read `/input/case.json` and the actual task. Discover the real PDFs; never infer content from filenames or domain labels.
2. Run the extractor before attempting detailed reading:

```bash
python3 /skills/weekly-skill/scripts/scan_ocr_guard.py \
  --case /input/case.json \
  --input-dir /input \
  --work /app/work \
  --output /app/output
```

When using a different installation directory, replace `/skills/weekly-skill` with that directory. No Python package installation is needed for the main CLI.

3. Read `/app/output/result.json`, `audit.json`, `review_queue.json`, `ocr_text.md`, and `blocks.jsonl`. The CLI writes an honest partial `result.json` early, preserving the original `case_id` and every original `output_contract` field.
4. Use the recovered text to perform the **actual requested task**. The CLI only extracts evidence: its final status remains `ready_for_agent`, `partial`, or `failed`, and it does not invent task answers. Edit `/app/output/result.json` to populate every original contract field with the answer, structured extraction, translation, evidence, status, and uncertainty required by the case. Keep `case_id` unchanged.
5. Ground every key conclusion in a page and, for OCR text, a `block_id`. `blocks.jsonl` supplies page, pixel and normalized bounding boxes, line confidence, backend, and token-confidence summaries. Per-page JSON/TSV under `pages/` retains individual tokens and their confidence.
6. Inspect every `review_queue.json` item against the referenced PNG under `/app/work/rendered/`. Use visual reading to accept, correct with an explicit uncertainty note, or declare text unreadable. Never silently repair a low-confidence number, sign, unit, name, or scientific claim. If visual inspection is unavailable, retain the uncertainty rather than guessing.
7. Distinguish **not reported in the source**, **not recovered by OCR**, **material missing**, and **tool failure**. Update the final task status and uncertainty after review; do not leave extraction-pending wording if the task has actually been completed. Then run the structural finalizer:

```bash
python3 /skills/weekly-skill/scripts/finalize_result.py \
  --case /input/case.json --output /app/output --status success
```

Use `--status partial`, `insufficient_evidence`, or another truthful outcome instead of `success` when appropriate. If the review queue is nonempty, `success` additionally requires `--reviews-resolved`, but only after actually inspecting every referenced image. The finalizer checks original `case_id`, contract-field presence and cited block IDs, then refreshes every manifest hash. It does not prove semantic correctness.

## Selection and review policy

- In default `auto` page mode, native text is classified as `healthy`, `weak`, `garbled`, or `absent`. Healthy pages are copied from `pdftotext` and are **never silently OCRed**. Only weak, garbled, or absent pages are rendered and OCRed.
- `--force` OCRs all pages, including healthy ones. This is an explicit diagnostic choice, not the default.
- OCR backend `auto` prefers Tesseract on Linux, otherwise uses Tesseract when available, then the bundled Swift/Vision helper on macOS. Override with `--ocr-backend tesseract` or `--ocr-backend swift`.
- Tesseract supplies word confidence; line confidence is the arithmetic mean of its word scores. Vision supplies line-candidate confidence; token boxes come from candidate ranges and inherit that line confidence, explicitly labeled `line_candidate_inherited`.
- The default review threshold is `0.80`. A high score does not prove correctness, and a low score is not permission to invent a replacement. Blank OCR output is flagged as blank/unreadable rather than filled in.
- Rendered PNGs remain in `--work`, not in `--output` or the Skill bundle. Page JSON points to the rendered image used for OCR.

## Common options

```bash
# Explicit diagnostic OCR of every page
python3 scripts/scan_ocr_guard.py --case /input/case.json --input-dir /input \
  --work /app/work --output /app/output --force

# Scientific text with another installed Tesseract language
python3 scripts/scan_ocr_guard.py --case /input/case.json --input-dir /input \
  --work /app/work --output /app/output --language deu

# Optional Vision language hints; omit to let Vision choose supported languages
python3 scripts/scan_ocr_guard.py --case /input/case.json --input-dir /input \
  --work /app/work --output /app/output --ocr-backend swift \
  --vision-languages en-US,zh-Hans
```

Use `--dpi 200` by default. A higher DPI can help small print but costs time and memory; it cannot restore information absent from a scan. Tesseract language data must already be installed. Vision availability and language support depend on the macOS runtime.

## Outputs and failure handling

`result.json` is created before PDF discovery. `ocr_text.md` combines healthy native text and selected OCR/fallback text with page-state labels. `pages/` contains per-page text and, for OCR attempts, normalized TSV and JSON. `blocks.jsonl`, `review_queue.json`, `audit.json`, and `manifest.json` provide evidence, review actions, diagnostics, and hashes.

Encrypted/malformed PDFs, missing Poppler tools, missing OCR backends/languages, render failures, timeouts, empty pages, and low-confidence lines are reported in the audit or review queue. Native fallback text is labeled when OCR fails. No readable text is a valid honest outcome; fabricated recovery is not. A failed run can have exit code 2 while still leaving useful diagnostic artifacts.

See `references/method.md` for decision rules and limitations, `references/artifacts.md` for schemas, and `examples/minimal/` for a marked synthetic end-to-end example. The example PDF is generated at test time and is not bundled.
