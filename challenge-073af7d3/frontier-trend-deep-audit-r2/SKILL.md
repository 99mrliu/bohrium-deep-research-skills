---
name: frontier-trend-deep-audit
description: 用于研究前沿与趋势分析的可复核深度审计：四种日期口径敏感性、版本谱系、年度与补零主题轨迹、探索性拐点、带主题端点证据的结构化事件、前沿候选近期轨迹与反证筛查、分阶段代表作、有界研究空白、结论-证据回链与不确定性披露；当任务要求判断领域现在做到哪、往哪走、哪里还空着，或检查趋势/演化/代表作/空白是否有证据时使用。不用于单纯绘图、无材料泛泛综述或把最新/高被引文献自动称为前沿。
---

# Frontier Evidence Audit

把“研究前沿综述”拆成**可复核记录 → 版本日期与去重 → 可复算统计 → 主题轨迹/事件 → 前沿候选筛查 → 有证据结论**。重点同时保证日期/版本真实性、趋势与演化证据覆盖、结论数值对账和不确定性；不要制造看似完备但无来源的叙事。

## 必须遵守

1. 先读 `/input/task.md` 与 `/input/case.json`，记录 `case_id`、问题日期口径、时间范围和原始 `output_contract`。不得沿用示例或预制任何正式答案。
2. 只从当前案例真实材料抽取论文记录。不得伪造标题、DOI、日期、引用数、来源定位或“未检出”结果；材料不足时保留缺失并报告 `partial`。
3. 在写 JSON 前阅读 [references/schema.md](references/schema.md)。工作文件放 `/app/work`，最终产物放 `/app/output`，只用 Python 3 标准库。
4. 区分三类信息：**来源原值**（日期、DOI、标题等）、**脚本计算**（canonical、计数、分位、候选点）、**Agent 分析**（趋势/演化/空白叙事）。后一类不能冒充来源事实或独立核验。
5. 本 Skill 不做领域级前沿认证，也不设置空白“法庭”。前沿候选必须说明近期窗口、最低活动证据、理由与反证；空白只能写成有语料、时间、主题、实际查询和近失记录理由的“不足/待核查”，不能由未检出推出全域不存在。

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
- `research_protocol.frontier_definition`：说明何谓前沿候选、近期窗口、最低 distinct 记录/活跃年要求，以及为何这些指标适合本问题；不要把高被引或新词直接等同前沿；
- `phases`：给连续、不重叠阶段，并附 `rationale` 与 `evidence_record_ids` 证明边界；缺省时脚本仅做等宽数据分期，不能包装成已知学科史；
- `trend_findings`：年度变化、候选拐点和右截断解释；
- `evolution_findings`：每条必须有 `when={start_year,end_year}` 和非空 `why`；原因未确定时明确写“材料未说明机制，原因未确定”；
- `evolution_events`：把演化拆成 `emerge/merge/split/decline/relabel/shift/persist` 事件，必须给 `when`、`why`、`from_topics/to_topics`（适用时）、`evidence_record_ids`、`locator/analysis_basis`、`alternative_explanations`、`limitations` 和 `supports_finding_ids`；证据必须落在事件窗口内且实际承载所声称的主题端点；`emerge` 必须有 `to_topics`，事件与结论必须有共同年份和主题证据；
- `frontier_candidates`：每项给 `topic`、`rationale`、后续 `research_question`、`counterevidence_or_near_misses` 与 `limitations`，并用 `near_miss_records=[{record_id,why_not}]` 给可解析的近失/反证；脚本用最近三个日历年、至少两条 distinct canonical、至少两个活跃年筛查，同时输出近期逐年计数、描述性方向与反证检查，不把候选认证为领域前沿；
- `gap_statements`：仅写有界不足，每项必须有 `scope` 与 `limitations`。

**每条趋势、演化、空白都必须有非空 `evidence_record_ids`，并有 `locator` 或 `analysis_basis`。** 数值叙事应在 `analysis_basis` 指明来源产物、年份、指标和计算值；脚本会重算 `annual_counts.csv`、`topic_year_counts.csv` 和拐点候选并拒绝矛盾。引用重复版本 ID 会解析到 canonical，但未知 ID 会使运行失败。空白应尽量附 `exclusion_evidence={queries,near_miss_records:[{record_id,why_not}]}`；缺少时只允许证据有限/待核查表述并标 `partial`。不要用无记录支持的“快速增长”“首次”“无人研究”等措辞。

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

至少打开 `result.json`、`audit.json`、四张统计/轨迹/日期口径 CSV、`evolution_events.csv`、`frontier_screen.json`、`evidence_coverage.json` 和 `artifact_manifest.json`，逐项检查：

- **日期/版本**：原日期是否保留；所选字段和 `selected_date_source_record_id` 是否符合题意；非法或未知日期是否披露。
- **口径敏感性**：`date_basis_sensitivity.csv` 是否显示同一版本簇在 online/print/preprint/first_public 下的移动；结论是否避免把单一口径当唯一真实时间。
- **去重**：规范 DOI 完全重复是否有 canonical 谱系；所有计数是否只计 canonical；近似标题是否仍只是候选，不同非空 DOI 是否被标题误合并。
- **年度**：观察范围内是否补零；unknown year 是否排除且逐条列出；小样本和最近年右截断是否进入解释。
- **主题**：分母是否是当年主题指派总数；多主题重复指派与无主题排除是否说明，不能改称“占全部论文比例”。
- **轨迹**：`topic_trajectories.csv` 是否补齐零值年；`record_share` 与 `assignment_share` 分母是否分清；首末活跃年、峰值和近3年活动是否回到记录 ID。
- **事件与前沿**：每个事件是否回答 when/why、有无替代解释、证据是否在窗口内并承载主题端点；前沿候选是否有持续近期活动、描述性轨迹和有理由的近失/反证，而不是只列最新或高被引文献。
- **拐点**：只能称候选；复核前后三年窗口、均值、差值和证据 ID，不写显著性或因果。
- **阶段代表作**：阶段是否覆盖有日期 canonical；每阶段是否有代表作及逐条选择理由。选择使用引用分位、新增主题覆盖和定位完整度，不得退化为总引用榜。
- **结论**：证据矩阵是否覆盖每条趋势、演化、空白；依据是否存在，范围与限制是否足够具体。
- **覆盖与清单**：`evidence_coverage.json` 各产品证据覆盖率是否完整；`artifact_manifest.json` 的字节数与 SHA-256 是否与文件一致。
- **契约/状态**：`result.json` 是否有正确 `case_id` 和原始 `output_contract` 全部字段；未映射字段是否保留键、置 `null` 并标 `partial`，不得删字段或把合同说明当作答案。

## 交付结构

最终回答应以复核后材料为依据，至少包含：

1. **时间趋势**：日期口径、canonical 年度计数、必要的零年、小样本/右截断和探索性候选点；
2. **主题演化**：年度主题计数/占比及明确分母，附证据 ID；
3. **主题事件与前沿候选**：when/why/替代解释、近期活动门槛、反证与待核查问题；
4. **分阶段代表作**：阶段边界、覆盖情况、选择口径与逐条理由；
4. **研究空白**：只有有界表述，逐项给范围、证据和限制；
5. **证据矩阵**：结论—证据 ID—定位/分析依据—限制；
6. **不确定性**：缺日期、近似重复、样本量、右截断、引用缺失、检索覆盖与未独立核验的叙事。

`review_outline.md` 是撰写骨架而非省略审计的替代品；`audit.json` 和 CSV 是复核依据。若 `status=partial`，在最终回答显著说明 `partial_reasons`；若 `blocked`，只报告阻塞原因和已有审计，不输出虚构综述。不要只交付图形或图片，图形即使另有需要也不能替代表格、证据矩阵与不确定性。

## 回归

```sh
PYTHONDONTWRITEBYTECODE=1 python3 -m unittest discover -s tests -v
```

27 项测试覆盖正向完整产物、全产物逐字节确定性、四种日期口径敏感性与自定义优先级、主题计数证据匹配、事件主题端点/窗口/结论断链、前沿近失引用与反证缺失、阶段证据越界、空白近失记录、无界措辞、重复 JSON 键、无效前沿阈值、合同字段保留和 manifest 哈希。
