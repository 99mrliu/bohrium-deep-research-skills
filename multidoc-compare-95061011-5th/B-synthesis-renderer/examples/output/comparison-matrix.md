# 多文档共同字段比较：synthetic-renderer-demo-001

> 本文件是 Agent 语义记录的离线渲染，不是来源抽取结果；不执行自动池化、跨条件数值平均或新定量结论。

- 状态：**成功**
- 单元格状态：`reported` / `not_reported` / `unclear`。未报告不写作 0，不可比不强制排序。
- 证据编号可跳转到 `comparison.html` 中同 ID 的原生 details 证据卡。

## 共同字段矩阵

| 字段 | SYNTHETIC A — B700 biochar for methylene blue adsorption (`DOC-A`) | SYNTHETIC B — Concentration response of B700 biochar (`DOC-B`) | SYNTHETIC C — B700 biochar for rhodamine B adsorption (`DOC-C`) |
|---|---|---|---|
| 研究对象 | **已报告**：B700 生物炭对水溶液中 methylene blue 的批次吸附去除。<br>[E0001](comparison.html#E0001) | **已报告**：B700 生物炭对 methylene blue 的批次吸附及初始浓度响应。<br>[E0008](comparison.html#E0008) | **已报告**：B700 生物炭对水中 rhodamine B 的批次吸附去除。<br>[E0015](comparison.html#E0015) |
| 数据来源 | **已报告**：同一合成松木锯末批次，700 °C 热解；作者三次重复测量。<br>[E0002](comparison.html#E0002) | **已报告**：另一合成松木锯末批次，700 °C 制备；作者三次重复批次测量。<br>[E0009](comparison.html#E0009) | **已报告**：合成松木锯末批次 C，700 °C 热解；作者三次重复测量。<br>[E0016](comparison.html#E0016) |
| 方法 | **已报告**：批次吸附实验，比较 50 与 100 mg/L 初始浓度系列。<br>[E0003](comparison.html#E0003) | **已报告**：批次水溶液吸附，50 与 100 mg/L 初始浓度系列。<br>[E0010](comparison.html#E0010) | **已报告**：rhodamine B 批次吸附实验；未与 methylene blue 做直接比较。<br>[E0017](comparison.html#E0017) |
| 实验条件 | **已报告**：50 mg/L；1 g/L；120 min；pH 7；150 rpm。<br>[E0004](comparison.html#E0004) | **已报告**：50/100 mg/L；1 g/L；120 min；pH 10；400 rpm。<br>[E0011](comparison.html#E0011) | **已报告**：50 mg/L rhodamine B；1 g/L；120 min；pH 7；150 rpm。<br>[E0018](comparison.html#E0018) |
| 评价指标 | **已报告**：Removal efficiency = 100 × (C0 − Ct) / C0，单位 %；50 mg/L 基线为 92%。<br>[E0005](comparison.html#E0005) | **已报告**：Removal efficiency = 100 × (C0 − Ct) / C0，单位 %；50/100 mg/L 分别为 70%/76%。<br>[E0012](comparison.html#E0012) | **已报告**：Removal efficiency = 100 × (C0 − Ct) / C0，单位 %；rhodamine B 为 84%。<br>[E0019](comparison.html#E0019) |
| 主要结论 | **已报告**：在 pH 7、150 rpm 下，初始浓度 50→100 mg/L 时去除率 92%→81%，方向为下降。<br>[E0006](comparison.html#E0006) | **已报告**：在 pH 10、400 rpm 下，初始浓度 50→100 mg/L 时去除率 70%→76%，方向为上升。<br>[E0013](comparison.html#E0013) | **已报告**：B700 在所述批次条件下去除 rhodamine B；原文未与 methylene blue 比较。<br>[E0020](comparison.html#E0020) |
| 局限性 | **已报告**：仅一个生物炭批次和一个初始 pH，外推受限。<br>[E0007](comparison.html#E0007) | **已报告**：pH 与搅拌未独立变化，不能把浓度响应单独归因于任一条件。<br>[E0014](comparison.html#E0014) | **未报告**：未报告<br>[E0021](comparison.html#E0021) |

## 六维可比性

### COMP-A-B：DOC-A ↔ DOC-B

**总体：部分可比。** 任务、指标、单位、名义材料、污染物和剂量/时长可比，但 pH 与搅拌不同且未独立变化，故浓度趋势可对照而不能合并为单一数值。

| 维度 | 判断 | 理由 | 原文证据 |
|---|---|---|---|
| 任务 | 可比 | 两者均为 B700 对 methylene blue 的批次吸附及 50→100 mg/L 浓度响应。 | This study investigates methylene blue removal from aqueous solution by B700 biochar in batch adsorption experiments. — `DOC-A` / `p01-para01` / Paper A，Abstract<br>This study examines methylene blue adsorption onto B700 biochar in batch aqueous experiments, with emphasis on the initial concentration response. — `DOC-B` / `p01-para01` / Paper B，Abstract |
| 指标口径 | 可比 | 均使用 100 × (C0 − Ct) / C0 的去除效率。 | Removal efficiency was calculated as 100 × (C0 − Ct) / C0 and reported in percent; the baseline removal efficiency was 92% at 50 mg/L. — `DOC-A` / `p03-para02` / Paper A，Metric<br>Removal efficiency was defined as 100 × (C0 − Ct) / C0 in percent; observed efficiencies were 70% at 50 mg/L and 76% at 100 mg/L. — `DOC-B` / `p03-para02` / Paper B，Metric |
| 单位 | 可比 | 去除效率均以 percent 报告；未做额外换算。 | Removal efficiency was calculated as 100 × (C0 − Ct) / C0 and reported in percent; the baseline removal efficiency was 92% at 50 mg/L. — `DOC-A` / `p03-para02` / Paper A，Metric<br>Removal efficiency was defined as 100 × (C0 − Ct) / C0 in percent; observed efficiencies were 70% at 50 mg/L and 76% at 100 mg/L. — `DOC-B` / `p03-para02` / Paper B，Metric |
| 材料 | 可比 | 均为 700 °C 松木生物炭 B700，但批次不同；材料名义可比不等于批次完全相同。 | B700 biochar was prepared from the same synthetic pine sawdust batch by pyrolysis at 700 °C, and all measurements were generated in triplicate by the authors. — `DOC-A` / `p02-para01` / Paper A，Materials and data<br>The B700 biochar was produced from a separate synthetic pine sawdust batch at 700 °C, and triplicate batch measurements were recorded by the authors. — `DOC-B` / `p02-para01` / Paper B，Materials and data |
| 污染物 | 可比 | 两篇目标污染物均为 methylene blue。 | This study investigates methylene blue removal from aqueous solution by B700 biochar in batch adsorption experiments. — `DOC-A` / `p01-para01` / Paper A，Abstract<br>This study examines methylene blue adsorption onto B700 biochar in batch aqueous experiments, with emphasis on the initial concentration response. — `DOC-B` / `p01-para01` / Paper B，Abstract |
| 预算/剂量/时长 | 可比 | 剂量 1 g/L 与接触 120 min 相同；pH/搅拌差异另在条件解释中保留。 | The baseline adsorption test used an initial methylene blue concentration of 50 mg/L, a biochar dose of 1 g/L, 120 min contact time, pH 7, and agitation at 150 rpm. — `DOC-A` / `p03-para01` / Paper A，Conditions<br>The concentration series used 50 and 100 mg/L methylene blue, a biochar dose of 1 g/L, 120 min contact time, pH 10, and agitation at 400 rpm. — `DOC-B` / `p03-para01` / Paper B，Conditions |

### COMP-A-C：DOC-A ↔ DOC-C

**总体：不可比。** 虽然公式、单位、材料和预算名义一致，目标污染物不同且 DOC-C 明确未做跨污染物比较，因此整体定量不可比。

| 维度 | 判断 | 理由 | 原文证据 |
|---|---|---|---|
| 任务 | 可比 | 均为 B700 的批次吸附去除任务。 | This study investigates methylene blue removal from aqueous solution by B700 biochar in batch adsorption experiments. — `DOC-A` / `p01-para01` / Paper A，Abstract<br>This study evaluates rhodamine B removal from water using B700 biochar in batch adsorption experiments. — `DOC-C` / `p01-para01` / Paper C，Abstract |
| 指标口径 | 可比 | 两者定义相同的去除效率公式。 | Removal efficiency was calculated as 100 × (C0 − Ct) / C0 and reported in percent; the baseline removal efficiency was 92% at 50 mg/L. — `DOC-A` / `p03-para02` / Paper A，Metric<br>Removal efficiency was calculated as 100 × (C0 − Ct) / C0 and expressed in percent; rhodamine B removal efficiency was 84%. — `DOC-C` / `p03-para02` / Paper C，Metric |
| 单位 | 可比 | 单位均为 percent。 | Removal efficiency was calculated as 100 × (C0 − Ct) / C0 and reported in percent; the baseline removal efficiency was 92% at 50 mg/L. — `DOC-A` / `p03-para02` / Paper A，Metric<br>Removal efficiency was calculated as 100 × (C0 − Ct) / C0 and expressed in percent; rhodamine B removal efficiency was 84%. — `DOC-C` / `p03-para02` / Paper C，Metric |
| 材料 | 可比 | 均为 700 °C B700 松木生物炭，但具体批次标识不同。 | B700 biochar was prepared from the same synthetic pine sawdust batch by pyrolysis at 700 °C, and all measurements were generated in triplicate by the authors. — `DOC-A` / `p02-para01` / Paper A，Materials and data<br>The B700 biochar came from the synthetic pine sawdust batch described as batch C and was pyrolyzed at 700 °C; triplicate measurements were recorded by the authors. — `DOC-C` / `p02-para01` / Paper C，Materials and data |
| 污染物 | 不可比 | methylene blue 与 rhodamine B 是不同目标污染物，去除率不可直接比较或池化。 | This study investigates methylene blue removal from aqueous solution by B700 biochar in batch adsorption experiments. — `DOC-A` / `p01-para01` / Paper A，Abstract<br>This study evaluates rhodamine B removal from water using B700 biochar in batch adsorption experiments. — `DOC-C` / `p01-para01` / Paper C，Abstract |
| 预算/剂量/时长 | 可比 | 名义剂量 1 g/L、接触 120 min 相同，但不能抵消污染物差异。 | The baseline adsorption test used an initial methylene blue concentration of 50 mg/L, a biochar dose of 1 g/L, 120 min contact time, pH 7, and agitation at 150 rpm. — `DOC-A` / `p03-para01` / Paper A，Conditions<br>The test used an initial rhodamine B concentration of 50 mg/L, a biochar dose of 1 g/L, 120 min contact time, pH 7, and agitation at 150 rpm. — `DOC-C` / `p03-para01` / Paper C，Conditions |

### COMP-B-C：DOC-B ↔ DOC-C

**总体：不可比。** 目标污染物不同，同时 pH/搅拌条件不同；不存在 DOC-C 的浓度趋势，因此不作跨污染物或趋势定量综合。

| 维度 | 判断 | 理由 | 原文证据 |
|---|---|---|---|
| 任务 | 可比 | 均为 B700 批次吸附去除，但 DOC-B 侧重浓度响应。 | This study examines methylene blue adsorption onto B700 biochar in batch aqueous experiments, with emphasis on the initial concentration response. — `DOC-B` / `p01-para01` / Paper B，Abstract<br>This study evaluates rhodamine B removal from water using B700 biochar in batch adsorption experiments. — `DOC-C` / `p01-para01` / Paper C，Abstract |
| 指标口径 | 可比 | 两者均为同一去除效率公式。 | Removal efficiency was defined as 100 × (C0 − Ct) / C0 in percent; observed efficiencies were 70% at 50 mg/L and 76% at 100 mg/L. — `DOC-B` / `p03-para02` / Paper B，Metric<br>Removal efficiency was calculated as 100 × (C0 − Ct) / C0 and expressed in percent; rhodamine B removal efficiency was 84%. — `DOC-C` / `p03-para02` / Paper C，Metric |
| 单位 | 可比 | 单位均为 percent。 | Removal efficiency was defined as 100 × (C0 − Ct) / C0 in percent; observed efficiencies were 70% at 50 mg/L and 76% at 100 mg/L. — `DOC-B` / `p03-para02` / Paper B，Metric<br>Removal efficiency was calculated as 100 × (C0 − Ct) / C0 and expressed in percent; rhodamine B removal efficiency was 84%. — `DOC-C` / `p03-para02` / Paper C，Metric |
| 材料 | 可比 | 均为 700 °C B700 松木生物炭，批次不同仍予保留。 | The B700 biochar was produced from a separate synthetic pine sawdust batch at 700 °C, and triplicate batch measurements were recorded by the authors. — `DOC-B` / `p02-para01` / Paper B，Materials and data<br>The B700 biochar came from the synthetic pine sawdust batch described as batch C and was pyrolyzed at 700 °C; triplicate measurements were recorded by the authors. — `DOC-C` / `p02-para01` / Paper C，Materials and data |
| 污染物 | 不可比 | methylene blue 与 rhodamine B 不同，不能跨污染物排序。 | This study examines methylene blue adsorption onto B700 biochar in batch aqueous experiments, with emphasis on the initial concentration response. — `DOC-B` / `p01-para01` / Paper B，Abstract<br>This study evaluates rhodamine B removal from water using B700 biochar in batch adsorption experiments. — `DOC-C` / `p01-para01` / Paper C，Abstract |
| 预算/剂量/时长 | 可比 | 剂量与接触时长相称；pH 和搅拌不同，且污染物不同仍主导总体不可比。 | The concentration series used 50 and 100 mg/L methylene blue, a biochar dose of 1 g/L, 120 min contact time, pH 10, and agitation at 400 rpm. — `DOC-B` / `p03-para01` / Paper B，Conditions<br>The test used an initial rhodamine B concentration of 50 mg/L, a biochar dose of 1 g/L, 120 min contact time, pH 7, and agitation at 150 rpm. — `DOC-C` / `p03-para01` / Paper C，Conditions |

## 结论关系卡

### REL-A-B-EFFECT：B700 在各自条件下对 methylene blue 的去除表现

- 论文对：`DOC-A ↔ DOC-B`
- 关系：**一致**
- 判断：两篇均报告非零去除效率，但具体数值只在各自条件下成立，不据此计算平均效果。
- 关系证据：
  - “Removal efficiency was calculated as 100 × (C0 − Ct) / C0 and reported in percent; the baseline removal efficiency was 92% at 50 mg/L.” — `DOC-A` / `p03-para02` / Paper A，Metric
  - “Removal efficiency was defined as 100 × (C0 − Ct) / C0 in percent; observed efficiencies were 70% at 50 mg/L and 76% at 100 mg/L.” — `DOC-B` / `p03-para02` / Paper B，Metric

### REL-A-B-TREND：初始 methylene blue 浓度 50→100 mg/L 时去除效率的方向

- 论文对：`DOC-A ↔ DOC-B`
- 关系：**冲突**
- 判断：DOC-A 报告下降而 DOC-B 报告上升。两篇 pH 和搅拌同时不同，且 DOC-B 明确无法独立归因，故保留冲突而不判定哪篇错误。
- 关系证据：
  - “In the concentration series, increasing the initial methylene blue concentration from 50 to 100 mg/L decreased removal efficiency from 92% to 81% under pH 7 and 150 rpm.” — `DOC-A` / `p04-para01` / Paper A，Conclusion
  - “Under pH 10 and 400 rpm, increasing the initial methylene blue concentration from 50 to 100 mg/L increased removal efficiency from 70% to 76%.” — `DOC-B` / `p04-para01` / Paper B，Conclusion
- 条件差异（other）：pH 7 对 pH 10、150 rpm 对 400 rpm 是已报告的伴随条件差异；材料没有证明它们造成方向冲突，只支持将其列为复核解释边界。
  - “The baseline adsorption test used an initial methylene blue concentration of 50 mg/L, a biochar dose of 1 g/L, 120 min contact time, pH 7, and agitation at 150 rpm.” — `DOC-A` / `p03-para01` / Paper A，Conditions
  - “The concentration series used 50 and 100 mg/L methylene blue, a biochar dose of 1 g/L, 120 min contact time, pH 10, and agitation at 400 rpm.” — `DOC-B` / `p03-para01` / Paper B，Conditions
- 条件差异（other）：DOC-B 的作者明确指出 pH 与搅拌未独立变化，因此不能把趋势归因于其中任一单因素。
  - “The authors note that pH and agitation were not varied independently, preventing attribution of the concentration response to either condition alone.” — `DOC-B` / `p05-para01` / Paper B，Limitations

### REL-A-C：B700 去除效率的跨论文结论关系

- 论文对：`DOC-A ↔ DOC-C`
- 关系：**不可比**
- 判断：目标污染物不同，DOC-C 还明确未与 methylene blue 比较；保留 92% 与 84% 各自语境，不判断高低或求均值。
- 关系证据：
  - “This study investigates methylene blue removal from aqueous solution by B700 biochar in batch adsorption experiments.” — `DOC-A` / `p01-para01` / Paper A，Abstract
  - “The authors conclude that B700 biochar removed rhodamine B under the stated batch condition, without comparing that removal to methylene blue.” — `DOC-C` / `p04-para01` / Paper C，Conclusion
- 条件差异（pollutant）：methylene blue 与 rhodamine B 不同，即使公式和单位一致也不能直接比较去除数值。
  - “This study investigates methylene blue removal from aqueous solution by B700 biochar in batch adsorption experiments.” — `DOC-A` / `p01-para01` / Paper A，Abstract
  - “This study evaluates rhodamine B removal from water using B700 biochar in batch adsorption experiments.” — `DOC-C` / `p01-para01` / Paper C，Abstract

### REL-B-C：初始浓度趋势及去除效率的跨论文关系

- 论文对：`DOC-B ↔ DOC-C`
- 关系：**不可比**
- 判断：DOC-B 研究 methylene blue 浓度趋势，DOC-C 仅报告 rhodamine B 单条件去除，缺少共同趋势和污染物基础。
- 关系证据：
  - “Under pH 10 and 400 rpm, increasing the initial methylene blue concentration from 50 to 100 mg/L increased removal efficiency from 70% to 76%.” — `DOC-B` / `p04-para01` / Paper B，Conclusion
  - “The authors conclude that B700 biochar removed rhodamine B under the stated batch condition, without comparing that removal to methylene blue.” — `DOC-C` / `p04-para01` / Paper C，Conclusion
- 条件差异（pollutant）：不同污染物且实验问题不同，不能用一方趋势解释另一方。
  - “This study examines methylene blue adsorption onto B700 biochar in batch aqueous experiments, with emphasis on the initial concentration response.” — `DOC-B` / `p01-para01` / Paper B，Abstract
  - “This study evaluates rhodamine B removal from water using B700 biochar in batch adsorption experiments.” — `DOC-C` / `p01-para01` / Paper C，Abstract

## 来源清单

| document_id | 标题 | 工单路径 |
|---|---|---|
| `DOC-A` | SYNTHETIC A — B700 biochar for methylene blue adsorption | papers/paper-a.md |
| `DOC-B` | SYNTHETIC B — Concentration response of B700 biochar | papers/paper-b.md |
| `DOC-C` | SYNTHETIC C — B700 biochar for rhodamine B adsorption | papers/paper-c.md |

## 证据索引（完整）

### E0001 · DOC-A / 研究对象

> This study investigates methylene blue removal from aqueous solution by B700 biochar in batch adsorption experiments.

- 来源：`DOC-A`；段落：`p01-para01`
- 定位：Paper A，Abstract，p01-para01

### E0002 · DOC-A / 数据来源

> B700 biochar was prepared from the same synthetic pine sawdust batch by pyrolysis at 700 °C, and all measurements were generated in triplicate by the authors.

- 来源：`DOC-A`；段落：`p02-para01`
- 定位：Paper A，Materials and data，p02-para01

### E0003 · DOC-A / 方法

> In the concentration series, increasing the initial methylene blue concentration from 50 to 100 mg/L decreased removal efficiency from 92% to 81% under pH 7 and 150 rpm.

- 来源：`DOC-A`；段落：`p04-para01`
- 定位：Paper A，Conclusion，p04-para01；方法范围由 Abstract 批次实验共同限定

### E0004 · DOC-A / 实验条件

> The baseline adsorption test used an initial methylene blue concentration of 50 mg/L, a biochar dose of 1 g/L, 120 min contact time, pH 7, and agitation at 150 rpm.

- 来源：`DOC-A`；段落：`p03-para01`
- 定位：Paper A，Conditions，p03-para01

### E0005 · DOC-A / 评价指标

> Removal efficiency was calculated as 100 × (C0 − Ct) / C0 and reported in percent; the baseline removal efficiency was 92% at 50 mg/L.

- 来源：`DOC-A`；段落：`p03-para02`
- 定位：Paper A，Metric，p03-para02

### E0006 · DOC-A / 主要结论

> In the concentration series, increasing the initial methylene blue concentration from 50 to 100 mg/L decreased removal efficiency from 92% to 81% under pH 7 and 150 rpm.

- 来源：`DOC-A`；段落：`p04-para01`
- 定位：Paper A，Conclusion，p04-para01

### E0007 · DOC-A / 局限性

> The authors state that only one biochar batch and one initial solution pH were examined, so generalization to other materials and waters is limited.

- 来源：`DOC-A`；段落：`p05-para01`
- 定位：Paper A，Limitations，p05-para01

### E0008 · DOC-B / 研究对象

> This study examines methylene blue adsorption onto B700 biochar in batch aqueous experiments, with emphasis on the initial concentration response.

- 来源：`DOC-B`；段落：`p01-para01`
- 定位：Paper B，Abstract，p01-para01

### E0009 · DOC-B / 数据来源

> The B700 biochar was produced from a separate synthetic pine sawdust batch at 700 °C, and triplicate batch measurements were recorded by the authors.

- 来源：`DOC-B`；段落：`p02-para01`
- 定位：Paper B，Materials and data，p02-para01

### E0010 · DOC-B / 方法

> The concentration series used 50 and 100 mg/L methylene blue, a biochar dose of 1 g/L, 120 min contact time, pH 10, and agitation at 400 rpm.

- 来源：`DOC-B`；段落：`p03-para01`
- 定位：Paper B，Conditions，p03-para01；方法范围由 Abstract 批次实验共同限定

### E0011 · DOC-B / 实验条件

> The concentration series used 50 and 100 mg/L methylene blue, a biochar dose of 1 g/L, 120 min contact time, pH 10, and agitation at 400 rpm.

- 来源：`DOC-B`；段落：`p03-para01`
- 定位：Paper B，Conditions，p03-para01

### E0012 · DOC-B / 评价指标

> Removal efficiency was defined as 100 × (C0 − Ct) / C0 in percent; observed efficiencies were 70% at 50 mg/L and 76% at 100 mg/L.

- 来源：`DOC-B`；段落：`p03-para02`
- 定位：Paper B，Metric，p03-para02

### E0013 · DOC-B / 主要结论

> Under pH 10 and 400 rpm, increasing the initial methylene blue concentration from 50 to 100 mg/L increased removal efficiency from 70% to 76%.

- 来源：`DOC-B`；段落：`p04-para01`
- 定位：Paper B，Conclusion，p04-para01

### E0014 · DOC-B / 局限性

> The authors note that pH and agitation were not varied independently, preventing attribution of the concentration response to either condition alone.

- 来源：`DOC-B`；段落：`p05-para01`
- 定位：Paper B，Limitations，p05-para01

### E0015 · DOC-C / 研究对象

> This study evaluates rhodamine B removal from water using B700 biochar in batch adsorption experiments.

- 来源：`DOC-C`；段落：`p01-para01`
- 定位：Paper C，Abstract，p01-para01

### E0016 · DOC-C / 数据来源

> The B700 biochar came from the synthetic pine sawdust batch described as batch C and was pyrolyzed at 700 °C; triplicate measurements were recorded by the authors.

- 来源：`DOC-C`；段落：`p02-para01`
- 定位：Paper C，Materials and data，p02-para01

### E0017 · DOC-C / 方法

> The authors conclude that B700 biochar removed rhodamine B under the stated batch condition, without comparing that removal to methylene blue.

- 来源：`DOC-C`；段落：`p04-para01`
- 定位：Paper C，Conclusion，p04-para01；Abstract 限定批次实验

### E0018 · DOC-C / 实验条件

> The test used an initial rhodamine B concentration of 50 mg/L, a biochar dose of 1 g/L, 120 min contact time, pH 7, and agitation at 150 rpm.

- 来源：`DOC-C`；段落：`p03-para01`
- 定位：Paper C，Conditions，p03-para01

### E0019 · DOC-C / 评价指标

> Removal efficiency was calculated as 100 × (C0 − Ct) / C0 and expressed in percent; rhodamine B removal efficiency was 84%.

- 来源：`DOC-C`；段落：`p03-para02`
- 定位：Paper C，Metric，p03-para02

### E0020 · DOC-C / 主要结论

> The authors conclude that B700 biochar removed rhodamine B under the stated batch condition, without comparing that removal to methylene blue.

- 来源：`DOC-C`；段落：`p04-para01`
- 定位：Paper C，Conclusion，p04-para01

### E0021 · DOC-C / 局限性

> Limitations: no limitations are stated in this note.

- 来源：`DOC-C`；段落：`p05-para01`
- 定位：Paper C，Limitations，p05-para01；该短note唯一局限性段，未声明具体限制

### E0022 · COMP-A-B / 任务

> This study investigates methylene blue removal from aqueous solution by B700 biochar in batch adsorption experiments.

- 来源：`DOC-A`；段落：`p01-para01`
- 定位：Paper A，Abstract

### E0023 · COMP-A-B / 任务

> This study examines methylene blue adsorption onto B700 biochar in batch aqueous experiments, with emphasis on the initial concentration response.

- 来源：`DOC-B`；段落：`p01-para01`
- 定位：Paper B，Abstract

### E0024 · COMP-A-B / 指标口径

> Removal efficiency was calculated as 100 × (C0 − Ct) / C0 and reported in percent; the baseline removal efficiency was 92% at 50 mg/L.

- 来源：`DOC-A`；段落：`p03-para02`
- 定位：Paper A，Metric

### E0025 · COMP-A-B / 指标口径

> Removal efficiency was defined as 100 × (C0 − Ct) / C0 in percent; observed efficiencies were 70% at 50 mg/L and 76% at 100 mg/L.

- 来源：`DOC-B`；段落：`p03-para02`
- 定位：Paper B，Metric

### E0026 · COMP-A-B / 单位

> Removal efficiency was calculated as 100 × (C0 − Ct) / C0 and reported in percent; the baseline removal efficiency was 92% at 50 mg/L.

- 来源：`DOC-A`；段落：`p03-para02`
- 定位：Paper A，Metric

### E0027 · COMP-A-B / 单位

> Removal efficiency was defined as 100 × (C0 − Ct) / C0 in percent; observed efficiencies were 70% at 50 mg/L and 76% at 100 mg/L.

- 来源：`DOC-B`；段落：`p03-para02`
- 定位：Paper B，Metric

### E0028 · COMP-A-B / 材料

> B700 biochar was prepared from the same synthetic pine sawdust batch by pyrolysis at 700 °C, and all measurements were generated in triplicate by the authors.

- 来源：`DOC-A`；段落：`p02-para01`
- 定位：Paper A，Materials and data

### E0029 · COMP-A-B / 材料

> The B700 biochar was produced from a separate synthetic pine sawdust batch at 700 °C, and triplicate batch measurements were recorded by the authors.

- 来源：`DOC-B`；段落：`p02-para01`
- 定位：Paper B，Materials and data

### E0030 · COMP-A-B / 污染物

> This study investigates methylene blue removal from aqueous solution by B700 biochar in batch adsorption experiments.

- 来源：`DOC-A`；段落：`p01-para01`
- 定位：Paper A，Abstract

### E0031 · COMP-A-B / 污染物

> This study examines methylene blue adsorption onto B700 biochar in batch aqueous experiments, with emphasis on the initial concentration response.

- 来源：`DOC-B`；段落：`p01-para01`
- 定位：Paper B，Abstract

### E0032 · COMP-A-B / 预算/剂量/时长

> The baseline adsorption test used an initial methylene blue concentration of 50 mg/L, a biochar dose of 1 g/L, 120 min contact time, pH 7, and agitation at 150 rpm.

- 来源：`DOC-A`；段落：`p03-para01`
- 定位：Paper A，Conditions

### E0033 · COMP-A-B / 预算/剂量/时长

> The concentration series used 50 and 100 mg/L methylene blue, a biochar dose of 1 g/L, 120 min contact time, pH 10, and agitation at 400 rpm.

- 来源：`DOC-B`；段落：`p03-para01`
- 定位：Paper B，Conditions

### E0034 · COMP-A-C / 任务

> This study investigates methylene blue removal from aqueous solution by B700 biochar in batch adsorption experiments.

- 来源：`DOC-A`；段落：`p01-para01`
- 定位：Paper A，Abstract

### E0035 · COMP-A-C / 任务

> This study evaluates rhodamine B removal from water using B700 biochar in batch adsorption experiments.

- 来源：`DOC-C`；段落：`p01-para01`
- 定位：Paper C，Abstract

### E0036 · COMP-A-C / 指标口径

> Removal efficiency was calculated as 100 × (C0 − Ct) / C0 and reported in percent; the baseline removal efficiency was 92% at 50 mg/L.

- 来源：`DOC-A`；段落：`p03-para02`
- 定位：Paper A，Metric

### E0037 · COMP-A-C / 指标口径

> Removal efficiency was calculated as 100 × (C0 − Ct) / C0 and expressed in percent; rhodamine B removal efficiency was 84%.

- 来源：`DOC-C`；段落：`p03-para02`
- 定位：Paper C，Metric

### E0038 · COMP-A-C / 单位

> Removal efficiency was calculated as 100 × (C0 − Ct) / C0 and reported in percent; the baseline removal efficiency was 92% at 50 mg/L.

- 来源：`DOC-A`；段落：`p03-para02`
- 定位：Paper A，Metric

### E0039 · COMP-A-C / 单位

> Removal efficiency was calculated as 100 × (C0 − Ct) / C0 and expressed in percent; rhodamine B removal efficiency was 84%.

- 来源：`DOC-C`；段落：`p03-para02`
- 定位：Paper C，Metric

### E0040 · COMP-A-C / 材料

> B700 biochar was prepared from the same synthetic pine sawdust batch by pyrolysis at 700 °C, and all measurements were generated in triplicate by the authors.

- 来源：`DOC-A`；段落：`p02-para01`
- 定位：Paper A，Materials and data

### E0041 · COMP-A-C / 材料

> The B700 biochar came from the synthetic pine sawdust batch described as batch C and was pyrolyzed at 700 °C; triplicate measurements were recorded by the authors.

- 来源：`DOC-C`；段落：`p02-para01`
- 定位：Paper C，Materials and data

### E0042 · COMP-A-C / 污染物

> This study investigates methylene blue removal from aqueous solution by B700 biochar in batch adsorption experiments.

- 来源：`DOC-A`；段落：`p01-para01`
- 定位：Paper A，Abstract

### E0043 · COMP-A-C / 污染物

> This study evaluates rhodamine B removal from water using B700 biochar in batch adsorption experiments.

- 来源：`DOC-C`；段落：`p01-para01`
- 定位：Paper C，Abstract

### E0044 · COMP-A-C / 预算/剂量/时长

> The baseline adsorption test used an initial methylene blue concentration of 50 mg/L, a biochar dose of 1 g/L, 120 min contact time, pH 7, and agitation at 150 rpm.

- 来源：`DOC-A`；段落：`p03-para01`
- 定位：Paper A，Conditions

### E0045 · COMP-A-C / 预算/剂量/时长

> The test used an initial rhodamine B concentration of 50 mg/L, a biochar dose of 1 g/L, 120 min contact time, pH 7, and agitation at 150 rpm.

- 来源：`DOC-C`；段落：`p03-para01`
- 定位：Paper C，Conditions

### E0046 · COMP-B-C / 任务

> This study examines methylene blue adsorption onto B700 biochar in batch aqueous experiments, with emphasis on the initial concentration response.

- 来源：`DOC-B`；段落：`p01-para01`
- 定位：Paper B，Abstract

### E0047 · COMP-B-C / 任务

> This study evaluates rhodamine B removal from water using B700 biochar in batch adsorption experiments.

- 来源：`DOC-C`；段落：`p01-para01`
- 定位：Paper C，Abstract

### E0048 · COMP-B-C / 指标口径

> Removal efficiency was defined as 100 × (C0 − Ct) / C0 in percent; observed efficiencies were 70% at 50 mg/L and 76% at 100 mg/L.

- 来源：`DOC-B`；段落：`p03-para02`
- 定位：Paper B，Metric

### E0049 · COMP-B-C / 指标口径

> Removal efficiency was calculated as 100 × (C0 − Ct) / C0 and expressed in percent; rhodamine B removal efficiency was 84%.

- 来源：`DOC-C`；段落：`p03-para02`
- 定位：Paper C，Metric

### E0050 · COMP-B-C / 单位

> Removal efficiency was defined as 100 × (C0 − Ct) / C0 in percent; observed efficiencies were 70% at 50 mg/L and 76% at 100 mg/L.

- 来源：`DOC-B`；段落：`p03-para02`
- 定位：Paper B，Metric

### E0051 · COMP-B-C / 单位

> Removal efficiency was calculated as 100 × (C0 − Ct) / C0 and expressed in percent; rhodamine B removal efficiency was 84%.

- 来源：`DOC-C`；段落：`p03-para02`
- 定位：Paper C，Metric

### E0052 · COMP-B-C / 材料

> The B700 biochar was produced from a separate synthetic pine sawdust batch at 700 °C, and triplicate batch measurements were recorded by the authors.

- 来源：`DOC-B`；段落：`p02-para01`
- 定位：Paper B，Materials and data

### E0053 · COMP-B-C / 材料

> The B700 biochar came from the synthetic pine sawdust batch described as batch C and was pyrolyzed at 700 °C; triplicate measurements were recorded by the authors.

- 来源：`DOC-C`；段落：`p02-para01`
- 定位：Paper C，Materials and data

### E0054 · COMP-B-C / 污染物

> This study examines methylene blue adsorption onto B700 biochar in batch aqueous experiments, with emphasis on the initial concentration response.

- 来源：`DOC-B`；段落：`p01-para01`
- 定位：Paper B，Abstract

### E0055 · COMP-B-C / 污染物

> This study evaluates rhodamine B removal from water using B700 biochar in batch adsorption experiments.

- 来源：`DOC-C`；段落：`p01-para01`
- 定位：Paper C，Abstract

### E0056 · COMP-B-C / 预算/剂量/时长

> The concentration series used 50 and 100 mg/L methylene blue, a biochar dose of 1 g/L, 120 min contact time, pH 10, and agitation at 400 rpm.

- 来源：`DOC-B`；段落：`p03-para01`
- 定位：Paper B，Conditions

### E0057 · COMP-B-C / 预算/剂量/时长

> The test used an initial rhodamine B concentration of 50 mg/L, a biochar dose of 1 g/L, 120 min contact time, pH 7, and agitation at 150 rpm.

- 来源：`DOC-C`；段落：`p03-para01`
- 定位：Paper C，Conditions

### E0058 · REL-A-B-EFFECT / 关系证据

> Removal efficiency was calculated as 100 × (C0 − Ct) / C0 and reported in percent; the baseline removal efficiency was 92% at 50 mg/L.

- 来源：`DOC-A`；段落：`p03-para02`
- 定位：Paper A，Metric

### E0059 · REL-A-B-EFFECT / 关系证据

> Removal efficiency was defined as 100 × (C0 − Ct) / C0 in percent; observed efficiencies were 70% at 50 mg/L and 76% at 100 mg/L.

- 来源：`DOC-B`；段落：`p03-para02`
- 定位：Paper B，Metric

### E0060 · REL-A-B-TREND / 关系证据

> In the concentration series, increasing the initial methylene blue concentration from 50 to 100 mg/L decreased removal efficiency from 92% to 81% under pH 7 and 150 rpm.

- 来源：`DOC-A`；段落：`p04-para01`
- 定位：Paper A，Conclusion

### E0061 · REL-A-B-TREND / 关系证据

> Under pH 10 and 400 rpm, increasing the initial methylene blue concentration from 50 to 100 mg/L increased removal efficiency from 70% to 76%.

- 来源：`DOC-B`；段落：`p04-para01`
- 定位：Paper B，Conclusion

### E0062 · REL-A-B-TREND / 条件差异

> The baseline adsorption test used an initial methylene blue concentration of 50 mg/L, a biochar dose of 1 g/L, 120 min contact time, pH 7, and agitation at 150 rpm.

- 来源：`DOC-A`；段落：`p03-para01`
- 定位：Paper A，Conditions

### E0063 · REL-A-B-TREND / 条件差异

> The concentration series used 50 and 100 mg/L methylene blue, a biochar dose of 1 g/L, 120 min contact time, pH 10, and agitation at 400 rpm.

- 来源：`DOC-B`；段落：`p03-para01`
- 定位：Paper B，Conditions

### E0064 · REL-A-B-TREND / 条件差异

> The authors note that pH and agitation were not varied independently, preventing attribution of the concentration response to either condition alone.

- 来源：`DOC-B`；段落：`p05-para01`
- 定位：Paper B，Limitations

### E0065 · REL-A-C / 关系证据

> This study investigates methylene blue removal from aqueous solution by B700 biochar in batch adsorption experiments.

- 来源：`DOC-A`；段落：`p01-para01`
- 定位：Paper A，Abstract

### E0066 · REL-A-C / 关系证据

> The authors conclude that B700 biochar removed rhodamine B under the stated batch condition, without comparing that removal to methylene blue.

- 来源：`DOC-C`；段落：`p04-para01`
- 定位：Paper C，Conclusion

### E0067 · REL-A-C / 条件差异

> This study investigates methylene blue removal from aqueous solution by B700 biochar in batch adsorption experiments.

- 来源：`DOC-A`；段落：`p01-para01`
- 定位：Paper A，Abstract

### E0068 · REL-A-C / 条件差异

> This study evaluates rhodamine B removal from water using B700 biochar in batch adsorption experiments.

- 来源：`DOC-C`；段落：`p01-para01`
- 定位：Paper C，Abstract

### E0069 · REL-B-C / 关系证据

> Under pH 10 and 400 rpm, increasing the initial methylene blue concentration from 50 to 100 mg/L increased removal efficiency from 70% to 76%.

- 来源：`DOC-B`；段落：`p04-para01`
- 定位：Paper B，Conclusion

### E0070 · REL-B-C / 关系证据

> The authors conclude that B700 biochar removed rhodamine B under the stated batch condition, without comparing that removal to methylene blue.

- 来源：`DOC-C`；段落：`p04-para01`
- 定位：Paper C，Conclusion

### E0071 · REL-B-C / 条件差异

> This study examines methylene blue adsorption onto B700 biochar in batch aqueous experiments, with emphasis on the initial concentration response.

- 来源：`DOC-B`；段落：`p01-para01`
- 定位：Paper B，Abstract

### E0072 · REL-B-C / 条件差异

> This study evaluates rhodamine B removal from water using B700 biochar in batch adsorption experiments.

- 来源：`DOC-C`；段落：`p01-para01`
- 定位：Paper C，Abstract
