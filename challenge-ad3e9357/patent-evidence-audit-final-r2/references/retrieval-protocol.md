# 专利/技术文献检索、去重与遗漏协议

## 1. 先定义覆盖义务，再写查询

把案例任务拆成 `coverage_requirements`，每项有稳定 `coverage_id`、可检查的 `requirement` 和 `required`。至少区分：

| 轨道 | 首选路径 | 补充路径 | 不能代替 |
|---|---|---|---|
| 号码 | 公开号/申请号/授权号/优先权号分别定位 | 同族成员、优先权关系、官方登记链接 | 仅关键词命中 |
| 专利主题 | 概念块 AND/OR、标题/摘要/权利要求字段 | IPC/CPC、申请人、引证、同族 | 把分类号当真实存在性证明 |
| 非专利主题 | 标题/摘要/全文关键词与短语 | DOI、作者、期刊、引证、专利引用 | 直接套用专利分类号 |
| 法律状态 | 官方登记的分辖区事件与查询基准日 | 官方影印件中的历史事件 | 聚合页、保护期推算 |
| 权利要求 | 明确公开/授权/补正版本及编号 | 版本差异文本对齐 | 文本相同即范围相同 |

概念块来自任务和材料，不来自结果倒推。每个块保留同义词、缩写、中英文、上下位概念和选择理由；至少执行一条互补路径。分类号必须有来源支持，引证必须保留方向（后向/前向）与来源。

## 2. 查询规格

`query_spec.json` 是本地确定性执行规格，不是预写答案：

```json
{
  "case_id": "与 case.json 一致",
  "database": "实际授权库或提供材料名称",
  "source_version": "实际版本；未知填 null",
  "query_date": "YYYY-MM-DD",
  "access_class": "green",
  "coverage_requirements": [{"coverage_id": "COV1", "requirement": "目标专利主题", "required": true}],
  "records": [{"path": "materials/record.txt", "document_id": "P1", "document_kind": "patent", "title": "原文标题", "char_start": 0, "char_end": 120, "identifiers": [{"raw": "原文号码", "role": "publication"}], "metadata": {"ipc": ["来源中的分类号"]}, "source_role": "official_facsimile"}],
  "queries": [{"query_id": "Q1", "track": "topic_keyword", "coverage_ids": ["COV1"], "blocks": [["概念A"], ["同义词B", "同义词C"]], "fields": ["title", "abstract", "claim"], "filters": {"document_kind": ["patent"]}}]
}
```

- `blocks` 内 OR、块间 AND；`terms` 每一项 AND；`exclude_terms` 为 NOT。
- `identifiers` 用规范号码相等匹配，不依赖空格、逗号或斜杠差异。
- `fields` 支持 `all/title/abstract/claim/claims/references/citations/metadata.ipc/metadata.cpc`；当前本地引擎对摘要、权利要求、引证使用记录文本范围，不宣称已做语义字段识别。
- 不提供 `records` 时，每个获准 UTF-8 文本文件作为一条记录；多文档文件必须提供真实字符范围，不能跨记录拼接证据。
- PDF 先由环境工具提取文本到 `/app/work/extracted/`，记录路径写 `extracted/...`，并保持页边界。OCR 只是提取假设。
- `access_class=red` 拒绝本地检索与留存；`yellow` 只保存许可允许的字段并记录限制。

## 3. 稳定去重，不做同族猜测

依次使用：规范公开号/授权号 → DOI → 非专利精确规范标题 → 来源路径与范围。专利不按相似标题合并；共同申请人、共同关键词或引证也不是同一文献的充分条件。

每个合并组保存 `basis`、保留候选、全部来源文档 ID/路径、冲突字段和理由。冲突不仅检查标题与文献类型，也检查同一 DOI/号码下不同来源的元数据值；主候选保留首个来源值，但冲突值必须在 `dedup_report.conflicts` 中可见。同族分析独立进行：简单族、扩展族、观察链接必须分开，观察链接的完整性始终为 `observed_only`。

## 4. 双向证据回链

本地引擎为每次命中生成：查询 → 候选 → 证据 → 原文件 SHA-256 → 字符区间。审计同时检查反向链接：

- 有命中的查询必须列出候选；
- 候选必须列出全部命中查询；
- 带 `candidate_id`/`query_id` 的证据必须进入对应列表；
- 证据声明的候选与查询必须存在，且该候选必须出现在同一查询的候选列表中；
- 候选 `provenance` 必须存在于输入清单且哈希一致；
- 重复引文可以存在，但每条证据必须有能精确复现的字符区间。

## 5. 遗漏不是空结果

零命中只说明“该来源 + 该检索式 + 该字段 + 该日期”没有命中。必须记录覆盖边界，并检查同义词、分类号、引证、未查库、语言、时间和权限缺口。失败、未执行、缺材料分别记录，不能改成 `empty`。

`coverage_matrix` 逐行列出覆盖义务、成功查询、候选、纳入/排除/待定、证据、遗漏和下一步。必需覆盖无成功查询时，最终结果必须是 `partial`。可选探针零命中可以保留为 `accepted_empty`，但仍展示召回风险。

遗漏状态只使用 `open`、`accepted_empty`、`resolved`。`resolved` 必须有非空 `resolution` 和至少一个 `followup_query_ids`；后续查询必须存在且实际 outcome 为 `hits` 或 `empty`，不能把 `not_run`、限流或权限失败当成关闭依据。必需覆盖仍有 `open` 遗漏时保持 `partial`。

## 6. 人工筛选与排序

号码命中、关键词命中、分类号命中都不自动等于相关。Agent 必须按案例标准填写 `screening.decision=include/exclude/uncertain` 与理由；排除也保留候选和证据。排序只能使用已记录因子（如互补查询覆盖、独立来源数、技术概念覆盖、证据强度），不得伪造数值分数。再次执行 `merge` 会按 `document_id`/`duplicate_group` 保留已填写的人工筛选、相关性和排序，并合并不同规格的覆盖定义；候选或证据 ID 与保留的外部记录冲突时，脚本确定性追加 `-Rnn` 并同步全部回链。任何 `access_class=red` 的记录都在检索前拒绝，不读取、命中或留存其内容。

## 7. 完成标准

`ok` 表示声明范围内的查询、候选、证据、回链、去重和必需覆盖通过自动审计；不表示全球文献穷尽、专利族完整、当前法律状态已知或保护范围等同。任何未核验的当前官方状态保持 `unknown`，并明确需要人工复核的具体来源和字段。
