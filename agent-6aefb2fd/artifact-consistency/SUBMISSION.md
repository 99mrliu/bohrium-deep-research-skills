# Artifact Consistency 提交说明

作品公开地址：https://github.com/99mrliu/bohrium-deep-research-skills/tree/main/agent-6aefb2fd/artifact-consistency

## 好任务

分组科研分析可能出现统计方法与数据结构不匹配、图形聚合与底表脱节、报告数字手工回填错误，以及结果文件与 `output_contract` 不一致。单有正确统计公式并不足以保证最终交付正确。本作品将显式分组统计、效应量、图表数据血缘、机器数字回填和交付封验连成一条可重算的证据链，使错误产物在交付前能够被机器拒绝。

该方向聚焦统计与下游产物一致性，不做多源真实性裁决或通用逐行清洗，也不根据数据标签猜测分组、终点、独立性或因果关系。

## 好作品

本 bundle 提供两个真实执行入口：

1. `scripts/artifact_consistency.py`：用于一个显式分组列和一个显式数值终点。执行描述统计、Shapiro–Wilk 与 Levene 诊断、透明的自动选检规则、经典/Welch 单因素 ANOVA 或 Kruskal–Wallis、效应量、成对比较和终点内 Holm 校正；生成 complete-case 分析表、逐行排除账簿、PNG、图源 manifest、机器回填报告和质量记录。
2. `scripts/multivariate_workflow.py`：用于同一显式分组下至少两个数值终点。逐终点调用主脚本的 analyze/seal/verify，保留 `endpoints/<endpoint>/` 独立产物，再生成聚合长表、排除账簿、完整终点统计数组、图清单、机器回填总报告和顶层 seal。独立 verifier 会重算聚合行数、图 hash、报告指标及契约字段。

正式运行遵循 `/input/case.json` 与 `/input/task.md` → `/app/work` → `/app/output`。分析开始即写 honest `partial`；最终 `result.json` 保留原始 `case_id`、完整 `output_contract`、实际字段值、`sources`、`uncertainty`、`change_records` 和限制。扁平字段及 `{"fields":[{"name":"..."}]}` 均可处理，未填字段不会被删除或伪装为成功。

主要交付包括：

- `analysis_data.csv`、`excluded_rows.csv`、`statistics.json`；
- 运行时 PNG 与 `figure_manifest.json`，记录源行、列、聚合和 SHA-256；
- `report.md`，关键数字由统计对象自动写入并携带统计文件 hash；
- `quality.json`、`run_log.json`、`result.json`、`seal.json`。

已实现的 Holm family 仅限**同一终点内部的成对比较**。多终点聚合不提供跨终点 adjusted p；收到未实现的 `global` family 配置时保持 `partial` 并非零退出。配对、重复测量、聚类、层级、协变量、多因素模型和因果识别不属于自动分析范围。非组间任务不得强行套用单因素检验。

依赖 Python 3.10+、NumPy、pandas、SciPy 和 Matplotlib Agg；版本由实际环境记录。缺软件、缺列、空表、设计不支持、数值无法计算、路径越界、hash 失效或报告指标不一致均明确报错。hash 只证明封验后字节一致，不证明科研设计、独立性或外部来源真实。

两个最小示例均标注为 **SYNTHETIC / 合成示例**：

```bash
python3 examples/run_synthetic.py --sandbox /tmp/ac-single-example
python3 examples/run_multivariate.py --sandbox /tmp/ac-multi-example
```

## 好效果

主代理从空目录重新执行了两组端到端测试：

- 单终点玩具传感器数据共 33 行，30 行进入分析；auto 规则选择 Welch ANOVA，得到 F=67.83423987413859、df1=2、df2=15.546875874287506、p=2.0903090672846803e-08、descriptive η²=0.7191301531876539。analyze、重复 seal、verify 和嵌套契约分支均通过。
- 双终点玩具材料数据在硬度与表面粗糙度两个终点各使用 25 行；聚合 endpoint-row 账目为 total=54、used=50、excluded=4。两个终点的独立 verifier 和顶层聚合 verifier 均通过，报告明确未做跨终点校正。
- 篡改单终点或多终点 `report.md` 后，verify 均返回 1 并定位 hash/报告不一致；恢复原始字节后再次通过。未支持的全局 family 分支返回诚实 `partial`，未生成全局 adjusted p。
- 单终点图和两幅多终点图均已目检，SYNTHETIC 标题、组标签、源行散点及均值 ±1 SD 完整清晰。

这些数值仅来自合成玩具输入，不是正式案例结果。本次未运行平台基础 Agent 对照，也未取得正式案例评分，因此不声称已证实的质量增益、效率增益或基准分数。
