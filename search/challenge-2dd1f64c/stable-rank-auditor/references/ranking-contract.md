# 可复算排序、版本家族与稳定性契约

## 1.  Rating 不是真值

Agent 根据实际研究问题与题录，为每条记录提供 `relevance`、`evidence_role`、五个 0–3 维度、排除理由、题录引文和自然语言 rationale。0 表示与该优先级维度不相符或没有可用支持，3 表示高度匹配且题录支持充分；中间值必须能在 rationale 中解释。它是透明启发式优先级，不是研究质量、效应大小或已验证标注准确率。

五维语义：

- `question`：整体研究问题与直接证据用途的吻合度；
- `population`：研究对象、人群、样本与限定条件；
- `method`：方法、干预/暴露、比较与研究设计；
- `outcome`：目标结局或评价任务；
- `reporting`：标题/摘要支持当前判断的完整程度，不是期刊声誉。

标签只由相关性和明确排除理由确定：direct/indirect → keep，unclear → pending，none 或明确 exclusion_reason → exclude。重复版本另作为 duplicate_version 排除出独立 top-k，但保留原相关性。

## 2. 权重和分数

默认权重为 question 0.35、population 0.20、method 0.20、outcome 0.15、reporting 0.10；只在用户或任务给出其他优先级时修改，并写入 ratings 文件。脚本把权重归一化。每个记录的基础分为：

$$100 \times \frac{\sum_d w_d x_d}{3\sum_d w_d}$$

角色修正为：core_evidence 加 0，method_reference 减 5，background 减 10，unassigned 加 0。最终分保留 6 位小数。该角色修正体现本轮阅读用途，不声称普遍最优，也不允许把间接方法文献解释为直接核心证据。

## 3. 完整排序、k 与平局

排序类别固定为：keep/direct → keep/indirect → pending → 其他 exclude → duplicate_version。类别内按最终分降序、reporting 降序、元数据完整度降序、record_id 升序。平局块由相同排序类别和最终分定义，即使已通过后续键打破顺序仍完整展示；不得悄悄加入随机扰动。

`k` 优先复制用户/任务明确值；无指定时才使用默认 3，并在 `k_policy.source` 如实注明。top-k 仅从 keep 的独立代表中选取，pending 不被塞入核心短名单。完整 ranking 始终保留所有输入记录。可保留记录不足时，top-k 缩短并报告 unfilled_slots，不复制条目凑数。

## 4. 版本家族

Agent 可用 DOI、标题、作者、摘要、输入显式关系识别 `families`，并指定 canonical_record_id。关系字段必须写实际依据。相同规范化 DOI 的非显式记录会由脚本组成候选家族；仅标题相似不得自动合并。

未指定 canonical 时，确定性选择顺序为：正式发表/期刊 > accepted > preprint > unknown，再比较元数据完整度、输入顺序和 record_id。正式版本并不因此获得额外相关性分。每个非 canonical 版本仍出现在 screened_records 和完整 ranking，标为 duplicate_version，不能当成第二项独立证据占据 top-k。家庭关系不充分时不得强行合并，应保留 singleton 并说明。

## 5. 五情景敏感性

固定标签与 canonical 代表，对五个维度分别执行一次“删除该维并将剩余权重归一化”的重算。每个情景输出新的 top-k、完整 keep 顺序、相对 baseline 的 added/dropped 和 changed。`top_k_stability_ratio` 是 top-k 完全不变的情景数除以 5。

该比率只刻画当前评分向量对指定权重扰动的敏感性；不是准确率、统计置信区间或模型重复运行的一致率。若 top-k 改变，相关记录进入 review_queue，复核其维度证据和任务优先级，而不是自动选择一个更有利的权重情景。

## 6. 复核队列和审计

队列包含 pending、未评分、引文缺失/无效、敏感性影响项，以及距 top-k 边界不超过 5 分的未入选 keep 项。复核之后必须更新 ratings 并重跑，不可直接手改 result 分数。

输出 priority_audit.md 列出完整排序、分数、家族/版本、平局块和理由。审计命令重新计算所有分数并检查候选身份、覆盖、连续 rank、引文和契约字段。重复运行同一 case 与 ratings 应得到逐字节一致的 result.json 和 priority_audit.md；路径、时间戳和随机数不进入结果。
