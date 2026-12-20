# Runnable synthetic example

**Everything in this directory is fictional and explicitly synthetic.** It is not an official case, answer key, whiteboard, benchmark, or claim of scientific validity. The 22 assertions were semantically authored for the supplied fictional text; the scripts do not auto-extract them.

## Run

From the Skill bundle root:

```bash
python3 -B scripts/run_example.py
```

No installation or third-party Python package is needed. The runner recreates only `examples/synthetic/generated/`, executes the production preparation/audit commands with local paths, and returns nonzero if any self-check fails.

## What the runner does

1. Prepares `input/case.json`, `input/task.md`, and the actual UTF-8 `input/materials/paper.txt`.
2. Copies the separately authored `assertions.json` into the work directory, emulating the required agent semantic-authoring step.
3. Audits 22 distinct assertions and writes `generated/output/result.json`.
4. Runs `rejection-assertions.json`, which deliberately changes a supported `95 nm` result to `900 nm` while retaining a genuine exact quote. Numeric and required-term checks must reject it; a real quote alone must not pass the claim.
5. Tests list/dict/JSON-schema contract preservation and exact vs. explicitly whitespace-normalized quote behavior.
6. Writes portable equivalents of the executed commands, actual exit codes, and self-checks to `generated/test-report.json`; machine-specific paths are not embedded.

## Actual generated outputs

The bundled outputs were produced by executing the command above and then inspected:

- Main preparation exit `0`; main audit exit `0`.
- `22` distinct assertions; `22` passed implemented structural checks; `0` errors and `0` warnings in this fixture.
- All 22 evidence spans verified at their declared source/page/paragraph locators.
- `case_id` and dynamic `notes` field preserved; contract validation passed.
- Rejection audit exit `2`, result status `error`, with `numeric_retention_failed` and `required_term_missing`; its quote itself verified as real.
- All `22` runner checks passed, including contract-form and whitespace-mode checks.

These are local fixture plumbing results, **not benchmark scores or evidence of real-world semantic accuracy**. `audit_summary.semantic_verification` remains `not_performed` even on main success.

## Files to inspect

- `assertions.json`: minimal input authoring example with direct and indirect evidence, qualifiers, hedges, numbers, units, and rationales.
- `rejection-assertions.json`: meaningful numeric contradiction rejection.
- `generated/work/corpus.json`: stable paragraph locators and source hashes.
- `generated/output/result.json`: complete successful structural result.
- `generated/rejection/output/result.json`: honest error result showing why the altered assertion failed.
- `generated/test-report.json`: actual exit codes and checks.

To run stages manually, use the commands in `SKILL.md`, replacing `/input` with this directory's `input`, `/app/work` with a writable work path, and `/app/output` with a writable output path. Copy `assertions.json` to `WORK/assertions.json` between preparation and audit only for this synthetic demonstration; production agents must author from the actual case.
