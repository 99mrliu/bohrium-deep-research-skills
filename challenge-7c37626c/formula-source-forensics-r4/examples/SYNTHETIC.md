# SYNTHETIC verification

## Scope

All fixture content and claimed results here are **SYNTHETIC**. Nothing is an official case answer, baseline comparison, official improvement, or score.

## Fixture

- `fixture/input/artifacts/publisher-source.xml.txt`: three display formulas: `eq-energy`, `eq-residual`, and `F1`, with labels `(1)`–`(3)`. Paragraphs 1–3 contain deliberately synthetic definitions. Delta (`δ`) is intentionally undefined.
- `eq-energy` contains `mfrac`, `msubsup`, `msqrt`, Greek beta, and U+2062 invisible times.
- `fixture/input/artifacts/source-formulas.xml.txt`: contains `eq-residual` and `F1`; omission of `eq-energy` is deliberate.
- `fixture/analysis.json`: paragraph locators for definitions, formula XPath locators for explanations, `not_reported` for delta/unavailable units, a source-bound four-step exact derivation for F1, and one exact F1 numeric/dimension check.

## Reproduce

From the Skill root:

```bash
TMPDIR=/path/to/writable/temp KEEP_SYNTHETIC_OUTPUT=1 \
  sh examples/run_synthetic_example.sh
PYTHONDONTWRITEBYTECODE=1 python3 -m unittest discover -s tests -v
```

The shell script uses `mktemp -d`, copies fixtures into that run directory, exports `PYTHONDONTWRITEBYTECODE=1`, and invokes only Python 3.9+ stdlib scripts. It keeps outputs by default for inspection. Set `KEEP_SYNTHETIC_OUTPUT=0` for guarded cleanup. Set `PYTHON` if needed.

## Actually executed checks

The complete script was run in the final workspace. Observed results:

1. **Main branch:** bootstrap `partial` → catalog `extracted` → scaffold/workplan → final `success`; 9/9 required fields present; validation errors 0 and completeness issues 0. Catalog count is 5 formula nodes total (3 publisher + 2 derived), with `eq-energy` the sole missing/publisher-only item, 0 orphans, 0 duplicate groups, and 0 same-ID structure mismatches. F1 has 4 `exact_verified` steps and final substituted value `0`; its separate MathML numeric check is `verified` with exact value `1/2` and matching dimensionless result.
2. **Malformed XML branch:** mismatched tags made extraction exit **2** as expected. `output/result.json` remained contract-complete with status `failed` and the parser message.
3. **No-formula branch:** a declared prose-only text artifact produced an empty catalog and final `insufficient_evidence`; variables and formula explanations remained empty, and the answer denied inference/zero filling.
4. **Scaffold-only branch:** finalizing the unmodified source-bound analysis skeleton exited 0 with `partial`, all required fields present, no validation errors, and explicit empty-explanation completeness issues. No definition, explanation, derivation, or numeric value was invented.

The script's final markers are:

```text
CONTRACT_ASSERT main: PASS; required_fields=9; missing=eq-energy; exact_steps=4; numeric=verified
EXPECTED_FAILURE malformed extract exit=2
CONTRACT_ASSERT malformed: PASS; failed result retained
CONTRACT_ASSERT missing-formula: PASS; insufficient_evidence; no invented formula/value
ALL_SYNTHETIC_TESTS_PASS
```

Inspect `main/output/formula_report.md`, `formula_catalog.json`, `provenance_ledger.json`, `derivation_check.json`, `numeric_check.json`, and `result.json` under the printed `SYNTHETIC_RUN_ROOT`. Copies of one actual run are included under `examples/output/` as clearly labeled illustrative synthetic outputs; their absolute paths refer to that run and are not portable evidence locators. The report was read back as text: three publisher sections and two derived sections are present, the omission is explicit, hashes/locators are populated, delta is `not_reported`, exact derivation verdicts, numeric values, and dimension checks are visible, and visual confirmation is explicitly not performed.

## Regression and determinism

The 32-test suite covers actual runtime `.xml` suffixes, a wrong rewrite becoming valid `partial`, a missing nonzero guard blocking downstream steps, fabricated source/quotes failing closed, non-finite/invalid expressions, identifier occurrence versus definition, external JATS DOCTYPE acceptance with standard named-entity fallback plus ENTITY/unknown-name refusal, formula-container IDs/labels, context candidates, MathML variant/string preservation, contract types and scaffold placeholder types, exact numeric/dimension checks (including `C = A*s`), and structure-hash tail invariance. R4 adds scaffold-only honest `partial`, SI-prefixed dimensions, matched-dimension subtraction, signed integer powers, multi-child square roots, zero negative-power refusal, and fenced-sequence refusal. The real-public-source excerpt in [REAL_PUBLIC.md](REAL_PUBLIC.md) verifies that a table label is not misreported as an equation number. Running the full synthetic pipeline twice in the same run directory produced byte-identical output artifacts.

## Limits

The fixture demonstrates mechanics and failure handling, not scientific correctness on official papers. It does not test OCR, PDF visual rendering, TeX compilation, unit conversion/scale auditing, or baseline-agent comparison. Role inference requires a unique strict structural superset pair; ambiguous/multi-file cases intentionally degrade to `partial`.
