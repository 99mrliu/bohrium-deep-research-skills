# Evidence ledger schema

`evidence.json` is one UTF-8 JSON object with `case_id`, `question`, `search`, `sources`, `passages`, and `claims`. Pass `--case /input/case.json` to require exact case identity matching. Add `example_kind: "synthetic"` only for synthetic examples. Unknown optional values should be `null`, not invented.

## `question` and `search`

`question` requires the strings `object`, `variables`, `comparator`, `outcome`, and `falsification_condition`. Missing fields are coverage warnings because an evidence graph cannot compensate for an untestable question.

`search.mode` is `material_inventory`, `executed`, `prospective`, or `mixed`. `search.entries[]` records `channel`, `status` (`planned` or `executed`), literal `query`, `hits_observed`, and optional `date_executed`. Planned entries must have null hit counts and no execution date, retrieved titles, result summaries, screening outcomes, or zero-result claims; executed entries may report an observed nonnegative integer or null when the interface does not expose a count. `prospective` accepts only planned entries, `executed` and `material_inventory` accept only executed entries, and `mixed` requires both statuses. `search.limits` and `unsearched_sources` delimit the conclusion. Detailed rules are in `protocol-and-assembly.md`.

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
- `locator`: page, section, table/figure, or line identifier. Use an object or nonempty string.
- `note`: optional explanation of tables, OCR, or extraction limitations.

Do not place paraphrases in `quote`. For PDF evidence, retain page boundaries in the extraction so that the manually recorded page locator can be checked. The script hashes the original artifact and extracted text separately; identical hashes do not establish publication authenticity.

## `claims[]`: scientific statements

Each claim has `claim_id`, `text`, `kind`, `decision_area`, and `evidence`. `decision_area` is a nonempty array drawn from `prior_work`, `novelty`, `feasibility`, `conflict`, `research_gap`, and `background`; at least the three core areas prior work, novelty, and feasibility must be covered across the ledger.

- `fact`: directly reported observation, method, result, or constraint. At least one `supports` link is required.
- `inference`: Agent synthesis from evidence. At least one `supports` link and a nonempty `reasoning` field are required. Reasoning must name the step not explicitly stated by the source.
- `unknown`: unresolved statement. A nonempty `reason` is required; absence of supporting evidence is acceptable only for this kind.
- `adjudication`: required when the same claim has both supporting and contradicting passages. If no justified resolution exists, keep the conflict unresolved and put it in `uncertainty`.

Each evidence link is `{ "passage_id": "P01", "role": "supports" }`. Roles are `supports`, `contradicts`, or `context`. Context explains background but does not satisfy support coverage.

A claim whose areas include `novelty` must also name `nearest_work` with a registered `source_id`, `shared`, `residual`, and `status` (`covered_in_scope`, `residual_difference_in_scope`, or `unresolved`). If no close work was found, provide `no_nearest_work_reason` summarizing the actual or proposed coverage instead; this does not establish global novelty.

## Exit and status semantics

`audit` writes both `audit.json` and `audit.md` even on failure. It exits 1 for invalid structure, missing files, quote mismatch, broken links, or unsupported factual/inferential claims. Duplicate identities, unadjudicated conflicts, missing locators, and unused evidence produce warnings and a `partial` audit status. These warnings must be resolved or carried into the final uncertainty section rather than silently discarded.
