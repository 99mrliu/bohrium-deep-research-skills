# Retrieval coverage and omission-cause audit

Case: `synthetic-omission-cause-lab-001`

Status: `complete` (exit_code `0`)

**合成示例，非正式案例结果**

## Baseline (strict identity only)

Denominator is the explicitly supplied known reference set after exact-identifier deduplication; it is never reconstructed from search results.

- Canonical references: **8**
- Covered: **1**
- Omitted: **7**
- Coverage: **0.1250**
- Title/author/year similarity is review-only and cannot create a hit.

## Omission causes

Each omission carries one attribution record per baseline query. `observed` denotes directly observed facts, `inferred` a bounded explanation, and `unknown` an unsupported attribution.

| Reference | Primary cause | Strength | All labels |
|---|---|---|---|
| R01 | time_window | observed | time_window, terminology |
| R02 | field_scope | inferred | field_scope, terminology |
| R03 | terminology | inferred | terminology |
| R04 | source_absent | inferred | source_absent |
| R05 | terminology | inferred | terminology, result_truncation |
| R06 | terminology | inferred | terminology |
| R07 | record_identity_anomaly | inferred | record_identity_anomaly, terminology |

## Organizer-local repair validation

All probes execute only against supplied local source snapshots. No live remote retrieval or remote coverage claim is made.

- Before: 1/8 (0.1250)
- After: 7/8 (0.8750)
- Residual omissions: 1
- Accepted probes: 16; rejected probes: 5
- Unique omitted references repaired: 6
- Evidence-supported omissions: 7/7
- Repeated accepted hits do not receive additional coverage credit.

## Uncertainty and limits

- Local snapshots support only organizer-local conclusions; they do not establish complete remote database coverage.

Residual reference IDs: R04
