# 合成示例的实测输出摘要

本摘要来自本地真实执行，**仅为合成示例**，不是平台正式案例、作者代码、原始数据复现或独立数学 Oracle 结果。完整 `intervention_report.json`、`intervention_report.md` 和 `result.json` 由 `run_example.sh` 生成。

- `case_id`: `synthetic-intervention-root-001`
- 实际运行数：2 个基线 + 4 个干预。
- `completion_status`: `complete`
- `status`: `partial`（所有材料和候选均为合成）
- 两个基线的 root 均为 `0.7390851332151607`，与目标 `0.7390851332` 的绝对误差为 `1.5160650512768825e-11`，在 `1e-6` 内。

| candidate | intervention | root delta from own baseline | effect status | paper comparison |
|---|---|---:|---|---|
| bisection | iteration_budget_8 | +0.0011492417848393277 | effect_detected | mismatched |
| bisection | omp_threads_2 | 0.0 | no_effect_detected | matched |
| newton | iteration_budget_8 | 0.0 | no_effect_detected | matched |
| newton | omp_threads_2 | 0.0 | no_effect_detected | matched |

`no_effect_detected` 只表示本次未超过事前效应阈值，不证明该因素普遍无关。完整结果保留每次 argv、OMP 值、stdout/stderr、指标、效应界限、论文目标来源与不确定性，并平铺所有示例契约字段。
