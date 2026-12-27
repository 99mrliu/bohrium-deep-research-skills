# Controlled Attribution Lab：论文数值方法的受控复现与验算

## 好任务

论文数值方法“结果对不上”时，常见失败不是缺少一次重跑，而是把参数、实现、数据、环境与随机种子变化混在一起，或直接相信候选自己声明的容差结论。本作品把差异归因变成事前封存、逐 run 配对、可失败并可独立复核的实验。

## 好作品

- 读取真实 `case.json` 的 `case_id` 与全部 `output_contract` 字段，区分正式回答合同与 artifact 路径账本。
- 计划 SHA256 封存目标、容差、指标定义/单位/聚合、假设、预测 signatures、全部命令与变体；封存后改动零执行。
- 参数/seed 变体按相同 seed 与 baseline 逐条配对；机械检查 argv、环境、cwd 和输入字节哈希，参数/seed 额外环境、cwd 或输入变化，以及环境干预额外 argv 变化，都不得强归因。
- runner 独立计算 `abs(run-target) <= abs_tol + rel_tol*max(abs(run),abs(target))`，以最多 4 ULP 的显式规则稳定十进制边界；候选自报只作交叉检查，`within` 必须为布尔值，容差数值或 `{abs,rel}` 语义等价才通过。
- 任一计划内配对运行失败即令效应/noise floor 为空并判 inconclusive，禁止用未配对幸存样本制造结论；`limitation_checks` 明确隐藏内部行为、signatures 和 PDF 图表仍需人工核验。
- 保存全部 stdout/stderr/argv/env/退出码/超时/输入哈希；A 失败不跳过 B；900 秒总预算内诚实落盘 partial。
- 输出 `result.json`、`intervention_report.json/.md`、逐 run 记录、预注册计划与哈希；科学判定、执行状态和交付状态分离。

最小调用：

```bash
bash examples/synthetic/run_example.sh /tmp/controlled-attribution-check
python3 tests/test_controlled_attribution.py
```

正式运行时先读取真实材料并写计划，再执行：

```bash
python3 scripts/controlled_attribution.py --seal-plan /app/work/plan.json
python3 scripts/controlled_attribution.py --plan /app/work/plan.json --output-dir /app/output
```

## 好效果与证据边界

本地合成示例实际执行 15 条命令：`A_steps_4_to_40=supported`、`A_steps_4_to_2=falsified`、`B_seed_only=inconclusive`。15 项回归全部通过，包括两次运行确定性投影、启动失败继续另一候选、候选自报不一致、隐藏第二变化、参数+环境共变、环境+argv 共变、失败配对禁止幸存样本分析、等价容差对象、非布尔容差声明、ULP 边界、容差依据占位符、负 noise epsilon 拒绝、来源哈希篡改和封存后放宽容差。提交树保留 `regression-summary.json`；完整运行产物按平台文件数限制保留在本地 `outputs/validation/`，不进入提交包。

这些是组织方合成夹具的机制验证，不是正式三案例、原作者代码、原始数据、物理实验或全量 PMLB 复现，也不冒充平台分数。正式案例的 PDF 页码/图表定位、趋势/误差棒/单位、仓库与数据缺失、自设参数和未测因素必须逐项保留。`success/complete` 只表示本次计划与证据交付完整，不证明数学真值或唯一根因。
