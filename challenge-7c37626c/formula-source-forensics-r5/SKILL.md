---
name: formula-source-forensics
description: Parse real publisher JATS/MathML (including external DOCTYPE), preserve formula structure and nearby source context, bind symbol claims to verbatim evidence, audit derived subsets, scaffold contract-complete analysis, and verify exact rational substitutions, dimensions, and source-bound derivations.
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

All scripts use Python 3.9+ standard library only, no network and no installation. Run with `python3 -B` to avoid cache files. The bundled XML examples use the safe suffix `.xml.txt`; runtime `.xml` inputs are parsed by content and remain supported. External JATS DOCTYPE declarations are accepted because ElementTree does not fetch the DTD; ENTITY declarations are rejected across the whole file. If an external DTD leaves standard names such as `&alpha;` or `&nbsp;` undefined, a fixed standard-library entity table resolves them without network access. Unknown names still fail closed, and entity-like text in comments/CDATA is not rewritten.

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

Read `/app/work/formula_catalog.json`. Each formula includes LaTeX, tokens, the complete structured tree, serialized MathML, annotations, identifier occurrences, source ID/number, exact XPath, source SHA256, and nearby `context_candidates` with exact XPath/text hash. Source IDs come only from the `math`, `disp-formula`, or `inline-formula` container; equation labels come only from formula containers, never a surrounding table or paragraph. Context candidates are reading aids, never definitions. Conversion warnings are explicit; unknown nodes are not silently dropped. `mathvariant`, `mtext`, and `ms` are retained.

Publisher/derived roles require a unique strict structural superset pair. Matching uses source ID first; absent IDs require one unique exact structure hash. Never match by position, basename, or fuzzy similarity. Report omissions, orphans, duplicates, same-ID structure changes, and ambiguous matches.

### 3. Scaffold, then author evidence-grounded analysis

```bash
python3 -B scripts/scaffold_analysis.py \
  --manifest /app/work/bootstrap_manifest.json \
  --catalog /app/work/formula_catalog.json \
  --output /app/work/analysis_skeleton.json
```

Read `/app/work/workplan.json`; copy the skeleton to `/app/work/analysis.json` and replace placeholders only from actual task/source evidence. The scaffold covers every publisher formula, every identifier occurrence, and every original contract field with its declared top-level type, but deliberately authors no scientific answer.

**The scaffold is not a deliverable. Do not finalize it unchanged.** Complete every publisher-formula explanation and the requested evidence-grounded analysis before finalize. Empty explanations intentionally fail validation and require returning to this step. Use `partial` only after substantive source-bound analysis when specific evidence is genuinely missing or a checked finding is blocked/violated; never use it to bypass scientific work.

Read the actual task and source context. Write `/app/work/analysis.json` following [formula_schema.md](references/formula_schema.md):

- `variable_definitions`: one entry per identifier occurrence, including `not_reported` entries. Extraction tokens are occurrences, never definitions.
- `formula_explanations`: explain every publisher formula, retaining assumptions, domains, and limits.
- `derivation` (optional): a source-bound zero-form graph with variables, assumptions, guards, dependencies, exact operations, and optional numeric samples. See [derivation_schema.md](references/derivation_schema.md).
- `derivations`: optional readable prose steps; do not use prose as a substitute for a checked graph.
- `recomputation`: when no checked graph is appropriate, state `not_applicable` or `insufficient_evidence` and why.
- `numeric_checks`: optional exact MathML substitutions. Each check has `id`, `formula_id` (source ID or structure hash), `values`, optional `expected_value`/`tolerance`, and optional `input_units`/`expected_unit`. Supported formulas use rational arithmetic; missing values or unsupported nodes remain blocked.
- `contract_payload`: original case-specific answer fields. Keep `sources`, `uncertainties`, and `change_records` truthful.

Every derivation variable must also have a `variable_definitions` evidence entry. For Greek/MathML symbols, keep the ASCII expression name in `name` and add `symbol` with the exact catalog symbol. Every derivation variable/assumption/step source must cite a catalog `source_id` or `structure_hash` through `formula_id`. Unknown IDs fail closed. `source_explicit.evidence_text` must occur verbatim (whitespace-normalized) in the cited XML context; fabricated quotes fail closed.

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
- `/app/output/numeric_check.json` — when numeric checks were supplied.

Finalize validates artifact hashes, document/formula XPath, source IDs, verbatim evidence, `not_reported` rules, contract field types, explanation/reference identity, and derivation source binding. It then checks the graph with [derivation_core.py](scripts/derivation_core.py) and [expr.py](scripts/expr.py), and evaluates supported MathML with [numeric_core.py](scripts/numeric_core.py) plus the dimensional parser in [units.py](scripts/units.py).

## Derivation and recomputation law

Expressions are **zero-forms**: `a-b` asserts `a=b`. Exact checking uses `Fraction` and sparse polynomials; there is no `eval`.

- `exact_verified`: exact algebra under retained premises. A `given` root is a source assertion, not independent proof of transcription.
- `numeric_witness`: finite samples or approach sequences support, but never prove, an approximation/limit.
- `blocked`: missing premise/value/dependency, unsupported operation, or unproved symbolic divisor.
- `violated`: unequal exact expressions, false guard, division by zero, domain failure, or failed tolerance.

`multiply_nonzero` and nonconstant divisors need a directly matching explicit `!=` guard; sampled nonzero is not universal proof. Approximation and limit steps never upgrade to exact. All-exact graphs can yield `success`; witnesses/blocked/violated steps yield valid `partial` findings. Malformed inputs or unknown evidence references yield nonzero exit and a retained failed result.

Numeric substitution is a separate exact check of the publisher MathML AST, not a claim that the Agent transcribed it correctly. Equations evaluate their right-hand result and retain the left-minus-right residual. Dimensional checks compare base-dimension vectors only; they do not convert units, validate scales, or model affine temperatures.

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

The synthetic fixture is explicitly labeled and is not an official answer. It covers safe `.xml.txt` parsing, external DOCTYPE with standard named-entity fallback and ENTITY/unknown-name refusal, structure/subset audit, context candidates, variable evidence, exact derivation and numeric/dimension checks, malformed XML, and no-formula refusal. Regression tests also cover actual `.xml` runtime inputs, wrong rewrites, missing guards, fabricated quotes/source IDs, contract types, non-finite values, and identifier-occurrence handling. A separate real-public-source PLOS JATS excerpt checks formula-container identity and table-versus-equation labels. See [SYNTHETIC.md](examples/SYNTHETIC.md), [REAL_PUBLIC.md](examples/REAL_PUBLIC.md), and [case_adaptation.md](references/case_adaptation.md).

## Limits

No OCR or visual rendering is performed. LaTeX is a structured transcription, not a guarantee that arbitrary TeX macros compile. The numeric evaluator supports a conservative rational MathML subset (including scripts, fractions, roots, parentheses, implicit multiplication, and single-row tables); unsupported functions, matrices, piecewise branches, non-rational roots, and symbolic values remain blocked. It does not prove general identities/inequality implications/limits or perform unit conversion/scale auditing. Complex ambiguous cases must remain partial with a clear manual handoff point.
