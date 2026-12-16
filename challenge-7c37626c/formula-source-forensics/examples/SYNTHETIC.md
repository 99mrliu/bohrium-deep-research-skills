# SYNTHETIC verification

## Scope

All fixture content and all claimed results in this file are **SYNTHETIC**. Nothing here is an official case answer, baseline comparison, official improvement, or score.

## Fixture

- `fixture/input/artifacts/publisher-source.xml`: two display formulas, `eq-energy` and `eq-residual`, with source IDs and labels `(1)`/`(2)`. Paragraphs 1–2 contain deliberately synthetic definitions. Delta (`δ`) is intentionally undefined.
- `eq-energy` contains `mfrac`, `msubsup`, `msqrt`, Greek beta, and U+2062 invisible times.
- `fixture/input/artifacts/source-formulas.xml`: contains only the structurally identical `eq-residual`; omission of `eq-energy` is deliberate.
- `fixture/analysis.json`: source-explicit paragraph locators for definitions, formula XPath locators for explanations, and `not_reported` for delta and unavailable units/ranges. No numerical values are invented.

## Reproduce

From `skill/`:

```bash
TMPDIR=/path/to/writable/temp KEEP_SYNTHETIC_OUTPUT=1 \
  sh examples/run_synthetic_example.sh
```

The script uses `mktemp -d`, copies fixtures into that run directory, exports `PYTHONDONTWRITEBYTECODE=1`, and invokes only Python 3.9+ stdlib scripts. It keeps outputs by default for inspection. Set `KEEP_SYNTHETIC_OUTPUT=0` for guarded cleanup. Set `PYTHON` if the Python 3 executable has another name.

## Actually executed checks

The complete script was run on 2026-12-16 with `TMPDIR` directed to the permitted inbox. Observed results:

1. **Main branch:** bootstrap `partial` → catalog `extracted` → final `success`; 9/9 required fields present; validation errors 0 and completeness issues 0. Catalog count is 3 formula nodes total (2 publisher + 1 derived), with `eq-energy` the sole missing/publisher-only item, 0 orphans, 0 duplicate groups, and 0 same-ID structure mismatches. The report contains `\frac`, `\sqrt`, explicit scripts, `InvisibleTimes`, formula `(1)`, and exact XPath. It starts with `# SYNTHETIC`.
2. **Malformed XML branch:** deliberately mismatched tags made extraction exit **2** as expected. `output/result.json` remained contract-complete with status `failed` and the parser message.
3. **No-formula branch:** a declared prose-only text artifact produced an empty catalog and final `insufficient_evidence`; variables and formula explanations remained empty, and the answer explicitly denied inference/zero filling.

The script's final markers were:

```text
CONTRACT_ASSERT main: PASS; required_fields=9; missing=eq-energy
EXPECTED_FAILURE malformed extract exit=2
CONTRACT_ASSERT malformed: PASS; failed result retained
CONTRACT_ASSERT missing-formula: PASS; insufficient_evidence; no invented formula/value
ALL_SYNTHETIC_TESTS_PASS
```

For each main run, inspect `main/output/formula_report.md`, `formula_catalog.json`, `provenance_ledger.json`, and `result.json` under the printed `SYNTHETIC_RUN_ROOT`. The report was read back and visually inspected as text: two publisher sections and one derived section are present, the omission is explicit, source hashes/locators are populated, delta is `not_reported`, and visual confirmation is explicitly not performed.

## Limits of this evidence

The fixture demonstrates mechanics and failure handling, not scientific correctness on official papers. It does not test OCR, PDF visual rendering, TeX compilation, SI dimensional analysis, numerical recomputation, or a baseline-agent comparison. Role inference requires a unique strict structural superset pair; ambiguous/multi-file cases intentionally degrade to `partial`.
