# Deterministic evidence and constraint methods

## 1. Upstream source admission

Bootstrap recursively discovers actual files below `--materials`, sorting by POSIX relative path. Exact case/task/spec paths and files under work/output are excluded. A source ID is:

```text
SRC_ + uppercase(first 12 hex characters of SHA256(relative_path UTF-8))
```

The original file SHA256, byte size, extraction status and extracted-text SHA256 are recorded. Compile hashes the original again; a post-bootstrap change requires rebootstrap. Case/task identities and hashes are input provenance only.

UTF-8 text/Markdown/CSV/JSON is decoded as `utf-8-sig`. JSON is retained as text for quoting rather than flattened into an answer layer. PDF is read using the existing `pdftotext -layout FILE -`; unavailable tools, nonzero extraction, invalid UTF-8, unsupported formats and unread files are distinct catalog states. No OCR or network fallback is silently assumed.

## 2. Quote matching and locators

Unicode whitespace sequences collapse to one ASCII space and leading/trailing whitespace is removed in both source and quote. A token-to-raw index map preserves actual positions. Every normalized substring match emits:

- normalized start/end;
- raw zero-based start and exclusive end;
- one-based start/end lines;
- form-feed-delimited start/end pages;
- raw verbatim excerpt.

Multiple matches are retained and warned about rather than silently choosing a new location. The first is the display locator. A missing quote, stale source, unknown source ID or unread source fails evidence admission.

## 3. JSON pointer admission

Pointers use `/` separators, `~0` for `~`, `~1` for `/`, and canonical nonnegative array indices. Missing keys, scalar descent and out-of-range indices are errors. The resolved value must equal `expected` recursively. Numeric 1 and 1.0 compare numerically; booleans remain type-strict. Expected values make input changes detectable.

## 4. Claim binding

Structured plan entries carry their own evidence arrays. A reference is admitted only if it is a verified material quote, verified case pointer, or explicit assumption with a confirmation item. Claim-like dictionaries containing `statement`, `claim`, or `specification` cannot inherit an implicit parent citation. Uncertainty/change/confirmation records and the evidence registry itself are excluded from that recursive claim-like check, while their own schemas are checked separately.

This validates provenance structure, not natural-language entailment. Authors must keep each claim narrow enough for its quote/pointer. Assumption-only support remains visibly unconfirmed in the matrix.

## 5. Canonical finite domains

For a range, `min`, `max`, and `step` are finite Decimals, `min <= max`, `step > 0`, and `unit` is preserved. Valid values satisfy:

```text
min <= x <= max
(x - min) mod step = 0
```

The reachable grid is `x_n = min + n*step`, for integer `0 <= n <= floor((max-min)/step)`. If declared max is not reachable, the domain itself is reported invalid rather than silently rounding the domain. Grid ratios and floor indices use `Fraction(Decimal)` exact rational arithmetic, not Decimal context division/modulo; therefore values beyond 40 significant digits do not acquire false grid membership or false numeric errors.

For a numeric invalid value, candidate neighboring indices are clamped to the reachable grid. The selected proposal minimizes `abs(x_n - actual)`; ties choose the smaller numeric grid value. Distances use coefficient-exact products/sums and `copy_abs`, avoiding unary-minus or `abs()` context rounding. `absolute_distance`, `grid_index`, original value, proposed value and unit are reported. Out-of-range values therefore project to a boundary when appropriate.

Enum membership uses strict JSON equality. There is no lexical/semantic nearest enum. A single allowed enum value may produce an `only_allowed_enum_value` proposal; multiple choices require author judgment.

## 6. Exact candidate accounting

For each item:

```text
corrected_subtotal = Decimal(unit_price) * Decimal(quantity)
recomputed_total   = sum(corrected_subtotal over all valid items)
```

Negative/nonfinite/missing prices, quantities or subtotals are malformed. A subtotal mismatch produces an exact correction. A total mismatch compares against the sum of **corrected** products. No binary floating point is used for accounting. Products use Decimal coefficient tuples and sums use a common base-10 exponent, so these operations do not incur context-precision rounding.

Budget uses `recomputed_total`, not a lower declared total. Deadline uses the candidate `est_days` in days; no minute conversion is invented. Excess cost and excess days are explicit. If an item is malformed, recomputed total is null/incomplete rather than deceptively partial-valid.

The mechanical proposal contains separate arrays for exact arithmetic corrections and nearest-grid repairs. It sets:

```text
proposal_only = true
scientific_optimization_claimed = false
prices_or_quantities_changed = false
est_days_changed = false
```

Over-budget, over-deadline and malformed issues remain in `remaining_blocking_issue_codes_after_mechanical_repair`. A candidate with either constraint violation must be rejected in the authored decision. Revised-plan cost/time is independently recomputed from steps and checked against the same contract.

## 7. Candidate isolation and validation semantics

Candidates are audited in independent try/except boundaries. A scalar candidate, malformed item or unexpected candidate-local error produces an issue for that candidate while peers continue. Canonical domain/contract defects are global compile errors. Original candidate issues are not themselves hidden or automatically treated as compile failure when the author has made a compatible decision; this allows a complete revised plan to explain flawed candidates honestly.

`validation.status=pass` means structural/provenance/accounting checks passed. `result.status=complete` additionally requires all dynamic output fields and a real PNG preview. Warnings from missing matplotlib leave the result partial. Scientific/safety approval is always false.

## 8. Output field mapping and honesty

Known dynamic fields map to full plan, scientific plan, candidate audit/decisions, evidence matrix, validation, sources, uncertainty, changes, confirmations, risks, parameters, steps, controls or artifact listings. Unknown required fields remain present with `partial=true`, a reason, and required action. They force result partial.

The comparison figure shows exact recomputed cost, declared days, and counts of admitted quote/pointer/assumption entries. Counts and bar heights are not quality scores, benchmark comparisons, effect estimates or measurements. SVG/PNG titles repeat the planning-only/no-optimization boundary.

## 9. Reproducibility and limitations

JSON is emitted with sorted keys, UTF-8, two-space indentation, no NaN, and no timestamps. Algorithms and tie breaks are deterministic. The optional figure uses matplotlib Agg and removes SVG date metadata. Absolute paths in runtime source records describe the actual run, not dependencies.

The compiler does not prove scientific entailment, assay suitability, causality, laboratory safety, ethics, actual resource existence, real prices, booking, calendar feasibility, or scientific optimality. It does not perform literature review, data modeling, scheduling, procurement, or laboratory execution. Human method/resource/safety owners must resolve confirmation items before any real work.
