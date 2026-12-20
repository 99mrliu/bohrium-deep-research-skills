# Evidence-anchored quality report

本报告由实际输入和 appraisal.json 生成；等级是可复算的偏倚/报告风险汇总，
不是研究结论正确性的证明。检索记录仅覆盖实际提供的离线材料。

- case_id: `synthetic-anchor-001`
- status: **success**
- overall_risk: **some_concerns**

## Search and screening

- scope: 仅检查合成目录中的单个离线快照；不推断实时数据库覆盖。

### Queries

- iteration 1: `synthetic placebo training randomized`；source: search_snapshot.json；hits: 1；notes: 合成快照返回一条记录

### Screening rules

- {"excluded": 0, "included": 1, "rule": "标题与合成研究问题直接匹配", "stage": "title/abstract"}

### Reference tracking

- {"action": "none", "from": "cand01", "result": "合成材料未提供引用图，未声称已追踪"}

### Search iterations

- {"change": "无", "iteration": 1, "rationale": "仅演示一次快照筛选"}

### Candidate decisions

| 候选 | 标题 | 年份 | 决定 | 相关性依据 | 来源 | 排除理由 |
|---|---|---|---|---|---|---|
| cand01 | A Synthetic Parallel-Group Study of a Placebo Training Program | 2024 | included | 虚构随机平行组研究，直接对应合成问题中的训练干预与四周结局。 | search_snapshot.json#/resultList/result/0 |  |

## Quality appraisal

| 文档 | 检查点 | 维度 | 判断 | 证据位置 | 证据原文 | 理由 |
|---|---|---|---|---|---|---|
| doc01 | 设计与问题是否相称 | research_design | low | src01:p001:l0004 p.1 l.4 | We used a randomized, parallel-group design with a waiting-list comparison. | 原文明确说明随机平行组及等待名单比较，设计类型可直接核对。 |
| doc01 | 样本量与组别分母 | sample_and_sampling | low | src01:p001:l0005 p.1 l.5 | Forty adults were allocated to the two groups, with twenty participants in each group. | 原文给出总样本和每组人数，分母明确；这不等于样本量充分。 |
| doc01 | 结局定义与测量时间 | measurement_and_outcomes | low | src01:p001:l0006 p.1 l.6 | The primary outcome was a ten-point self-report score measured at four weeks. | 主要结局、量表范围和测量时间均有明确定位。 |
| doc01 | 统计模型与不确定性报告 | statistical_analysis | some_concerns | src01:p001:l0007 p.1 l.7; src01:p001:l0010 p.1 l.10 | The analysis compared group means using a two-sample t test.<br>The mean difference was 2.1 points; confidence intervals were not reported. | 说明了均值比较方法，但结果未报告置信区间，效应精度无法从所给文本复核。 |
| doc01 | 证据是否足以支持广泛结论 | evidence_sufficiency | some_concerns | src01:p001:l0012 p.1 l.12 | The study was not powered to detect small differences and explored one outcome only. | 作者明确指出研究不足以检出小差异且仅探索一个结局，因此不宜外推为广泛疗效结论。 |
| doc01 | 分配隐藏与盲法报告 | bias_risk | insufficient_evidence | src01:p001:l0004 p.1 l.4 | We used a randomized, parallel-group design with a waiting-list comparison. | 现有短文说明随机分配，但没有足够信息判断分配隐藏或盲法，不能据此判定低风险。 |
| doc01 | 结果与局限的报告完整性 | reporting_completeness | some_concerns | src01:p001:l0009 p.1 l.9; src01:p001:l0010 p.1 l.10 | All forty participants completed the four-week assessment.<br>The mean difference was 2.1 points; confidence intervals were not reported. | 文本报告了完成人数和均值差，但明确缺少置信区间，统计报告不完整。 |

## Omissions

- unsearched_source: 未提供其他数据库或引用图；本示例只覆盖一个合成快照。；影响：不能据此主张检索无遗漏。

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
