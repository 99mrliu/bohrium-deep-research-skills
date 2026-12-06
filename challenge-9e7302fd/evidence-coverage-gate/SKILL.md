---
name: evidence-coverage-gate
description: 面向研究方法与统计审查的任务要求双向覆盖门控；从 task.md 登记检查项，以原文证据形成 findings，检查缺失材料与 partial 降级，提供 checkpoint/resume、失败恢复和原子化 result/review 输出，不执行统计数值复算。
---

# Evidence Coverage Gate

## 核心边界

本 Skill 的主产物是 **task-specific 要求 → 检查项 → finding** 的可审计双向覆盖矩阵，而不是统计复算器。不要计算或重算 P 值、置信区间、效应量、样本量或原文表格数值。可以审查统计方法是否适配、报告是否完整、解释是否越界，以及是否存在应当由复算工具另行处理的问题。

通用方法学清单只用于提示审查面。**任务要求必须由 Agent 阅读当前 `task.md` 后逐条登记**；不得把示例中的要求、缺陷或严重度当作隐藏案例答案。材料没有提供或无法抽取时，写 `partial` / `not_checkable`，不得猜测后写 `checked_clean`。

## 官方路径与固定交付

- 输入：`/input/case.json`、`/input/task.md` 与实际全文材料。
- 工作：`/app/work`。
- 输出：`/app/output/result.json` 和 `/app/output/review_report.md`。
- `result.json` 必须保留原 `case_id`，并包含 `output_contract` 声明的全部字段。脚本兼容 list/dict/JSON-schema-like contract；未知自定义字段由 `review.json.contract_values` 显式填写。
- 最终 `status` 由门控推导：存在缺失材料、`partial`、`not_checkable` 或未解决证据状态时为 `partial`。严重度门控与完成状态分开，不能用“有 major finding”代替“审查已完成”，也不能用“已读完”掩盖材料缺口。

## 必需流程

以下命令中的 `$SKILL_DIR` 指当前 Skill 目录；官方环境可使用本 Skill 的实际安装路径。全程只需 Python 3 标准库。

### 1. 初始化、抽取和立即回退

```bash
python3 "$SKILL_DIR/scripts/audit_gate.py" init \
  --input-dir /input --work-dir /app/work --output-dir /app/output
```

`init` 会：

1. 读取 `case.json` 与 `task.md`，直读 UTF-8 文本，并以 `pdftotext -layout` 抽取实际 PDF（含页码标记）及材料清单；
2. **立即**在官方输出路径写入诚实的 `partial` fallback；
3. 生成 `/app/work/plan.json`、`review_template.json` 和真实 checkpoint；
4. 对缺失、非 UTF-8 或不支持格式记录错误，不把 `task.md` 冒充全文。

如全文未被自动发现，用 `--source /input/实际文件名` 显式指定；若格式不可读，应取得可读文本后重跑 `init`，否则保留不可检查降级。重跑 `init` 会开始新一轮运行，因此已有有效审查时应先备份工作文件。

### 2. 阅读 task.md，登记任务特定要求

编辑 `/app/work/plan.json`：

- 将 task.md 拆成可独立检查的 `requirements`，使用稳定唯一 ID（建议 `R-001` 等）；
- 每条保留 `requirement`、`source`、`source_locator`、`source_quote`、`applicability`、`rationale`；
- task.md 的要求必须有逐字 `source_quote`，不能只写“按任务审查”；
- 参考 `references/methodology_checklist.md` 补充**有任务或材料依据的适用检查**，但不能用通用模板替代任务逐句登记；
- 完成登记后设 `task_analysis.registration_complete=true`，并将 `unmapped_task_points` 清空；若确实还有未映射点，不得假装完成，应继续拆分登记。

```bash
python3 "$SKILL_DIR/scripts/audit_gate.py" checkpoint \
  --work-dir /app/work --stage requirements_registered --status completed \
  --note "已逐句登记 task.md 要求"
```

完成 checkpoint 会实际检查 plan；失败时事件仍被记录但返回非零，必须修复后重记，不能跳过。

### 3. 阅读全文并建立 review.json

复制 `review_template.json` 为 `review.json`，保留 plan 中的全部 requirement ID 和登记原文。逐条执行检查，并填写：

- `check_status`：`checked_clean`、`checked_with_findings`、`partial`、`not_checkable` 或 `not_applicable`；
- `evidence`：非空证据对象列表，每项有 `locator.document`、可选 section/page/line、`quote`、`supports`；
- `finding_ids`：与该要求双向关联的 finding ID 列表；
- 任何降级项还需 `gap_reason`，或关联 `missing_materials` / 在 `limitations` 中明确说明。

`checked_clean` 不是“没发现问题”的快捷选项：至少一条实际原文证据必须能定位并支持该结论，且不能同时挂 finding。`not_applicable` 需要理由；不可读、未提供或证据不足不得写成 clean。

每条 finding 必须有：

- 唯一 `finding_id`、标题、**单个主 `requirement_id`**；
- `locator` 与逐字 `quote`；
- `defect_type`、`severity`；
- 非空 `evidence`（ locator + quote + supports ）；
- 可执行的 `recommendation`；
- `status`：`confirmed`、`partially_verified`、`unresolved` 或 `resolved`。`resolved` 还必须有 `resolution_evidence`。

若同一缺陷跨多个要求，选择一个主要求，并在其他要求的证据或说明中指向同一事实；必要时拆成不同 finding。不要建立无法双向校验的多对多隐式关系。缺陷类型和严重度门控见 `references/severity_and_defects.md`，完整字段规则见 `references/schema_and_failure_policy.md`。

### 4. 记录证据审查与覆盖审计

```bash
python3 "$SKILL_DIR/scripts/audit_gate.py" checkpoint \
  --work-dir /app/work --stage evidence_reviewed --status completed \
  --note "已阅读全文并记录每项检查状态"
python3 "$SKILL_DIR/scripts/audit_gate.py" checkpoint \
  --work-dir /app/work --stage coverage_audited --status completed \
  --note "已检查双向引用、重复 ID、覆盖缺口与 clean 证据"
```

`coverage_audited` 会拒绝：重复 ID、悬挂引用、单向关联、plan/review 要求漂移、pending/缺失状态、空 finding 证据、无法在材料中定位的 quote、无依据 `checked_clean`、缺失材料未导致 partial/not_checkable，以及未填的 contract 自定义字段。

### 5. 生成并检查 review_report.md

```bash
python3 "$SKILL_DIR/scripts/audit_gate.py" render-report --work-dir /app/work
python3 "$SKILL_DIR/scripts/audit_gate.py" checkpoint \
  --work-dir /app/work --stage review_written --status completed \
  --note "报告包含全部 requirement 与 finding"
```

可从结构化 review 确定性生成报告，避免矩阵与正文不一致。若手工编辑报告，仍须包含所有 requirement_id 和 finding_id，并保留缺失材料、实际证据、严重度、状态及修改建议。

### 6. 定稿

```bash
python3 "$SKILL_DIR/scripts/audit_gate.py" finalize \
  --work-dir /app/work --output-dir /app/output
```

只有验证通过才原子化替换官方输出。任何失败都会写 `/app/work/finalize_errors.json`，记录 failed checkpoint，并保留已有 fallback 或上一份有效输出。

### 7. 中断恢复

```bash
python3 "$SKILL_DIR/scripts/audit_gate.py" resume --work-dir /app/work
```

按 `next_action` 继续。不得仅凭上下文记忆声称某阶段完成；checkpoint 的 completed 状态依赖真实文件检查。若 checkpoint JSONL 损坏，修复或重建工作记录，不要直接 finalize 跳过验证。

## 最低内容覆盖

根据 task.md 和材料适用性覆盖：

1. 研究设计：问题/设计匹配、对照、随机化/分配隐藏、盲法、混杂、选择偏倚、时间顺序；
2. 变量定义：暴露/干预、结局、协变量、测量工具、单位、时点、缺失数据；
3. 统计方法：设计与模型适配、聚类/重复测量、多重性、假设与敏感性分析、统计报告；**不做数值复算**；
4. 样本量：主要结局、预期效应与变异、显著性/把握度、失访或设计效应、实际样本流程；
5. 结果报告：分母、流程、效应估计与不确定性、方案偏离、不良事件、阴性与阳性结果的一致性；
6. 六类横向质量：事实、引用、方法、统计、论证、规范。

## 诚实交付优先级

时间不足时，完成结构化 review 并明确未检查范围，再 finalize 为 `partial`，远优于编造 clean。只有无法形成有效 review 的紧急失败才保留 init fallback；fallback 不是正常完成品。报告不得声称外部文献已核实，除非实际核对；不得因合成示例中的缺陷模式而预设当前案例结论。
