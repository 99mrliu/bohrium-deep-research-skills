# Predicate and evidence rubric

This rubric guides agent semantic work. Automated diagnostics implement only its literal/structural parts; they do not prove that a quote entails an assertion.

## 1. Atomicity test

An assertion is atomic only when changing any one of these elements changes its identity:

1. one resolved subject;
2. one directed relation from the controlled vocabulary;
3. one object/value/outcome;
4. one shared qualifier scope and modality.

Split “A increased X and decreased Y” into two assertions. Split an observed numerical change from the author’s causal or mechanistic interpretation. Split measurements made under different conditions when those conditions change truth evaluation. Do not split a baseline and endpoint away from a directional change if doing so loses the relation; retain both values in one change assertion. Do not create a list-valued object to avoid splitting.

The script warns on selected compound markers and rejects list-valued objects. These are prompts for review, not reliable semantic extraction or a complete compound-sentence detector.

## 2. Predicate selection

- **Measurement:** use `has_value` for a quantity/category and preserve sign, unit, and conditions. Use `measured_as` only when the measurement framing itself matters.
- **Directional change:** use `increases` or `decreases` for the measured variable. Use `improves`, `reduces`, or `outperforms` only when the outcome and favorable direction are actually defined.
- **Association vs. cause:** `associated_with`/`correlates_with` never licenses `causes`. A causal predicate needs explicit causal support, not temporal order alone.
- **Negation:** `no_change_in` and `not_associated_with` mean no detected effect/association in the reported context. Preserve detection limits and statistical uncertainty; never convert them to proof of absence.
- **Fallback:** `other` creates an explicit relation-review warning. Do not stretch `causes`, `has_property`, or `associated_with` merely to avoid the fallback.

Full definitions are machine-read from `references/predicates.json`; an unknown predicate is a structural error.

## 3. Evidence sufficiency and minimality

For each assertion, ask whether the quoted evidence contains every element needed for a reviewer to evaluate it:

- resolved subject and object, including the direction of comparison;
- baseline/comparator and both endpoints for a change;
- numerical sign, value, unit, denominator, time, dose, matrix, population, and other claim-defining conditions;
- negation, approximation, hedges, and modality;
- enough context to resolve pronouns, abbreviations, and “this result.”

Use the smallest contiguous paragraph span satisfying those conditions. A clause is often sufficient for a concentration; two sentences may be necessary when temperature or another condition is reported separately. Multiple evidence items are appropriate for cross-paragraph inference. Whole paragraphs and spans over 1,200 characters or three sentences trigger minimality review. `minimal_rationale` must explain why trimming would lose necessary content.

### Direct evidence

The quoted source explicitly states the asserted relation with equivalent scope and modality. A directly quoted author interpretation can directly support “the authors suggest X,” but it does not make X experimentally proven. Distinguish measurement statements from interpretation statements.

### Indirect evidence

The agent derives the relation from quoted facts, such as an ordinal comparison from two explicit measurements. Set `evidence_type: indirect`, explain the inference in `inference_rationale`, include all necessary spans, and avoid claiming unreported significance or causality. High confidence on indirect evidence triggers review.

`required_terms` catches missing distinctive literals. Number/unit checks compare assertion tokens with verified quotes; hedge and qualifier checks surface nonliteral retention for review. These checks can miss paraphrase errors, wrong entity binding, or an incorrect relation and can false-positive when a number appears elsewhere in a quote. Manual semantic review remains mandatory.

## 4. Quote and locator protocol

1. Select `source_id` and `paragraph_id` from the prepared corpus, never from memory.
2. Copy a contiguous quote exactly. The verifier returns page, paragraph hash, quote hash, and character offsets.
3. Prefer `exact`. If only whitespace differs, set `whitespace_normalized` explicitly; no punctuation, Unicode, numeric, or wording normalization is performed.
4. For repeated quotes, specify 1-based `occurrence`. Ambiguous repeats are rejected.
5. Use separate evidence items for separate paragraphs/pages. A quote cannot silently cross a paragraph boundary.
6. Re-open the original material when extraction warnings occur, especially for PDF layout, superscripts, tables, and symbols.

A successful span check means “this exact/normalized text exists here,” nothing stronger.

## 5. Duplicates and conflicts

Duplicate candidates use identical IDs, whitespace-normalized statements, or canonical subject/predicate/object/qualifier keys. Review wording and evidence before merging; preserve distinct provenance if sources differ.

Conflict candidates use the same canonical subject and qualifier scope with different objects for the same predicate, or opposite predicate pairs such as `increases`/`decreases`. They are intentionally conservative candidates. Different times, doses, populations, or versions can make both statements valid; do not auto-resolve. Report source conflict explicitly when the materials genuinely disagree.

## 6. Provenance quality

Maintain the chain:

`case_id -> source content hash/ID -> bibliographic metadata/version -> page -> paragraph hash/ID -> quote hash/offsets -> assertion ID`.

Record title, authors, year, version, and identifier when supported by the actual case/material. DOI or URL can satisfy the identifier-presence check. Missing metadata yields a provenance warning, not invented values. Declared or agent-authored metadata is not independently authenticated. Keep extraction method and warnings so PDF/text-version differences can be reviewed.

## 7. Final semantic checklist

Before accepting the structural output, verify each assertion by reading the source context:

- Is there exactly one falsifiable relation?
- Are subject and direction correct?
- Does the predicate match reporting strength?
- Is every qualifier/hedge/number/unit faithful?
- Is every evidence item necessary, and jointly sufficient?
- Is direct vs. indirect labeling honest?
- Are unresolved, conflicting, or unreported items labeled rather than filled?
- Can another reviewer reproduce the chain from the result and original material?

If any answer is no, revise and rerun. A clean structural audit is only a handoff to this review.
