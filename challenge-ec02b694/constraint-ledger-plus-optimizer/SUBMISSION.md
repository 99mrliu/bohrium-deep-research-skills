# Constraint Ledger Plus 2.1 提交说明

## 好任务

本作品面向具有有限参数域、组合约束、候选方案、响应指标和资源预算的实验参数优化。目标不是只给出合法参数，而是提高多目标取舍和有界搜索本身的质量：受支配候选不应因效用并列胜出，无序类别不应被当成连续刻度，域外点不应扭曲探索距离，有限枚举预算也不应只消耗在字典序前缀。

## 好作品

正式运行时只读 `/input/case.json`、`/input/task.md` 和实际来源，在 `/app/work` 编写证据规格，在 `/app/output` 生成结果。Python 3.9+ 标准库即可运行；PDF 来源需要系统 `pdftotext`。

```sh
python3 /skills/weekly-skill/scripts/ledger.py bootstrap --input /input --work /app/work --output /app/output
# Agent 阅读实际材料后编写 /app/work/evidence_spec.json
python3 /skills/weekly-skill/scripts/ledger.py verify --input /input --work /app/work --output /app/output --spec /app/work/evidence_spec.json
```

本版保留来源账本、Decimal 可行性/成本审计和原始候选身份，集中修改优化主链：

- **Pareto-first 效用选择**：所有 eligible 候选仍保留 Pareto layers、utility 和 regret，但 `best_supplied_evaluation` 只在第一 Pareto 层内比较效用，避免零权重并列选择受支配候选。
- **参数类型对应距离**：数值网格做归一化距离；无序 enum 使用 match/mismatch 距离，仅 `ordered=true` 使用声明位置距离。
- **约束感知锚点**：域外或离网格候选在 `anchor_audit` 中排除，不参与 maximin；域内但成本不可行的位置仍保留其几何记录。
- **覆盖导向的有界枚举**：完整枚举保持 canonical Cartesian；capped 时先检查上下界角点，再用各轴 coprime stride 生成 deterministic domain-cover lattice，并记录去重数、子集哈希和逐轴覆盖率。该子集仍不是全局枚举。

`result.json` 保留 `case_id` 和原始 `output_contract.required_fields`，并链接完整 `response_tradeoff`、`search_trace`、停止原因、不确定性和确认项。无实测响应时不构造 surrogate 或未来响应预测。

## 好效果

本地效果证据全部来自真实执行的 **SYNTHETIC** 回归，不是正式案例结果、基础 Agent 对照或平台分数。`sh examples/invoke.sh` 真实执行 bootstrap/verify、负例和隔离复跑，结果写入 `examples/output/run_report.json`。

合成用例分别复现并验证四项改进：三分类无序距离由不正确的 1/2/1 统一为 1/1；零权重并列时从第一 Pareto 层选择 S-R，而非第二层 S-A；域外 S-B 不再作为锚点；12/30 capped 子集覆盖全部参数轴取值。新 next point 为 `mix_minutes=30`、`mode=gentle`、`temperature=25.0`，其最小有效锚点距离为 `5/12`，相对旧前缀子例的 `1/3` 增加 `1/12`；单点成本 170、累计计划成本 340 和累计 2 days 均通过精确算术检查。30/30 完整域对照检查 30 个唯一组合并保持 canonical 顺序，其最佳最小锚点距离为 `1/2`，进一步说明 capped 子集不是全局枚举。九类 verify 产物在隔离复跑中逐字节一致。

上述数值只证明合成场景中的可复算算法行为。正式三案例的优化质量、相对基础 Agent 的增益和最终分数由平台运行判定，本说明不预测分数。
