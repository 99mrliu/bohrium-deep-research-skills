# Judgment and writing rules

## Search and screening ledger

Fix the question, scope, inclusion/exclusion criteria, deduplication, and stopping rule before claiming screening results. For every executed search source, record the literal query, filters, execution date or supplied-material inventory rule, number observed, and reason for stopping. For every candidate record, record included/excluded and a criterion-based reason. Do not convert database-specific syntax into a fictitious unified query. Report inaccessible full texts separately from papers excluded on scientific grounds.

For a prospective protocol, write only the sources, literal queries to be run, screening rules, and planned amendments. `hits_observed` stays null; do not supply execution dates, found records, screening counts, or a “no prior work” conclusion. If the task mixes executed and planned work, use `mixed` and keep their entries separate. Record any later protocol amendment in `change_records` with its reason and affected scope.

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

## Final assembly and cross-check

1. Every problem variable has a definition, comparator, outcome, and falsifier.
2. Every key comparison and innovation statement resolves to at least one exact passage.
3. Every critical feasibility premise is either sourced or explicitly an assumption with a test, failure effect, and stop condition.
4. Contrary passages and screening limitations appear in the main conclusion where they change that conclusion.
5. The official `output_contract` fields—not only an attachment or an extra index—contain all audited prior-work, novelty, feasibility, and research-gap claim identifiers.
6. `check-result --audit` rejects a success status paired with a failed/partial audit, a case mismatch, unknown graph references, or decision claims absent from the official fields.
7. The final status reflects incomplete material and tool failures; missing fields remain present.

For readability, keep the main result decision-first: question and scope, nearest-work comparison, novelty boundary, conditional feasibility, conflicts and candidate gap. Put the full ledger and machine logs in their named artifacts rather than repeating them in every official field.
