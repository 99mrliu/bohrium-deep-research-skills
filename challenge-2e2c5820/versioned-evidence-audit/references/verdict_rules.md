# 判定、版本比较与输出规则

## 单版本判定优先级

按以下顺序取第一个命中项，不计算总分：

1. `readable=false` 或 `coverage_complete=false` → `undetermined`。
2. 任一有效硬门槛为 `violated` 或 `conflicting` → `infeasible`。
3. 任一 `missing` 或 `unknown` → `conditionally_feasible`。
4. 任一非硬门槛 `violated` 或 `conflicting` → `conditionally_feasible`；case 明示硬阈值时该检查已在第 2 步处理。
5. 16 项全部 `satisfied` 或 `not_applicable` → `feasible`。

`not_applicable` 也需要证据。未报告永远不是 satisfied。infeasible 是被审版本的科学/开工结论，不代表脚本运行失败；完整审查和契约填写成功时，result.json 仍可 `status=success`。

## 显式开工条件

所有非 satisfied/NA 判断都进入该版条件清单，保留 check_id、judge、action、owner、acceptance_criterion。硬门槛 violated/conflicting 同时标为 blocker；missing/unknown 虽未必证明不可行，也必须关闭相应条件后才能按 feasible 理解。条件不是“进一步确认”的同义反复，而是有动作、责任方和验收标准的可关闭事项。

## 逐版本证据差异

仅比较相邻版本中同一 check_id 的：

- 状态是否改变；
- evidence 的 source_id/path/locator/quote 是否改变；
- 硬 blocker 是否新增或解除；
- 前版未关闭且新版仍未关闭的条件。

证据相同但 finding 文字改变不会制造差异行。方案文本变了而状态和引文未变时，由 Agent 在 `version_notes` 说明；notes 不参与门槛运算。差异报告不按缺失数量、条件数量或总分排名。

## result.json 状态

- `success`：finalize 完成、全部版本可读且覆盖完整，所有契约字段均由 Agent 明确填写或从已核实结果安全映射；版本可以是 infeasible。
- `partial`：至少一版不可读/覆盖不全，或契约字段只能保留诚实占位，或 init/失败恢复阶段尚未完成严格审查。
- init 总是先写 `partial`，并保留契约全部字段及 case_id、sources、uncertainty、change_record。
- finalize 校验失败返回非零，保留/写入带错误原因的 partial result；绝不把失败改成 success。

缺失字符串、数值、布尔字段用 `null`，缺失数组用 `[]`，缺失对象递归保留子字段占位（无子字段时为 `{}`），并在 uncertainty 列出完整字段路径。明确提供的空数组/空对象不会被自动当成成功值之外的特殊“通过”；它们仍按契约校验，且不会与缺失字段混淆。

## 契约字段安全映射

Agent 应先填写 `audit.contract_results`。仅在字段缺失时，脚本可做以下保守映射；明确值优先：

| 归一化字段名 | 来源 |
|---|---|
| `case_id` | 脚本保留字段，取 case |
| `plan_verdicts` / `verdicts` / `feasibility_by_version` | 各版 verdict 对象 |
| `feasibility` / `verdict` | 仅单版本时取该版 verdict；多版本且目标类型为 object 时取各版对象 |
| `selected_plan_id` / `recommended_version` | 有证据的 recommendation.selected_plan_id，否则仍为缺失 |
| `recommendation` | recommendation rationale |
| `conditions` / `start_conditions` / `conditions_to_start` | 全部版本的开工条件数组 |
| `evidence_matrix` | 固定文件名 `evidence_matrix.md` |
| `version_comparison` | 固定文件名 `version_comparison.md` |
| `sources` / `status` / `uncertainty` / `change_record` | 脚本保留字段，取实际运行记录 |

映射值还必须通过字段 spec 的类型检查，否则保留占位并列 uncertainty。其他名称不猜测。契约的对象 properties/fields/outputs 与数组 items 会递归校验；常见 type、enum、required、minimum/maximum、minLength/maxLength、minItems/maxItems、pattern 也会检查。
