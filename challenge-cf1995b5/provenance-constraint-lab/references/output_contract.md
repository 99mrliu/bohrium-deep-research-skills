# Runtime artifacts and review checklist

## Work artifacts

- `source_catalog.json`: real discovered files, stable IDs, original/extracted hashes and extraction limitations.
- `material_text/SOURCE_ID.txt`: text actually used for quote matching.
- `plan_spec.template.json`: complete editing skeleton; placeholders intentionally fail compile.
- `bootstrap_audit.json`: early warnings/errors and next action.
- `plan_spec.json`: the only agent-authored input to compile.

## Final artifacts

| File | Review question |
|---|---|
| `result.json` | Are `case_id` and every dynamic required field present? Is status honestly complete/partial/blocked? |
| `plan.json` / `plan.md` | Are hypotheses falsifiable, variables operational, controls matched, steps resourced, and acceptance/risks actionable? |
| `evidence_matrix.json` / `.md` | Does every claim node bind admitted evidence? Are actual offsets/locators present? Are assumptions visibly unconfirmed? |
| `candidate_audit.json` | Are original declarations, exact recomputation, units, case pointers and all blocking violations retained? |
| `validation.json` | Are errors empty? Are warnings understood? Does pass get interpreted only as planning validation? |
| `candidate_evidence_comparison.svg` | Does the text/vector figure agree with candidate audit and evidence counts? |
| `candidate_evidence_comparison.png` | Is it a real rendered preview, not a placeholder? If missing, is result partial with warning? |

## Dynamic result mappings

Known required fields include:

- `revised_plan`, `plan`, `experimental_plan`, `scientific_plan`;
- `candidate_assessment`, `candidate_audit`, `candidate_revisions`;
- `validation`, `status`, `sources`, `uncertainty`, `change_log`, `confirmation_items`;
- `assumptions`, `evidence`, `evidence_matrix`, `risks`, `resource_contract`;
- `parameters`, `steps`, `controls`, `artifacts`, `limitations`.

`case_id` is always present. Any other organizer-required name is included as an explicit partial object and prevents `complete`; the compiler does not guess its semantics.

## Exit/status matrix

| Condition | Process | `result.status` |
|---|---:|---|
| Bootstrap succeeded, spec not authored | 0 | partial |
| Bootstrap case/task failure | nonzero | blocked |
| Compile malformed/unreadable core input | nonzero | blocked |
| Bad quote/pointer, missing plan section, invalid decision, revised-plan violation | nonzero | partial |
| Validation passes but unknown dynamic field or PNG unavailable | 0 | partial |
| Validation passes, all fields mapped, SVG+PNG exist | 0 | complete |

A candidate’s original arithmetic/domain errors can coexist with complete **revised planning artifacts** only when its authored decision is compatible and all violations remain visible. This is not scientific acceptance of that candidate.
