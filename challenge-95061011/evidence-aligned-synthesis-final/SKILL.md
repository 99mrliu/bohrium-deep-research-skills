---
name: evidence-aligned-synthesis
description: Evidence-backed multi-document comparison with field-level source links, estimand-specific operation gates, cross-document claim alignment, consensus/disagreement classification, difference explanations, and auditable synthesis reports.
---

# Evidence-Aligned Synthesis

Use this Skill when a multi-document task asks for a common-field comparison and a defensible synthesis. Its center is **evidence-aligned estimands plus scoped claim synthesis**, not a blanket six-dimension court. A mismatch can block RANK without blocking DESCRIBE, and directional consensus never implies quantitative comparability.

## Required runtime workflow

1. Read `/input/case.json`, `/input/task.md`, `/input/comparison-workorder.json`, and **every** document under `/input/corpus/`. Do not let the workorder limit which source documents are read.
2. Identify each intended operation and normalize the evidence-backed estimands. An estimand comprises outcome/metric definition, population/material/pollutant, intervention/method, condition/budget, time/horizon, and unit/scale. Preserve exact `source_document_id`, `paragraph_id`, and contiguous source quote for every record. Add `evidence[].fields` paths so each normalized cell can be traced to the quote that supports it.
3. Before quantitative synthesis, check task identity, metric definition, units, material, pollutant, and budget. Preserve `not_reported`; never impute a budget or pool unlike datasets/dyes because both show percent.
4. Write `/app/work/estimands.json` using [the schema reference](references/runtime-and-schemas.md). The agent supplies semantic records, operation requests, evidence-linked limitation cards, and `synthesis_topics`; the deterministic script does not invent normalization or scientific claims.
5. Apply [estimand/gate definitions](references/estimands-and-gates.md), [the exact unit-transform policy](references/units-and-transforms.md), and [the synthesis rules](references/synthesis-and-alignment.md). DESCRIBE tolerates unlike measures; DIRECTION requires caveats; RANK needs one known compatible stratum; TRANSFORM needs a whitelisted exact conversion; POOL additionally needs strong explicit exchangeability. For each synthesis topic, state its scope, link every claim to exact evidence, classify consensus/partial consensus/disagreement conservatively, and explain differences by sample, method, condition, metric, budget, or an explicit unresolved status.
6. Run:

   ```bash
   PYTHONDONTWRITEBYTECODE=1 python3 scripts/compare_estimands.py --input /input --work /app/work --output /app/output
   ```

7. Deliver `/app/output/comparison-matrix.md`, `/app/output/comparison-operations.md`, `/app/output/synthesis-report.md`, `/app/output/evidence-cards.jsonl.txt`, and `/app/output/result.json`. Verify exact `case_id`, all original dynamic `output_contract` keys and their list/dict types, all-document matrix coverage, field-level evidence coverage, claim/explanation cards, and actual `sources`, `uncertainty`, and `change_records`.

## Decision discipline

Unknown core values block quantitative operations but leave the descriptive matrix intact. Noncomparability is a valid completed result: status can be `success` with RANK/POOL blocked. Use `partial` for incomplete work, missing synthesis topics, or a disagreement with no evidence-linked explanation; an explicitly unresolved difference is still a completed finding. Optional missing mild moderators do not automatically make work partial. Never run automatic meta-analysis or fabricate heterogeneity statistics, precision, pooled effects, or exchangeability.

## Failure handling

If a document cannot be parsed, a quote cannot be verified, a version is duplicated, or a topic is unrelated, preserve the failure location and write an honest `partial` result. Do not copy a value from another paper, invent a paragraph locator, convert an unknown value, or turn an unresolved conflict into consensus. Save the matrix and evidence cards that are supportable before stopping.

## Validation

Run the included synthetic three-paper example and standard-library tests locally:

```bash
PYTHONDONTWRITEBYTECODE=1 python3 scripts/run_example.py
PYTHONDONTWRITEBYTECODE=1 python3 -m unittest discover -s tests -v
```

The example demonstrates equal percentages across different metrics/pollutants, exact min-to-hour conversion, an unreported budget, successful descriptive completion, and strict failure of fake pooling.
