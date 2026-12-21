# SYNTHETIC minimal example

This is a synthetic smoke-test example, **not** an official case, scientific claim, prepared official answer, or benchmark result. Only textual input/result snapshots are bundled. The image-only PDF and PNGs are generated at runtime and deliberately omitted from the Skill.

Generate and run from a writable temporary directory:

```bash
python3 scripts/make_synthetic_fixture.py --output-dir /tmp/scan-ocr-example
python3 scripts/scan_ocr_guard.py \
  --case /tmp/scan-ocr-example/input/case.json \
  --input-dir /tmp/scan-ocr-example/input \
  --work /tmp/scan-ocr-example/work \
  --output /tmp/scan-ocr-example/output \
  --ocr-backend swift
```

Fixture generation requires PyMuPDF only for creating the test PDF. The main pipeline does not import PyMuPDF. On Linux with Tesseract, omit `--ocr-backend swift` or use `--ocr-backend tesseract`.

`case.json` is the actual generated synthetic input. `result.json` is a completed, explicitly synthetic agent adaptation based on the observed macOS Swift/Vision OCR lines. The raw extractor intentionally leaves the answer pending; the bundled example then demonstrates the required evidence and final status. To validate an adapted run and refresh its manifest, run:

```bash
python3 scripts/finalize_result.py \
  --case /tmp/scan-ocr-example/input/case.json \
  --output /tmp/scan-ocr-example/output --status success
```

Add `--reviews-resolved` only when a nonempty review queue has actually been inspected. In real use, ground every answer in the generated transcript and blocks rather than copying this synthetic example.
