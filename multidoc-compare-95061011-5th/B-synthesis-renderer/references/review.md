# 离线复核与验收指南

## 复核优先级

1. **先看 result.json。** case_id 是否等于实际输入；原 output_contract 键是否全部保留；status 是否因错误/未知合同字段为 partial。
2. **再看 review-queue.md。** 先处理 critical validation，再处理冲突、不清楚、未报告和合同未映射项。队列提供语义 JSON 接管位置，不自动修改科学内容。
3. **打开 comparison.html。** 断网也可打开。用搜索定位 document_id、paragraph_id 或引文；切换“全量 / 冲突 / 待复核”，再恢复全量，避免把筛选后的视图误当完整结果。
4. **逐格展开。** 对照实际 PDF/工单检查 value、quote、source_document_id、paragraph_id 和 locator。特别检查引文是否来自该格所属论文，而非另一篇的相似句。
5. **复核六维和关系。** 不可比是否仍有完整矩阵；冲突是否同时保留双方及条件差异；条件差异是否被过度写成因果解释。
6. **禁用 JavaScript 复查。** 所有正文、矩阵、卡片、来源与队列仍应存在；原生 details 应可展开。搜索/筛选不是阅读前提。
7. **检查移动端与键盘。** 窄屏允许矩阵横向滚动；Tab 可到链接、summary、搜索和按钮；焦点指示清晰；aria-live 只报告可见计数。

## 最小抽样表

建议至少抽取每篇一个 metrics 格、每对一条六维证据、每张 conflict 卡两侧证据，以及全部 unclear 格。离线工作簿可记录：

| 检查项 | 通过标准 |
|---|---|
| 文档覆盖 | 工单声明 ID 与语义 documents 完全一致。 |
| 七字段 | 每篇七字段均至少一格，未报告也有范围定位。 |
| 来源一致 | 每格 source_document_id 等于所属文档且已声明。 |
| 引文忠实 | quote 逐字，locator 能在实际材料找到，不改方向/限定。 |
| 指标边界 | 数据集、口径、单位、材料、污染物和预算随值保留。 |
| 结论边界 | 关系为五个合法值之一，条件差异有证据。 |
| 无数值越界 | 未出现渲染器自动池化、平均、补齐或新定量结论。 |
| HTML 安全 | `<script>` 等输入只显示为文本，不形成可执行节点。 |
| 合同完整 | 原键无丢失；未知键留空且有 uncertainty + partial。 |
| 可访问性 | 无 JS 全量可读，键盘可操作，窄屏不隐藏证据。 |

## 重跑与更新

只修改 `/app/work/synthesis.json` 中的语义或复核状态，追加 change_records，再用同一 case 和 workorder 重跑。evidence ID 按当前记录遍历顺序生成，因此插入记录后编号可能变化；正式引用时同时保存 source_document_id + paragraph_id + locator，而不只保存 E 编号。

## 已知边界

- 结构和 ID 校验不能证明 quote 真存在于 PDF，也不能证明 Agent 的科学解释正确；必须对实际材料抽查。
- `not_reported` 只表示声明的检索范围内未找到，不是全文不存在的逻辑证明。
- 搜索是浏览器端字面子串匹配，不是语义检索；筛选只影响显示，不改变 JSON/Markdown。
- HTML 的 success 是渲染/验证状态，不是论文质量评级或平台分数。
- 合成示例只能证明流程与呈现可运行，不构成真实科研效果、基础 Agent 对照或效率提升证据。
