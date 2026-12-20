# Evidence ledger schema

`evidence.json` is one UTF-8 JSON object with `case_id`, `question`, `search`, `sources`, `passages`, `comparisons`, and `claims`. Pass `--case /input/case.json` to require exact case identity matching. Add `example_kind: "synthetic"` only for synthetic examples. Unknown optional values should be `null`, not invented.

## `question`: testable problem

Required fields are `object`, `variables`, `comparator`, `outcome`, and `falsification_condition`. Variables may be a list; the other fields are normally concise strings. A missing comparator or outcome is an explicit limitation, not a reason to invent one.

## `search`: executed work versus prospective protocol

- `protocol_id`: stable identifier copied into the official result's `search_coverage`.
- `mode`: `material_inventory`, `executed`, `prospective`, or `mixed`.
- `entries[]`: each item has `source`, literal `query` (or inventory rule), and `status: planned|executed`.
- Only an `executed` entry has an integer `hits_observed >= 0`. For a `planned` entry, `hits_observed` is null; execution dates, result summaries, records, and screening outcomes are forbidden.
- `time_window`, `languages`, `inclusion`, `exclusion`, `deduplication`, `stopping_rule`, and `unsearched_sources` are required and may state a deliberate unrestricted scope or limitation. `mixed` requires both planned and executed entries.

A material inventory describes only supplied files. A prospective protocol is not evidence that a query ran or that no prior work exists. In `prospective` mode, result-like fields are forbidden both in entries and at the top level; `screening_results`, execution dates, total hits, and equivalent aliases are invalid even when empty or zero.

## `sources[]`: one input record

| Field | Required | Meaning |
|---|---|---|
| `source_id` | yes | Stable local identifier such as `S01`; never reuse for a different work |
| `title` | yes | Title as read from the material |
| `year` | no | Reported publication year or `null` |
| `doi` | no | DOI if actually present; URL and `doi:` forms are normalized |
| `text_file` | yes | UTF-8 extraction, relative to `--material-root` or absolute |
| `artifact_file` | no | Original PDF or other source artifact, resolved in the same way |

Multiple records with the same normalized DOI, or with the same normalized title and year, form a duplicate-identity group. This is a review signal, not automatic proof that two distinct versions must be merged. Inspect version and record provenance before merging. If there is no DOI, title/year identity is a heuristic.

## `passages[]`: exact evidence spans

- `passage_id`: unique identifier.
- `source_id`: existing source.
- `quote`: verbatim shortest sufficient passage. The audit trims leading/trailing whitespace and collapses internal whitespace before substring matching; all other characters must match.
- `locator`: a nonempty string or an object containing a substantive page, section, table/figure, or line value. Empty strings, null-only objects, and empty objects are invalid.
- `note`: optional explanation of tables, OCR, or extraction limitations.

Do not place paraphrases in `quote`. For PDF evidence, retain page boundaries in the extraction so that the manually recorded page locator can be checked. The script hashes the original artifact and extracted text separately; identical hashes do not establish publication authenticity.

## `comparisons[]`: nearest-work comparison cards

Each comparison has a unique `comparison_id`, a `proposal`, and exact links `nearest_source_id` plus `nearest_passage_id`. The passage must belong to that source and pass exact-quote validation.

Required substantive fields are `task`, `method`, `data`, `baseline`, `outcome_definition`, `units`, `nearest_result`, `limitations`, `comparability_reason`, `shared_component`, and `residual_difference`. Use `unreported` for an unreported result rather than inventing zero or inferiority. `comparability_status` is `comparable`, `partially_comparable`, `not_comparable`, or `unresolved`; unresolved comparability makes the audit partial. The comparison must be linked by at least one claim.

## `claims[]`: scientific statements and decision roles

Each claim has `claim_id`, `text`, `kind`, `decision_areas`, and `evidence`.

- `fact`: directly reported observation, method, result, or constraint. At least one `supports` link is required.
- `inference`: Agent synthesis from evidence. At least one `supports` link and a nonempty `reasoning` field are required. Reasoning must name the step not explicitly stated by the source.
- `unknown`: unresolved statement. A nonempty `reason` is required; absence of supporting evidence is acceptable only for this kind.
- `decision_areas`: nonempty array drawn from `prior_work`, `novelty`, `feasibility`, `conflict`, `research_gap`, and `background`. The graph must cover prior work, novelty, feasibility, and a bounded candidate research gap.
- `adjudication`: required when the same claim has both supporting and contradicting passages. If no justified resolution exists, keep the conflict unresolved and put it in `uncertainty`.

A non-unknown novelty claim also has `comparison_id`, `nearest_source_id`, `shared_with_nearest`, `residual_difference`, and `novelty_status`. The nearest source and shared/residual text must exactly match the linked comparison card. At least one exact supporting passage must come from the nearest source. Status is `covered_in_scope`, `residual_difference_in_scope`, or `unresolved`. An unknown novelty claim uses `unresolved`, may leave an unavailable nearest source and comparison null, and explains why.

A feasibility premise may use `premise_status: observed|assumed|unknown`. An assumed premise requires `minimal_test`, `failure_effect`, and `stop_condition`.

Each evidence link is `{ "passage_id": "P01", "role": "supports" }`. Roles are `supports`, `contradicts`, or `context`. Context explains background but does not satisfy support coverage.

## Exit and status semantics

`audit` writes both `audit.json` and `audit.md` even on validation failure. It exits 1 for invalid structure or field types, empty graph arrays, missing question/protocol/comparisons/core decisions, comparison dimension or passage errors, missing files, quote mismatch, empty locators, broken links, or unsupported factual/inferential claims. Duplicate identities, unresolved novelty/comparability, unadjudicated conflicts, and unused evidence produce warnings and a `partial` audit status. These warnings must be resolved or carried into the final uncertainty section rather than silently discarded.

`audit.json` contains `ledger_sha256`, computed over compact UTF-8 JSON with sorted keys. This canonical hash is independent of JSON indentation and key order but changes with any substantive value. The final result stores the same value as `evidence_sha256`; `check-result --ledger` recomputes it from the delivered ledger and rejects stale or mismatched artifacts.
