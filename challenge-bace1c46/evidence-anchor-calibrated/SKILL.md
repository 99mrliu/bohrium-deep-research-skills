---
name: evidence-anchor-calibrated
description: >-
  以审稿人视角评价科研论文的全文质量：核对结论与研究设计、样本和统计分析是否相容，
  按文献类型检查具体偏倚环节，区分实际方法缺陷与结论措辞夸大，并用原文位置支持研究
  设计、证据充分性、偏倚风险和报告完整性判断。适用于筛选文献、评价研究质量、识别统计
  或因果过度推断及处理缺报的请求；不用于仅凭摘要推断全文质量或编造检索覆盖。
---

# evidence-anchor-calibrated：全文审稿与风险校准

## 目标与边界

本技能回答“该文的设计、数据和分析能否支持其实际结论”。输出不是摘要复述，也不是把
“方法已报告”直接等同于低风险，而是 `检查点 → 具体审稿判断 → 原文依据 → 位置 → 等级`。
优先检查结论—设计—分析链、效应与不确定性、具体偏倚机制和文献类型特有环节；证据不足
可以弃权，不得用常识补齐原文。

本技能辅助审稿，不做文件真实性鉴定、双人评审或临床/政策决策。检索只保留题面所需的
候选、来源、筛选和遗漏；不另建复杂台账或扩展报告字段。全文质量评价优先于增加候选数量，
离线快照不代表实时数据库覆盖。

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

### 1. 最小完成检索记录

从 `case.json` 与 `task.md` 提取研究问题、纳排范围和限制。按实际材料记录候选的标题、
标识、来源、相关性、纳排理由，以及实际查询、筛选、追踪和遗漏。未执行的查询或追踪不写成
已完成；无结果、冲突、缺失元数据和权限限制分别说明。完成这些必要记录后立即进入全文审稿，
不把时间耗在额外检索工程、格式装饰或增加候选数量上。

### 2. 先读全文，核对结论—设计—分析链

先读 Methods、Results、表格/图注及可得补充材料，再读摘要和 Discussion 的结论表述。对每篇
全文明确写出：实际研究设计、主要结论属于描述/关联/因果/预测中的哪一类、分析人群与分母、
比较组、结局和效应指标。若只有摘要或全文部分可读，保留可评价项，其余为 `insufficient_evidence`
并标为 `partial`；不得从摘要补造方法细节。

逐项回答三个审稿问题：设计能否回答该结论；实际分析是否对应设计和结局；Discussion/摘要的
结论是否超出 Results。观察性关联不得因 $P<0.05$ 改写成因果，预测模型不得只因区分度高就称
临床有效，单组前后变化不得自动归因于干预。样本量“较大”或结果显著均不等于证据充分。
结论措辞夸大首先影响 `evidence_sufficiency` 和 `reporting_completeness`；只有设计本身不能
回答主要问题时才降低 `research_design`，只有存在实际偏倚机制时才降低 `bias_risk`，不得因
一句过度声称把各维度机械抬为 `high`。

使用索引中的 `passage_id` 和原文短句支持判断；解释表格时同时查看表题、分母、效应值和脚注。
`not_reported`/`insufficient_evidence` 写明实际查看范围（`absence_scope`）。引文是复核入口，
不能替代对研究设计、偏倚机制或统计口径的解释。

### 3. 按设计选择检查点，并判断实际风险

每篇至少覆盖 `research_design`、`evidence_sufficiency`、`bias_risk`、
`reporting_completeness`。定量研究通常还需独立的 `sample_and_sampling`、
`measurement_and_outcomes`、`statistical_analysis`；按原文设计选择
`references/rubric.md` 的特有检查点，不适用项说明设计依据，不用四个泛化条目替代全文评价。

每个适用检查点先写原文显示的具体事实，再写它如何影响结论。`low` 需要支持该环节的正面
证据，不能仅因“有 Methods”或“做了检验”而给出；`some_concerns` 对应已识别但影响有限的
问题；`high` 需要直接威胁主要结论的严重机制。缺失报告不自动等于高风险，未知不与低风险
合并。同一事实可在不同维度提供上下文，但各条目必须回答不同问题，不能复制同一理由重复抬级。
统计检查至少覆盖适用的分母/分析人群、效应与区间、缺失数据、模型或校正变量、多重性以及
摘要与正文数值一致性，不能只复述 $P$ 值。

### 4. 终检与交付

先做审稿终检，再运行 finalize：逐篇检查四个核心维度和设计特有项是否真正评价；每条 `low`
是否有正面依据；主要结论是否被设计和分析支持；效应、分母和区间是否与结论口径一致；所有
`not_reported` 是否有查看范围；结论措辞问题是否被误写成设计或偏倚高风险。发现泛化评语或
重复抬级时，回到全文区分方法缺陷与表述问题，不通过增加无关字段或重复引文来掩盖缺项。

随后查看 `validation.errors`、`coverage` 和总体等级，修正引文或汇总错误。最终检查 `case_id`、
全部契约字段、候选与筛选记录、`uncertainties` 和 `change_records`；材料不足保留 `partial`。

## 结果契约

`result.json` 顶层至少包含：

- `case_id`、`status`（`success`/`partial`/`failed`）、`output_contract`；
- `main_results`：`appraisals`、`candidates`、`search_trace`、`omissions`、`coverage`、
  `overall_risk` 和 `validation`；
- `evidence`：证据索引、评价输入、逐条证据记录及人类可读报告的位置；
- `uncertainties`：缺失、冲突、不可解析、范围限制和未填契约字段；
- `change_records`：索引、语义评价、校验和降级动作的可审计记录。

总体等级由脚本按公开阈值重算，不能由 appraisal 中自报的分数覆盖。`success` 只表示本次
记录通过内部完整性校验，不表示研究结论被证明正确；存在引文不符、核心维度缺失、无评价
记录或未完成搜索说明时为 `partial`。

## 资源与最小示例

- `references/rubric.md`：维度、检查点、证据要求、等级和汇总规则。
- `references/output_schema.md`：`appraisal.json` 的可复制模板、搜索记录和证据字段。
- `scripts/index_sources.py`：实际文本层读取与稳定定位索引。
- `scripts/finalize_appraisal.py`：引文回查、覆盖检查、等级复算和契约镜像。
- `examples/`：**完全合成示例**，含一篇虚构文本、虚构检索快照和一份手工构造的评价输入；
  运行方法及其真实生成输出见示例说明，不是平台正式案例答案。

在 64 次模型请求/900 秒预算内，索引和最小检索记录完成后，把主要时间用于全文 Methods、
Results 和结论的实质审稿，最后留一次校验和一次修订机会。不要扩展检索工程，也不要为了
覆盖更多论文而牺牲设计特有检查点和风险判断。
