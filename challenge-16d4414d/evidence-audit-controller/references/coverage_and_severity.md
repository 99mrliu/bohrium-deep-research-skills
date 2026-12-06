# 覆盖、严重度与诚实完成门

## 六分面最低检查

| 键 | 最低检查 | 不应做什么 |
| --- | --- | --- |
| `fact_check` | 关键数值、方向、单位、样本范围在摘要/结果/图表文字间是否一致。 | 不凭领域常识替换原文数值。 |
| `citation_support` | 外部主张与引文对应；有全文才核对支持范围、条件和强度。 | 不把 DOI/书目存在当作内容支持。 |
| `method_design` | 设计能否回答研究问题；样本、划分、对照、限制与结论范围是否匹配。 | 不把“还可做更多实验”自动当缺陷。 |
| `statistical_reporting` | n、误差/区间、检验与比较口径是否明确且前后一致。 | 不做原始数据重分析；无统计内容时说明适用边界。 |
| `reasoning_chain` | 前提—证据—结论是否有跳跃，相关/因果、替代解释和结论强度是否匹配。 | 不用“逻辑不足”作无证据指控。 |
| `academic_norms` | 论证相关透明度、限制、图表/章节承诺是否交付。 | 不查重、不查 AI 率、不评价参考文献格式。 |
| `cross_section` | 摘要/引言承诺、方法、结果、讨论/结论之间的对应与收窄。 | 不把有意收窄或角色差异误报为矛盾。 |

## 覆盖状态

- `pass`：已实际检查，未发现经裁决成立的问题；需要 note 和 passage_ids。
- `issues`：至少一个相关 confirmed finding；candidate_ids 必须对应。
- `pending`：相关候选 pending，或所需材料不可得；写明缺什么。
- `not_checked`：未执行；最终不能 complete。

若一个根因同时影响多个分面，在候选的 `coverage_facets` 列出，例如：

```json
"coverage_facets": ["method_design", "reasoning_chain", "cross_section"]
```

主 `facet` 仍只有一个，正式 finding 不重复。

## 文档逐段覆盖

`document_review.status=pass` 必须列出 passages.jsonl 中**全部** passage IDs。分批阅读时合并 ID 列表；只读摘要和结论不能写 pass。`pending` 可用于时间/材料限制并说明未读范围；`not_checked` 会使质量门非零。

PDF 页码由 pdftotext 的 form feed 分页得到。空页或扫描 PDF 不会生成可用文本，必须保留抽取警告。未识别章节标题不等于章节必然不存在，记录“未识别/可能标题变体”。

## 严重度三因素

每条 confirmed 填：

- `main_conclusion_impact`：`none/low/moderate/high`，对核心结论方向或适用范围的影响。
- `reproducibility_impact`：`none/low/moderate/high`，他人能否按文中方法理解/重复该论证的影响。
- `fixability`：`localized/moderate/structural`，逐句修复、跨段修复或需要结构性新增证据。
- `rationale`：解释三个取值，不只给标签。

脚本派生 `severity.level`：

- 主结论或可复现性任一 `high` → `high`；
- 否则主结论/可复现性任一 `moderate`，或 `fixability=structural` → `medium`；
- 否则 `low`。

`fixability` 描述修复成本，不抵消科学影响。可以“主结论影响 high、修复 localized”，例如把摘要过强句精确降级。

## 完成条件

`complete` 不要求无 findings，而要求审查已完成且不确定性已清：质量门通过、无 pending、逐段通读完成、七项均 pass/issues、材料抽取完整、自定义契约字段有可靠值。任何一项不满足均 partial。零 findings 可以是 complete，也可以在未检查时 partial；二者必须靠覆盖记录区分。
