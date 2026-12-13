---
name: adaptive-inference-report
description: 面向独立两组、配对、Pearson 相关和简单线性回归的下游 estimand 驱动推断与 SVG 报告；默认 Welch，直接绑定 JSON 数值，并诚实保存 partial。
---

# Adaptive Inference Report

## 何时使用

当用户给出 CSV 或 SQLite 观测数据，并要求以下任一任务时使用：

- 明确对比两个**独立组**的总体均值，报告 Welch 估计、区间、原始观测和 Hedges g。
- 对**同一对象前后测/匹配对**估计个体内部平均差，报告配对区间和 dz。
- 估计两个数值变量的 **Pearson 相关**，报告 Fisher-z 区间。
- 拟合**一个数值自变量、一个数值因变量**的简单线性回归，报告斜率、截距、R²、拟合线和残差图。
- 用户强调 estimand、置信区间、原始数据可视化、数值可追溯或缺失/重复行政策。

邻近但**不要触发**本 Skill：按 D'Agostino/Levene 等检验结果自动选择检验的流程；因素方差分析、混合模型、非参数/置换/Bootstrap 主分析；多元或逻辑回归；生存分析；因果识别；非劣效/等效检验；贝叶斯后验；只有图像而没有底层数据的任务。三个及以上组可给描述统计，但必须 `partial`，不能冒充 k 组整体检验。

## 不可违背的分析约定

1. 先写清设计、方向与 estimand，再计算。独立两组的方向固定为 `group_order[1] - group_order[0]`；未指定时按组名字典序排列并在结果中记录。
2. 独立两组**始终默认 Welch**，不设正态性或方差齐性门槛，不执行 Bootstrap，不包含独立审计脚本。
3. 估计值、置信区间和原始观测同等重要。p 值不替代效应大小；区间不包含零不证明因果或实际重要性。
4. 缺失和非数值仅按当前分析字段逐行排除，并记录每组/分析数量。完全重复行默认保留；只有 `duplicate_policy: drop_beyond_first`（或 `drop/remove/exclude/deduplicate`）才删除第一行之外的完全重复行。
5. 不自动删除异常值、不 Winsorize、不静默变换数据。诊断图用于暴露问题，不用于自动裁决数据去留。
6. 只有实际检验多个结局时才使用 Benjamini–Hochberg FDR，并同时保留 raw p；单一结局不做事后调整。
7. `report.md` 必须由同一个内存 `result` 对象渲染，SVG 由同一批分析数值生成；禁止在 Markdown 中手工另填统计结果。
8. 先保存诚实 partial，再加载和计算。信息不足、设计被猜测、k 组超出实现范围、区间不可估计或合同字段未知时，不声称 complete。

## 输入合同

运行时读取 `/input/case.json`、`/input/task.md` 和显式传入的 CSV/SQLite。`task.md` 中仅解析独立的 `key: value` 行；task 的显式键覆盖 case 同名键。不要把散文中的词当作设计证据。

| 设计 | `design` | 必需字段 | 可选字段 |
|---|---|---|---|
| 独立两组 | `independent` | `group`, `outcome` 或 `outcomes` | `group_order`, `alpha`, `unit`/`units` |
| 配对宽表 | `paired` | `pair: ["pre", "post"]` | `alpha`, `unit` |
| 配对长表 | `paired` | `group`, `outcome`, `pair` 或 `id` | `group_order`, `alpha` |
| 相关 | `correlation` | `x`, `y` | `alpha` |
| 简单回归 | `simple_linear_regression`（或 `regression`） | `x`, `y` | `alpha`, `unit` |

- `alpha` 默认 0.05；`units` 可为按结局名索引的对象。
- SQLite 通过 URI `mode=ro` 只读打开。只有一个用户表时可自动选择，多表必须指定 `table`。
- 未显式给 design 时只做保守字段推断，保留假设并将状态标为 `partial`。没有足够字段时不做推断。
- 输出合同可用 `--output-contract` 指定，或置于 `case.output_contract`（对象或相对 case 的路径）。支持 `required_fields`、`required`、`fields`、`outputs` 列表/对象和 JSON Schema `properties`；原字段逐项保留。常见复数别名绑定到同一结果对象，未知字段保留为 `null` 并触发 partial。

## 精确 CLI 工作流

Playground 的标准调用如下。数据路径可替换为实际 `/input/*.csv`、`*.sqlite`、`*.sqlite3` 或 `*.db`；重复 `--data` 表示按行拼接多个输入。未传 `--data` 时依次读取 case 的 `data_file`/`sources`/`materials`，或自动选择输入目录中唯一的数据文件；发现多个未声明数据源时要求明确选择，不盲目拼接。

```bash
python3 /skills/weekly-skill/scripts/estimand_report.py \
  --case /input/case.json \
  --task /input/task.md \
  --data /input/data.csv \
  --work-dir /app/work \
  --output-dir /app/output
```

如有独立合同文件，精确追加：

```bash
  --output-contract /input/output_contract.json
```

可用 `python3 .../estimand_report.py --help` 查看全部显式参数。退出码：`0=complete`、`2=partial`、`1=failed`；非零退出不代表没有保存结果。

## 输出和验收

`/app/output` 至少包含：

- `result.json`：`case_id`、合同全部原始字段、`status`、`sources` 及逐源 SHA256、`uncertainty`、`exceptions`、`change_records`；动态生成 `cleaning/descriptive/hypothesis_test/effect_size/confidence_interval/interpretation/limitations/visualizations`。
- `report.md`：设计、清洗、描述统计、检验、效应、区间、解释、诊断、限制、来源哈希和图链接。
- `analysis.svg`（多结局时 `analysis_1.svg` 等）：真实文本 SVG。组设计含原始点与效应 CI；配对含个体连线；相关含散点和 Fisher CI；回归含拟合线及 residuals-vs-fitted 面板。
- `deduplicated.csv`：只应用整行重复政策的原值快照及 SHA256；分析级缺失排除不静默写回该快照。`artifacts` 与 `reproducibility` 记录产物、Python 版本、管线哈希和确定性状态。

`/app/work/partial_result.json` 是初始化时提前保存的诚实部分结果，`result.snapshot.json` 是最终快照。失败/部分结果也必须保留合同字段与可读报告。

公式、分布近似、边界条件和解释警示见 [references/estimands-and-intervals.md](references/estimands-and-intervals.md)。本地端到端命令、已知数值断言及预期文件见 [examples/minimal-example.md](examples/minimal-example.md)。
