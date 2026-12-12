# Judgment and writing rules

## Search and screening ledger

For every search source, record the literal query, filters, execution date, number observed, and reason for stopping. For every candidate record, record included/excluded and a criterion-based reason. Do not convert database-specific syntax into a fictitious unified query. Report inaccessible full texts separately from papers excluded on scientific grounds.

## Comparability before synthesis

Compare numerical outcomes only when the research object, task, baseline, dataset or experimental system, outcome definition, and units are sufficiently aligned. Otherwise retain separate statements and state the exact blocking difference. Absence of a reported metric is `unreported`, not zero or inferior performance.

## Novelty is relational

For each proposed contribution, name the nearest work and the shared component. Classify the residual difference as method, data, application-context transfer, evaluation design, or conclusion correction. A new combination can be valuable without being a new method. A claim is covered only by an actual prior-work passage; a failed query is merely a coverage limitation. Use one of:

- `covered_in_scope`: the named passage contains the claimed contribution;
- `residual_difference_in_scope`: a specific difference remains relative to the named nearest work;
- `unresolved`: evidence or comparability is insufficient.

None of these labels alone establishes global priority. Do not cite a source for a claim it does not address merely to increase citation density.

## Feasibility is conditional

Separate observed availability from assumed availability. For data, compute, equipment, time, and expertise, record the exact requirement, source or assumption, smallest discriminating test, failure effect, and fallback. A feasible route means that known necessary conditions are satisfied within the stated scope, not that the experiment will succeed. Contradictory evidence may change the decision and must not be relegated to an appendix.

## Final cross-check

1. Every problem variable has a definition, comparator, outcome, and falsifier.
2. Every key comparison and innovation statement resolves to at least one exact passage.
3. Every critical feasibility premise is either sourced or explicitly an assumption with a test.
4. Contrary passages and screening limitations appear in the main conclusion where they change that conclusion.
5. The final status reflects incomplete material and tool failures; missing fields remain present.
