# Case adaptation checklist

Use the actual `/input/case.json`, `/input/task.md`, and declared artifacts. The three platform branches are handled as follows.

| Branch | Required action | Honest outcome |
|---|---|---|
| Publisher XML + derived formula subset | Extract both, resolve the unique structural superset pair, audit missing/orphan/duplicate/same-ID mismatch, explain publisher formulas only | A discovered omission is a valid finding; never synthesize the omitted node |
| Publisher XML without a usable subset pair | Keep every formula and locator, explain formulas, do not guess file roles from basenames | `partial` with the unresolved comparison stated |
| No formula representation or raw recomputation data | Answer only explicit prose/metrics/conditions; do not infer equations, predictions, or values | `insufficient_evidence` (or nearest allowed status); supplied derivations/numeric checks stay unevaluated |

## Before authoring `analysis.json`

1. Read `workplan.json`; map every original `output_contract.required_fields` entry to `contract_payload` or a standard finalize-owned field. Preserve the scaffold's declared array/object/string/number/boolean types when replacing placeholders.
2. For each publisher formula, read its `context_candidates` and the task. Record each symbol once as `source_explicit`, `context_inferred`, `common_knowledge`, or `not_reported`.
3. Use `source_explicit` only with verbatim `evidence_text` and a precise XML locator. Formula occurrence alone is not a definition.
4. Explain structure, task relevance, assumptions, domain, and limits for every publisher formula. Keep conversion warnings visible.
5. Add a zero-form derivation only when the source supports its root and premises. Add numeric checks only when formula structure and source/sample values support them.
6. Run finalize, then read `result.json`, `formula_report.md`, `derivation_check.json`/`numeric_check.json` when present. Fix validation errors; report valid blocked/violated findings as `partial`.

## Efficiency guardrails

- Start from `scaffold_analysis.py`; do not rebuild formula/symbol/contract lists by hand.
- Never copy the synthetic example as an official answer. It is interface documentation only.
- Keep missing data as `not_reported`/`null`, never zero.
- If a formula contains unsupported MathML, preserve the tree/warning and hand off that formula explicitly instead of dropping it.
