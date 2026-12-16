---
name: frontier-evidence-audit
description: 用于研究前沿与趋势分析中的时间/版本口径审计、论文去重谱系、逐年与主题年度可复算统计、探索性拐点、主题演化、分阶段代表作、有界研究空白、逐结论证据矩阵和不确定性披露；当任务要求基于论文/预印本/会议材料梳理领域演进、比较 online/print/preprint 日期或检查趋势结论是否可追溯时使用。不用于单纯绘图、只美化图表或无证据材料的泛泛领域综述。
---

# Frontier Evidence Audit

把“研究前沿综述”拆成**可复核记录 → 版本日期与去重 → 可复算统计 → 有证据结论**。重点保证上游日期/版本没有被静默改写、计数能够重算、结论能回到记录；不要制造看似完备但无来源的叙事。

## 必须遵守

1. 先读 `/input/task.md` 与 `/input/case.json`，记录 `case_id`、问题日期口径、时间范围和原始 `output_contract`。不得沿用示例或预制任何正式答案。
2. 只从当前案例真实材料抽取论文记录。不得伪造标题、DOI、日期、引用数、来源定位或“未检出”结果；材料不足时保留缺失并报告 `partial`。
3. 在写 JSON 前阅读 [references/schema.md](references/schema.md)。工作文件放 `/app/work`，最终产物放 `/app/output`，只用 Python 3 标准库。
4. 区分三类信息：**来源原值**（日期、DOI、标题等）、**脚本计算**（canonical、计数、分位、候选点）、**Agent 分析**（趋势/演化/空白叙事）。后一类不能冒充来源事实或独立核验。
5. 本 Skill 不设置研究空白“法庭”、排除证据裁决或冲突配对。空白只能写成有语料、时间、主题与检索边界的“不足/待核查”，不能由未检出推出全域不存在。

## 执行流程

### 1. 明确问题、实际范围并抽取 records

先枚举并阅读当前案例的实际材料，不能从文件名或领域标签猜内容。PDF 使用平台提供的文本抽取、页面渲染和 OCR 工具；抽取失败的具体页或文献列入限制，不能补造。把研究问题、材料范围、实际执行的来源/查询及日期、纳入与排除规则写入 `analysis.research_protocol`。只提供语料而未外部检索时，明确写“未执行外部检索；全量读取所给材料”，不得把计划查询写成已执行。

在 `/app/work/records.json` 写 `{ "records": [...] }`。每条至少有唯一 `record_id`，尽量提供：

- 原始 `title`、`doi`；
- `dates.online/print/preprint/first_public` 的原值，无法获得则留空，不按另一版本猜日期；
- `topics`、`citations`、`source_locator`、`provenance`。

`source_locator` 应能定位到材料页码、段落、表图或片段。引用数只是所选快照的一项选样指标，不等于质量。按题意设置 case 中 `question_date_basis`；若题意要求特定字段回退顺序，用 `date_priority` 显式配置。`first_public` 默认取版本簇内最早有效公开日期。

### 2. 写证据绑定 analysis

在 `/app/work/analysis.json` 提供：

- `research_protocol`：必填对象，含 `research_question`、`scope`、`sources_and_queries`、`inclusion_criteria`、`exclusion_criteria`；缺项会保留产物并标 `partial`；
- `phases`：优先根据材料与问题给连续、不重叠阶段；缺省时脚本仅做等宽数据分期，不能把它包装成已知学科史；
- `trend_findings`：年度变化、候选拐点和右截断解释；
- `evolution_findings`：主题出现、共存、转移或扩展的具体线索；
- `gap_statements`：仅写有界不足，每项必须有 `scope` 与 `limitations`。

**每条趋势、演化、空白都必须有非空 `evidence_record_ids`，并有 `locator` 或 `analysis_basis`。** 数值叙事应在 `analysis_basis` 指明来源产物、年份、指标和计算值；引用重复版本 ID 会解析到 canonical，但未知 ID 会使运行失败。不要用无记录支持的“快速增长”“首次”“无人研究”等措辞。

### 3. 运行审计

```sh
python3 /skills/weekly-skill/scripts/temporal_audit.py \
  --case /input/case.json \
  --records /app/work/records.json \
  --analysis /app/work/analysis.json \
  --task /input/task.md \
  --outdir /app/output
```

进程返回 0 才表示计算完成；返回 2/3 时检查 `result.json` 的 `blocked` 错误并修复输入或证据链，不能绕过校验补写答案。示例与单命令说明见 [examples/README.md](examples/README.md)。

### 4. 复核产物

至少打开 `result.json`、`audit.json` 和两张统计 CSV，逐项检查：

- **日期/版本**：原日期是否保留；所选字段和 `selected_date_source_record_id` 是否符合题意；非法或未知日期是否披露。
- **去重**：规范 DOI 完全重复是否有 canonical 谱系；所有计数是否只计 canonical；近似标题是否仍只是候选，不同非空 DOI 是否被标题误合并。
- **年度**：观察范围内是否补零；unknown year 是否排除且逐条列出；小样本和最近年右截断是否进入解释。
- **主题**：分母是否是当年主题指派总数；多主题重复指派与无主题排除是否说明，不能改称“占全部论文比例”。
- **拐点**：只能称候选；复核前后三年窗口、均值、差值和证据 ID，不写显著性或因果。
- **阶段代表作**：阶段是否覆盖有日期 canonical；每阶段是否有代表作及逐条选择理由。选择使用引用分位、新增主题覆盖和定位完整度，不得退化为总引用榜。
- **结论**：证据矩阵是否覆盖每条趋势、演化、空白；依据是否存在，范围与限制是否足够具体。
- **契约/状态**：`result.json` 是否有正确 `case_id` 和原始 `output_contract` 全部字段；未映射字段是否保留键、置 `null` 并标 `partial`，不得删字段或把合同说明当作答案。

## 交付结构

最终回答应以复核后材料为依据，至少包含：

1. **时间趋势**：日期口径、canonical 年度计数、必要的零年、小样本/右截断和探索性候选点；
2. **主题演化**：年度主题计数/占比及明确分母，附证据 ID；
3. **分阶段代表作**：阶段边界、覆盖情况、选择口径与逐条理由；
4. **研究空白**：只有有界表述，逐项给范围、证据和限制；
5. **证据矩阵**：结论—证据 ID—定位/分析依据—限制；
6. **不确定性**：缺日期、近似重复、样本量、右截断、引用缺失、检索覆盖与未独立核验的叙事。

`review_outline.md` 是撰写骨架而非省略审计的替代品；`audit.json` 和 CSV 是复核依据。若 `status=partial`，在最终回答显著说明 `partial_reasons`；若 `blocked`，只报告阻塞原因和已有审计，不输出虚构综述。不要只交付图形或图片，图形即使另有需要也不能替代表格、证据矩阵与不确定性。
