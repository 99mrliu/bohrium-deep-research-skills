---
name: artifact-consistency
description: >-
  对显式分组的一个或多个数值终点执行可复核的描述统计、前提诊断、单因素 omnibus 检验、效应量和终点内 Holm 多重比较，并生成带数据血缘的图、机器数字回填报告、result/output_contract 与 SHA-256 seal/verify。用户要求“统计前提”“效应量”“图表和底层数据一致”“报告数字可回算”“交付前机器核验”“篡改拒绝”或端到端科研分析证据链时使用。不用于多源真实性裁决、逐行通用清洗、配对/重复测量自动识别或因果判断。
---

# Artifact Consistency

把“统计结果—图—报告—交付契约”变成一条可由脚本重算和拒绝篡改的证据链。核心新增价值不是再做一份结论，而是让结论中的关键数字、图的聚合、输入哈希和 `output_contract` 在交付前接受同一套机器核验。

## 触发与边界

适用于：一个明确的类别分组列、一个或多个明确数值终点、用户声明的 `between_subjects` 单因素比较；输入为 CSV、TSV 或 JSON records。支持经典/Welch 单因素 ANOVA、Kruskal–Wallis、效应量、成对比较及 Holm 校正。单终点使用 `artifact_consistency.py`；至少两个终点使用 `multivariate_workflow.py`，逐终点独立分析并聚合可复核产物。

不要猜测分组列、数值列、实验单位或设计。配对、重复测量、聚类、层级、协变量调整、多因素设计和未知独立性不属于本工具的自动分析范围。若题目要求这些设计，交付 honest partial，说明需要相应模型；不要把普通组间检验冒充正确答案。工具永不自动认定研究单位独立，也不作因果结论、外部真实性裁决、异常值清洗或插补。

## 平台运行契约

1. 先读实际 `/input/case.json` 与 `/input/task.md`，检查数据字典、字段语义、显式分组/数值变量及原始 `output_contract`。不得按文件名或领域标签补造内容。
2. 中间文件只放 `/app/work`，最终可交付文件只放 `/app/output`。不要修改 `/input`。
3. 若 `case.json` 没有本工具的 `analysis` 配置，但任务明确给出数据路径和两个字段，可用命令行 `--data`、`--group-column`、`--value-column --design between_subjects` 显式传入；也可在 `/app/work/analysis_config.json` 写仅含 `analysis`/`figure` 的覆盖配置并用 `--config`。原始 `case_id` 和 `output_contract` 不可被覆盖。
4. 分析一开始即写 `status: partial` 的 `result.json`。成功后才改为 `success`；缺列、缺软件、空表、设计不支持、数值无法计算或契约文件缺失时保持 `partial`，非零退出，并写明错误和限制。
5. 最终 `result.json` 原样保留 `case_id` 和完整 `output_contract` 对象，每个命名契约字段在顶层填入**实际产物路径、数组或计算值**，不是照抄说明文字。保留 `sources`、`uncertainty`、`change_records`、状态及限制。支持扁平字段与 `{"fields":[{"name":"..."}]}`；无法填值的字段保持 `null` 并使结果为 `partial`。
6. 必须依次运行 analyze、seal、verify。verify 失败不得声称完成，交付前修复并重跑；不能修复就保留 partial 和失败原因。

标准调用：

```bash
python3 /skills/weekly-skill/scripts/artifact_consistency.py analyze \
  --case /input/case.json --task /input/task.md \
  --work /app/work --output /app/output \
  --data /input/explicit.csv --group-column GROUP --value-column VALUE \
  --design between_subjects
python3 /skills/weekly-skill/scripts/artifact_consistency.py seal \
  --case /input/case.json --output /app/output
python3 /skills/weekly-skill/scripts/artifact_consistency.py verify \
  --case /input/case.json --task /input/task.md --output /app/output
```

如果输入 `case.json` 已含下述配置，可省略字段参数：

```json
{
  "case_id": "actual-id",
  "analysis": {
    "data": "actual.csv",
    "group_column": "actual_group",
    "value_column": "actual_value",
    "design": {"structure": "between_subjects", "independence": "unverified"},
    "test": "auto",
    "alpha": 0.05
  },
  "figure": {"title": "Observed values and group means ±1 SD"},
  "output_contract": {}
}
```

如果 analyze 使用了 `--config`，seal 和 verify 也必须传入同一个 `--config`，以复用自定义产物路径并核验配置哈希。

### 多终点任务

当任务明确要求同一分组下至少两个数值终点时，在 `/app/work` 生成含 `analysis.value_columns` 的配置，并运行：

```bash
python3 /skills/weekly-skill/scripts/multivariate_workflow.py run \
  --case /input/case.json --task /input/task.md --work /app/work --output /app/output
python3 /skills/weekly-skill/scripts/multivariate_workflow.py verify \
  --case /input/case.json --task /input/task.md --work /app/work --output /app/output
```

聚合器逐终点真实执行 analyze/seal/verify，保留 `endpoints/<endpoint>/` 独立证据，并生成长表、排除账簿、汇总统计、图清单和机器回填总报告。完整配置见 [references/multivariate.md](references/multivariate.md)。

**已实现的校正是每个终点内部的 pairwise Holm；未实现跨终点 omnibus/pairwise 全局校正。** 默认 `multiplicity_family=endpoint_specific`，报告醒目标明无全局 adjusted p。若原任务明确要求跨终点 family，不得把终点内 Holm 冒充全局校正：在 `/app/work` 编写并执行符合任务 family 定义的校正代码，保留全部原始 p、校正公式和输出；无法在预算内正确实现则诚实 `partial`。聚合器收到未实现的 `global` 配置会拒绝成功封口。

若任务不是独立组间单因素问题（如连续目标回归、配对设计或专用 SQL 查询），不要强行套用本检验。按原任务执行适当分析，仍须遵守图源、数字回填、契约和 hash 原则；本工具的自动统计 verifier 不能替代其他模型的诊断。

相对数据路径以 `case.json` 所在目录为基准。`test` 可为 `auto`、`anova`、`welch` 或 `kruskal`；`group_order` 可选。输出路径可用 `analysis.artifacts` 或契约中的标准字段配置，必须位于 output 内。完整字段与产物见 `references/runtime_contract.md`，统计规则见 `references/methods.md`。

## 交付前必须检查

- `statistics.json`：描述统计、Shapiro/Levene 诊断、选择理由、omnibus、效应量、成对比较和 Holm 校正。
- `analysis_data.csv` 与 `excluded_rows.csv`：两变量 complete-case 分析集及逐行排除原因；这不是通用清洗产物。
- `group_summary.png` 与 `figure_manifest.json`：散点、均值 ±1 SD，实际列名、源行号、源 CSV 哈希和每组聚合。
- `report.md`：所有关键数字由 statistics 生成，带机器可读回填标记与统计文件哈希；不要手工改数字。
- `quality.json`、`run_log.json`：输入哈希、行数账目、软件版本、步骤与限制。
- `result.json` 和 `seal.json`：原样契约、产物清单、SHA-256 和文件大小。

verifier 会检查契约字段、`case_id`、路径逃逸/缺失、封验哈希、图源与聚合重算、报告指标覆盖及其与统计的一致性、原始输入哈希和“不假装核验独立性”。任一不一致均非零退出。hash 通过只证明封验后未变化，不证明科研设计或外部来源真实。

## 依赖与故障处理

需要 Python 3.10+、NumPy、pandas、SciPy、Matplotlib（Agg）。无网络、个人目录或付费软件依赖。版本由实际环境写入 `quality.json`，不得虚构。缺软件时工具明确报错并保留 partial，不静默换用近似函数。Matplotlib 不可用时，即使统计可算，也不宣称完成图和验证链。

## 最小合成示例

`examples/` 是 **SYNTHETIC / 合成示例**，玩具传感器续航数据与任何正式案例无关。运行：

```bash
python3 /skills/weekly-skill/examples/run_synthetic.py --sandbox /app/work/artifact-consistency-example
```

该脚本通过 subprocess 真正执行 analyze/seal/verify，篡改 `report.md` 后要求 verify 非零拒绝，再恢复原文件并要求 verify 通过。预期示意输出见 `examples/expected_output.md`；运行产物写到 sandbox，不写入 Skill bundle。

多终点合成示例使用另一组玩具材料硬度/粗糙度数据：

```bash
python3 /skills/weekly-skill/examples/run_multivariate.py --sandbox /app/work/artifact-consistency-multi-example
```

它真实执行双终点 run/verify、两个终点的独立复核、聚合报告篡改拒绝，以及未实现全局 family 时的 honest partial。示意见 `examples/expected_multivariate.md`。
