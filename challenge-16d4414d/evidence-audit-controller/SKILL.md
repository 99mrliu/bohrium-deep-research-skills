---
name: evidence-audit-controller
description: "审查论文或科研材料的论证、证据、方法、统计报告、引用支持和跨章节一致性时使用；尤其适合需要逐条对抗误报、给出原文定位与可执行修订，或处理长文、PDF 解析失败、引用不可得和待复核项的交付型审查。不用于纯语言润色、翻译、查重、参考文献格式检查、原始数据复算、投稿建议，或只要摘要/主张证据图谱而无需候选裁决与交付质量门的任务。"
---

# Evidence Audit Controller：候选对抗裁决与交付质量控制

## 核心原则

不是尽可能多报问题，而是让每个候选先接受“指控—辩护—裁决”。每条候选都必须有：

1. **指控**：作者原句、passage、问题类型与具体断裂。
2. **上下文与角色**：完整相关段落；区分 `author/cited/hypothesis/control/limitation`。
3. **最强无辜解释**：以最有利、仍符合全文的方式解释作者，而非稻草人。
4. **反证检查**：主动寻找会推翻指控的限定、对照、后文收窄或其他证据。
5. **明确裁决**：`confirmed/rejected/pending`。confirmed 必须具体说明替代解释为何不成立；rejected 留痕但不进 findings；pending 写明缺什么材料或下一项检查。
6. **逐句修订**：confirmed 必须有可定位的 `target_quote`、动作、替换文本或所需证据，以及完成测试。

脚本只执行确定性质量门，不替 Agent 判断科学真伪。允许零 findings；不得为数量把 rejected/pending 升级为 confirmed。本技能不是跨章节图谱构建器，也不是单纯引文锚定器。

## 正式运行契约

- 安装：`/skills/weekly-skill`；仅 Python 3 标准库与已有 `pdftotext`。
- 输入：`/input/case.json`、`/input/task.md` 和实际论文材料。读取实际内容，不依据文件名或领域标签猜结论。
- 工作：`/app/work`。
- 最终：`/app/output/result.json`、`/app/output/review_report.md`、`/app/output/audit_trail.json`。
- `case.json` 可为 object/list；`output_contract` 可为 list/dict/缺失。结果始终保留原 `case_id`、原契约字段及默认七字段：`case_id/status/review_report/findings/sources/uncertainty/change_log`。
- 第一次脚本调用在抽取前先写诚实 partial。PDF 失败、扫描件、无 passages、不支持格式、核心章节未识别都进入不确定性记录，不编造。

## 执行步骤（在 900 秒、64 请求内完成）

通常 3 个脚本阶段加 2–6 次 Agent 阅读/修订即可，不需要外部服务。

### 1. 初始化、分段与保底交付

```bash
export SKILL=/skills/weekly-skill
python3 "$SKILL/scripts/init_audit.py" \
  --input /input --work /app/work --output /app/output
```

读取：

- `/app/work/passages.jsonl`：稳定 `passage_id/source/section/page/sequence/text`；PDF 按页再分段。
- `/app/work/case_context.json`：case、原契约、材料抽取状态、章节识别与限制。
- `/app/work/facet_plan.json`：六分面及跨章节检查问题。

### 2. Agent 通读、对抗裁决与覆盖登记

按 `source/page/sequence` 分段通读全部 passages。长文分批读取，每批记录已读 ID；没时间或材料缺失时如实使用 `pending/not_checked`，不得把未读部分写成 pass。

在 `/app/work/candidates.json` 写候选及裁决。完整字段和可运行骨架见 [references/schemas.md](references/schemas.md)，裁决策略见 [references/adversarial_protocol.md](references/adversarial_protocol.md)。也可把裁决字段放在 `/app/work/adjudications.json`，脚本按 `candidate_id` 合并并以后者覆盖前者。

每个 confirmed 至少要有：

- 原文 `quote + passage_id`，且 `context.text` 是同一 passage 的原文上下文并包含 quote；
- `evidence_spans` 中至少一个 `accusation` 和一个 `support` 或 `comparison` 角色；
- 非空的 `innocent_reading`、已执行的 `counterevidence_check`、具体 `alternative_rejection_basis`；
- `author_role=author`。若原句是 cited/hypothesis/control/limitation，不得直接判为作者自身缺陷；重新定位真正的作者主张，或 rejected/pending；
- 严重度三因素与合法 revision。标准见 [references/coverage_and_severity.md](references/coverage_and_severity.md)。

在 `/app/work/coverage.json` 写：

- `document_review`：`pass` 必须列出所有已读 passage IDs；否则 `pending/not_checked`；
- 六个精确键 `fact_check/citation_support/method_design/statistical_reporting/reasoning_chain/academic_norms`，以及 `cross_section`；
- 每项状态只能是 `pass/issues/pending/not_checked`，附 `note/passage_ids/candidate_ids`；
- 一个候选可用 `coverage_facets` 关联多个分面，避免同一根因重复造 finding。

### 3. 确定性裁决质量门

```bash
python3 "$SKILL/scripts/adjudicate.py" --work /app/work
```

产物：`gated_adjudications.json`、规范化 `coverage.json`、`gate_summary.json`。

- 退出 **0**：结构与覆盖门通过；科学材料不足导致的 pending 仍合法存在。
- 退出 **2**：至少一个质量门失败。读取 `gate_summary.json`，修复候选/覆盖后重跑。失败候选已自动降为 pending，不能进入 findings。
- 若无法修复，继续 finalize 交付 partial；不得删除失败候选来伪装通过。

主要门：quote/passage 精确匹配、上下文包含主张、角色防误判、confirmed 两类证据角色、反证与替代解释排除、严重度三因素、revision 可执行、root_cause_id 去重、全 passage 通读和七项覆盖一致。详见 schema 文档的错误码表。

### 4. 编译最终交付

```bash
python3 "$SKILL/scripts/finalize.py" --work /app/work --output /app/output
```

只有 confirmed 成为正式 findings；每条都有：

```text
location / quote / type / severity / rationale / basis / revision
```

`basis` 保留上下文、证据 spans、角色、无辜解释、反证和替代解释排除；`revision` 落到具体 target quote。`result.json` 和报告还保留 rejected、pending、覆盖矩阵、材料限制与 change log，`audit_trail.json` 保留完整裁决记录。

只有满足以下全部条件，status 才为 `complete`：质量门通过、无 pending、document_review=pass、七项覆盖均为 pass/issues、材料抽取无阻塞、自定义契约字段无未解释的 null。否则 `partial`，这不是脚本失败。

若原 `output_contract` 含额外自定义字段，可在 `/app/work/contract_values.json` 提供可靠值；不得覆盖默认七字段。缺失值保留 null 并在 `null_reasons` 说明，状态保持 partial。

## 异常处理

| 情况 | 必须行为 |
| --- | --- |
| PDF 无文本/扫描件/pdftotext 失败 | 登记 `scanned_or_empty/pdf_failed`，请求 OCR 或可读稿；不猜页内容。 |
| 引用全文不可得 | 可审稿件转述强度，但“引用不支持”保持 pending；列出所需全文/章节。 |
| hypothesis、negative control、limitation 看似矛盾 | 先按原角色作最强无辜解释；多数应 rejected，不误报作者实测矛盾。 |
| quote 不匹配、缺上下文/反证/修订 | 自动 pending，adjudicate 退出 2；修复后重跑。 |
| 长文未读完、分面 not_checked | 保留未检查状态，最终 partial；不得以空 findings 暗示无问题。 |
| 材料可审但没有成立问题 | 七项完成且无 pending 时可 complete，findings=[]。 |

## 本地合成验证

`examples/` 含完全虚构的计算材料/机器学习稿件、Agent 裁决文件、真实运行输出和失败夹具，全部显著标注 **SYNTHETIC / 合成示例，非正式结果**。命令与预期退出码见 [examples/COMMANDS.md](examples/COMMANDS.md)。正常示例演示 1 confirmed、1 rejected、1 pending；失败示例演示错误 quote 和缺 innocent_reading 自动 pending、退出 2、正式 findings 为 0。它们不是正式测试答案或分数证据。
