# Review and quality-control protocol

## 1. Evidence first

Read the actual full text, including tables, captions, footnotes, and supplements supplied in the case. Do not infer numbers from the synthetic examples or from another case. `prepare_case.py` discovers and hashes files and decodes UTF-8 text; it is not a PDF parser and performs no semantic extraction.

For PDF-only material, use an available document-reading capability to inspect the PDF. If an exact, location-preserving UTF-8 transcription is created, register it with `--extracted-text`. Otherwise the agent may record page-based evidence, but each such quote remains unverified and the final status must be `partial`. A visual/page reference is not a claim that a script verified the words.

Use stable semantic keys. Two values should share `metric`, `population`, and `timepoint` only when the agent has determined that they represent the same underlying quantity. A response rate and a completion rate, or all-randomized and per-protocol samples, must not be grouped merely because their numbers look similar.

## 2. Numeric recomputation rules

### Reported precision and rounding

For a continuous value with `reported_decimals = d`, the rounding unit is `10^(-d)` and the default half-ULP absolute tolerance is `0.5 × 10^(-d)` in the reported unit. Participant, event, and generic count units are discrete and default to exact zero tolerance; this prevents accumulated rounding budgets from excusing unequal integer counts. Calculations use `decimal.Decimal` at 40-digit precision. Pass/fail comparisons use the unrounded recomputation; a rounded display value is additional evidence, not the comparison input.

For a derived percentage:

```text
recomputed = 100 × numerator / denominator
absolute_error = abs(reported - recomputed)
pass iff absolute_error <= effective_tolerance
```

For a proportion, omit the factor 100. Percent and proportion values are converted to a common percent scale before cross-location comparison. Days/hours and common count synonyms are normalized; `percent` and `percentage_points` are intentionally not interchangeable.

For two rounded values `a` and `b` converted to the same unit:

```text
pass iff abs(a - b) <= half_ulp(a) + half_ulp(b)
```

For a continuous total `T` and components `x_i`:

```text
pass iff abs(T - sum(x_i)) <= half_ulp(T) + sum(half_ulp(x_i))
```

For participant/event/count units, every budget in that formula is zero and the sum must match exactly.

An explicit absolute tolerance requires a rationale and must be no larger than the applicable default after unit conversion. This prevents a conveniently broad tolerance from hiding a conflict. There is no automatic relative tolerance. A zero-decimal `33%` has tolerance 0.5 percentage points, so it agrees with exact 33.333…%; `45.0%` does not.

### Significance

With an exact p-value, `p <= alpha` supports `significant`; otherwise it supports `not_significant`. This boundary convention is recorded in every check. For `<`, `<=`, `>`, and `>=` p-value bounds, the engine only accepts a claim when the bound logically determines it; otherwise the correct assessment is `indeterminate`. It does not recompute p-values without a test statistic and model, and it does not treat statistical significance as clinical importance.

### Intervals

The engine tests both lower/upper ordering and estimate containment. Each comparison receives only the sum of relevant half-ULP budgets. An interval can therefore tolerate a last-digit rounding discrepancy but not an excluded point estimate or reversed bounds. Confidence-level semantics and whether the CI method is appropriate remain agent responsibilities.

## 3. Six-facet review

The QC gate requires the six review facets specified by the challenge:

1. `fact_checking`: cross-location values, sample sizes, names, directions, and factual transcription.
2. `citation_support`: source existence and whether the cited evidence supports the statement; this numeric Skill records the agent's bounded judgment rather than constructing a citation graph.
3. `methods_design`: design, allocation, controls, populations, measurements, and reproducibility.
4. `statistical_reporting`: arithmetic derivations, sums, significance wording, intervals, denominators, and uncertainty reporting.
5. `argument_chain`: premises, causal/generalization steps, alternative explanations, and limitations.
6. `academic_integrity`: attribution, ethics, data/code availability, conflicts, and applicable declarations.

Use `not_applicable` only with a case-specific rationale and inspected source IDs. For `fact_checking` or `statistical_reporting` marked covered, at least one corresponding deterministic check must exist. Agent-led facets require full-source review and a rationale. Issues are authored in `other_findings`; they receive the same evidence-locator and duplicate checks as engine findings.

## 4. Findings and evidence

Each finding has a stable ID, facet, issue type, severity, title, description, finding-specific suggestion, deduplication key, and evidence. Numeric findings also embed the failed recomputation. The engine retains every pass/fail check under `numeric_recompute.checks`, making agreement auditable instead of reporting only defects. Failed pairwise checks for the same metric/population/timepoint, and repeated derivations with the same inputs and conflicting result, are consolidated into one root-cause finding; the cluster retains every underlying check and unique evidence item.

For text sources, a locator uses inclusive, one-based `line_start`/`line_end`. Optional inclusive one-based `column_start`/`column_end` require an exact substring match. Without columns, the quote must occur verbatim within the selected lines. Line endings are normalized to LF during preparation. For unextracted PDFs, a page can be recorded but verification is explicitly unresolved.

Duplicate finding IDs or invalid evidence are blocking errors. Repeated deduplication keys or duplicate facet/title/evidence signatures fail the duplicate QC gate and produce `partial`; they are not silently discarded.

## 5. Checkpoint, resume, and changes

`checkpoint.json` records case/task/material fingerprints, ledger fingerprint after the first audit, attempt number, completed stages, and status. `--resume` verifies fingerprints and replays deterministic calculations from the ledger rather than reusing stale numeric conclusions. If the ledger or any material changed, resume fails. Use `--new-attempt` to acknowledge a new ledger or rerun preparation when source materials changed.

The agent records ledger edits and review decisions in `change_records`. The script appends its own attempt record with fingerprints and check counts, retains prior script records when an earlier result is available, and replaces the same-attempt record on an unchanged resume rather than duplicating it. `run_log.jsonl` records preparation, recalculation, validation, QC, and completion events. Writes use temporary files and atomic replacement.

## 6. Honest status and failure semantics

- `complete`: all required material/evidence checks and six-facet QC are satisfied. Findings may still be numerous and severe.
- `partial`: some review or verification remains, coverage is inadequate, duplicates remain, or another nonblocking QC gate fails. Enumerate `uncertainties` and `unchecked_items`.
- `blocked`: required case/material/ledger inputs are missing or invalid, evidence locators are wrong, input fingerprints are stale, or schema errors prevent a trustworthy audit.

Exit 0 only for complete/QC-pass, exit 1 for partial/QC-fail, and exit 2 for blocked or invalid invocation. Never convert an exception, unreadable PDF, missing source, or invalid quote into a silent pass.
