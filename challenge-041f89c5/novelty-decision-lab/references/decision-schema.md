# Decision model schema

The top-level object contains `case_id`, `question`, `search_scope`, `novelty_claims`, `constraints`, and optional `conflicts`. Synthetic demonstrations must also set `example_kind` to a clear synthetic label.

## Question

Required string fields are `object`, `intervention`, `comparator`, `outcome`, and `falsification_test`. The falsification test should state a measurable observation that rejects the expected conclusion, not merely a plan to “evaluate” it.

## Search scope

- `sources_searched`: actual sources used, not sources merely recommended.
- `queries`: literal executed queries, with source-specific filters where relevant.
- `limits`: date, language, access, screening, and stopping limits.

Missing coverage fields produce cautions. The Agent should also report the search ledger in the final research product.

## Novelty claims

Each entry requires:

- `claim_id`, `text`, and `claimed_type` (`method`, `data`, `context`, `evaluation`, `conclusion`, or `combination`);
- `discriminating_test` and `falsification_condition`;
- `nearest_works`: an array of named nearest works. If a documented search finds none, use an empty array; the result remains unresolved/partial and the gate is `novelty_unresolved`, not a global-novelty proof.

Each nearest work requires `work_id`, nonempty `evidence_refs`, and a `dimensions` object with all five relations. Source locators should identify the actual file and page/section/table. Relations are `same`, `different`, or `unknown`; unknown is not equivalent to different.

## Constraints

Each entry uses:

- `constraint_id`, `category`, and `requirement`;
- `critical`: Boolean, whether failure invalidates the current design;
- `availability`: `supported`, `assumed`, `unknown`, or `violated`;
- `evidence_refs`: mandatory for supported availability;
- `validation_test` and `stop_condition`: mandatory for assumed/unknown constraints;
- `fallback`: recommended when a constraint may fail.

Use concrete quantities when actually reported (memory, sample size, deadline, personnel time); never invent a numeric threshold. `assumed` is an explicit working premise, not a negative finding.

## Conflicts

Each conflict has `conflict_id`, at least two substantive `evidence_refs` identifying the competing evidence, and `resolution`. If resolution is empty, retain the conflict as unresolved and include it in final uncertainty. A resolution should explain population, method, outcome, or quality differences rather than simply choosing the preferred result.

## Result verification

`verify-result` checks that all fields in the current case's direct, list, `fields`, `properties`, or `required` output contract remain present, in addition to the required runtime metadata. It does not test whether scientific reasoning is right; that requires the decision audit and source reading.
