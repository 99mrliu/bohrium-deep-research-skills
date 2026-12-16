# Protocol and final assembly

This guide prevents an evidence ledger from becoming a substitute for the requested assessment. The official `output_contract` always controls field names; the following content must be represented inside those fields rather than deferred to an attachment.

## Executed, prospective, and inventory protocols

Use `search.mode` as follows:

| Mode | Appropriate use |
|---|---|
| `material_inventory` | All supplied files are inventoried, with no external database search |
| `executed` | At least one actual query was run and its literal form is recorded |
| `prospective` | The task asks for a future search/screening protocol; no query has been run |
| `mixed` | Supplied materials or some databases were searched, while additional searches are proposed |

Every `search.entries[]` item contains `channel`, `status`, `query`, `hits_observed`, and optional `date_executed`. A `planned` entry must use `hits_observed: null`; counts, retrieved titles, execution dates, and “no results” are forbidden for planned searches. An `executed` entry records what actually happened, including zero hits or unavailable counts. Do not relabel a proposed query as executed merely because its syntax is plausible.

Record language, date window, inclusion/exclusion criteria, deduplication rule, stopping rule, inaccessible sources, and unsearched sources in `limits` and `unsearched_sources`. The conclusion must match this scope: a prospective protocol cannot establish that prior work is absent.

## Minimum scientific content

### Question definition

Populate all `question` fields: `object`, `variables`, `comparator`, `outcome`, and `falsification_condition`. The falsifier must be an observation that would reject the expected answer. A goal such as “improve performance” is incomplete until the comparator and outcome are explicit.

### Prior-work comparison

For each genuinely close work, report task, mechanism/method, data or experimental system, baseline, metric definition, unit, main result, and limitation. Cite the supporting `claim_id` and exact `passage_id`. If numerical comparison is invalid, name the blocking difference instead of ranking numbers. Record aliases and duplicate identities so that record count is not presented as unique-work count.

### Novelty assessment

Evaluate each proposal claim against a named nearest work. State:

1. the shared component;
2. the residual difference and its type: method, data, context transfer, evaluation, or conclusion correction;
3. `covered_in_scope`, `residual_difference_in_scope`, or `unresolved`;
4. the evidence span and comparability limit;
5. a discriminating test or falsification condition where relevant.

A residual difference within supplied materials is not global priority. Changing only application context should not be described as a new mechanism.

### Feasibility assessment

For data, compute, equipment, time window, and personnel capability, state the concrete requirement, current availability, source or explicit assumption, smallest validation, failure effect, and fallback. Given constraints in `case.json` are evidence about the scenario, not completed experiments. Critical unknowns need a stop condition. Feasibility is conditional and does not imply experimental success.

### Conflicts, gaps, and uncertainty

Register supporting and contradicting spans for consequential disagreements. Adjudicate by population, mechanism, split, metric, or design quality where the material permits; otherwise retain the conflict unresolved. Separate genuine candidate gaps from meaningless combinations and inadequate search coverage.

## Assembly under time pressure

Prioritize decision-relevant claims rather than exhaustively linking every background sentence. A complete minimum graph contains the question, the closest-work comparisons, each proposed novelty claim, every critical feasibility premise, and all outcome-changing conflicts. Peripheral descriptive claims may remain outside the graph only if they are omitted from the final conclusion as well.

Before finalizing:

1. Every original contract field contains substantive content, not merely a filename or pointer to another artifact.
2. `case_id`, source locators, uncertainty, and change records are populated; status reflects remaining limits.
3. The main text distinguishes source facts, Agent inferences, assumptions, and unknowns.
4. Prospective searches have no fabricated results; executed searches have traceable query records.
5. Unique-work counts are distinct from input-record counts.
6. Every key conclusion follows its `claim_id` to an exact passage, and every critical assumption has a validation and stop condition.
7. The narrative presents contrary evidence where it changes the decision.
8. `check-result` passes after the evidence audit; neither check replaces semantic reading.

Save a bounded partial result early, then improve it. A smaller complete graph with all four judgments is more useful than a long background review without novelty or feasibility conclusions.
