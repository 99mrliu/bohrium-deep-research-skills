# 量表与判定规则

本量表是最小通用骨架，不宣称替代某一学科的正式偏倚工具。先按原文识别设计，再把适用的
检查点展开；不适用必须写理由，不可评价必须写缺失范围。所有判断均须有证据锚点。

## 核心维度与检查点

| 维度 | 至少检查的问题 | 典型证据位置 |
|---|---|---|
| `research_design` | 设计是否与研究问题相称；组间/前后比较、随访或资料来源是否清楚；设计特有的选择机制是否说明 | Methods、Study design、Participants、流程图 |
| `evidence_sufficiency` | 样本或资料量、抽样/纳入、测量与结局定义是否足以支持该结论；效应与不确定性是否同时呈现 | Methods、Outcomes、Results、表/图 |
| `bias_risk` | 选择、偏离既定测量/分析、缺失数据、测量和选择性报告等具体环节是否有风险迹象 | Methods、Supplement、流程图、表格及伦理/注册信息 |
| `reporting_completeness` | 关键方法、数值、分母、统计模型、局限和利益冲突是否报告；摘要与正文是否一致 | 全文、表格、补充材料、Declarations |

定量研究通常还要单列 `sample_and_sampling`、`measurement_and_outcomes`、
`statistical_analysis`。随机试验关注分配与盲法，观察性研究关注混杂与选择，诊断研究关注
参考标准和阈值，定性研究关注取样、研究者反思与资料分析，综述关注检索、纳排和合成方法。
这些是由设计触发的检查点，不是可以脱离原文套用的评分清单。

## 标签语义

- `low`：所查环节有明确且相容的报告，未见会改变该环节解释的具体风险迹象。
- `some_concerns`：存在一个或多个具体疑点，但现有材料不足以归为严重风险。
- `high`：原文明确显示严重的选择、测量、分析或报告问题，且与结论解释直接相关。
- `insufficient_evidence`：材料缺失、只有摘要、文本/表格不可读，或报告不足以判断。
- `not_reported`：在已说明的检索范围内未找到所需报告；汇总时按未知处理，不自动等同高风
  险。
- `not_applicable`：该检查点与已识别设计无关，必须给出设计依据。

“未见迹象”只能在实际查看相应章节后使用；不能将没有报告写成“没有偏倚”。

## 证据记录要求

每条评价项使用 `item_id` 唯一标识，含 `dimension`、`checkpoint`、`judgment`、`rationale`、
`evidence` 和必要的 `absence_scope`。证据对象至少包含 `passage_id` 与 `quote`；可以添加
`source_id`、`page`、`line_start`、`line_end`、`section` 方便人工阅读，但脚本以索引中的
passage 为准。引文允许换行和连续空白归一化，不允许改词、补数字或拼接不相邻句子。

对于 `not_reported`/`insufficient_evidence`，`absence_scope` 写明查看过的章节、页码、表格
或补充材料，并说明缺少的具体字段。没有全文时不得以摘要中未出现某方法细节推断其未做。

## 可复算的总体规则

对每篇文档，先将 `not_reported` 视为未知，将 `not_applicable` 排除：

1. 任一适用检查点为 `high`，总体为 `high`；
2. 否则任一为 `some_concerns`，总体为 `some_concerns`；
3. 否则任一为 `insufficient_evidence` 或 `not_reported`，总体为 `insufficient_evidence`；
4. 仅当所有适用检查点均为 `low` 且至少有一项时，总体为 `low`；
5. 没有评价项时总体为 `insufficient_evidence`，并触发部分完成。

该规则是风险汇总而非统计评分，不能解释为效应量、正确率或临床推荐。多文档案例的总体
字段保留逐文档结果；若契约强制单一值，采用最高风险等级并在不确定性中说明该聚合方式。
