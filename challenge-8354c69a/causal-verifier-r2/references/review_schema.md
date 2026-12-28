# `review.json` schema

`review.json` is written by the agent after reading `task.md`, `case.json`, and the
actual materials. The adjudicator validates it; it does not create observations,
candidate mechanisms, predictions, confirmations, or numeric results.

All paths are relative to `--input-dir` (normally `/input`). A locator must identify
a precise JSON pointer, sheet/cell/range, page/table/figure, code symbol, or line
range. A bare filename or a vague phrase such as "the data" is not a locator.

```json
{
  "research_goal": "Decision-relevant question, including the observed conflict.",
  "hypotheses": [
    {
      "id": "H1",
      "statement": "Mechanism-level hypothesis stated before adjudication.",
      "variables": ["manipulated_or_observed_variable", "outcome_variable"],
      "direction": "Expected direction and comparison, not merely 'different'."
    }
  ],
  "observations": [
    {
      "id": "O1",
      "observation_type": "trend",
      "statement": "What the cited material shows, without inventing values.",
      "source": {"file": "relative/path.xlsx", "locator": "Sheet1!B2:C9"},
      "value": "optional scalar copied from the source",
      "unit": "optional unit copied or explicitly interpreted",
      "quality": "Replication, calibration, missingness, and known limitations."
    }
  ],
  "candidates": [
    {
      "id": "C1",
      "statement": "A mechanism that could produce the observations.",
      "support_ids": ["O1"],
      "oppose_ids": ["O2"],
      "untested_assumptions": ["Assumption that the proposed check can test."]
    }
  ],
  "controls": [
    {
      "id": "K1",
      "kind": "confounder",
      "statement": "A shared alternative explanation or control condition.",
      "candidate_ids": ["C1", "C2"],
      "source": {"file": "relative/path.csv", "locator": "rows 2-9"}
    }
  ],
  "checks": [
    {
      "id": "Q1",
      "stage": "recheck",
      "action": "A concrete, executable recheck or experiment.",
      "target_source": {"file": "relative/path.xlsx", "locator": "Sheet1!B2:C9"},
      "observable_criterion": "A pre-declared observable that separates predictions.",
      "predictions": {
        "C1": "Distinct expected observation for C1.",
        "C2": "Distinct expected observation for C2."
      },
      "cost": 1.5,
      "time": 2,
      "risk": "low",
      "required_confirmation": false
    }
  ],
  "resources": {
    "max_cost": 5,
    "max_time": 8,
    "equipment": ["explicit equipment or fixture"],
    "constraints": ["access, safety, sample, or schedule constraint"]
  },
  "expert_confirmations": [],
  "uncertainty": ["Optional agent-authored uncertainty."],
  "limitations": ["Optional agent-authored limitation."],
  "contract_values": {
    "optional_custom_contract_field": "Value supplied only when the case contract requires it."
  }
}
```

## Required records and validation

- **research_goal**: nonempty text.
- **source integrity**: every source may include `expected_sha256` (64 hex characters)
  copied after reading the actual file. The adjudicator always records the observed
  SHA-256 and byte count. A stale or malformed expected hash prevents success.
- **hypotheses**: nonempty array; every item has a unique `id`, nonempty `variables`,
  and an explicit `direction`.
- **observations**: nonempty array; unique `id`, `statement`, `source.file`,
  `source.locator`, and `quality`. `observation_type` is exactly `trend`, `anomaly`,
  or `context`; the agent chooses it from the material and the script never guesses.
  `value` and `unit` are optional, but a unit without a value is rejected.
- **candidates**: nonempty array; unique `id`, nonempty `statement`, arrays
  `support_ids`, `oppose_ids`, and `untested_assumptions`. Every evidence id must
  refer to a validated observation.
- **controls**: array; unique `id`, supported `kind`, nonempty `statement`, and
  `candidate_ids`. `kind` is `confounder`, `negative_control`, `positive_control`,
  or `procedural_control`. A `confounder` linked to two or more candidates is
  reported as shared.
- **checks**: nonempty array; unique `id`; `stage` is `recheck` or
  `next_experiment`; nonempty `action` and `observable_criterion`; a validated
  `target_source`; and `predictions` mapping every candidate to a nonempty expected
  observation. `cost` and `time` must be explicit positive finite numbers. Zero,
  infinity, omitted values, and hidden defaults are rejected. `risk` must be
  `low`, `medium`, `high`, or `critical`; high/critical checks must set
  `required_confirmation` to `true`.
  Predictions must be observable outcomes, not bare likelihood phrases. For JSON
  sources, `/...` pointers and simple `$.path[0:4].field` selectors are resolved;
  an unresolvable selector is an error. Other formats retain the locator but are
  explicitly marked `locator_present_unverified` rather than falsely validated.
- **resources**: object. Optional `max_cost` and `max_time` are positive finite;
  `equipment` and `constraints` are string arrays when present. Omitting a limit
  means "not supplied", not "unlimited"; an absent limit is not invented.
- **expert_confirmations**: array. Each real confirmation has `check_id`, `confirmer`,
  `statement`, and a verifiable `source`. Never write one without an actual source.
  The adjudicator neither grants safety approval nor converts a planned check into
  completed work.
- **contract_values**: optional map for nonstandard fields demanded by
  `output_contract`. It must not be used to override the five evidence sections;
  those are projected directly from observations and checks.

## Evidence rules

1. `support_ids` and `oppose_ids` are claims about relevance, not proof. Use
   `oppose_ids` for observations whose expected pattern conflicts with the
   candidate, not merely for "not yet tested".
2. Do not use the same observation as both support and opposition without an
   explicit explanation in `quality` or the candidate statement.
3. A candidate may legitimately have no support or no counterevidence; the
   adjudicator reports that state. Do not fill arrays to make the review look
   complete.
4. Every `target_source` must be inspectable before the check is run. A proposed
   new measurement can target the protocol or data schema that defines what will
   be observed, but it cannot cite a nonexistent future log as if it already
   existed.
5. Predictions must be observation-level statements. "C1 is more likely" is not a
   prediction. "C1 predicts the reference delta exceeds the stated repeatability
   band while batch is fixed" is testable.
6. Keep paper claims and workbook calculations distinct. Cite each to its own
   source and locator.

## Minimality

Use the smallest review that represents the real decision: usually 2-4 candidates,
the observations that discriminate among them, one shared-confounder control when
present, and checks spanning at least one high-discrimination and one lower-cost
follow-up. More fields do not improve validity.
