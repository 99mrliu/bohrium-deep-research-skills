# 裁决与质量门规则

## 标签和独立性

`low` 是有原文支持的低风险判断；`some_concerns` 是具体但尚未达到严重的疑点；`high` 是
与结论解释直接相关的严重问题；`insufficient_evidence` 是无法判断；`not_reported` 是在指定
范围未找到报告；`not_applicable` 只用于有设计依据的不适用。缺失报告不自动变成高风险。

独立性是过程属性：两个通道必须分别生成原始评价，B 不得读取 A 的内容。模型第二通道必须
明确标为模型，不得宣称人类双人评审。若两个 reviewer_id 相同、independence 说明相互看过，
或只有一份文件，独立性质量门不通过。即使两个通道一致，也只能说明重复性，不说明真实性。

## 比较指标

对同一 `(document_id,item_id)` 且两侧均有标签的条目，观察一致率为
`agree / paired`。Cohen's kappa 为 `(observed - expected) / (1 - expected)`，其中 expected
由两侧标签边际分布计算；若没有成对条目或 `expected=1`，kappa 为 `null`。同时报告配对数、
标签分布和证据引用重叠，避免只报一个百分比。指标不用于加权风险等级。

## 裁决优先级

1. 标签一致且证据/理由齐全：保留共识，但仍接受证据门检查。
2. 标签不一致或单侧缺失：必须重新查看实际来源，记录 final_label、理由和证据；不得取均值、
   按字母顺序或默认采用某一侧。
3. 争议无法由现有材料解决：`insufficient_evidence` 是合法 final_label，但必须记录争议与
   查看范围；没有 decision 则 `unresolved`，不是共识。
4. 修改任何一侧标签、证据或理由：追加审计记录，保留原始输入。

## 最终风险与状态

每篇文档排除 `not_applicable` 后，任一 `high` → `high`；否则任一 `some_concerns` →
`some_concerns`；否则任一未知/未报告 → `insufficient_evidence`；只有全部适用项为 `low`
才为 `low`。没有条目则为未知。多篇文档保留逐篇值；契约强制单值时采用最高风险并说明。

质量门：`independent_reviews`、`core_coverage`、`evidence_complete`、`all_disagreements_resolved`、
`search_documented`、`contract_fields_handled`。核心覆盖分别对 A、B 计算，任一通道漏项即失败，
不能用两人的并集补齐。任何关键门失败或存在未解决分歧，状态为
`partial`；输入/比较/裁决文件无法读取或没有可用评价时为 `failed`。状态描述交付完整性，
不是论文质量本身。
