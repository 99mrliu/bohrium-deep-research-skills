# SYNTHETIC / 合成示例：主张—证据审查报告

> 合成示例，非正式结果；所有论文、引文和结论均为虚构。

- case_id: `synthetic-claim-map-001`
- status: **complete**
- findings: **3**（confirmed 3；pending_review 0）

## 审查结论摘要

合成审查完成31个块和六分面。核心摘要的因果、疾病预防及全成人表述超出观察性12周CRP证据；adherence承诺缺少方法和结果交付；讨论把CRP下降且CI跨零误述为显著升高。P002的CRP变化及CI承诺已完整交付。明确假设、他人观点、预期对照和作者局限均单独建模，未直接报为缺陷。

## Findings

### F001 — major / evidence_gap / confirmed

- facet: `reasoning`
- sentence location: S001-B00005, S001, abstract
- verbatim quote: “The treatment reduced systemic inflammation and prevents disease in all adults.”
- reason: 方法只有单中心观察性暴露和12周CRP，未收集疾病终点；结果CI跨零。由样本内biomarker到因果、临床预防及全成人存在三重跨越，局限章节也明确不承认这些强结论。
- linked claims: C001
- linked evidence: L001, L002, L003
- linked promises: none
- severity rationale: conclusion impact=high; reasoning break=high; repairability=easy. 该句是摘要核心结论且包含因果、预防和普遍外推，断裂高；可通过删除未支撑强结论并回到实际biomarker结果修复，无需把新数据伪装成已有数据。
- revision target: “The treatment reduced systemic inflammation and prevents disease in all adults.”
- action: downscope：将因果/预防/全成人结论改为观察性样本内CRP描述并保留不确定性。
- verification blocks: S001-B00005, S001-B00012, S001-B00016, S001-B00019
- replacement text: “Among treated participants aged 60–65 years, mean CRP changed by -0.4 mg/L (95% CI -0.9 to 0.1) over 12 weeks; this observational biomarker study did not evaluate disease prevention.”
- required evidence: 若要保留疾病预防或全成人结论，需相应临床终点、因果设计和外部效度证据；当前材料未提供。
- completion test: 替换句明确60–65岁治疗组、12周、CRP和CI，不再声称显著降低、因果、预防或全成人，并与结果B19及方法B16一致。

### F002 — major / evidence_gap / confirmed

- facet: `method_design`
- sentence location: S001-B00009, S001, introduction
- verbatim quote: “We will analyze adherence as a predictor of CRP change.”
- reason: 承诺矩阵P001要求method和result；全部已读方法块只说明暴露、CRP及变化计算，结果只交付CRP变化，均未出现adherence测量、预测模型或结果，因此承诺未交付。
- linked claims: none
- linked evidence: none
- linked promises: P001
- severity rationale: conclusion impact=medium; reasoning break=high; repairability=hard. 缺失的是明确承诺的完整分析链，影响研究问题完整性；若保留该承诺，需已有或可获得的adherence数据及方法、结果双重交付，不能靠措辞假装完成。
- revision target: “We will analyze adherence as a predictor of CRP change.”
- action: 二选一：补充adherence测量与预测方法及对应结果；若没有数据，删除该分析承诺并把它列为未测试问题。
- verification blocks: S001-B00009, S001-B00012, S001-B00015, S001-B00016, S001-B00019
- replacement text: “Adherence was not analyzed in this study; its relationship with CRP change remains untested.”
- required evidence: 若保留原承诺，需给出adherence定义和测量、缺失处理、预测模型及带不确定性的CRP变化结果。
- completion test: 承诺矩阵P001的method与result均有有效块交付，或引言不再承诺该分析且正文明确其未测试；不得只在讨论中重复承诺。

### F003 — major / fact_error / confirmed

- facet: `fact_check`
- sentence location: S001-B00024, S001, discussion
- verbatim quote: “CRP increased significantly during treatment.”
- reason: 结果和Table 1均报告5.0降至4.6 mg/L、变化-0.4 mg/L，95% CI -0.9到0.1；讨论句把下降写成上升，并把跨零区间写成显著，与本文结果直接冲突。
- linked claims: C006
- linked evidence: L006
- linked promises: none
- severity rationale: conclusion impact=high; reasoning break=high; repairability=easy. 讨论对主要终点的方向和统计含义均作相反陈述，直接影响结果解释；已有结果足以逐句纠正，因此不是critical。
- revision target: “CRP increased significantly during treatment.”
- action: 按结果纠正变化方向，并删除与跨零CI冲突的显著性断言。
- verification blocks: S001-B00018, S001-B00019, S001-B00024
- replacement text: “Mean CRP decreased from 5.0 to 4.6 mg/L, but the 95% CI for the within-person change (-0.9 to 0.1 mg/L) included zero.”
- completion test: 讨论与B18、B19及Table 1的数值方向一致，且不再把包含零的95% CI称为显著升高。

## 跨章节主张—证据图谱

核心作者主张必须连接 supports、qualifies 或 pending_review；cited_view/hypothesis/limitation/control_expectation 不直接构成作者缺陷。

| claim | type / strength | scope and qualifiers | relations | cross-section |
|---|---|---|---|---|
| C001 | author_assertion / preventive | all adults; no time or clinical endpoint restriction stated for the prevention claim | qualifies:E001, qualifies:E002, qualifies:E003 | yes |
| C002 | cited_view / associational | a prior commentary; may mediate | supports:E004 | yes |
| C003 | hypothesis / associational | study hypothesis; without assuming that this hypothesis had already been proven | NONE | no |
| C004 | control_expectation / unspecified | observational comparison group design; not an observed result | NONE | no |
| C005 | author_assertion / descriptive | treated participants; baseline to week 12; mean within-person change; 95% CI -0.9 to 0.1 | supports:E001 | no |
| C006 | author_assertion / descriptive | during treatment; significantly | contradicts:E001 | yes |
| C007 | limitation / unspecified | single-center observational study of adults aged 60–65 years; cannot establish causality; cannot generalize to all adults | NONE | no |
| C008 | limitation / unspecified | 12-week biomarker measurements; cannot establish disease prevention | NONE | no |
| C009 | hypothesis / unspecified | clinical disease-prevention hypothesis; motivate, but do not establish | qualifies:E001 | yes |

### Adversarial Grill（不是 finding 列表）

- **C001**:
  - [not_resisted] 临床疾病预防是否由实际终点直接检验？ → 方法明确未收集临床疾病终点，只有CRP，因此未抵御。
  - [not_resisted] 观察性暴露比较能否排除混杂并支持治疗导致变化？ → 方法明确没有随机分配，也未给出足以确立因果的分析，因此未抵御。
  - [not_resisted] 所有成人的普遍性是否由抽样和随访范围支持？ → 仅有单中心60–65岁成人与12周数据，不能抵御全成人外推挑战。
  - [resisted] 是否至少直接测量了某种炎症biomarker，而不是完全无测量？ → 结果直接报告CRP从5.0到4.6 mg/L及变化置信区间；这一窄范围测量挑战被抵御，但不推出显著因果或预防。

## 推理链审计

每条核心作者主张都必须有前提链和范围/强度迁移裁决；强主张还必须有桥接假设与替代解释。缺口只有链接到 confirmed finding 才算已报告。

| chain | claim | premises | assumptions | alternatives | transfer | verdict | findings |
|---|---|---|---|---|---|---|---|
| R001 | C001 | L001, L002, L003 | A001=refuted; A002=unresolved; A003=refuted | X001=open; X002=open | causal, endpoint, population / unjustified | unsupported | F001 |
| R002 | C005 | L004 | none | none | none / justified | adequate | none |

### R001 — C001

- summary: 前提只支持样本内CRP描述；因果、预防和全成人三项迁移均未闭合。
- assumption A001 [refuted]: 12周CRP变化可以作为疾病预防的替代终点。；basis=L002
- assumption A002 [unresolved]: 既有治疗暴露的比较足以识别治疗对CRP的因果效应。；basis=L003
- assumption A003 [refuted]: 单中心60–65岁样本可外推到所有成人。；basis=L003
- alternative X001 [open]: 自然病程、回归均值或共同干预可能解释CRP变化，而非治疗效应。；exclusion=材料未报告随机化或足以排除这些替代解释的调整。；basis=L003
- alternative X002 [open]: CRP变化可能只反映短期biomarker波动，并不对应疾病被预防。；exclusion=没有临床疾病终点，无法排除这一解释。；basis=L001, L002
- scope/strength transfer [unjustified]: causal, endpoint, population — 观察性短程biomarker结果未提供因果识别、临床终点或外部效度依据。

### R002 — C005

- summary: 描述性主张由同范围结果直接支撑，不发生强度或范围迁移。
- scope/strength transfer [justified]: none — 主张保留治疗组、12周、个体内均值变化和95% CI，与结果同范围。

## 承诺—交付矩阵

| promise | required | delivered | missing | status | findings |
|---|---|---|---|---|---|
| P001 | method, result | none | method, result | undelivered | F002 |
| P002 | method, result | method, result | none | delivered | none |

## 六分面与跨章节覆盖

| facet | status | notes |
|---|---|---|
| 事实核验 (`fact_check`) | issues_found | F003：讨论方向和显著性与结果直接冲突。 |
| 引用支持 (`citation_support`) | checked_clean | 所供合成来源支持带may的转述；范围仅限材料内部，未声称外部事实已核。 |
| 方法设计 (`method_design`) | issues_found | F002为adherence承诺无方法/结果交付；观察设计本身未单列为缺陷。 |
| 统计报告 (`statistical_report`) | checked_clean | 方法、结果及保守讨论中的点估计与95% CI口径一致；未重算原始数据。F003的相反显著性表述归入事实核验。 |
| 论证链 (`reasoning`) | issues_found | F001：从观察性biomarker到因果、预防、全成人的推理链断裂。 |
| 学术规范 (`academic_norms`) | checked_clean | 假设、预期对照与局限均有清楚角色标记；本示例无查重或学术不端判断。 |

| cross-section check | status | notes |
|---|---|---|
| abstract_vs_body | issues_found | 摘要的因果、预防、全成人强于方法、结果和局限，见F001。 |
| introduction_promises_vs_delivery | issues_found | P001 undelivered，见F002；P002 delivered，不报缺陷。 |
| methods_vs_results | issues_found | CRP方法和结果口径一致；引言承诺的adherence在两端均无交付，作为跨章节缺口登记。 |
| results_vs_discussion | issues_found | B23和B25保守且一致；B24方向和显著性相反，见F003。 |
| figures_tables_vs_text | issues_found | Table 1文本与结果一致，但与讨论的显著升高冲突，见F003。 |
| limitations_vs_claim_scope | issues_found | 讨论和局限承认边界，摘要未保留这些必要边界，见F001；局限句本身不报缺陷。 |

Chunks read: **1/1**。

### 章节登记

- abstract: reviewed — 比较设计、年龄、biomarker与强预防结论。
- introduction: reviewed — 区分转述和假设；登记两条分析承诺。
- methods: reviewed — 核查观察设计、CRP测量、预期对照、CI方法和无临床终点。
- results: reviewed — 核查CRP方向、变化、CI和Table 1文本。
- discussion: reviewed — 区分保守描述、错误方向句和未确立的预防假设。
- limitations: reviewed — 局限明确，不将承认局限本身报为缺陷；用于检验摘要是否越界。
- conclusion: not_applicable — 没有独立Conclusion章节；讨论末句承担保守解释，已审查，未虚构缺失章节问题。
- references: reviewed — 只核查所供合成参考文本与文内转述的一致性，不作外部检索声明。

## Sources

| source | path | extraction | detail |
|---|---|---|---|
| S001 | manuscript.md | extracted | UTF-8 read with replacement for invalid bytes |

## Validation / pending limits

无结构校验错误。无错误不等于科学结论为真。

## Uncertainty

- SYNTHETIC / 合成示例：所有数据、论文和引用均虚构；未进行外部文献检索，引用支持仅针对所供合成文本内部的一致性。

## Change log

- prepared source blocks and honest partial
- validated claim graph, promise deliveries, finding quotes and revisions
- rendered report and machine-readable matrices
- 逐块完成31/31块覆盖和六分面检查。
- 建立9条分类主张、7条证据边及2条承诺；核心C001和C005均有合法关系。
- 对C001执行4项Grill，其中biomarker已被直接测量的窄挑战标记resisted且未报finding。
- 仅确认F001–F003三个有原文和图谱依据的问题；未把C002/C003/C004/C007/C008/C009直接报为作者缺陷。
