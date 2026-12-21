---
name: relation-auditor
description: >-
  面向科研文献完整译文的下游语义保真审校与可追溯修订。用硬锚点规则和 Agent 语义裁决双通道检查数字、范围、百分比、单位、公式、DOI/URL、引用与图表编号，执行 CSV 术语表，核验否定、比较、排他限定、条件、因果、让步和指代，并输出双语对照、纯译文、fresh QA 与 before/after/rationale 修订台账。适用于已有或正在逐节生成的源文—译文记录；不是版面分析或分段工具，不做无依据自动替换。
---

# relation-auditor

## 目标与边界

本 Skill 负责**译后保真、证据定位和针对性修订**，不负责 PDF 版面分段、栏序恢复或自动翻译。输入记录可以来自 Agent 的完整翻译流程；本 Skill 保留其既有章节和定位，不重新设计版面结构。

两条通道缺一不可：

1. **硬锚点通道**：脚本对数字、数值范围、百分比、带数单位、LaTeX 公式、DOI、URL、方括号文献编号和图表编号做多重集核对；缺失与新增都报硬失败。CSV 术语表是实际检查约束，不是提示装饰。
2. **语义关系通道**：脚本只发现否定、比较、排他限定、条件、因果、让步、指代的候选线索。Agent 必须回到原文裁决 `preserved`、`violated` 或 `uncertain`，填写双方精确证据和理由；线索命中本身不是“翻译正确”的证明。

脚本**绝不改译文**。每次修订由 Agent 根据当前原文执行，记录整段 `before`、`after`、`source_evidence`、`rationale`、`reviewer: Agent` 和基线 `finding_ids`。最终化会对当前记录重新审计，不信任旧报告；未解决硬失败、未决语义复核或缺失动态合同字段都会得到诚实的 `partial`。

## 运行时路径与不可违反的契约

### 输入：`/input`

1. 读取真实的 `/input/task.md`、`/input/case.json` 以及 case 中列出的实际论文材料。不得按文件名、领域标签或本说明中的合成内容猜正式答案。
2. 从实际 `case.json` 读取真实 `case_id`（兼容顶层 `case_id`、`id`、`task_id` 或嵌套 `case`）。`finalize.py --case-id` 若与文件值冲突会拒绝运行；禁止编造 `case-001` 之类正式标识。
3. 逐项读取实际 `output_contract`。它是**动态合同**，本 Skill 不用固定字段列表替代它，不丢弃未知字段。支持直接字段映射、`properties`、`fields`、`required_fields` 等常见形态；特殊结构仍需 Agent 按原义映射。
4. 原论文是事实依据。材料缺失、无法判断、材料相互冲突、运行失败分别记录，不把未报告写成事实。

### 中间态：`/app/work`

只把可重建中间态放在这里，例如：

- `records.section-*.json`：逐节即时保存的当前完整翻译记录；
- `records.current.json`：去重、按任务顺序合并后的当前记录；
- `records.baseline.json`：本轮针对性修订前的快照；
- `glossary.csv`、`baseline_qa_report.json`、`repair_ledger.json`；
- `contract_values.json`：Agent 对动态 `output_contract` 中任务特定字段的真实回答；
- PDF 文本抽取、OCR 和页面检查中间文件。

定位本 Skill 安装目录为 `SKILL_DIR`（平台通常安装到 `/skills/weekly-skill`），使用 `PYTHONDONTWRITEBYTECODE=1 python3 "$SKILL_DIR/scripts/..."`。脚本仅依赖 Python 3 标准库，不读取作者本机路径。

### 最终输出：`/app/output`

至少生成以下实际文件，而不只是 JSON 中的路径声明：

- `result.json`：真实 `case_id`、状态、来源定位、不确定性、动态合同全部字段及文件引用；
- `bilingual.md`：逐段 Source/Target、locator、status、rationale；
- `translation_zh.md`：完整中文译文，不是摘要；
- `change_log.json`：校验后的 Agent 修订台账，标准 JSON 数组；无修订时为 `[]`，不能省略；
- `qa_report.json`：finalize 当场重新生成的当前报告。

本方向不承诺 Office/幻灯片交付；若动态合同另需可编辑 Office、图示等，则按平台要求另做真实 PDF/PNG 预览，不得伪造渲染状态。

## 时间、请求数与提前 partial

总预算为 **900 秒、64 次模型请求，单次响应含推理最多 16384 tokens**。平台记录模型、版本和原生轨迹；不得自造分数或调用次数。

- **0–60 秒**：读合同与材料，确认真实 case_id，建立工作文件，并立刻写 `/app/output/result.json` 的提前 `partial` 版本。此时也要列出动态合同全部字段，未完成的值用 `null`，在 `contract_missing_fields` 和 `status_reasons` 说明；同时写已有 sources、uncertainty 和已生成文件路径。
- **翻译与审校阶段**：逐节保存，避免长文末尾才落盘。按任务规模合并低风险审校请求，但代词、否定、限定、因果不得因省请求而跳过。
- **针对性修复阶段**：只重读和修改受影响 segment，不重译整篇；修改后同步更新该段的 semantic_reviews，旧证据不再匹配时脚本会拒绝 stale review。
- **至少预留 120 秒**：全量 fresh audit、ledger 校验、最终渲染、动态合同完整性检查和文件存在性检查。若预算接近上限，先交付带明确限制的 `partial`，不要牺牲完整性或伪造成功。

三次案例、三次重复以及基础 Agent 对照由平台执行；本地合成例不替代平台测评。

## 标准执行流程

### 1. 完整翻译并逐节建立记录

遵循任务指定范围完整翻译标题、摘要、正文、图注、表头/单元格、公式与编号、引用标记和任务要求的其他部分。不得用大意、摘要或改写冒充全文翻译。记录文件使用标准 JSON 数组，每条 object 至少含：

`segment_id/source/target/locator/rationale/status`

使用稳定且唯一的 segment_id，locator 保留页码、章节、段落、图表或公式位置。跨页只影响定位，不在此 Skill 中重新做版面分段。每完成一节立即写入 `/app/work/records.section-*.json`，再合并当前版本并运行一次审校；合并时排除重复 segment_id，确认没有漏段。

### 2. 建立并执行术语表

优先使用任务给定术语表；若需补充，Agent 依据原文和领域语境建立 `/app/work/glossary.csv`。CSV 必须有 `source,target`，可含 `case_sensitive,forbidden_variants,note`。不要凭领域标签臆造术语。

运行：

```bash
PYTHONDONTWRITEBYTECODE=1 python3 "$SKILL_DIR/scripts/audit_translation.py" \
  --records /app/work/records.current.json \
  --glossary /app/work/glossary.csv \
  --case-id '实际case_id' \
  --output /app/work/current_qa_report.json
```

源段出现术语源文时，译文必须出现规定译名，禁用变体不得出现。脚本只报告，不做全局替换。多义词是否适合锁定译名由 Agent 判断；必要时修正术语表并留下理由，而不是绕过失败。

### 3. Agent 裁决语义关系

对报告中的 `semantic_review` 和 Agent 自行发现的其他关系逐段阅读原译文，把裁决写入**当前记录**的可选 `semantic_reviews`。每项包含：

- `relation_type`：八类之一；`direction`：`source_to_target` 或 `target_to_source`；
- `verdict`：`preserved` / `violated` / `uncertain`；
- `source_evidence`、`target_evidence`：分别是当前 source、target 的非空精确子串；
- `reviewer: Agent` 和具体 `rationale`。

目标新增否定、因果、比较等也会形成 `target_to_source` 候选，必须判断是合理显化还是无中生有。脚本无法靠词典证明命题等价；即使全部通过，也须在交付说明中保留**人工复核代词/否定/限定/因果**的清单。无法裁决时用 `uncertain`，finalize 为 `partial`，不得编造 `preserved`。

### 4. 依据原文做针对性修订

先保存基线记录和基线报告。对每个 `violated`、硬锚点或术语失败，Agent 回查 locator 指向的原文，只修改必要部分；禁止无证据自动替换、批量润色或把未读内容补成事实。

将整段 before/after 写入 `/app/work/repair_ledger.json`。finalize 强制检查：

- before 与 baseline target 完全一致，after 与当前 target 完全一致；
- source_evidence 是当前 source 的精确子串，source 在前后记录中未变；
- locator 匹配、reviewer 为 Agent、status 为 applied、rationale 非空；
- 所有 finding_ids 存在于提供的基线报告；
- baseline 与 final 之间每个发生变化的 target 都有且只有一条台账；未登记变化会拒绝。

这能验证可追溯性和一致性，但不能把错误理由自动变成科学真理；Agent 仍须对修订内容负责。详见 `references/format.md`。

### 5. 最终化：必须 fresh audit

```bash
PYTHONDONTWRITEBYTECODE=1 python3 "$SKILL_DIR/scripts/finalize.py" \
  --records /app/work/records.current.json \
  --glossary /app/work/glossary.csv \
  --baseline-records /app/work/records.baseline.json \
  --baseline-report /app/work/baseline_qa_report.json \
  --ledger /app/work/repair_ledger.json \
  --case-json /input/case.json \
  --contract-values /app/work/contract_values.json \
  --output-dir /app/output
```

没有修订时可省略 baseline 和 ledger；有 ledger 就必须有 baseline-records。baseline-report 只用于对比及 finding_id 溯源，当前 status 永远来自本次重新审计。若某动态字段不是自动产物（例如 `answer`、任务特定结构化结果），Agent 必须在 `contract_values.json` 填真实值。缺字段会被置 `null` 并标 `partial`，不能静默删除。

退出码：audit 的 `0` 只表示没有硬失败，仍须检查是否有 open review；`1` 表示硬失败。finalize 的 `0` 为 success，`1` 为 partial，`2` 为输入、台账或合同一致性错误。

## 动态 output_contract 与 result.json

自动产物常用键包括 `case_id,status,sources,uncertainty,change_records,qa_report,bilingual,translation_zh,change_log_file,summary,comparison`。这些不是允许忽略实际合同的固定白名单。

1. 把合同要求的每个字段名原样放到 result 顶层；已知产物可复用自动值。
2. 任务特定字段由 Agent 通过 `--contract-values` 提供，可包含合同未显式列出但任务要求的真实字段。
3. contract values 不得覆盖脚本生成的 case_id、status、summary、sources、uncertainty 等证据字段，冲突会拒绝运行；硬失败或待复核存在时自动降为 `partial`。
4. `output_contract_fields` 记录解析到的字段，`contract_missing_fields` 列出未填字段。任何非空缺失列表都不得声称 success。
5. 若合同形态无法可靠解析，Agent 应按原文人工建立完整 values，并把解析限制写进 uncertainty/status_reasons，而不是猜一个字段。

## 异常与人工接管

- **PDF 文字层缺失或跨栏混乱**：用平台 PDF 文本和渲染工具查看真实页面，必要时 OCR；保留页码与区域定位。本 Skill 不把错误抽取顺序当成正确原文。
- **扫描件模糊、公式/表格是图片**：对照渲染页逐项转录。看不清的数字、上下标、表头或引用标 `uncertain`/空 target + `untranslated`，写明页码和人工接管位置；绝不猜值。
- **参考文献无法解析**：保留原始标记和 URL/DOI，说明解析边界；不要虚构文献元数据。
- **原文残缺、材料缺失或冲突**：分别标 `missing`、`uncertain` 或冲突说明，保留可见证据，不补造科研数据。
- **混合语言**：区分应保留的专名、缩写、基因/化学符号与漏译。非目标语言长段须 Agent 检查；脚本锚点通过不代表已经完整翻译。
- **空译文/失败状态**：产生 completeness 硬失败，最终 `partial`。已翻译部分照常逐节保存和渲染，明确未完成范围。
- **服务或工具失败**：保留最近可用记录和实际错误，不用“已运行”替代真实状态。

## 可复核合成例

`examples/synthetic/` 是明确标注的合成数据，包含故意有错的 baseline、Agent 修订后的 records、术语表、台账和真实生成输出。它覆盖图注、表号、公式、数字/范围/百分比/单位、DOI/URL、引用，以及否定、比较、排他、条件、因果、让步和指代。

复现命令及实测口径见 `examples/synthetic/README.md`；方法边界见 `references/method.md`。示例的 21→0 只是同一合成记录集的可重复发现数变化，**不是平台增益、基础 Agent 对照或正式案例成绩**。
