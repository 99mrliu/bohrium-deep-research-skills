# Synthetic minimal example

All titles, DOIs, studies, values, and conclusions in this directory are synthetic. They are not platform cases, real references, or benchmark results.

## Input

- `input/materials/`: two short UTF-8 source texts containing contrasting outcomes under different synthetic data splits.
- `input/evidence.json`: two source identities, three exact passages, three inference claims, and one unknown claim; one split-independent inference is contradicted and bounded, while a separate novelty claim names Study A as nearest work and preserves only an evaluation-design difference.
- `input/evidence_bad.json`: deliberately contains a quote absent from the source and an unsupported factual claim.
- `input/evidence_bad_protocol.json`: deliberately assigns fabricated hits, execution dates, titles, and a result summary to a `planned` query, then contradicts `prospective` mode with an executed entry; the protocol audit must reject all of these.
- `input/case.json`: a synthetic dynamic output contract.
- `input/result_draft.json`: a complete synthetic result for contract validation.

## Execute

From the Skill root:

```bash
bash examples/run_example.sh
```

The runner uses Python 3's standard library and no network access. It initializes a result skeleton, inventories the two real synthetic text files with hashes, audits the valid question/search/decision coverage, checks a complete result, and requires both invalid ledgers to exit 1. A zero runner exit therefore means the accepted and rejected paths behaved as specified.

## Generated outputs

- `output/inventory/inventory.json`: two inventoried source files, their SHA-256 values, and ready/pending status; `evidence.draft.json` is an unfilled bibliographic draft, not a guessed answer.
- `output/good_audit/audit.json` and `.md`: material hashes, exact quote matches, complete question/search/core decision coverage, and the adjudicated conflict.
- `output/bad_audit/audit.json`: exact-quote and support errors; `output/bad_run.json` records failure status.
- `output/bad_protocol_audit/audit.json`: rejection of the planned query's fabricated hit count.
- `output/result_skeleton.json`: all synthetic contract fields plus required runtime metadata.
- `output/result.json`: copied synthetic draft, explicitly not an official answer.
- `output/result_validation.json`: field and status validation.

The good audit's `success` status means structural and exact-text checks passed. It is not a machine finding that the synthetic claims are semantically correct or globally novel.
