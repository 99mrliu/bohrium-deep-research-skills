# 判据语义与闸门规则

## 1. 先编译问题，再阅读候选

从实际 `case.json`、`task.md` 和用户限制中提取研究对象/人群、干预或暴露、方法或研究设计、结局、时间范围及显性排除条件。输出 `criterion_set`，每个必需 facet 写清可观察的 match / mismatch 条件。不得自行添加年份、语言、期刊级别、样本量或研究设计限制。

`required_facets` 只能使用 `population`、`intervention`、`method`、`outcome`、`timeframe`。重复的合法 facet 只计一次；非法项会登记为判据缺陷，使已提供判定保持 pending 和 partial。某一维度不受限时不要列为必需，并在记录中设为 `not_applicable`。查询串只是候选快照的 provenance，不是纳排标准。

## 2. 四种 facet 状态

- `match`：当前题录明确满足该判据，必须附本条 `title` 或 `abstract` 中的逐字 `quote` 与字段名。
- `mismatch`：当前题录明确陈述与判据不相容，必须附逐字证据；近似词、缺少某词或 Agent 推断不等于 mismatch。
- `unknown`：题录未提供足以判断的信息。不能将“摘要未报告”改写为“研究未实施”。
- `not_applicable`：此维度不受问题约束，或另一条明确 mismatch 已足以决定排除；它不能被用来掩盖本可判断的必需条件。

证据校验仅确认引文来自对应记录；`note` 必须另写语义映射，防止引文真实但解释错误。不要使用其他论文、外部常识或输入夹具的说明替代本条证据。

## 3. 标签由规则计算，不由自报标签决定

按以下优先顺序处理：

1. `match` / `mismatch` 缺少逐字证据，或触发的排除规则没有逐字证据：`pending(evidence_defect)`，保留缺陷并进入复核队列。
2. 必需 facet 出现 `mismatch` 或显性排除被触发：`exclude`。`none` 不能覆盖已匹配的必需条件；若 `none` 与至少一个必需 match 并存且没有明确 mismatch，改为 `pending(contradictory_relevance_claim)`。
3. 相关性为 `unclear`、任一必需 facet 为 `unknown`，或排除状态不清：`pending`。
4. `direct` 且全部必需 facet 均为 `match`：`keep`。
5. `indirect` 且至少一个必需 facet 为 `match`、其余必需维度有明确的非直接适用说明：`keep`，用途必须标成间接证据；不得冒充核心直接证据。
6. 其他情况：`pending`。

因此，缺失摘要通常扩大 pending 而不是制造 exclude；明确的人群或设计冲突则保留可核对的排除理由。Pending 是本轮筛选的已完成状态，不等于运行 partial；只有未评估、证据缺陷、无效判据或契约字段无法产出才使运行状态为 partial。没有有效必需 facet 时，不产生 keep/exclude。

## 4. 排序与复核队列

排序只服务初筛：keep（direct 先于 indirect）→ pending → exclude；组内依次比较必需条件匹配数、证据支持置信度、稳定记录 ID。它不是研究质量评分。每条 exclude 仍保留在输出中，禁止静默删除。

只有实际输入明确要求 top-k 时才截断：只从 keep 中取前 k 条，direct 始终先于 indirect；没有 k 就不截断，负 k 钳为 0。`k_policy` 记录请求值、有效值、来源和未填槽位；每条 `top_k` 回链总体排名及支持条件的原文证据。不得用 pending 填补空位，也不得把置信度解释为准确率。

复核队列记录 `not_assessed`、`evidence_defect`、`insufficient_bibliographic_evidence` 和未获判据支持的相关性主张。对不同意见，回到同一 facet 列出支持与反对引文；无法在题录内解决时保留 pending，不宣称已经完成人工裁定。

## 5. 重复、版本与冲突

第一套 Skill 的重心不是版本排序，但不能让重复记录消失：每个输入位置都有唯一 `record_id`，相同来源 ID 的后续实例使用 `~2` 等后缀并保留 `source_record_id`。若摘要与元数据冲突，不修改原始字段；在 rationale / uncertainty 中说明，并降低终端标签的确定性。预印本和正式版本是否属于同一研究，需 DOI、标题、作者或输入显式关系支持，不能只凭相似标题合并。

## 6. 完成与遗漏声明

结果始终覆盖有限快照中的每条记录，包含来源路径、输入位置、元数据原样副本、逐 facet 依据、复核队列和变更记录。遗漏声明只能说明未进行快照外检索；不可声称数据库级召回、全文核验或人类双人筛选。接口、权限或全文不可用时，仍先交付所有候选的 pending partial，并准确列出未完成部分。
