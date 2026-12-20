# 实验方案资源与风险可行性审查 Skill

## 好任务

实验方案在科学原理上合理，并不等于能够按约束开工。设备型号与能力、库存和采购、样本及耗材、审批、成本、步骤依赖、既有预订和截止时间分散在不同材料中，任何未核实项都可能改变版本结论。本作品审查实际提供的每个方案版本，把缺失信息与明确违规分开，并将结论定位到来源、参数、清单行和步骤，避免把“方案未写”误判为“条件已满足”。

## 好作品

Skill 使用 Python 3 标准库，无第三方依赖。运行时读取 `/input/case.json`、`/input/task.md` 及实际材料，在 `/app/work` 构造规范化审查，在 `/app/output` 生成结果：

```bash
python3 /skills/weekly-skill/scripts/resource_audit.py init \
  --case /input/case.json --output-dir /app/output
python3 /skills/weekly-skill/scripts/resource_audit.py finalize \
  --case /input/case.json --review /app/work/normalized_review.json \
  --output-dir /app/output
```

`init` 先写入含 `case_id` 和全部原始输出合同字段的诚实 `partial`。Agent 按 `references/normalized-schema.md` 逐版本填写七类审查、引文、有限参数域、资源、样本、成本、审批和 DAG 步骤；`finalize` 复算 Decimal 算术与确定性非抢占排程，生成 `result.json`、`calculations.json`、`resource_ledger.md`、`schedule.csv` 和 `feasibility_report.md`。报告逐版本完整列出七类审查的状态、发现、证据和纠正条件，便于直接复核；缺失合同值保留为 `null`，校验失败返回非零并保留错误与适用范围。

本作品适用于具有明确候选方案和资源/时间/合规材料的版本化可行性审查，不用于预测实验响应、替代伦理或安全批准、虚构供应商承诺，也不主张贪心排程为全局最优。`examples/` 全部标注为合成示例，不是正式案例答案。

## 好效果

本地合成端到端用例真实执行 `init` 和 `finalize`：A-fast-overdraw 因有限参数越界及样本/耗材缺口判为 `infeasible`，B-conditioned 因采购和审批未闭环判为 `conditionally_feasible`；两者实际排程分别为 13 和 17 小时，确定性选择 B-conditioned。回归检查同时确认七类定性发现完整进入报告，且原合同字段、来源、不确定性和变更记录均保留。

正式固定案例及加载/不加载 Skill 的公平对照由平台统一运行。本文件不把合成示例或本地检查表述为正式案例结果，也不预填测评分数。
