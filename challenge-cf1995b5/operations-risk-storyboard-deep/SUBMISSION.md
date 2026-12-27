# Operations Risk Storyboard — Deep Revision

## 好任务

科研人员需要把研究目标变成可排期、可执行、可复核的实验方案，而不是一份通用流程目录。本 Skill 聚焦“方案细化为运行表”这一高频环节：在给定候选计划、资源/价格/预约合同和真实材料后，补齐假设、变量、对照、参数依据、设备与人员、耗材库存、时间成本、风险责任人和异常处置，并给出可验证的优化建议。

## 好作品

调用方式：

```bash
python3 /skills/weekly-skill/scripts/bootstrap.py \
  --case /input/case.json --task /input/task.md \
  --work /app/work --output /app/output

# Agent 读取实际材料并作者化 /app/work/schedule_spec.json 后：
python3 /skills/weekly-skill/scripts/compile_runbook.py \
  --case /input/case.json --task /input/task.md \
  --spec /app/work/schedule_spec.json \
  --work /app/work --output /app/output
```

关键流程：

1. 读取实际 case/task/材料字节，审计三个候选的范围、枚举、精确算术、预算与期限。
2. 生成确定性 DAG 排期，检查设备/操作员互斥、可用窗、预约槽、依赖交接、精确增量成本、停机与固定延迟 what-if。
3. 要求每个参数提供选择依据、备选值、权衡、失败模式和确认状态。
4. 用 JSON pointer 或文本行号建立逐字证据账本，并双向核对 claim/evidence 回链。
5. 要求每个任务具备负责人、时长依据、前置条件、有序操作、安全控制、后置条件和记录。
6. 精确审计耗材需求与库存，输出执行检查清单、风险责任链和假设性优化探针。

主要输出包括 `result.json`、`plan.json`、`runbook.md`、`schedule.json`、`booking_sheet.md`、`validation.json`、`quality_report.json`、`parameter_decisions.json`、`evidence_ledger.json`、`execution_checklist.md`、`optimization_report.json`、`optimization.md` 和基线与扰动甘特图。

边界：所有时间均为相对计划分钟；不构成真实预约、报价、安全/伦理批准、科学有效性证明或实测性能。缺失信息保持 `partial`/`unknown`，证据不可读、引文不匹配、库存不足或 DAG 不可行时输出 `blocked`，不编造事实。

## 好效果

官方基线为 attempt `147758`，最终 70.00 分（partial）。本深度版本在原 70 分 operations-risk-storyboard 上恢复并增强，未使用 66 分方向。

本地可复核结果：

- 失败复现：6/6 项在 70 基线上失败，增强后 6/6 通过。
- 完整合成回归：通过；基线 480 分钟、停机场景 570 分钟、精确成本 176、无资源重叠。
- 深度质量：3/3 参数决策、9/9 可执行任务、8 条逐字证据、23/23 双向回链 claim。
- 深度负例：7/7 通过，覆盖缺失操作程序、缺失参数决策、伪引文、断回链、耗材短缺、风险无责任人、资源无关键性。
- 确定性：相同输入、spec 与路径连续编译两次，16 个输出文件逐字节一致。
- 资源与优化：精确库存需求 2、可用 2、剩余 0 并触发补货点提醒；报告 960 分钟期限余量、24 单位预算余量、4 个占用瓶颈和 3 个假设性优化探针。

以上是本地软件与合成示例结果，不是新的官方评分或真实实验结论。
