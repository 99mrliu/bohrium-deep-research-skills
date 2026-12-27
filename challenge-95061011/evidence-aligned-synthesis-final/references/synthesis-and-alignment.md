# Cross-document alignment and synthesis

## 1. Keep three questions separate

1. **Field alignment:** do normalized cells use the same definition and carry exact evidence?
2. **Claim alignment:** within a stated topic scope, do papers support the same direction/polarity and strength?
3. **Quantitative comparability:** after approved exact transforms, do all estimand dimensions and scales match?

A `consensus` answer to question 2 does not answer question 3. The report therefore prints `quantitative_scope_state` independently as `aligned`, `not_established`, or `not_applicable` for directional topics.

## 2. Field-level evidence links

Each record evidence item may add:

```json
{
  "source_document_id": "paper-a",
  "paragraph_id": "p2",
  "quote": "Exact contiguous source text.",
  "fields": ["metric", "condition", "estimate"]
}
```

`fields` contains record paths such as `outcome`, `metric.name`, `budget`, `time`, or `estimate.direction`. A parent path covers its children. The script validates that every path exists, computes linked/unlinked core-field coverage, and reports gaps without deleting the descriptive result.

Optional per-record `limitations` are evidence-backed cards:

```json
{
  "limitation_id": "paper-a-limitation-1",
  "statement": "What is limited and why it matters.",
  "evidence": [
    {"source_document_id": "paper-a", "paragraph_id": "p3", "quote": "Exact source text."}
  ]
}
```

## 3. Synthesis topic schema

`estimands.json` may contain a top-level `synthesis_topics` list. It is required for a complete multi-document synthesis in this Skill; omission produces an honest `partial` result.

```json
{
  "topic_id": "stable-topic-id",
  "question": "The precise cross-document question.",
  "scope": "directional_only or quantitative_after_exact_transform",
  "alignment_dimensions": ["estimate.direction"],
  "claims": [
    {
      "claim_id": "stable-claim-id",
      "estimand_id": "a-decolorization",
      "polarity": "supports",
      "direction": "decrease",
      "strength": "quantitative",
      "statement": "A faithful claim limited to what the source supports.",
      "evidence": [
        {
          "source_document_id": "paper-a",
          "paragraph_id": "p2",
          "quote": "Exact contiguous source text.",
          "fields": ["estimate", "metric"]
        }
      ]
    }
  ],
  "synthesis": {
    "consensus_statement": "What agrees, with the scope stated explicitly.",
    "divergence_statement": "What differs or remains noncomparable; never write 'none' without checking.",
    "limitations": ["Boundary on the synthesis."]
  },
  "explanations": [
    {
      "explanation_id": "stable-explanation-id",
      "category": "metric",
      "dimensions": ["metric", "pollutant"],
      "statement": "Evidence-backed reason for the difference, or an explicit unresolved statement.",
      "status": "supported",
      "evidence": [
        {"source_document_id": "paper-a", "paragraph_id": "p2", "quote": "Exact source text."}
      ]
    }
  ]
}
```

Controlled values:

- `polarity`: `supports`, `opposes`, `mixed`, `not_reported`;
- `direction`: `increase`, `decrease`, `no_change`, `mixed`, `not_reported`;
- `strength`: `quantitative`, `qualitative`, `mixed`, `not_reported`;
- explanation `category`: `sample`, `dataset`, `method`, `condition`, `metric`, `budget`, `unresolved`, `other`;
- explanation `status`: `supported`, `plausible`, `unresolved`.

Claim evidence must come from the claim's own `source_document_id`. Explanation evidence may span documents, but every quote must be exact. The deterministic code validates provenance and computes classes; it does not prove that a statement is scientifically entailed by its quote.

## 4. Conservative classification

- `consensus`: at least two sources supply determinate claims and all agree in polarity, direction, and strength within the stated scope.
- `partial_consensus`: the direction/polarity agrees, but coverage, direction reporting, or strength is incomplete or mixed.
- `disagreement`: determinate claims conflict in polarity or direction.
- `insufficient_evidence`: fewer than two sources or no determinate claim.

A disagreement with no explanation makes the overall status `partial`. A disagreement with an evidence-linked `unresolved` explanation remains a completed finding and adds `UNRESOLVED_DIFFERENCE` to uncertainty.

## 5. Outputs and audit path

- `comparison-matrix.md`: normalized cells, field coverage, topic alignment, difference explanations, limitations, and exact evidence.
- `comparison-operations.md`: original operation gates plus synthesis verifiability summary.
- `synthesis-report.md`: executive synthesis and detailed claim/explanation evidence cards.
- `evidence-cards.jsonl.txt`: one machine-readable card per claim or difference explanation.
- `result.json`: exact `case_id` plus the original dynamic `output_contract`; recognized synthesis fields are populated only when requested.

To audit a conclusion, follow `topic_id → claim_id/explanation_id → source_document_id/paragraph_id → exact quote`, then recompute the topic class and inspect `uncertainty` for unresolved or unlinked items.
