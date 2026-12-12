# Synthetic decision-gate example

All research objects, works, evidence locators, and resource statements are fictitious. This is an executable interface demonstration, not an official test output or measured agent comparison.

## Run

From the Skill root:

```bash
bash examples/run_example.sh
```

No installation or network access is required beyond Python 3.

## Normal model

`input/decision.json` contains two innovation claims:

- `N-METHOD` claims a method contribution, but the nearest work differs only in application context. The assessment should return `context_transfer_not_method` and `covered_or_misclassified_in_scope`.
- `N-DATA` differs from its named nearest work on data. It should return `residual_difference_in_scope`, with global priority explicitly not assessed.

One critical data-permission premise is assumed, while the critical compute premise has synthetic evidence. The decision should therefore be `conditional_go`, with permission and split-hash verification as the priority test. Unverified assumptions make the audit `partial`.

## Adversarial paths

- `decision_no_go.json` marks authorized data access as violated; the decision must be `no_go_as_designed` even though another design aspect may remain possible.
- `decision_bad.json` deliberately uses the invalid relation `unique`; the assessment must exit 1 and identify the offending dimension.

## Generated files

- `conditional/assessment.json` and `.md`: pairwise judgments, constraint table, priority test, and conditional gate.
- `no_go/assessment.json` and `.md`: violated critical gate and five-dimensional coverage.
- `invalid/assessment.json`: validation failure for the unsupported relation.
- `result.json`: synthetic partial result copied from the labeled input draft.
- `result_check.json`: successful validation of the list-form output contract and partial-result uncertainty.
- `*_run.json`: captured real command statuses.

A successful run demonstrates deterministic rule behavior only. It does not demonstrate that the fictitious proposal is scientifically valuable.
