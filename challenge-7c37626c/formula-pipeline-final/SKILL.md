---
name: formula-source-forensics
description: Parse publisher MathML without losing structure, bind symbols and formula claims to exact source evidence, audit derived formula subsets, and check source-cited derivations with exact rational algebra and honest numeric witnesses.
---

# Formula Source Forensics + Derivation Recompute

## Purpose and trigger

Use this Skill when a paper formula task provides XML/MathML (including `publisher-source.xml` or `source-formulas.xml` at runtime) and asks for LaTeX/structure, variable definitions, source locations, subset completeness, stepwise derivation, substitution, or checking an existing derivation. It combines two evidence layers: **what the publisher node actually contains** and **what can be proved from an explicitly transcribed zero-form graph**.

Do not use it to invent formulas from a filename, prose, expected answer, screenshot, or missing raw data. No formula-bearing material means `insufficient_evidence` (or the nearest contract-allowed state), not a reconstructed answer.

## Runtime contract

- Read `/input/case.json` and `/input/task.md`; never assume case contents from labels.
- Work in `/app/work`; put editable artifacts and final `result.json` in `/app/output`.
- Preserve every original `output_contract.required_fields` field and use only allowed status values.
- Save an honest partial result early; improve incrementally.
- Cite exact artifact, SHA256, XPath/source ID, and page/paragraph/section where available.
- Keep source facts, context inference, common knowledge, and `not_reported` distinct.
- Do not claim visual confirmation, OCR accuracy, official cases, benchmark gains, or scientific facts absent from the material.

All scripts use Python 3.9+ standard library only, no network and no installation. Run with `python3 -B` to avoid cache files. The bundled XML examples use the safe suffix `.xml.txt`; runtime `.xml` inputs are parsed by content and remain supported.

## Required workflow

### 1. Bootstrap before parsing

```bash
python3 -B scripts/bootstrap.py \
  --input-dir /input --work-dir /app/work --output-dir /app/output
```

Read `/app/work/bootstrap_manifest.json` and the early `result.json`. Only paths explicitly declared under `case.json.artifacts` or `materials` are resolved. Missing files, parse failures, absent formulas, and non-formula prose stay distinct. The early result already has the case ID, all contract-required fields, sources, uncertainties, and change records.

### 2. Extract structure and audit subset identity

```bash
python3 -B scripts/mathml_forensics.py \
  --manifest /app/work/bootstrap_manifest.json
```

Read `/app/work/formula_catalog.json`. Each formula includes LaTeX, tokens, the complete structured tree, serialized MathML, annotations, identifier occurrences, source ID/number, exact XPath, and source SHA256. Conversion warnings are explicit; unknown nodes are not silently dropped.

Publisher/derived roles require a unique strict structural superset pair. Matching uses source ID first; absent IDs require one unique exact structure hash. Never match by position, basename, or fuzzy similarity. Report omissions, orphans, duplicates, same-ID structure changes, and ambiguous matches.

### 3. Author evidence-grounded analysis

Read the actual task and source context. Write `/app/work/analysis.json` following [formula_schema.md](references/formula_schema.md):

- `variable_definitions`: one entry per identifier occurrence, including `not_reported` entries. Extraction tokens are occurrences, never definitions.
- `formula_explanations`: explain every publisher formula, retaining assumptions, domains, and limits.
- `derivation` (optional): a source-bound zero-form graph with variables, assumptions, guards, dependencies, exact operations, and optional numeric samples. See [derivation_schema.md](references/derivation_schema.md).
- `derivations`: optional readable prose steps; do not use prose as a substitute for a checked graph.
- `recomputation`: when no checked graph is appropriate, state `not_applicable` or `insufficient_evidence` and why.
- `contract_payload`: original case-specific answer fields. Keep `sources`, `uncertainties`, and `change_records` truthful.

Every derivation variable must also have a `variable_definitions` evidence entry. Every derivation variable/assumption/step source must cite a catalog `source_id` or `structure_hash` through `formula_id`. Unknown IDs fail closed.

### 4. Validate, recompute, and finalize

```bash
python3 -B scripts/finalize.py \
  --manifest /app/work/bootstrap_manifest.json \
  --catalog /app/work/formula_catalog.json \
  --analysis /app/work/analysis.json
```

Read back all outputs before answering:

- `/app/output/result.json` — contract-complete answer, status, sources, uncertainties, changes, validation.
- `/app/output/formula_report.md` — readable formulas, variables, explanations, subset findings, and derivation summary.
- `/app/output/formula_catalog.json` and `provenance_ledger.json` — machine-checkable evidence.
- `/app/output/derivation_check.json` — when a derivation graph was supplied.

Finalize validates artifact hashes, document/formula XPath, source IDs, definitions, `not_reported` rules, contract fields, and derivation source binding. It then checks the graph with [derivation_core.py](scripts/derivation_core.py) and [expr.py](scripts/expr.py).

## Derivation and recomputation law

Expressions are **zero-forms**: `a-b` asserts `a=b`. Exact checking uses `Fraction` and sparse polynomials; there is no `eval`.

- `exact_verified`: exact algebra under retained premises. A `given` root is a source assertion, not independent proof of transcription.
- `numeric_witness`: finite samples or approach sequences support, but never prove, an approximation/limit.
- `blocked`: missing premise/value/dependency, unsupported operation, or unproved symbolic divisor.
- `violated`: unequal exact expressions, false guard, division by zero, domain failure, or failed tolerance.

`multiply_nonzero` and nonconstant divisors need a directly matching explicit `!=` guard; sampled nonzero is not universal proof. Approximation and limit steps never upgrade to exact. All-exact graphs can yield `success`; witnesses/blocked/violated steps yield valid `partial` findings. Malformed inputs or unknown evidence references yield nonzero exit and a retained failed result.

## Status and failure handling

- `success`: requested structure/evidence/derivation coverage is complete; all checked steps exact.
- `partial`: incomplete coverage, ambiguous roles, numeric witness, blocked/violated step, or only part of the task is answerable.
- `insufficient_evidence`: no formula representation; no reverse engineering or zero filling. A supplied derivation is recorded as unevaluated.
- `failed`: unreadable/malformed inputs, invalid references, contract mismatch, or internal validation failure.

If the contract lacks a preferred status, use its nearest allowed value. Scientific contradictions are findings, not crashes. Tool/input failures exit nonzero while preserving the best honest result.

## Synthetic example and regression

```bash
TMPDIR=/path/to/writable/temp KEEP_SYNTHETIC_OUTPUT=1 \
  sh examples/run_synthetic_example.sh
PYTHONDONTWRITEBYTECODE=1 python3 -m unittest discover -s tests -v
```

The synthetic fixture is explicitly labeled and is not an official answer. It covers safe `.xml.txt` parsing, structure/subset audit, variable evidence, four exact derivation steps, malformed XML, and no-formula refusal. Regression tests also cover actual `.xml` runtime inputs, wrong rewrites, missing guards, fabricated source IDs, non-finite values, and identifier-occurrence handling. See [SYNTHETIC.md](examples/SYNTHETIC.md).

## Limits

No OCR or visual rendering is performed. LaTeX is a structured transcription, not a guarantee that arbitrary TeX macros compile. The checker does not automatically translate MathML into an AST, prove general function identities/inequality implications/limits, or perform SI unit auditing. Complex ambiguous cases must remain partial with a clear manual handoff point.
