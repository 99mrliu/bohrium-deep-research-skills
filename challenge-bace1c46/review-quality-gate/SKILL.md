---
name: review-quality-gate
description: >-
  为文献研究质量评价建立可审计的双人/双通道复核与裁决流程：分离两次独立评价，逐检查点
  比较判断和证据，报告一致性与分歧，要求有理由的人工或模型裁决，并把未解决分歧、缺失
  证据和检索遗漏转为诚实 partial。适用于需要提高评价一致性、复核偏倚等级、追踪人工修改
  或比较基础 Agent 与 Skill Agent 输出的请求；不用于把一致率当作正确率或虚构人类评审。
---

# review-quality-gate：文献评价的复核与裁决质量门

## 目标与边界

本技能关注**评价过程是否可重复、分歧是否被看见、最终等级是否有裁决依据**，而不是重新
实现全文解析或来源真实性鉴定。输入可以是一篇论文及其候选检索记录；每个评价者都必须
回到实际原文记录检查点、标签、证据位置和理由。技能将两次评价转换成比较表、分歧清单、
裁决记录和质量门结果，使第二位研究者能复现“谁在何处以什么证据做了什么改动”。

一致性只描述两次标签是否相同，不能证明判断正确，也不能替代内容真实性核验。没有真实
人类参与者时，必须写 `model_independent_pass` 或其他实际通道，绝不能把模型第二遍输出
称为“双人独立评审”。只有一次评价、评价者相互看过答案或裁决未完成时，状态必须是
`partial`，并说明对结论的影响。

## 运行契约与资源

- 评测器通常将本技能放在 `/skills/weekly-skill`；原始输入为 `/input/case.json`、
  `/input/task.md` 和实际论文/PDF/离线检索材料。所有中间文件写 `/app/work`，最终文件写
  `/app/output`，不要修改 `/input` 或技能目录。
- `case_id` 使用 `case_id` → `id` → `caseId` 回退。递归寻找案例中的 `output_contract`、
  `contract`、`output_fields` 或 `required_fields`，镜像其全部字段；未知字段填 `null` 并
  记录原因，不能用编造的总体质量或检索覆盖率填充。
- 全程离线。只能使用实际提供的论文、Crossref/EuropePMC/publisher 快照、引用图和导入记录；
  不得把快照结果写成实时检索，不得虚构全文、引文、评审者、分数或人工操作。
- 脚本只依赖 Python 3 标准库。文本/PDF 的语义阅读由 Agent 完成；扫描件、只有摘要、图表
  不可读或权限失败时，相关检查点标 `insufficient_evidence`，并保留其他可完成项目。

## 调用步骤

设 `B` 为技能目录。先分别从实际材料形成两份**互相不可见**的评价 JSON，字段格式见
`references/review_schema.md`，保存为 `/app/work/review_a.json` 与 `/app/work/review_b.json`。
随后运行比较：

```bash
python3 "$B/scripts/compare_reviews.py" \
  --case /input/case.json \
  --review-a /app/work/review_a.json --review-b /app/work/review_b.json \
  --workdir /app/work --output-dir /app/output
```

该步骤立即写出 `result.json` 骨架、`comparison.json` 和 `comparison.md`。骨架的
`in_progress` 不是最终状态。检查分歧后，将每个不一致或缺失条目的裁决写入
`/app/work/adjudication.json`，再运行：

```bash
python3 "$B/scripts/finalize_review.py" \
  --case /input/case.json --comparison /app/work/comparison.json \
  --adjudication /app/work/adjudication.json \
  --output-dir /app/output
```

最终产出 `result.json` 与 `review_report.md`。正常处理（包括诚实 partial）返回 0；必要
JSON 无法读取返回 1；参数错误返回 2。比较或终检发现的错误必须保留在结果中，不可手工
删除以制造通过。

## 评价与裁决协议

### 1. 固定范围，独立评价

先从任务书提取研究问题、纳排标准、研究设计和报告范围，固定同一检查点集合。至少包含
`research_design`、`evidence_sufficiency`、`bias_risk`、`reporting_completeness`，再按文献
类型增加抽样、测量/结局、统计或综述检索等检查点。评价者 A 完成并落盘后再启动评价者 B；
B 的上下文不得包含 A 的标签、理由、分歧提示或本技能的预期结论。两者可以共享任务书、
原文和空白量表，但不能共享对方的评价。

每条记录必须有稳定 `item_id`、`dimension`、`label`、`rationale` 和 `evidence_refs`。证据
引用至少包含实际文件、页/段/表定位及连续原文短句；缺报要写查看范围，不把未报告等同于
未实施。适用标签为 `low`、`some_concerns`、`high`、`insufficient_evidence`、`not_reported`、
`not_applicable`，定义见 `references/adjudication_rules.md`。

### 2. 比较而非平均

比较脚本按 `(document_id, item_id)` 对齐两份记录，输出一致、标签分歧、单侧缺失、证据
引用重叠和覆盖率。观察一致率只在两次都有标签的条目上计算；Cohen's kappa 在可识别时
同时给出，样本过少或没有变异时保留 `null` 并解释，不能用百分比伪装成稳定性证明。
不同检查点不能因语义相似而自动合并；ID 不一致先作为过程错误处理。

### 3. 显式裁决

所有 `disagree`、`missing_a`、`missing_b` 都必须有 `adjudication.json` 中的 decision，包含
`final_label`、实际裁决者/通道、针对争议点的理由和最终证据引用。裁决者必须重新查看原文，
不能简单取平均、按多数投票或默认采用 A。没有足够证据时最终标签可以是
`insufficient_evidence`，但仍要写明争议和查看范围。完全一致不等于免于证据质量门；两条
相同但没有证据的记录仍然不通过。

若裁决改变了双方标签，或补充/删除证据，必须在 `change_records` 追加旧值、新值、原因和
证据位置；不得覆盖历史 review 文件。人工修改应保存为新的 decision，不要把人工痕迹写成
模型原始输出。未裁决分歧保留为 `unresolved`，最终状态为 `partial`。

### 4. 检索、遗漏与最终质量门

候选文献和筛选过程放在 adjudication 的 `candidates`、`search_trace`、`omissions` 中，逐条
记录来源、查询、纳排理由、排序/追踪依据及未搜索来源。空结果、元数据冲突、全文权限和
引用图缺失分别报告；不要以候选数量替代证据质量。

终检质量门包括：两次评价者身份/通道不同且独立性属实、核心检查点覆盖、最终标签有证据、
所有分歧已裁决、检索过程与遗漏说明存在、契约字段已处理。任一关键门未过则 `partial`；
没有任何可用评价或输入无法读取则 `failed`。总体风险按公开规则从最终条目重算，一致性
指标不会改变风险等级。

## result.json 结构

顶层至少含 `case_id`、`status`、`output_contract`、`main_results`、`evidence`、
`uncertainties`、`change_records`。`main_results` 包含 `final_appraisal`、`agreement`、
`disagreements`、`adjudications`、`quality_gates`、`candidates`、`search_trace`、`omissions`、
`coverage` 和 `overall_risk`；`evidence` 指向两次原始评价、比较文件、裁决文件及报告。
所有 output_contract 字段同时在 `output_contract` 中出现，并不冲突地镜像到顶层。

## 资源与合成示例

- `references/review_schema.md`：两份评价与裁决 JSON 的字段模板。
- `references/adjudication_rules.md`：标签、独立性、分歧、质量门和指标解释。
- `scripts/compare_reviews.py`：逐项对齐、观察一致率、kappa 和证据重叠。
- `scripts/finalize_review.py`：裁决完整性、最终评价、契约镜像与审计报告。
- `examples/`：**完全合成**的一篇论文、两份独立模型通道评价和一份裁决输入；含一处真实
  标签分歧，用于演示从分歧到可复核结论，而非正式案例答案。

预算紧张时优先保存两份原始评价和比较结果，再完成所有高风险/未知条目的裁决；没有时间
完成第二次评价时，交付单评价加 `partial`，不要伪造第二份文件。终检至少保留一次脚本
校验和一次人工/模型查看报告的机会。
