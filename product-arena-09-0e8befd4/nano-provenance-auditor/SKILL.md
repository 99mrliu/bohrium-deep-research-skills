---
name: nano-provenance-auditor
description: >-
  Audit upstream/midstream scientific assertion atomicity, evidence sufficiency,
  quote-to-source alignment, and provenance completeness for text or PDF research
  cases. Use when an agent must semantically split conclusions into atomic claims,
  bind minimal direct or indirect evidence, retain numbers/units/hedges/qualifiers,
  detect duplicate or conflict candidates, and emit a dynamic JSON result contract.
  This is not an HTML/RDF renderer or an automatic claim extractor.
---

# Nano Provenance Auditor

Build a reviewable chain `source -> page/paragraph -> literal quote -> atomic assertion` for the actual case. The agent performs the reading and semantic assertion authoring; Python only prepares stable locators and audits the authored structure.

## Non-negotiable boundaries

- Read `/input/case.json`, `/input/task.md`, and the real supplied materials. Never infer content from a domain label, filename, prepared answer, or this bundle's synthetic example.
- Do **not** use regular expressions to auto-extract assertions. Regexes in the code only surface atomicity, number, unit, and hedge diagnostics after the agent has authored assertions.
- A verified quote proves only that the requested span occurs at the declared locator. `status: success` means the implemented structural audit passed, **not** semantic entailment, scientific truth, or external provenance verification.
- Preserve uncertainty, absence of reporting, conflicting evidence, extraction failures, and unresolved dynamic fields. Do not silently repair contradictory evidence or merge conflict candidates.
- Work in `/app/work`; write `/app/output/result.json` early and replace it atomically after the audit. Python 3 standard library is sufficient. Actual PDFs are parsed with the runtime's `pdftotext -layout`; scanned pages without a text layer remain an explicit limitation.

## Production workflow

Set `SKILL_DIR` to the installed bundle (normally `/skills/weekly-skill`). Run from any writable current directory:

```bash
python3 -B "$SKILL_DIR/scripts/prepare_case.py" \
  --input /input --work /app/work --output /app/output
```

This first writes a partial `result.json` preserving `case_id` and every declared `output_contract` field, then creates:

- `/app/work/corpus.json`: real source text, content hashes, source IDs, page anchors, paragraph IDs, offsets, declared metadata, and extraction warnings;
- `/app/work/result_skeleton.json` and `output_schema.json`: early result and normalized dynamic contract;
- `/app/work/assertions.template.json`: an empty authoring envelope, not extracted answers;
- `/app/work/run_state.json`: current handoff state.

Next, **the agent must read the task and corpus** and write `/app/work/assertions.json` using `references/field-dictionary.md`. Follow this semantic protocol for every requested conclusion:

1. Determine the requested scope and distinguish reported findings, interpretations, and background. Do not invent missing conclusions.
2. Split coordinated, comparative, causal, and conditional statements until each assertion has one independently falsifiable subject/predicate/object relation. Keep causal interpretation separate from the measurement that motivates it.
3. Resolve pronouns and ellipses; make the subject and relation direction explicit. Use the narrowest predicate in `references/predicates.json`. Keep population, intervention, comparator, time, matrix, dose, temperature, model, and other scope in `qualifiers`.
4. Transcribe numerical values, signs, units, approximations, hedges, and negation faithfully. List distinctive literals that must remain in evidence under `required_terms`.
5. Choose the smallest quote that retains all claim-defining terms and conditions. Use `direct` only when the quoted material explicitly states the relation. Use `indirect` for an agent inference and explain it in `inference_rationale`; multiple spans are allowed when each is necessary.
6. Record exact `source_id` and `paragraph_id` anchors from the corpus. Use `match_mode: exact`; only use `whitespace_normalized` when differences are whitespace alone. Add 1-based `occurrence` for repeated quotes. Never silently normalize punctuation, symbols, numbers, or wording.
7. Populate only source metadata supported by the case or actual material. Unknown title, author, year, version, or identifier stays unknown; the audit reports provenance gaps rather than fabricating them.
8. Put task-specific answers into dynamically declared fields through `result_overrides`. Audit-critical fields (`case_id`, status, assertions, sources, uncertainties, changes, warnings/errors) are computed and cannot be overwritten by an override.

Then run:

```bash
python3 -B "$SKILL_DIR/scripts/audit_assertions.py" \
  --work /app/work --output /app/output
```

Inspect `/app/output/result.json`, `/app/work/audit.json`, and the quoted source context. Correct authoring errors and rerun the audit. Exit `0` means no assertion-level structural errors (warnings or contract-only partial completion may remain); exit `2` means rejected assertions or audit failure; preparation exit `3` means no readable supported source. A final `partial` result is appropriate when some assertions fail, extraction is incomplete, or dynamic fields remain unresolved. `error` is used when no usable audited assertion/source remains or the workflow fails.

## Quality review

Read `references/predicate-evidence-rubric.md` before authoring. The audit checks:

- controlled predicates, required assertion/evidence fields, and direct/indirect inference rationale;
- exact or explicitly whitespace-normalized quote spans, source/page/paragraph anchors, occurrence, offsets, and text hashes;
- required terms plus number, unit, hedge, and qualifier retention diagnostics;
- atomicity and overlong/multi-sentence evidence warnings, with minimality rationales;
- duplicate/conflict **candidates**, never automatic scientific adjudication;
- source provenance completeness and the full assertion-to-source chain;
- common JSON-schema, list, and dict output contracts, including agent overrides for custom fields.

Structural validation cannot detect every misstatement. Manually test whether each minimal quote truly supports the complete subject, predicate direction, object, scope, and modality. If it does not, narrow or split the assertion, add necessary evidence, mark indirect inference, or leave the claim unresolved.

## Runnable synthetic example

From the bundle root:

```bash
python3 -B scripts/run_example.py
```

The fictional fixture contains 22 distinct, explicitly synthetic assertions and an altered-number rejection case. It writes real outputs under `examples/synthetic/generated/`; see `examples/synthetic/README.md`. These outputs are local plumbing tests only, not official answers, benchmark results, or comparisons.

## Resources and limitations

- `scripts/prepare_case.py`: early result, text/PDF extraction, stable locators.
- `scripts/audit_assertions.py`: assertion, evidence, provenance, duplicate/conflict, and contract audit.
- `scripts/nano_lib.py`: stdlib implementation shared by both stages.
- `references/field-dictionary.md`: concise input/output fields.
- `references/predicate-evidence-rubric.md`: semantic authoring and review rules.
- `references/result-contract.md`: dynamic contract forms, status, and failure behavior.

No dependencies are installed. Supported text-like materials are read as UTF-8 (replacement is warned); PDF extraction requires `pdftotext`. OCR, table-image interpretation, external metadata lookup, semantic theorem proving, and HTML/RDF rendering are outside scope. Contract validation implements the documented JSON-schema subset; unsupported keywords are not claimed as validated.
