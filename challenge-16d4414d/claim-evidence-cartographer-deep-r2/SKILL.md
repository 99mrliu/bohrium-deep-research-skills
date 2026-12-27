---
name: claim-evidence-cartographer
description: 审查论文、预印本或科研报告的论证与章节衔接时触发：把摘要/引言/方法/结果/讨论中的主张及限定条件连成跨章节主张—证据图谱，核查核心结论的支撑与推理断裂，并用承诺—交付矩阵逐项核对引言承诺在方法和结果中的交付；适合“结论是否超出数据”“方法与结果是否回答研究问题”“给出句级依据和可执行修改”的任务。不用于单纯润色、翻译、查重、参考文献格式检查、原始数据复算，也不把仅做SHA256/原文锚定、文献列表核对或无正文的文件转换当作完整审查。
---

# Claim–Evidence Cartographer

## 目标与创新边界

本技能的核心不是通用审稿清单，也不是引文锚定器，而是两张相互引用的图：

1. **跨章节主张—证据图谱**：区分作者断言、他人观点、假设、局限和预期对照；保留范围、人群、时间、终点及限定语；检查核心作者主张是否有 `supports / qualifies / pending_review` 关系，并显式标出跨章节边。
2. **承诺—交付矩阵**：把引言或摘要中的分析承诺映射到方法和结果交付；缺哪一种交付就显示哪一种缺口，不用“结果不够充分”笼统代替。

原文块和 quote 复验只是基础正确性门。图谱缺口不会被脚本自动写成科学缺陷；没有证据时允许零 finding。脚本不检索或虚构外部文献，不重算原始数据，不声称 benchmark 分数。

## 运行契约

- 安装：`/skills/weekly-skill`；只依赖 Python 3 标准库与已有 `pdftotext`。
- 输入：`/input/case.json`、`/input/task.md` 及实际论文材料。必须读真实文件，不根据文件名或领域标签猜正文。
- 工作：`/app/work`；最终：`/app/output/result.json`、`review_report.md`、`claim_graph.json`、`promise_matrix.json`、`coverage.json`。
- `result.json` 保留原 `case_id`，并包含原 `output_contract` 声明的全部顶层字段。list、字段 dict、`fields`、JSON-Schema-like `properties/required` 均可处理；缺失或未知结构回退并留痕。`case_id/status/review_report/findings/sources/uncertainty/change_log` 始终存在，未知自定义字段置 null 并写明 `null_reasons`，不编造。
- 预算：900 秒、64 次模型请求内。第一次脚本调用即保存诚实 partial；长文不截断，按 chunk 覆盖。无法读完全部内容时最终仍为 partial。

## Agent 执行步骤

设 `SKILL=/skills/weekly-skill`。本地复跑时将路径换成本 bundle 的绝对路径。

### 1. 最先抽取、分块并写 partial

```bash
python3 "$SKILL/scripts/prepare_case.py" \
  --input-dir /input --work-dir /app/work --out-dir /app/output
```

先读 `/app/work/source_manifest.json`、`coverage_template.json`，再按清单读 `chunks/*.txt`。每个正文单元有稳定 `block_id`、章节候选和来源；PDF 另有页码。`blocks.json` 是定位索引。PDF 抽取失败、空白页、疑似扫描件、不支持格式、空文本均进入 manifest 和 uncertainty；章节候选不是结构事实，Agent 须结合原文纠正登记。

### 2. 逐块建模，不先凑 finding

在 `/app/work` 新建以下 JSON；详细字段、示例和枚举见 `references/workfile_schema.md`：

- `claims.json`：抽取摘要、引言、结果、讨论/结论的主张。`type` 只能是 `author_assertion / cited_view / hypothesis / limitation / control_expectation`。作者断言必须保留 `scope` 和 `qualifiers`；没有限定也明确写 `none stated`，不得从别处偷补限定。
- `evidence_links.json`：把主张连接到 `own_result / own_method / cited_source / figure_table / assumption`，关系为 `supports / qualifies / contradicts / pending_review`。`reason` 解释证据怎样作用于主张，而非只写“相关”。核心作者断言至少要有一条支撑、限定或待复核边。
- `promises.json`：每条承诺填 `required_delivery`（通常为 `["method","result"]`）及实际 `deliveries`。交付项必须指向方法或结果中的具体句块；没有交付就保留空数组，由脚本形成缺口。
- `findings.json`：只写可由原文和图谱关系支持的问题。允许空列表。
- `review_meta.json`：从 coverage template 转移并更新 chunks、sections、六分面和跨章节检查，另写 summary、uncertainty、change_log。每个 read chunk 必须列出其全部 block_id，不能以“已通读”代替清单。

可在一块多章节的 chunk 中同时记录，但必须逐块核查。若预算不足，优先完成摘要—结论—结果的核心图，再完成引言承诺—方法—结果矩阵；未读 chunk 保持 unread/partial，最终不得标 complete。

### 3. 做语义审查与反证式 Grill

按 `references/review_protocol.md` 检查六分面：事实核验、引用支持、方法设计、统计报告、论证链、学术规范，并完成六项跨章节检查。尤其比较摘要与正文、方法口径与结果、结果与讨论、局限与结论范围、图表与正文。

对 `strong=true` 或强度为 `causal / universal / preventive / predictive` 的作者主张写 **3–5 项** Grill：尝试从设计、替代解释、人群/时间/终点外推和限定条件推翻它，记录 `resisted / not_resisted / pending` 及回应。被抵御的挑战只留在图谱，不报 finding；未抵御的挑战也必须有独立 finding 证据才可报告。

论证链不新增工作文件。对每条 confirmed 的 `reasoning_gap / evidence_gap / method_design / cross_section_inconsistency`，在 `findings.reason` 中依次写清：**前提**（实际设计和测量）、**桥接**（从前提到主张必须假设什么）、**断裂**（哪一步没有证据或被材料反证）、**边界**（人群/时间/终点/强度如何超出）。同时在 `evidence_links.reason` 解释证据究竟支持、限定还是反驳哪一步；finding 必须链接同一主张的 claim-evidence 链，或链接具体的未交付 promise。

明确标注的 cited_view、hypothesis、limitation、control_expectation 不得直接作为作者缺陷。若 finding 只连接这些类型，构建器会拒绝 confirmed 并降为 pending_review；唯一例外是已有 `cited_source` 矛盾边、专门核查转述与来源是否相符的 `citation_support` finding，这不是把他人观点本身当成作者缺陷。

### 4. 写可执行 finding 与严重度

每个 finding 必须有：

- sentence 级 `location.block_id` 和逐字 `location.quote`；
- `facet`、`type`、`status=confirmed/pending_review`、可核对 `reason`；
- `severity=critical/major/minor/suggestion` 及 `severity_rationale`，分别说明核心结论影响、推理断裂、可修复性；
- `revision`：`target_quote` 必须与 finding quote 相同，`action` 和 `completion_test` 必填，并给 `replacement_text` 或 `required_evidence`。

`action` 和 `completion_test` 必须写到具体动作与可核对条件；只写“加强论证 / 充分证明 / 保持一致”会被降为 pending_review。承诺缺口可用 `promise_ids` 闭合，不要求再造一条 claim-evidence 链。

按协议判级：高结论影响+高推理断裂且难修复通常为 critical；高影响或高断裂通常为 major；局部可修且不影响主结论通常为 minor；纯可选改进为 suggestion。脚本计算推荐等级并检查一致性。待复核不是 confirmed 缺陷，不得给虚假确定性。

### 5. 构建并核验最终交付

```bash
python3 "$SKILL/scripts/build_review.py" \
  --work-dir /app/work --out-dir /app/output --strict
```

`--strict` 下任何结构/引用/覆盖错误退出 2，但仍先写出可检查的 partial 结果。常规模式退出 0 并把坏 block、缺 quote、引文不匹配等 finding 降为 pending_review。修复所有错误后重跑；不要绕过校验。最终人工检查：

需要逐字节复跑时，`prepare_case.py` 与 `build_review.py` 均可加 `--generated-at 2026-12-27T12:00:00+00:00`；它只固定产物时间戳，不改变审查逻辑。

1. result 的 case_id 与输入一致，契约字段无遗漏；未知字段有 null 原因。
2. 报告中的每条 quote 能回到指定块，revision 落在同一句。
3. 核心主张有合法关系，强主张有 3–5 个 Grill，所有承诺均显示交付或缺口。
4. 六分面、六项跨章节检查和全部 chunk 覆盖真实完成才为 complete；否则 partial。
5. PDF/扫描件/缺章节/外部引用不可达的边界在报告和 uncertainty 中可见。

## 最小合成示例

`examples/synthetic-input/` 是**虚构的 12 周单中心观察性短论文**，仅测 biomarker，却出现疾病预防和全成人外推，并有 adherence 承诺未交付；另含明确假设、他人观点和预期对照，用于验证不误报。`examples/synthetic-agent/` 是示例 Agent 工作 JSON，不是正式答案。

端到端复跑（输出会覆盖示例产物，工作文件放临时目录）：

```bash
BUNDLE=/skills/weekly-skill
WORK=/tmp/cec-synthetic-work
python3 "$BUNDLE/scripts/prepare_case.py" \
  --input-dir "$BUNDLE/examples/synthetic-input" \
  --work-dir "$WORK" --out-dir "$BUNDLE/examples/synthetic-output"
cp "$BUNDLE"/examples/synthetic-agent/*.json "$WORK"/
python3 "$BUNDLE/scripts/build_review.py" \
  --work-dir "$WORK" --out-dir "$BUNDLE/examples/synthetic-output" --strict
```

`examples/synthetic-output/` 内均为真实脚本生成的 **SYNTHETIC / 合成示例，非正式结果**。示例不代表平台固定案例、白板或测评结果。

## 限制与失败处置

- PDF 仅使用 `pdftotext -layout`；扫描件无文本、工具缺失、超时均记 `extract_error/no_text`，不猜页内容。空白页逐页登记。
- DOC/DOCX/RTF 与图片不会被该脚本伪解析，登记需要外部抽取或视觉检查。若平台另有工具，可先抽取为文本再重跑 prepare。
- 外部参考文献不可获取时，只能核查文内归属和已有材料，相关结论标 pending/uncertainty；不虚构 DOI、文献内容或检索事实。
- 任何工作 JSON 缺失或非法，最终 status=partial。没有足够依据时不强制报缺陷，零 finding 可以是合法结果。
- 详细工作 schema 见 `references/workfile_schema.md`；语义规则、严重度、覆盖和 Grill 见 `references/review_protocol.md`。
