# Review quality-gate report

本报告区分一致性、裁决和最终风险；一致性不是正确率。

- case_id: `synthetic-review-001`
- status: **success**
- observed agreement: 0.8
- Cohen kappa: 0.6875000000000001

## Quality gates

```json
{
  "independent_reviews": true,
  "core_coverage": true,
  "evidence_complete": true,
  "all_disagreements_resolved": true,
  "search_documented": true,
  "contract_fields_handled": true
}
```

| 文档 | 检查点 | A | B | 最终标签 | 解决状态 | 证据数 |
|---|---|---|---|---|---|---|
| doc01 | doc01.bias | low | some_concerns | some_concerns | adjudicated | 2 |
| doc01 | doc01.design | low | low | low | consensus | 1 |
| doc01 | doc01.reporting | low | low | low | consensus | 2 |
| doc01 | doc01.stats | insufficient_evidence | insufficient_evidence | insufficient_evidence | consensus | 1 |
| doc01 | doc01.sufficiency | some_concerns | some_concerns | some_concerns | consensus | 2 |

## Uncertainties

- 完全合成示例；A 的 low 是故意设置的可争议初始判断，不是真实人工评审。
- 完全合成示例；B 是独立模型通道的虚构记录，不是真实人类评审。
- 这是完全合成示例；裁决由合成模型通道记录演示，不是真实人类裁决。
