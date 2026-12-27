# 判据、证据、冲突与排序语义

## 1. 先编译问题，再阅读候选

从实际 `case.json`、`task.md` 和用户限制提取人群、干预/暴露、方法/设计、结局、时间范围及显性排除条件。`required_facets` 只能含 `population`、`intervention`、`method`、`outcome`、`timeframe`。不受限的维度不列为必需，并在记录中设为 `not_applicable`。不得添加未声明的年份、语言、期刊级别、样本量或设计限制；查询词不是纳排标准。

## 2. facet 状态与证据

- `match`：题录明确满足判据，必须附本条 title/abstract 的逐字引文。
- `mismatch`：题录明确陈述与判据不相容，必须附逐字引文；近似词或缺少某词不等于 mismatch。
- `unknown`：信息不足；不能把“摘要未报告”改成“研究未实施”。
- `not_applicable`：维度不受限，或已有明确 mismatch 足以决定排除；不能用来掩盖本可判断的必需条件。

脚本只验证引文存在性和字符偏移，不验证语义映射。`note` 必须独立说明为何该引文支持状态；不得用其他论文、外部常识或夹具说明替代本条证据。

## 3. 标签计算顺序

1. match/mismatch 无有效引文、触发排除无引文、冲突证据无效：`pending(evidence_defect)`。
2. 任一冲突 `unresolved=true`：`pending(unresolved_conflict)`，即使其他条件倾向 exclude。
3. 没有受支持的必需 facet：`pending(no_required_facets_defined)`，防止空判据产生 vacuous direct。
4. 必需 facet mismatch 或显性排除触发：`exclude`。
5. relevance=unclear、任一必需 facet unknown、排除状态不清：`pending`。
6. relevance=none：若与已匹配必需条件矛盾则 `pending(contradictory_relevance_claim)`，否则 `exclude`。
7. direct 且全部必需 facet match：`keep`。
8. indirect 且至少一个必需 facet match，其余条件有明确非直接适用说明：`keep`，用途为间接证据。
9. 其他情况：`pending`。

Pending 是本轮已完成的筛选状态，不等于运行失败；未评估、证据缺陷、未决冲突、版本族/判定校验缺陷或契约字段无法产出使运行状态为 partial。

## 4. 冲突与不确定性

冲突记录必须包含 `issue`、`supporting_evidence`、`opposing_evidence`、`resolution`、`unresolved`。支持和反对引文都来自当前题录；标题与摘要冲突、元数据与摘要冲突、重复导出意见冲突均保留原文，不静默改写。不能在题录内解决时保持 pending，并进入复核队列。置信度是 Agent 的语义判断，不是经校准的概率，不能覆盖证据缺陷。

## 5. 版本族与重复导出

显式家族需提供至少两个不同已知 record_id、canonical_record_id、relation 和非空 basis。不得只凭相似标题合并。脚本另识别规范化 DOI 与规范化标题完全相同的导出；该规则不推断摘要相似性。

代表选择依次考虑：语义标签、relevance、必需条件匹配数、发表阶段、元数据完整度、record_id。发表阶段中正式发表/期刊 > 接受 > 未知 > 预印本/审稿中。所有导出保留在原结果中，`screening_label` 和 `screening_decision_basis` 保留版本合并前的筛选判断；非代表为 `duplicate_version`，不占独立 top-k 名额。

## 6. 可解释稳定排序

类别顺序固定为 keep/direct、keep/indirect、pending、exclude、duplicate_version。优先级分数为：

`100 * Σ(match=2, unknown=1, mismatch/not_applicable=0) / (2 * 必需 facet 数)`

必需 facet 等权，不引入隐藏主题、期刊或年份偏好。同分依次比较：必需条件匹配数降序、置信度降序、必需证据覆盖率降序、record_id 升序。每个平局组公开成员与比较顺序。该分数只服务初筛关注顺序，不是研究质量、效应量或准确率。

k 从实际案例的 requested_top_k/top_k/k 读取，其次读取 assessments.k；都没有则 k=0。top-k 只取 canonical keep，超量钳制并记录未填名额。留一必需 facet 的敏感性分析固定标签与版本族，只重算优先级；无非空 k 时比率为 null。

## 7. 复核、完成与遗漏

复核队列包含未评估、证据缺陷、信息不足、未决冲突、矛盾主张、版本代表变化、top-k 敏感性变化及截断线 5 分内的候选。结果覆盖有限快照每条记录，保留来源路径、输入位置、原元数据、逐 facet 证据和变更记录。不得声称数据库级召回、全文核验或人类双人筛选；接口、权限或全文不可用时先交付可复核的 partial。
