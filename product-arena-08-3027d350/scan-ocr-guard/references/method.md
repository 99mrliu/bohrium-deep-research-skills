# Method and boundaries

## Pipeline

1. **Case-preserving initialization.** Parse the original case and create `result.json` with its unchanged `case_id` and all fields named by `output_contract`. The initial state explicitly says extraction is incomplete.
2. **Artifact discovery.** Recursively discover actual `.pdf` files beneath `--input-dir`; do not rely on labels or a pre-extracted answer layer. Hash each PDF.
3. **Native page-state classification.** Run Poppler `pdftotext -layout -enc UTF-8`. Form-feed characters delimit pages. Count alphanumerics, replacement characters, disallowed controls, and conservative mojibake markers.
   - `absent`: no alphanumeric native text; could be a scan or a genuinely blank page.
   - `garbled`: replacement/control characters, repeated mojibake markers, or an extreme symbol ratio.
   - `weak`: some native text, but fewer than `--min-native-chars` alphanumerics (default 40).
   - `healthy`: none of those conditions; auto mode does not OCR it.
   These are routing heuristics, not proof of semantic correctness. A healthy layer can still contain reading-order or glyph errors; use `--force` for an explicit comparison when needed.
4. **Actual rendering.** Render only selected pages with `pdftoppm -singlefile -png`, default 200 DPI. The PNG, not an assumed source label, is the OCR input and visual review reference.
5. **OCR and normalization.** Auto backend selection prefers Tesseract, particularly on Linux. If it is unavailable on macOS, run the text-only Swift helper using `VNRecognizeTextRequest` at accurate recognition level with language correction disabled. Normalize both backends to line/token TSV and JSON with top-left pixel boxes, normalized boxes, and confidence in `[0,1]`.
6. **Confidence review.** Tesseract line confidence is the mean of word scores. Vision token scores are inherited from the line candidate and are not independent measurements. Queue low-scoring lines/tokens and empty OCR pages. Inspect the rendered PNG before accepting consequential values.
7. **Evidence packaging.** Preserve native fallback text if OCR returns no lines. Do not spell-correct, complete sentences, reconcile values, or infer table cells. Package page-linked text and confidence artifacts, then leave task-specific contract completion to the agent.

## Why this is not table reconstruction

The pipeline recognizes text lines and word/token boxes from page images. It does not detect rulings, infer row/column spans, reconstruct native geometric tables, or assign scientific meaning to formulas. OCR tokens may be used as evidence for visual reading, but no grid is synthesized. Reading order is native Poppler order for healthy pages and OCR observation order for recovered pages; multi-column reading-order correction is outside scope.

## Failure behavior and limitations

- Encryption, malformed content, missing tools, unsupported language data, timeouts, and invalid backend output are surfaced rather than hidden. Processing other discovered PDFs continues where possible.
- A blank page and an unreadable scanned page can both produce no OCR lines. The artifact says `no_ocr_text`; it does not claim to know which caused it.
- Low resolution, rotation, handwriting, mathematical notation, uncommon scripts, and degraded scans can produce wrong text even with high confidence. Confidence is a review prioritizer, not calibrated correctness.
- Vision token confidence repeats its source line-candidate score. Tesseract word scores and Vision scores are not directly comparable.
- Short healthy native pages may route to OCR; unusual mathematical native text may be labeled garbled. Thresholds are configurable and all decisions are audited.
- `pdftotext` supplies no per-word confidence or native bounding boxes in this workflow; native blocks therefore use `confidence: null` and `bbox: null` rather than invented values.
- OCR does not establish whether a scientific result is absent from the paper. Search the recovered context and state the evidence limit.
- Main extraction uses only Python standard library, Poppler, and the selected OCR backend. PyMuPDF is used only by the optional synthetic fixture generator.
- Some macOS Command Line Tools upgrades leave both a stale `usr/include/swift/module.modulemap` and its `bridging.modulemap` replacement, causing a duplicate `SwiftBridging` compilation error. When exactly those files and `sandbox-exec` are present, the CLI hides only the stale file for its Swift child processes. It does not modify the OS; the workaround is recorded in `audit.json`. Without `sandbox-exec`, the compiler error is reported normally.

## Suggested visual review gate

For each review item, open the exact `rendered_image`, locate the block using its pixel bounding box, and compare the whole line. Record corrections only when directly visible. If pixels are ambiguous, retain the OCR text with uncertainty or mark it unreadable. Recheck names, numerical digits, decimal points, minus signs, units, and references even when their confidence is high.
