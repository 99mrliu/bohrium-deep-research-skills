# 数据模式、双向覆盖与失败策略

## 1. 文件与运行状态

| 文件 | 生成者 | 用途 |
|---|---|---|
| `work/plan.json` | init + Agent | 输入清单、contract、task-specific 要求登记 |
| `work/review_template.json` | init | 结构化审查模板，不是完成品 |
| `work/review.json` | Agent | 最终检查状态、证据、findings、缺失材料 |
| `work/review_report.md` | render-report 或 Agent | 完整人读报告 |
| `work/checkpoints.jsonl` | 脚本 | 追加式真实阶段事件 |
| `work/checkpoint.json` | 脚本 | 最近事件 |
| `work/finalize_errors.json` | finalize 失败时 | 可操作的失败原因 |
| `output/result.json` | init/finalize | 原 case_id + contract 全字段 |
| `output/review_report.md` | init/finalize | fallback 或验证后的正式报告 |

`init` 先写官方 partial fallback，再生成 plan。重跑 init 表示新运行，会重置 checkpoint；若已有有效工作，先备份。所有脚本持久化内容均为 UTF-8 文本。

## 2. plan.requirements 登记模式

```json
{
  "requirement_id": "R-001",
  "requirement": "检查主要结局是否有工具、方向和时点定义",
  "source": "task",
  "source_locator": {"document": "task.md", "section": "第2项"},
  "source_quote": "task.md 中对应要求的逐字原文",
  "applicability": "applicable",
  "rationale": "为何是独立检查以及适用范围"
}
```

plan 中 `task_analysis.registration_complete` 必须为 `true`，`unmapped_task_points` 必须为 `[]`。这是一项 Agent 的显式任务覆盖声明，脚本随后检查 plan→review 的 ID 和登记原文是否被保留，并验证每条 source_quote 能在登记材料中定位、task 快照哈希未漂移。脚本不通过关键词猜隐藏要求，也不把示例要求移植到官方案例。

## 3. review.requirements 检查模式

```json
{
  "requirement_id": "R-001",
  "requirement": "与 plan 完全一致",
  "source": "task",
  "source_quote": "与 plan 完全一致",
  "source_locator": {"document": "task.md", "section": "第2项"},
  "applicability": "applicable",
  "rationale": "检查边界",
  "check_status": "checked_with_findings",
  "evidence": [
    {
      "locator": {"document": "manuscript.md", "section": "Methods"},
      "quote": "实际原文",
      "supports": "原文只说明问卷评估，未给工具/评分，因此支持报告不完整而非工具无效"
    }
  ],
  "finding_ids": ["F-001"],
  "gap_reason": "仅 partial/not_checkable 时用于说明未覆盖范围"
}
```

`check_status` 合法值：

- `checked_clean`：已检查且未发现缺陷；必须至少一条可定位、支持 clean 的 evidence，`finding_ids=[]`。
- `checked_with_findings`：已检查且有 finding；至少一个双向 finding_id，并附实际 evidence。
- `partial`：只覆盖部分子项；必须说明 gap，并通常关联 missing_material。
- `not_checkable`：当前材料无法执行；必须说明 gap，并通常关联 missing_material。
- `not_applicable`：有充分理由不适用；无需伪造 evidence。

除 `not_applicable` 外，evidence 都必须非空。每条 evidence 有 `locator.document`、逐字 `quote` 和 `supports`。quote 会在 init 的 UTF-8 抽取快照中验证，仅忽略空白差异。

## 4. findings 模式

```json
{
  "finding_id": "F-001",
  "title": "主要结局测量定义不足",
  "requirement_id": "R-001",
  "defect_type": "variable_definition",
  "severity": "major",
  "locator": {"document": "manuscript.md", "section": "Methods"},
  "quote": "实际原文",
  "evidence": [
    {
      "locator": {"document": "manuscript.md", "section": "Methods"},
      "quote": "实际原文",
      "supports": "该句仅提供笼统问卷描述，缺少可重复测量定义"
    }
  ],
  "recommendation": "补充量表名称、版本、评分方向、范围与第12周评估流程。",
  "status": "confirmed"
}
```

必需字段不可省略。主 quote 和每条 evidence quote 都必须定位。每条 finding 只有一个主 requirement_id；对应 requirement 必须反向列出 finding_id。跨主题事实可以拆成多条 finding，或在另一 requirement 的 evidence 中说明，不允许悬空多对多关系。

## 5. missing_materials 与降级

```json
{
  "material_id": "M-001",
  "material": "研究方案与统计分析计划",
  "status": "not_provided",
  "reason": "全文明确说明未随稿提供。",
  "impact": "无法核实随机化实施与预设分析。",
  "requirement_ids": ["R-002"]
}
```

每条缺失材料必须关联至少一个 requirement，且被关联 requirement 必须为 partial/not_checkable。`limitations` 用自然语言说明剩余边界；`summary` 不得把不可检查写成无缺陷。

## 6. output_contract 宽容处理

支持：

1. 直接 dict：`{"summary":"string","findings":"array"}`；
2. JSON-schema-like dict：`{"properties":{...},"required":[...]}` 或 `{"fields":{...}}`；
3. list：`["summary","findings"]`；
4. descriptor list：`[{"name":"summary","type":"string"}]`。

`case_id` 始终取 case.json 原值。已知 canonical 字段由结构化 review 投影；同义字段包括 `issues`、`requirement_checks`、`coverage_matrix`、`material_gaps`、`overall_assessment` 等。其他自定义字段必须在 `review.contract_values` 中以同名字段填写。脚本不会用示例值冒充未知字段。fallback 会保留所有字段并使用空值/空容器，同时明确 `partial`。

## 7. 定稿拒绝条件

- plan 或 review 缺失、JSON 损坏、case_id 不一致；
- task 登记未完成，或仍有 unmapped_task_points；
- plan/review requirement ID 集合或登记原文漂移；
- requirement/finding/material 重复 ID；
- finding→requirement 或 requirement→finding 悬挂、单向或交叉不一致；
- requirement 状态缺失/非法，checked_clean 挂 finding，checked_with_findings 无 finding；
- checked_clean 没有实际可定位证据；
- finding 缺定位、原文、类型、严重度、证据、建议、status 或主 requirement_id；
- quote 不在声明材料中；
- 缺失材料未映射，或关联项未 partial/not_checkable；
- 不可读全文却声称 complete；
- report 缺少任一 requirement_id/finding_id；
- output_contract 自定义字段未填写。

## 8. 失败恢复矩阵

| 失败 | 行为 | 恢复 |
|---|---|---|
| case/task/全文缺失或不可读 | init 仍写 partial fallback，并记录 initialization_errors | 补材料后重跑 init；无法补齐则 review 中 not_checkable/partial |
| PDF 无 pdftotext、抽取为空或扫描件 | 标 unreadable，记录具体原因，不猜正文 | 使用 PDF/OCR 工具取得可读全文后重跑 init |
| 其他不支持的格式 | 不假装抽取成功，标 unsupported_format | 提供 UTF-8 可读全文并用 `--source` |
| Agent/进程中断 | 官方 fallback 或上一份有效输出仍在 | `resume`，从 next_action 继续 |
| completed checkpoint 校验失败 | 事件带 validation_errors，返回非零 | 修复真实文件，再记录同阶段 completed |
| review.json 缺失 | finalize 返回非零，保留 fallback | 从模板建立 review，再 validate/render/finalize |
| 双向覆盖或证据失败 | 不写无效官方结果，生成 finalize_errors.json | 按错误逐项修复，重跑 coverage_audited |
| report 缺失或漏 ID | finalize 失败并保留现有输出 | render-report 后重新 review_written |
| checkpoint JSONL 损坏 | resume/checkpoint 报具体行号 | 修复记录；不得跳过验证直接交付 |
| 自定义 contract 字段未填 | finalize 失败 | 在 review.contract_values 填同名字段 |

失败路径不会删除已有 result/report。成功 finalize 使用同目录临时文件和 `os.replace` 原子替换单个文件；两个文件分别写入，因此若在两次替换之间发生外部强制断电，应以 checkpoint 和 finalize 重跑恢复一致，而不能宣称跨文件事务。
