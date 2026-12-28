# SYNTHETIC minimal example

This example is a software fixture only. It is not an official case, scientific claim, prepared official answer, or benchmark. Only text/code is bundled; the image-only PDF and PNGs are generated at runtime.

## Run

```bash
python3 scripts/make_synthetic_fixture.py --output-dir /tmp/ocr-ledger-example
python3 scripts/scan_ocr_guard.py \
  --case /tmp/ocr-ledger-example/input/case.json \
  --input-dir /tmp/ocr-ledger-example/input \
  --work /tmp/ocr-ledger-example/work \
  --output /tmp/ocr-ledger-example/output \
  --ocr-backend tesseract --review-threshold 0.99
```

Inspect `/tmp/ocr-ledger-example/work/rendered/doc-001/doc-001-page-0001.png`. Then run the complete adaptation and image-bound review flow:

```bash
python3 examples/minimal/run_example.py \
  --work /tmp/ocr-ledger-example --record-reviewed
```

The second command regenerates the same fixture and records review receipts. Use `--record-reviewed` only after actual visual inspection.

## Checks

```bash
python3 -B examples/minimal/failure_reproduction.py --work /tmp/ocr-ledger-failure-checks
python3 -B examples/minimal/regression.py --work /tmp/ocr-ledger-regression
```

The first checks repeat-run determinism, text-only packaging, dual-pass consensus, strict non-null types, and fabricated-quote rejection. The second checks healthy native bypass, explicit forced OCR, corrupt/missing input behavior, and stale review-image hash rejection. Run `run_example.py` in a sibling `example/` directory first if the regression's review-hash case is desired.

`result.json` is a completed, explicitly synthetic adaptation from the local Tesseract run. Real cases require independent reading of their own PDFs and tasks.
