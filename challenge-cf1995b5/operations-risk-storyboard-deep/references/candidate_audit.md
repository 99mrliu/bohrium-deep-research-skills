# Canonical candidate audit and dynamic output mapping

Bootstrap looks for `candidate_plans`, then `candidates`/`plans`, including a common nested wrapper containing exactly three candidate objects. It audits what is present and does not repair, choose, or invent candidates.

For each candidate it records source JSON pointers and pass/fail/unknown checks for:

1. **Canonical identity and finite domains:** `version` is the primary candidate ID (`plan_id`/`candidate_id`/`id` remain compatibility aliases). Canonical `type=range` checks inclusive `min/max` and exact `(value-min)/step` integer membership; canonical `type=enum` checks `values`. Legacy min/max and allowed-values aliases remain accepted. A missing candidate parameter is unknown, not a failure fabricated from another plan.
2. **Exact line arithmetic:** `unit_price * quantity` and their total are computed with exact rational arithmetic converted back to finite Decimals, without a 40-digit context rounding boundary. Every line must be an object with `unit_price`, `quantity`, and `subtotal`; missing/malformed fields are explicit failures. Candidate `total_cost` must equal the exact line sum. Display rounding never masks a discrepancy.
3. **Contract feasibility:** exact recomputed cost must be `<= resource_contract.budget_cap`; `est_days <= deadline_days` uses the candidate deadline when supplied and otherwise the canonical contract deadline (planning/top-level aliases are fallbacks). Missing values are unknown. No conversion from `est_days` to DAG minutes occurs.

A failed candidate can coexist with a complete, separately authored runbook: the audit is evidence for selection, not automatic authorization or rejection of all scheduling. Missing canonical plans make `candidate_assessment.status=partial`. Every compile recomputes this assessment from the current case and rewrites `candidate_assessment.json`; an earlier `result.json` is never reused as the audit source. Authored `selected_parameters` and matching task-level parameters undergo the same range/step/enum validation.

The deep-quality layer additionally requires a parameter decision for every selected domain value. A candidate's domain-valid value is not automatically optimal: the decision must state rationale, alternatives, tradeoff, failure mode, confirmation status and evidence links. See `quality_and_optimization.md`.

## Dynamic required fields

`result.json` always includes `case_id` and every string in `case.output_contract.required_fields` (a dict of field definitions is also accepted by taking its keys). Standard aliases map to the actual plan/runbook/schedule/booking/validation/comparison artifacts. Direct scientific fields map to the authored arrays. Provenance fields map to sources, uncertainty, change_log and confirmation_items.

An organizer-specific field with no defensible mapping becomes:

```json
{"status":"partial","value":null,"reason":"No source-grounded mapping is available ..."}
```

No placeholder score, quote, measurement or invented schema is substituted. The artifact status separately states that `complete` concerns planning/schedule artifact completeness only.
