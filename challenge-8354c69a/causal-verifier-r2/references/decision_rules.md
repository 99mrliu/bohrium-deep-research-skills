# Deterministic adjudication rules

The adjudicator is an evidence and design auditor. It does not estimate a causal
effect, fit a statistical model, or assign a probability to a mechanism.

## 1. Citation integrity

For every `source` and `target_source`:

1. `file` must be a nonempty relative path, resolve beneath `--input-dir`, contain no
   `..`, and name an existing regular file.
2. `locator` must be nonempty. The script cannot semantically verify a locator, so a
   human or agent must still inspect the cited cell, page, curve segment, code
   symbol, or line range.
   For JSON files the script additionally resolves RFC-6901-style pointers and
   simple `$.path[index]` / `$.path[start:stop].field` selectors. A selector that
   cannot be resolved is an error. Non-JSON locators are reported as present but
   unverified; they are never claimed as semantically checked.
3. Every cited file is fingerprinted with SHA-256 and byte count. If the review
   supplies `expected_sha256`, it must match the current file. This detects reading
   one version and adjudicating another; it does not prove the file is authentic.
4. Every candidate evidence id must exist in `observations`. An unknown id or an
   observation with an invalid source is an error.
5. A citation failure prevents `success`; the output remains `partial` and names the
   failing path.

No source content is interpreted by the script. In particular, it does not read a
curve, workbook formula, paper paragraph, or log to infer a cause.

## 2. Candidate coverage

For each candidate:

- `support_ids` and `oppose_ids` are deduplicated and restricted to validated
  observations.
- `has_discriminating_test` is true only when the candidate appears in a valid
  check whose predictions differ from at least one other candidate's prediction.
- `shared_confounder_control_ids` lists `confounder` controls that include the
  candidate and at least one other candidate.
- `candidates_without_support` = no validated support ids.
- `candidates_without_opposition_evidence` = no validated oppose ids.
- `candidates_without_falsification_test` = no eligible discriminating check.

These are flags, not automatic rejection. A candidate with no support is retained
as an explicit weak alternative; it is not silently deleted.

## 3. Check discrimination

For each check, reject bare likelihood wording such as "more likely" and normalize
each expected observation by trimming and collapsing whitespace. For every
unordered candidate pair that has predictions:

- the pair is **distinguished** when the two normalized prediction strings differ;
- `distinct_candidate_count` counts candidates that differ from at least one other
  candidate;
- `distinguished_pair_count` counts unordered distinguished pairs.

For `n` predicted candidates, the maximum pair count is `n * (n - 1) / 2`. Missing
predictions, unknown candidate ids, and empty predictions are validation errors.
There is no pseudo-probability, likelihood ratio, or "confidence score". A count of
one means the check separates one pair; it does not mean the check is 100% reliable.

Checks with validation errors are excluded from `valid_check_ids` and from the
eligible discriminating set. `success` requires at least one eligible check with a
positive distinguished-pair count. If all checks predict the same observation for
every candidate, the result is `partial` with `no_discriminating_action`.

## 4. Ranking

Valid checks are sorted by this tuple:

1. distinguished pair count, descending;
2. distinct candidate count, descending;
3. `cost`, ascending;
4. `time`, ascending;
5. risk order (`low` < `medium` < `high` < `critical`), ascending;
6. check id, ascending.

The order is a reproducible design priority under stated constraints. It is **not**
a causal probability, expected information gain, or claim that the first check will
succeed. Cost and time units must be declared consistently by the agent; the script
compares numbers but cannot infer currency, hours, or machine time.

## 5. Resource and risk constraints

- Every check must state positive finite `cost` and `time`. Zero cost, zero time,
  missing values, `Infinity`, `NaN`, and defaults are errors.
- Every check must state a risk category. High and critical risk require
  `required_confirmation: true`.
- If `resources.max_cost` exists, each check cost and the sum of all valid check
  costs are compared with it. The same applies to `max_time`.
- If a required confirmation is absent, the check is reported as missing
  confirmation and cannot support `success`.
- The script never fabricates an approval, a completed measurement, a wet-lab
  result, a device log, or a safety permit. A planned check remains a proposal.

## 6. Status and exit codes

- `success` / exit `0`: review schema and citations validate; the contract parses;
  all required contract fields are nonempty; at least one valid discriminating check
  exists; resource and confirmation checks pass.
- `partial` / exit `2`: useful adjudication exists but one or more validation,
  citation, contract, resource, confirmation, or discrimination requirements fail.
  `limitations` names each failure.
- `unable_to_determine` / exit `3`: the review file is missing, unreadable, or not a
  JSON object, so no causal adjudication is possible.
- usage error / exit `4`: the case file is unreadable or lacks `case_id`.

`init` always writes a `partial` result with empty five sections and exits `0`.
`adjudicate` writes `work/adjudication.json`, `output/result.json`, and
`output/review.md` even when validation fails.

## 7. Output contract handling

The original `output_contract` object is copied unchanged into `result.json`.
Common encodings are parsed for required field names:

- a list of field names;
- `required_fields`, `required_output_fields`, or `required_sections`;
- `fields` as a list or object;
- JSON-Schema-like `properties` plus `required`;
- nested `schema`, `json_schema`, `result`, or `result_json`;
- a direct map containing standard output keys.

A required field is filled by computed output when its name is standard. Otherwise
the agent may supply it in `contract_values`. If the contract shape cannot be parsed,
the status is `partial`; if a required field is absent or empty, status is `partial`.
The adjudicator never invents a missing contract value.

## 8. Five-section projection

- `trends`: only observations with `observation_type: "trend"`, copied with their
  exact id, statement, source, quality, and optional value/unit.
- `anomalies`: only observations with `observation_type: "anomaly"`, copied the same
  way.
- `cause_candidates`: candidates plus computed coverage flags.
- `recheck_steps`: valid, ranked checks with `stage: "recheck"`.
- `next_experiments`: valid, ranked checks with `stage: "next_experiment"`.

The script does not generate numerical trends, anomaly magnitudes, or causes from
free text. If the agent did not cite an observation, it does not appear in these
sections.
