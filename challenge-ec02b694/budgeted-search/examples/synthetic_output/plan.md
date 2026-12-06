# 预算约束有限域多目标实验搜索计划

> **SYNTHETIC / 合成演示：响应值仅用于算法验证，不得作为实验事实。**

- case_id：`SYNTH-EC02B694-001`
- 结果状态：`partial`；范围：machine_checkable_planning_and_search_only_not_experimental_completion
- 研究目标：SYNTHETIC ONLY: demonstrate constrained enzyme-response planning; these are not real experimental data or an official benchmark case.
- 停止：`awaiting_next_round` — Next point(s) are proposed; their responses remain unknown until measurement.

## 1. 建议与下一轮开机参数

当前按明确权重选出的已给值方案：`SYNTH-R3-BALANCED`；这只是 `best_supplied_observation`，不是全局最优或未来响应承诺。

参数：`ph=7`，`substrate=SYNTH_B`，`temperature_c=70`
响应：86 % (synthetic_example)；2 % (synthetic_example)

下一轮点 1：`ph=6`，`substrate=SYNTH_B`，`temperature_c=60`
  - 增量估计成本 `60`，估计 `1` 天；响应：**未测量**。
下一轮点 2：`ph=8`，`substrate=SYNTH_A`，`temperature_c=60`
  - 增量估计成本 `60`，估计 `1` 天；响应：**未测量**。

## 2. 响应定义与判读

| 指标 | 单位 | 方向 | 目标 | 可接受容差 | 测量方法 | 判读规则 |
|---|---|---|---|---|---|---|
| Synthetic yield response (`yield`) | % | maximize | 95 | 0 | SYNTHETIC value entry only; no real analytical method or future measurement is claimed. | For real use require independently calibrated measurement and predeclared QC; this fixture does not satisfy that requirement. |
| Synthetic impurity response (`impurity`) | % | minimize | 1 | 0.1 | SYNTHETIC value entry only; not real chromatography or experimental evidence. | For real use require validated analytical QC and batch blank checks; this fixture does not satisfy that requirement. |

## 3. 三个版本化候选的 Decimal 成本与响应比较

| plan_id / version | 参数 | 总成本 | 天数 | 单独预算可行 | Pareto层 | utility | 排序状态 |
|---|---|---:|---:|---|---:|---:|---|
| P-A / synthetic-v1 | ph=6, substrate=SYNTH_A, temperature_c=60 | 60 | 1 | True | 2 | 0.353846153846153846153846153846153846153846153846153846153846 | ranked_on_supplied_values |
|  | 成本项 synthetic enzyme | 20 × 1 = 20 |  |  |  |  |  |
|  | 成本项 synthetic instrument allocation | 40 × 1 = 40 |  |  |  |  |  |
| P-B / synthetic-v2 | ph=7, substrate=SYNTH_A, temperature_c=70 | 80 | 1 | True | 2 | 0.446666666666666666666666666666666666666666666666666666666667 | ranked_on_supplied_values |
|  | 成本项 synthetic enzyme | 20 × 2 = 40 |  |  |  |  |  |
|  | 成本项 synthetic instrument allocation | 40 × 1 = 40 |  |  |  |  |  |
| P-C / synthetic-v3 | ph=8, substrate=SYNTH_B, temperature_c=80 | 120 | 2 | False | — | — | unranked_missing_or_infeasible_responses |
|  | 成本项 synthetic enzyme | 20 × 2 = 40 |  |  |  |  |  |
|  | 成本项 synthetic instrument allocation | 40 × 2 = 80 |  |  |  |  |  |

## 4. 变量、对照和执行步骤

### 变量

```json
[
  {
    "name": "temperature_c",
    "role": "factor",
    "unit": "degree_C",
    "source_refs": [
      "S001"
    ]
  },
  {
    "name": "ph",
    "role": "factor",
    "unit": "pH",
    "source_refs": [
      "S001"
    ]
  },
  {
    "name": "substrate",
    "role": "categorical_factor",
    "unit": "synthetic_level",
    "source_refs": [
      "S001"
    ]
  },
  {
    "name": "synthetic mixing time",
    "role": "held_constant_control",
    "value": "10 min",
    "source_refs": []
  }
]
```

### 对照

```json
[
  {
    "id": "SYNTH-CONTROL-REFERENCE",
    "parameters_or_condition": "P-A alongside each synthetic batch",
    "purpose": "Illustrate an explicit reference control; actual laboratory suitability is unassessed."
  },
  {
    "id": "SYNTH-CONTROL-BLANK",
    "parameters_or_condition": "No-enzyme synthetic blank at the same substrate level",
    "purpose": "Illustrate background subtraction planning only."
  }
]
```

### 步骤

1. SYNTHETIC step 1: an expert must replace this illustrative protocol with a validated local SOP and approvals; do not execute this fixture.
2. SYNTHETIC step 2: conceptually prepare reference, blank and treatment conditions; randomize within the prospective block.
3. SYNTHETIC step 3: apply the exact next-point parameter mapping and record any deviation instead of silently snapping a failed setpoint.
4. SYNTHETIC step 4: obtain real measurements with a validated method, source locator, QC outcome and actual replicate count; return null if unavailable.
5. SYNTHETIC step 5: append measured observations and rerun; do not reuse synthetic responses in formal analysis.

每轮设置：

```json
{
  "batch_size": 2,
  "max_rounds": 4,
  "next_point_rule": "maximin",
  "replicate_policy": "SYNTHETIC protocol placeholder: three independent runs per point would be required, but costs here are per single fixture evaluation; not sufficient for execution.",
  "randomization_blocking": "SYNTHETIC placeholder: randomize within a block and include P-A reference; no actual random seed or batch was used.",
  "measurement_blinding": "Synthetic fixture has no real measurement; real execution requires an assessor-blinding decision.",
  "data_return_schema": "For each executed point return actual parameters, response value/unit/basis=measured, source_refs, cost, days, deviations; never replace missing values with predictions."
}
```

## 5. 逐轮成本、响应和停止轨迹

只有 `admitted=true` 的 evaluation 才增加 planned cumulative cost/days；违规或超资源行保留自身成本及 would-be 算术，但不会消耗执行预算。

| round | observation | 自身成本/天数 | planned cumulative cost/days | would-be cumulative cost/days | admitted | 排除原因 |
|---:|---|---:|---:|---:|---|---|
| 1 | candidate:P-A:round1 | 60 / 1 | 60 / 1 | 60 / 1 | true | — |
| 1 | candidate:P-B:round1 | 80 / 1 | 140 / 2 | 140 / 2 | true | — |
| 1 | candidate:P-C:round1 | 120 / 2 | 140 / 2 | 260 / 4 | false | hard_constraint_violation |
| 2 | SYNTH-R2-LOW-IMP | 60 / 1 | 200 / 3 | 200 / 3 | true | — |
| 2 | SYNTH-R2-HIGH-YIELD | 60 / 1 | 260 / 4 | 260 / 4 | true | — |
| 3 | SYNTH-R3-BALANCED | 60 / 1 | 320 / 5 | 320 / 5 | true | — |

预算轨迹：`{"currency": "CNY", "budget_cap": "700", "deadline_days": "15", "planned_cumulative_cost": "320", "planned_cumulative_days": "5", "remaining_cost": "380", "remaining_days": "10", "admitted_evaluation_count": 5, "rejected_evaluation_count": 1, "all_listed_evaluations_would_be_cost": "440", "all_listed_evaluations_would_be_days": "7", "semantics": "prospective execution arithmetic over admitted evaluations only; rejected comparisons never consume remaining resources; not actual spend, booking, or procurement"}`

完整逐目标归一化、Pareto 层、支配关系和 stopping 配置见 `search_trace.json`，不要只按表中 utility 推断科学最优。

## 6. 风险、异常和确认门

- {"action":"Exclude/pause; do not silently clip or relax the limit; request expert review.","risk":"Synthetic P-C violates the synthetic 75 degree C equipment ceiling.","trigger":"temperature_c > 75 or actual equipment deviation"}
- {"action":"Reject formal use; all such rows require --synthetic and result status remains partial.","risk":"Synthetic values may be mistaken for scientific observations.","trigger":"Any use outside algorithm regression testing"}
- {"action":"Replace with validated source-grounded methods and reconcile replicate cost/time before approval.","risk":"Illustrative QC and replicate policy is not a real protocol.","trigger":"Before any laboratory execution"}

Do not commence execution until applicable safety, ethics, equipment, booking, price, and expert confirmations are resolved. Prospective constraints are not approvals.

- [ ] SYNTHETIC ONLY: an actual execution would require safety/ethics and equipment-owner review.
- [ ] Confirm real measurement methods, acceptance criteria, replication, resource quantities, price/booking and cumulative cost accounting.
- [ ] Resolve the deliberately infeasible P-C candidate instead of accepting its exclusion as an equipment approval.

## 7. 来源定位与限制

- `S001` `examples/synthetic_case.json`；SHA-256 `2270a4ed808b0c2f05f54178013488ddf9872514ac01f5d0b43907c933fc8517`。定位：`[{"locator": "JSON pointers /parameter_domains and /candidate_plans", "supports": "Synthetic domains and candidate parameters/cost arithmetic only.", "quote": "SYNTHETIC ONLY"}]`
- `S002` `examples/synthetic_task.md`；SHA-256 `55fa89ecff435a38a60c17b0b06d4683bcf92c401f6fea177be5b335fee2548d`。定位：`[{"locator": "Paragraph 2", "supports": "Deliberate synthetic 75 degree C conflict and exclusion instruction only.", "quote": "The evaluator must exclude that point rather than silently change it."}]`

缺失响应不参与响应 Pareto 比较；未预测下一轮响应。成本与时间均为前瞻性估计。安全阈值不得由搜索算法自动放宽。
