# Constraint Ledger Plus 提交说明

## 好任务

本作品处理有明确参数域、设备/材料约束、候选方案及资源预算的实验参数规划。实际困难在于候选值可能落在有限域之外，成本、期限或组合约束可能相互冲突，响应、成本与时间的取舍也可能缺少可复核记录。Skill 将来源定位、候选可行性、精确算术、响应取舍和下一步提议保存在同一审计链中；无可行解、材料缺失或证据不足时明确输出 partial，而不把规划结果写成实测、科学最优或安全批准。

## 好作品

在正式运行环境中只读 `/input/case.json`、`/input/task.md` 及实际来源材料，在 `/app/work` 编写证据规格，在 `/app/output` 保存结果。Python 3.9+ 标准库即可运行；PDF 来源另需系统 `pdftotext`。

```sh
python3 /skills/weekly-skill/scripts/ledger.py bootstrap --input /input --work /app/work --output /app/output
# Agent 阅读实际材料后编写 /app/work/evidence_spec.json
python3 /skills/weekly-skill/scripts/ledger.py verify --input /input --work /app/work --output /app/output --spec /app/work/evidence_spec.json
```

核心产物为 `result.json`、`revised_plan.json`、`candidate_assessment`（嵌于主结果）、`validation.json`、`evidence_ledger.json`、`sources.json`、`response_tradeoff.json`、`search_trace.json`、`plan.md` 和 `feasibility.svg`。`result.json` 保留 `case_id` 与输入 `output_contract.required_fields` 的全部字段。适用范围、输入规格、停止条件和异常语义见 `SKILL.md` 与 `references/`；`examples/` 提供可执行最小流程。

本版本保持证据账本、Decimal 成本/期限审计、Pareto/精确效用和有界 maximin 搜索不变，仅修正不可行候选省略响应值时的误判，并补齐本提交说明。不可行候选直接标为 `excluded_infeasible`；只有可行候选缺少所请求响应时才形成响应缺失 blocker。

## 好效果

本地证据来自真实执行的 **SYNTHETIC** 回归，不是正式案例结果、基础 Agent 对照或分数承诺。运行 `sh examples/invoke.sh` 会执行 bootstrap/verify、负例、早期 partial 和隔离复跑，并生成 `examples/output/run_report.json`。覆盖范围包括：来源引文定位、参数网格与组合约束、成本/预算/期限、响应单位与依据、Pareto/效用、累计预算内的下一步、无响应场景、候选身份冲突、单位继承与显式冲突、不可行候选省略响应，以及全部九类 verify 产物的逐字节确定性复跑。

新增回归先复现旧逻辑在不可行候选无响应时返回 partial 的问题，再验证修复后可行候选继续排序、不可行候选保持排除且主结果为 complete。正式三案例效果及相对基础 Agent 的增益由平台在相同条件下运行后判定；本说明不预填或预测该结果。
