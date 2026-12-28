# Method and boundaries

## Pipeline

1. **Case-preserving initialization.** Preserve `case_id` and every `output_contract` key. Initial values are type-shaped placeholders, not answers; top-level task status remains `partial`.
2. **Discovery and hashing.** Recursively find actual `.pdf` files and hash each source. No label or pre-extracted answer layer is trusted.
3. **Native page-state classification.** Poppler `pdftotext -layout -enc UTF-8` supplies form-feed-delimited pages. Alphanumeric count, replacement/control characters, mojibake markers, and symbol ratio route pages as `healthy`, `weak`, `garbled`, or `absent`.
4. **Selective rendering.** Auto mode renders only non-healthy pages with `pdftoppm -singlefile -png` at 200 DPI. `--force` is an explicit all-page diagnostic.
5. **Dual-pass OCR.** Tesseract PSM 3 is the primary raw transcript; PSM 6 is an independent segmentation pass. `difflib.SequenceMatcher` compares whitespace/case-normalized line keys only. Raw text, tokens, and boxes are never changed by consensus.
6. **Review prioritization.** Lines below `0.92` consensus are queued. Tokens containing digits are queued below `0.95` confidence or `0.98` consensus. Tokens below the configured threshold (default `0.80`) are queued. Mixed alphanumeric tokens receive non-binding confusable suggestions.
7. **Evidence packaging.** Native fallback is labeled if OCR returns nothing. The pipeline does not repair spelling, complete sentences, reconcile values, reconstruct tables, or infer scientific meaning.
8. **Final gate.** The finalizer checks strict contract types, exact OCR quote substrings, page/bbox consistency, and complete review receipts bound to current PNG SHA-256 values.

## Why this is not layout reconstruction

This Skill recovers text evidence from page images. It does not detect table rulings, infer merged cells, reconstruct columns, or interpret formulas. OCR observation order is not a claim of scientific reading order. Native healthy pages retain Poppler text without OCR geometry.

## Failure behavior and limitations

- Missing tools/languages, encryption, malformed content, timeouts, blank pages, and invalid OCR output are surfaced. Other PDFs continue where possible.
- A blank page and an unreadable scan can both yield no OCR lines; the artifact does not pretend to know which.
- Low resolution, rotation, handwriting, mathematical notation, uncommon scripts, and degraded scans can produce wrong text even with high confidence.
- Consensus measures agreement between two segmentations of the same pixels; it is not independent ground truth or calibrated correctness.
- Tesseract word confidence is averaged for line confidence. No token score is invented.
- `pdftotext` supplies no per-word confidence or boxes here; native blocks use null confidence/bbox rather than fabricated geometry.
- OCR cannot establish that a scientific result was not reported. Search recovered context and state the evidence limit.
- Main extraction uses Python standard library, Poppler, and Tesseract only. PyMuPDF is used solely by synthetic fixture/regression generators.
- `SOURCE_DATE_EPOCH` (default `0`) fixes artifact timestamps. Same-path reruns are byte-deterministic; cross-machine path/tool metadata can differ.

## Visual review receipt

Open the exact PNG, locate the line by pixel bbox, and compare the whole line. Record `accept`, `correct`, or `unreadable` with a nonempty note and the current image SHA-256. A correction belongs in the answer, not in raw OCR evidence. If pixels are ambiguous, retain uncertainty or mark unreadable.
