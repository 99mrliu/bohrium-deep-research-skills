# Evidence-anchored quality report

本报告由实际输入和 appraisal.json 生成；等级是可复算的偏倚/报告风险汇总，
不是研究结论正确性的证明。

- case_id: `synthetic-anchor-001`
- status: **success**

| 文档 | 检查点 | 维度 | 判断 | 证据位置 | 理由 |
|---|---|---|---|---|---|
| doc01 | 设计与问题是否相称 | research_design | low | src01:p001:l0004 p.1 l.4 | 原文明确说明随机平行组及等待名单比较，设计类型可直接核对。 |
| doc01 | 样本量与组别分母 | sample_and_sampling | low | src01:p001:l0005 p.1 l.5 | 原文给出总样本和每组人数，分母明确；这不等于样本量充分。 |
| doc01 | 结局定义与测量时间 | measurement_and_outcomes | low | src01:p001:l0006 p.1 l.6 | 主要结局、量表范围和测量时间均有明确定位。 |
| doc01 | 统计模型与不确定性报告 | statistical_analysis | some_concerns | src01:p001:l0007 p.1 l.7; src01:p001:l0010 p.1 l.10 | 说明了均值比较方法，但结果未报告置信区间，效应精度无法从所给文本复核。 |
| doc01 | 证据是否足以支持广泛结论 | evidence_sufficiency | some_concerns | src01:p001:l0012 p.1 l.12 | 作者明确指出研究不足以检出小差异且仅探索一个结局，因此不宜外推为广泛疗效结论。 |
| doc01 | 分配隐藏与盲法报告 | bias_risk | insufficient_evidence | src01:p001:l0004 p.1 l.4 | 现有短文说明随机分配，但没有足够信息判断分配隐藏或盲法，不能据此判定低风险。 |
| doc01 | 结果与局限的报告完整性 | reporting_completeness | some_concerns | src01:p001:l0009 p.1 l.9; src01:p001:l0010 p.1 l.10 | 文本报告了完成人数和均值差，但明确缺少置信区间，统计报告不完整。 |

## Coverage and validation

```json
{
  "coverage": {
    "doc01": {
      "item_count": 7,
      "missing_core_dimensions": [],
      "valid_evidence_count": 9,
      "overall_risk": "some_concerns"
    }
  },
  "validation": {
    "ok": true,
    "errors": [],
    "warnings": [],
    "checked_quotes": 9
  }
}
```

## Uncertainties

- 这是完全合成示例，不能外推到真实论文或真实检索覆盖率。
