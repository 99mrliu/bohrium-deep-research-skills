# 最近邻比较与决策口径

## 五维关系

每个最近邻独立比较以下五维，不允许只用一个“相似/不相似”总分替代：

| 维度 | 判 `same` 的条件 | 判 `different` 的条件 |
|---|---|---|
| `method` | 核心机制、模型或实验原理相同，允许工程细节有别 | 核心机制或实验原理有可定位差异 |
| `data` | 数据来源、对象和关键划分实质相同 | 新数据、不同对象或改变结论的数据划分 |
| `context` | 应用任务与使用场景相同 | 应用对象、任务或部署场景不同 |
| `evaluation` | 基线、结局定义和评价方式相同 | 比较协议或结局定义不同 |
| `conclusion` | 科学主张及其方向相同 | 修正、限定或反驳原有结论 |

原文未提供足够信息时填 `unknown`。`different` 必须有来源定位，改名、改写或换同义术语不构成差异。不同论文的指标数值不可直接排列比较时，评价维度应保留差异并解释原因。

## 确定性归类

- 五维全同：`covered_in_scope`，只表示该最近邻在输入范围内覆盖。
- 声称方法创新，但 `method=same` 且唯一变化是 `context=different`：`context_transfer_not_method`。
- 声称维度为 `same`，即使其他维度不同：`claimed_dimension_already_present`，须重写创新陈述。
- 声称维度为 `different`：`residual_difference_in_scope`，保留残余差异，不推断全球首创。
- 声称维度为 `unknown`，或没有已确认差异：`unresolved*`。
- `combination` 不把清单变长当作创新；只有具体组合及其可检验效应才能构成范围内差异。

多个最近邻中任一覆盖或纠偏，整体即为 `covered_or_misclassified_in_scope`；这不是对所有可能工作的全局否定。任何整体标签都不等于专利自由实施或优先权法律意见。

## 决策门

1. 任一关键约束为 `violated`：`no_go_as_designed`。
2. 问题模型不完整：`revise_question`。
3. 所有创新陈述均被覆盖或误分类：`revise_novelty_claims`，不能因资源可用直接 go。
4. 任一创新结论未决：`novelty_unresolved`，先补最近邻检索或原文比较。
5. 关键约束为 `assumed/unknown`：`conditional_go`，先运行最小判别测试。
6. 未声明关键约束或没有创新陈述：`insufficient_basis`，不能默认资源或创新依据充足。
7. 已声明关键约束均为 `supported` 且仍有残余差异：`go_within_stated_scope`。

这是规则化范围判断，不是成功概率。非关键风险可进入备选方案，但不能抵消关键否决项。`partial` 审计状态用于提醒假设、未知、冲突或覆盖限制；它不自动等同于 no-go。
