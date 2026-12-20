# SUBMISSION

- Challenge: `challenge-ec02b694`
- Skill: `constraint-ledger-plus` 2.2.0
- Bundle: `constraint-ledger-plus-protocol-arm.zip`
- Source: https://github.com/99mrliu/bohrium-deep-research-skills/tree/main/challenge-ec02b694/constraint-ledger-plus-protocol
- Entrypoint: `SKILL.md`

## Validated baseline preserved

This working copy was restored byte-for-byte from the local `constraint-ledger-plus` baseline before the changes below. Historical official attempts 147702 and 147140 scored 76.666667. The rejected contract-edge and optimizer variants are not ancestors of this bundle. Existing provenance, Decimal domain/cost/deadline checks, candidate aliases, supplied-response Pareto/utility and bounded maximin search behavior are retained.

## Changes in this version

1. Add seven-category experimental protocol quality checks: hypotheses/variables, controls, experimental operations, response/QC, resources/time, risks/exceptions and four confirmation categories.
2. Require `steps` to contain actual `experimental_operation` entries with purpose, resources, duration and record location; planning calculations no longer substitute for an experiment protocol.
3. Add two-stage decision semantics. First `verify` produces `candidate_audit`; after the agent reviews validation/response/search artifacts, `verify --final` validates `final_decision` and publishes one `primary_experimental_plan`.
4. Require the final selected candidate to match `revised_plan`, cover every original/revised candidate in the comparison, and document any deliberate deviation from supplied-best metadata.
5. Add a readable primary recommendation and experimental-step table to `plan.md`; retain the raw agent-authored `revised_plan.json` separately.

## Reproduction and evidence

```sh
python3 scripts/run_example.py
python3 scripts/ledger.py --version
```

The synthetic suite checks positive field-level quality trails, non-experimental-step rejection, first-pass non-final semantics, missing/mismatched final decisions, deterministic final rerun, response ranking, no-response unknown handling, legacy units, aliases, arithmetic/quote/budget negatives and early partial output. All examples are synthetic planning fixtures, not official-case results, physical measurements, quotations, bookings, approvals or a promised platform score.
