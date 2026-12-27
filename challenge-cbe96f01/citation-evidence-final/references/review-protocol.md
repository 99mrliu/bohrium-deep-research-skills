# Agent review protocol

## A. Read before judging

1. Read `task.md` and identify the requested claims, citation set, time frame, and permitted materials.
2. Read the manuscript extraction and split the smallest meaningful claims. Preserve the exact wording and modality.
3. For each citation, open the actual source extraction. Read surrounding methods, results, limitations, and version notices rather than selecting a convenient sentence.
4. Record missing or inaccessible sources immediately. Do not fill gaps from memory or from a title.
5. If external source retrieval is permitted, save the actual artifact, URL, retrieval date, and version/retraction check. If it is not permitted, use only supplied snapshots, record a stable `local_identifier` and actual acquisition context, and state that limitation. Abstract-only evidence must remain explicitly bounded; titles and search snippets are insufficient for substantive support.

## B. Build the claim–citation–source–evidence chain

For every citation assessment, be able to answer:

- What exactly does the manuscript assert?
- Which local citation marker is attached to that assertion?
- Which concrete source snapshot does that marker denote?
- Does that exact local marker occur in the located manuscript line, and does its explicit label mapping resolve to the assessed source?
- Is that snapshot the cited identity and version?
- Which observed and expected identifiers were matched, and is the snapshot bound to the material declared for this source?
- Which exact passage is being used as evidence?
- Does that passage establish this proposition, only part of it, contradict it, or leave it unresolved?

Multiple citations are independent assessments unless the manuscript explicitly makes them jointly necessary. If evidence only works jointly, say so in each rationale and add an argument link rather than hiding the dependency.

## C. Six-dimensional comparison guide

### Population

Check species, age, health status, recruitment, sample size, and exclusions. Animal anxiety-like behavior is not the same population or outcome as adult human anxiety. A result in a selected trial population may not support an unrestricted clinical recommendation.

### Intervention or exposure

Check the actual manipulation or exposure, intensity, duration, delivery, adherence, and operational definition. Similar labels do not establish equivalent interventions.

### Comparator

Check waitlist, usual care, placebo, no handling, baseline, and active comparator separately. A change from baseline is not automatically a between-group effect. If no comparator is part of the claim, use `not_applicable` and explain why.

### Outcome

Check construct, instrument, unit, direction, and whether the outcome is direct, surrogate, or proxy. Statistical significance is not itself the claimed clinical outcome.

### Time or condition

Check follow-up and measurement windows, setting, co-interventions, software/protocol version, and conditions needed for the claim. Short-term evidence does not automatically support long-term benefit.

### Modality and certainty

Distinguish association, prediction, randomized causal effect within a studied population, extrapolated human causality, hypothesis, and recommendation. Preserve hedges such as “may” and “associated with.” A significant association does not justify “causes”; an animal causal effect does not by itself justify a human causal claim.

## D. Source reliability and version checks

- Match title plus other identifying information and the content itself; a matching title alone is insufficient. Compare like identifiers (DOI to DOI, PMID to PMID) and preserve conflicts rather than declaring a match.
- Record a concrete version/date and whether corrections or retractions were checked. State the method and its limits in `retraction_check`.
- Keep `pending_review` or `unknown` when a version/retraction source cannot be checked. This makes dependent substantive support verdicts `indeterminate`.
- A snapshot proves what bytes were reviewed, not that a website is authoritative or that a source is current.
- Retrieval date is when the source was obtained. Snapshot ingestion time is separate and must not be relabelled as retrieval date.

## E. Fact, methods, statistics, argument, and integrity

Use the citation graph as the center and add facet findings where they affect interpretation:

- **Fact checking:** recompute simple reported arithmetic when possible; compare numbers and directions to source text.
- Record numeric checks with explicit units and comparison rules; preserve percent-versus-fraction conventions and tolerance bases. Check the same quantity across abstract, body, tables, and figures, including denominators, absolute versus relative values, units, time windows, and direction. Add an optional `evidence_id` when a numeric check is tied to one exact passage. Every conflict must remain linked to a finding or open uncertainty, and agreement alone never establishes citation support.
- **Methods:** identify design and causal-identification limits, measurement validity, attrition, confounding, and selective reporting.
- **Statistics:** distinguish absolute from relative change, report denominators and uncertainty, and check that p-values or confidence intervals are not converted into proof of clinical importance.
- **Argument chain:** mark missing premises, generalization steps, alternative explanations, and recommendations that exceed evidence.
- **Academic integrity:** verify attribution, disclose synthetic examples, avoid invented source metadata, and record correction/retraction uncertainty.

These checks do not require duplicating a page/paragraph audit. Link each issue back to atomic claims, sources, evidence, or argument links.

## F. Honest completion

`completed` means the requested review workflow was performed and all required output fields are present. It can legitimately include indeterminate assessments and open uncertainties. `partial` means some requested work could not be completed or validation still has errors. `blocked` means the core review could not proceed. Never erase an uncertainty merely to make the run look complete.

Before finishing, inspect `report.md`: every finding should show its judgment, severity, recommendation, manuscript location, exact source evidence, and source snapshot; the six facets and claim/evidence indexes should be present. This is a human review step, not a new machine gate.
