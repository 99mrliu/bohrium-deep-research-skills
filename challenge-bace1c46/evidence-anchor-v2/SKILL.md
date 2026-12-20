---
name: evidence-anchor-v2
description: >-
  对给定科研问题或论文做证据锚定的文献质量评价：先读取实际输入并建立带页码、行号、
  章节和原文短句的证据索引，再按研究设计、证据充分性、偏倚风险和报告完整性逐项判断，
  用明确阈值汇总等级。适用于需要检索候选文献、保留筛选依据、定位评价证据、识别缺报或
  给出可复核质量表的请求；不用于仅凭摘要推断全文质量、替代同行评审或编造检索覆盖。
---

# evidence-anchor-v2：证据锚定的文献质量评价

## 目标与边界

本技能解决的是“评价判断如何回到原文”的问题。输出单位不是论文摘要或笼统的可靠性
评语，而是 `检查点 → 判断 → 证据短句 → 位置 → 等级` 的记录。每条记录必须能由第二位
复核者在同一输入文件中找到；证据不足是合法的结论，不得用常识补齐原文未报告的方法、
样本量、统计量或偏倚信息。

本技能的重心是**证据定位和量表驱动评价**，不是文件真实性鉴定、元数据修复、双人评审
或临床/政策决策。它可以评价一篇论文，也可以先根据本地检索材料形成候选集再评价；不
声称离线快照代表实时数据库覆盖，不把候选数量当作质量。

## 触发与输入

当用户提供科研问题、论文/PDF/文本、检索结果或本地 Crossref/EuropePMC/publisher 响应，
并要求筛选、排序、研究质量或偏倚评价时使用。若只有文献管理、格式转换或与研究质量无关
的摘要改写请求，不必启动完整量表。

运行时遵守以下契约：

- 原始输入在 `/input/case.json`、`/input/task.md` 及其实际材料中；工作文件写入
  `/app/work`，最终结果写入 `/app/output`。不要把技能目录当作可写工作区。
- `case_id` 按 `case_id`、`id`、`caseId` 顺序取值，缺省为 `unknown_case`。
- `output_contract` 可能嵌套在案例 JSON 的任意层级。必须递归找出其声明的**全部字段**，
  在 `result.json` 的 `output_contract` 中逐字段填值；同时把不冲突的字段镜像到顶层，
  便于不同评测读取器使用。无法由材料支持的字段填 `null`，并在 `uncertainties` 说明，
  不能为了“完整”而猜值。
- 不发起网络请求，不把文件名当成文献内容。PDF 必须通过实际文本层提取；无文本层、
  只有摘要、图表无法解析或权限失败时保留可完成部分并标为 `partial`。
- 所有脚本只使用 Python 3 标准库；PDF 提取调用系统 `pdftotext`，没有该工具时对该文件
  诚实降级，其他文件继续处理。

## 端到端调用

设技能安装目录为 `B`（评测时通常为 `/skills/weekly-skill`），先运行索引脚本：

```bash
python3 "$B/scripts/index_sources.py" \
  --input-dir /input --case /input/case.json \
  --workdir /app/work --output-dir /app/output
```

该步骤写出 `/app/work/evidence_index.json`、每个文档的文本层副本以及一个合法的
`/app/output/result.json` 骨架。骨架的 `status=in_progress` 只表示尚未完成评价，不能作为
最终结果保留。随后阅读索引和必要的原文上下文，在 `/app/work/appraisal.json` 写入实际
判断（格式见 `references/output_schema.md`），最后运行：

```bash
python3 "$B/scripts/finalize_appraisal.py" \
  --case /input/case.json --index /app/work/evidence_index.json \
  --appraisal /app/work/appraisal.json \
  --workdir /app/work --output-dir /app/output
```

最终生成 `result.json` 和 `quality_report.md`。脚本返回 0 表示流水线完成（结果仍可能是
诚实的 `partial`）；输入路径不存在或 JSON 无法读取返回 1；参数错误返回 2。不要绕过
校验器直接手改最终 JSON 来掩盖错误。

## 模型侧工作流

### 1. 明确问题、范围和候选集

从 `case.json` 与 `task.md` 提取研究对象、干预/暴露、比较、结局、研究设计、时间和语言
限制；若案例已给定范围，不擅自扩展。先读 `evidence_index.json/search_ledger`：脚本从实际
Crossref、EuropePMC、publisher 或引用图 JSON 提取候选，保留文件与 JSON Pointer 来源，按
DOI/PMID/PMCID 或标题加年份去重，并列示 `metadata_conflicts`、`reference_edges` 和
`import_states`。这些记录只代表离线输入，不证明实时覆盖或导入成功。

在 `appraisal.json/candidates` 中按 `candidate_id` 回填每条台账候选的 `relevance`、`decision`
（`included`/`excluded`/`uncertain`）、排序理由及排除原因；脚本会合并原始来源，不得删除难以
筛选的候选。若另有材料内记录，可补充完整候选对象。冲突值不得擅自选一个覆盖其余值，增量导入
状态必须与来源定位一起解释。

在 `search_trace` 中逐次记录原始查询、查询来源、筛选条件、排序理由、引用追踪和每轮新增/排除
数量。没有执行的查询不要写成已执行；离线结果只能表述为该快照内的结果。对无结果、重复、冲突、
权限限制和可能遗漏分别写入 `omissions` 或 `uncertainties`，不能用“检索全面”代替遗漏分析。

### 2. 先定位，再判断

`evidence_index.json` 中每个 `passage` 都有稳定的 `passage_id`、源文件、页码、页内行号、
章节和原文 `text`。优先复制完整短句或表格单元内容到评价记录的 `evidence[].quote`，并填
对应 `passage_id`；跨行引文使用同一来源连续的 `passage_ids`，不要拼接不相邻句子。
需要解释表格时同时记录表号/标题所在 passage 与相关数值所在 passage。

每个检查点至少引用一条支持其判断的证据。`not_reported` 或 `insufficient_evidence` 也必须
说明检索过的章节/表格范围（`absence_scope`），最好附上显示研究设计或报告范围的锚点；
“没有看到”不等于“研究没有做”。若仅有摘要，只能评价摘要实际支持的条目，其余标为
`insufficient_evidence`，并在状态与不确定性中说明全文不可得。

### 3. 使用文献类型匹配的检查点

先依据原文方法描述识别研究设计，不因文件名或领域标签猜设计。至少覆盖以下四个维度：
`research_design`、`evidence_sufficiency`、`bias_risk`、`reporting_completeness`；对定量
研究增加样本/抽样、测量/结局和统计分析检查点，对定性、综述或其他设计改用相应检查点并
说明不适用项。检查点定义、标签和汇总阈值见 `references/rubric.md`。

`low` 仅表示该检查点所见偏倚风险低，不是论文整体“正确”；`some_concerns` 表示存在可能
影响解释的具体问题；`high` 需要原文支持的严重问题；`insufficient_evidence` 表示无法判断。
不要把 `not_reported` 自动改写成 `high`，也不要把多个缺失项平均成一个看似精确的分数。

### 4. 终检与交付

运行 finalize 后逐项查看 `validation.errors`、`coverage` 和 `quality_report.md`：引文必须在
所标 passage 中逐字（允许空白归一化）存在，多段引文必须有序且连续；每个已索引全文必须有
对应 `source_id` 的评价，四个核心维度必须有记录，所有总体等级必须能由条目结果复算。候选的
标题、来源、相关性和纳排决定缺一不可，排除必须给理由。若校验失败，回到原文修正 appraisal
后重新运行；若材料本身不足，保留 `partial` 并写清限制。最终检查 `case_id`、全部契约字段、
候选与筛选记录、证据位置、`uncertainties` 和 `change_records` 均已落盘。

## 结果契约

`result.json` 顶层至少包含：

- `case_id`、`status`（`success`/`partial`/`failed`）、`output_contract`；
- `main_results`：`appraisals`、`candidates`、`search_trace`、`omissions`、`coverage`、
  `overall_risk` 和 `validation`；
- `evidence`：证据索引、评价输入、逐条证据记录、离线检索台账及人类可读报告的位置；
- `uncertainties`：缺失、冲突、不可解析、范围限制和未填契约字段；
- `change_records`：索引、语义评价、校验和降级动作的可审计记录。

总体等级由脚本按公开阈值重算，不能由 appraisal 中自报的分数覆盖。`success` 只表示本次
记录通过内部完整性校验，不表示研究结论被证明正确；存在引文不符或拼接、已索引全文漏评、
核心维度缺失、候选漏筛、无评价记录或未完成搜索说明时为 `partial`。

## 资源与最小示例

- `references/rubric.md`：维度、检查点、证据要求、等级和汇总规则。
- `references/output_schema.md`：`appraisal.json` 的可复制模板、搜索记录和证据字段。
- `scripts/index_sources.py`：实际文本层读取、稳定定位索引和离线检索台账。
- `scripts/finalize_appraisal.py`：引文连续性/原文回查、文档与候选覆盖检查、等级复算和契约镜像。
- `scripts/regression_test.py`：无网络合成回归，覆盖台账去重、漏筛、错引文、漏评、报告和确定性。
- `examples/`：**完全合成示例**，含一篇虚构文本、虚构检索快照和一份手工构造的评价输入；
  运行方法及其真实生成输出见示例说明，不是平台正式案例答案。

在 64 次模型请求/900 秒预算内，先落盘索引和骨架，再集中阅读与评价，最后留至少一次
校验和一次修订机会。不要为了覆盖更多论文而牺牲每条判断的证据定位。
