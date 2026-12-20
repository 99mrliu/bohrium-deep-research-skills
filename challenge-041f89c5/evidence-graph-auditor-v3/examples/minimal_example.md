# Synthetic minimal example

All titles, DOIs, studies, values, and conclusions in this directory are synthetic. They are not platform cases, real references, or benchmark results.

## Input

- `input/materials/`: two short UTF-8 source texts containing contrasting outcomes under different synthetic data splits.
- `input/evidence.json`: a testable question, an identified supplied-material protocol, two source identities, three exact passages, one full nearest-work comparison card, three inference claims, and one unknown claim. The claims cover prior work, novelty, feasibility, conflict, and a bounded candidate research gap; the comparison links Study B and its exact passage.
- `input/evidence_bad.json`: deliberately contains a quote absent from the source and an unsupported factual claim; under the extended schema it also lacks the required question and protocol.
- `input/case.json`: a synthetic dynamic output contract.
- `input/result_draft.json`: a complete synthetic result whose official fields carry exact question/protocol copies, the full nearest-work card, all core decision links, the audited novelty status, and the canonical evidence hash.
- `regression_tests.py`: creates additional synthetic mutations under `output/regression/`; it does not access official cases or external services.

## Execute

From the Skill root:

```bash
bash examples/run_example.sh
```

The runner uses Python 3's standard library and no network access. It initializes a result skeleton, audits the valid ledger, checks the result against that exact audit and ledger, and requires the invalid ledger to exit 1. It then executes 53 focused regressions: direct-field and schema-metadata contract preservation, entry-level and top-level planned-search pollution, missing question/protocol/decision/comparison coverage, comparison dimensions and passage identity, empty graph, empty locator, malformed types, failed-audit gating, unknown graph/nearest/comparison references, audit case identity, stale ledger and result hashes, omitted or altered official question/protocol/comparison/novelty status, conflicting duplicate copies, JSON boolean-versus-integer differences, unknown novelty status, ledger-only misuse, valid cross-checks, and byte-identical reruns. A zero runner exit means both accepted and rejected paths behaved as specified.

## Generated outputs

- `output/good_audit/audit.json` and `.md`: material hashes, canonical ledger hash, exact quote matches, comparison coverage, decision coverage, claim coverage, and the adjudicated conflict.
- `output/bad_audit/audit.json`: exact-quote and support errors plus missing protocol/question errors; `output/bad_run.json` records failure status.
- `output/result_skeleton.json`: all synthetic contract fields plus required runtime metadata.
- `output/result.json`: copied synthetic draft, explicitly not an official answer.
- `output/result_validation.json`: dynamic fields, audit status, graph references, exact question/protocol/comparison delivery, and result—audit—ledger hash closure.
- `output/regression/summary.json`: all 53 synthetic regression results, with `ok: true` only when every check passes; `output/regression_run.txt` is the console record.

The good audit's `success` status means structural, protocol, exact-text, and graph checks passed. It is not a machine finding that the synthetic claims are semantically correct, globally novel, or experimentally completed.
