# Evidence ledger schema

`evidence.json` is one UTF-8 JSON object with `case_id`, `sources`, `passages`, and `claims`. Pass `--case /input/case.json` to require exact case identity matching. Add `example_kind: "synthetic"` only for synthetic examples. Unknown optional values should be `null`, not invented.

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

Each claim has `claim_id`, `text`, `kind`, and `evidence`.

- `fact`: directly reported observation, method, result, or constraint. At least one `supports` link is required.
- `inference`: Agent synthesis from evidence. At least one `supports` link and a nonempty `reasoning` field are required. Reasoning must name the step not explicitly stated by the source.
- `unknown`: unresolved statement. A nonempty `reason` is required; absence of supporting evidence is acceptable only for this kind.
- `adjudication`: required when the same claim has both supporting and contradicting passages. If no justified resolution exists, keep the conflict unresolved and put it in `uncertainty`.

Each evidence link is `{ "passage_id": "P01", "role": "supports" }`. Roles are `supports`, `contradicts`, or `context`. Context explains background but does not satisfy support coverage.

## Exit and status semantics

`audit` writes both `audit.json` and `audit.md` even on failure. It exits 1 for invalid structure, missing files, quote mismatch, broken links, or unsupported factual/inferential claims. Duplicate identities, unadjudicated conflicts, missing locators, and unused evidence produce warnings and a `partial` audit status. These warnings must be resolved or carried into the final uncertainty section rather than silently discarded.
