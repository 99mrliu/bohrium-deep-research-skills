# Synthetic minimal example

All titles, DOIs, studies, values, and conclusions in this directory are synthetic. They are not platform cases, real references, or benchmark results.

## Input

- `input/materials/`: two short UTF-8 source texts containing contrasting outcomes under different synthetic data splits.
- `input/evidence.json`: two source identities, three exact passages, two inference claims, and one unknown claim; one split-independent inference is contradicted and then bounded by retaining the split distinction.
- `input/evidence_bad.json`: deliberately contains a quote absent from the source and an unsupported factual claim.
- `input/case.json`: a synthetic dynamic output contract.
- `input/result_draft.json`: a complete synthetic result for contract validation.

## Execute

From the Skill root:

```bash
bash examples/run_example.sh
```

The runner uses Python 3's standard library and no network access. It initializes a result skeleton, audits the valid ledger, checks a complete result, and requires the invalid ledger to exit 1. A zero runner exit therefore means both the accepted and rejected paths behaved as specified.

## Generated outputs

- `output/good_audit/audit.json` and `.md`: material hashes, exact quote matches, claim coverage, and the adjudicated conflict.
- `output/bad_audit/audit.json`: exact-quote and support errors; `output/bad_run.json` records failure status.
- `output/result_skeleton.json`: all synthetic contract fields plus required runtime metadata.
- `output/result.json`: copied synthetic draft, explicitly not an official answer.
- `output/result_validation.json`: field and status validation.

The good audit's `success` status means structural and exact-text checks passed. It is not a machine finding that the synthetic claims are semantically correct or globally novel.
