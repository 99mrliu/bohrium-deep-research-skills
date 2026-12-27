---
name: artifact-consistency
description: >-
  面向科研表格的可复核多步骤分析 Skill：读取实际 case/task/数据字典，处理 CSV、TSV、JSON records 与只读 SQLite，记录完整案例、精确重复和 IQR 标记；按显式设计执行单因素组间比较、多终点编排或连续结果标准化 OLS，并生成图源血缘、机器回填报告、result/output_contract、SHA-256 seal 与独立 verify。适用于要求“清洗—统计—作图—报告—复核”同源闭环的科研数据分析；不用于猜测列角色、配对/重复测量/聚类自动识别、因果识别或多源真实性裁决。
---

# Artifact Consistency

把“原始表 → 清洗账本 → 统计模型 → 图 → 报告 → 契约结果”变成同一条可重算、可拒绝篡改的证据链。本版在 72 分分组基线之上保留原有 seal/verify 能力，并补齐连续结果建模、无表头/SQLite 导入、重复与 IQR 问责以及更完整的契约字段映射。

## 触发与边界

适用于任务已经提供或能够从实际材料明确确定：

- `grouped`：一个类别分组列和一个数值终点；支持经典/Welch ANOVA、Kruskal–Wallis、效应量、成对比较和终点内 Holm。
- `multivariate`：一个分组列和至少两个数值终点；逐终点独立分析后聚合证据。
- `continuous`：一个连续 target 和至少一个数值 feature；输出 Pearson/Spearman、标准化 OLS、VIF、残差诊断、影响点和预测。

不要猜分组、目标、特征、实验单位、单位或因果结构。配对、重复测量、聚类、层级、协变量调整、多因素模型、生存/时间序列和分类性能评测不在自动范围内；任务要求时保留 honest partial 并说明需要其他模型。IQR 与 Cook distance 只标记，不自动删除。

## 平台运行契约

1. 先读实际 `/input/case.json`、`/input/task.md`、数据字典和原始文件。不得按 Concrete/Iris/Wine 等标签补造字段、单位或答案。
2. 中间文件只写 `/app/work`；最终结果和可编辑产物只写 `/app/output`。`/input` 只读。
3. 分析开始即写 `status=partial` 的 `result.json`。成功后才写 `success`；缺列、空表、类型错误、缺软件、秩亏、契约无法填充等保持 partial 并非零退出。
4. 最终 `result.json` 原样保留 `case_id` 和完整 `output_contract`。每个命名字段在顶层填实际路径、数组或计算值；说明文字不能当结果。无法填值保持 `null`、列入 `unpopulated_contract_fields` 并保持 partial。
5. 必须运行 analyze → seal → verify。verify 非零不得声称完成；先修复并重跑，不能修复就交付 partial 和失败原因。
6. 若同一案例同时给出 CSV 与 SQLite：先核对行数、列顺序、类型和逐单元格值，把对账结果写入 `/app/output/source_audit.json`，再显式选择主源。两者不一致时在 uncertainty 写差异并说明选择依据；无法裁决则 partial。不要静默任选一个。

```bash
python3 /skills/weekly-skill/scripts/source_audit.py \
  --left /input/snapshot.csv --right /input/snapshot.sqlite \
  --table ACTUAL_TABLE --output /app/output/source_audit.json
```

退出码 0=逻辑一致，2=存在差异，1=审计失败；差异数量、列和前若干逐单元格差异写入 JSON。hash 只识别字节，不证明外部真实性。

## 输入导入

三个脚本共享以下规则：

- CSV/TSV 默认 `utf-8-sig`；可用 `encoding`、`delimiter` 覆盖。
- `header=true` 强制首行表头；`header=false` 强制无表头并要求 `column_names`；`header="auto"` 用首行与后续行的数值结构保守检测，全数值首行不会吞掉数据。
- 无表头且未给 `column_names` 时使用中性名 `column_1…`，不按数据集名称猜字段。
- SQLite 以 URI `mode=ro` 打开，必须显式给 `analysis.table`，拒绝不存在的表/视图。
- 相对数据路径以 `case.json` 所在目录解析；CLI 可显式覆盖。

## 1. 单终点分组比较

```bash
python3 /skills/weekly-skill/scripts/artifact_consistency.py analyze \
  --case /input/case.json --task /input/task.md \
  --work /app/work --output /app/output \
  --data /input/actual.csv --group-column ACTUAL_GROUP \
  --value-column ACTUAL_VALUE --design between_subjects
python3 /skills/weekly-skill/scripts/artifact_consistency.py seal \
  --case /input/case.json --output /app/output
python3 /skills/weekly-skill/scripts/artifact_consistency.py verify \
  --case /input/case.json --task /input/task.md --output /app/output
```

`case.json` 也可直接含配置：

```json
{
  "case_id": "actual-id",
  "analysis": {
    "data": "actual.csv",
    "group_column": "actual_group",
    "value_column": "actual_value",
    "design": {"structure": "between_subjects", "independence": "unverified"},
    "test": "auto",
    "alpha": 0.05,
    "duplicate_policy": "drop",
    "outliers": "flag"
  },
  "figure": {"title": "Observed values and group means ±1 SD"},
  "output_contract": {}
}
```

清洗规则：组或数值缺失/空白、非数值、无穷值逐行排除并记录 `source_row`；`duplicate_policy=drop` 时跨全部源列识别精确重复、保留首次并记录 `duplicate_of`，默认 `keep` 只标记；`outliers=flag` 时按 Q1−1.5·IQR/Q3+1.5·IQR 标记，永不自动删除。所有行满足 `n_total=n_used+n_excluded`。

统计规则见 [references/methods.md](references/methods.md)。auto 先诊断再选检验；独立性始终 `independence_machine_verified=false`。

## 2. 多终点分组比较

当任务明确要求同一分组下至少两个数值终点时，在 `/app/work` 生成含 `analysis.value_columns` 的配置并运行：

```bash
python3 /skills/weekly-skill/scripts/multivariate_workflow.py run \
  --case /input/case.json --task /input/task.md \
  --work /app/work --output /app/output
python3 /skills/weekly-skill/scripts/multivariate_workflow.py verify \
  --case /input/case.json --task /input/task.md \
  --work /app/work --output /app/output
```

逐终点真实执行 analyze/seal/verify，保留 `endpoints/<endpoint>/` 独立证据，再生成长表、排除账簿、汇总统计、图清单和机器回填总报告。**当前只实现终点内 pairwise Holm；未实现跨终点 omnibus/pairwise 全局校正。** 收到未实现的 `multiplicity_family` 保持 partial，不伪造全局 adjusted p。详见 [references/multivariate.md](references/multivariate.md)。

## 3. 连续结果建模

```bash
python3 /skills/weekly-skill/scripts/continuous_workflow.py analyze \
  --case /input/case.json --task /input/task.md \
  --work /app/work --output /app/output \
  --data /input/actual.csv --target-column ACTUAL_TARGET \
  --feature-columns FEATURE_A,FEATURE_B
python3 /skills/weekly-skill/scripts/continuous_workflow.py seal \
  --case /input/case.json --output /app/output
python3 /skills/weekly-skill/scripts/continuous_workflow.py verify \
  --case /input/case.json --task /input/task.md --output /app/output
```

配置示例：

```json
{
  "case_id": "actual-id",
  "analysis": {
    "mode": "continuous",
    "data": "actual.sqlite",
    "table": "actual_table",
    "target_column": "actual_target",
    "feature_columns": ["feature_a", "feature_b"],
    "duplicate_policy": "drop",
    "outliers": "flag",
    "alpha": 0.05
  },
  "output_contract": {}
}
```

输出：

- 清洗表、逐行排除账簿、`cleaning_log.json`、`outlier_flags.csv`；
- target/feature 描述统计、Pearson 与 Spearman（各自特征族内 Holm）；
- 带截距的总体标准化 OLS：β、SE、t、p、95% CI、R²/adjusted R²、整体 F、VIF；
- 残差 Shapiro、Breusch–Pagan、Durbin–Watson、leverage、Cook distance 与 top influence rows；
- `model_predictions.csv` 保留逐行 fitted/residual/leverage/Cook distance；
- 观察值–拟合值、残差–拟合值、系数森林图三面板 PNG 与 manifest；
- 唯一模板生成的 `report.md`、`quality.json`、`run_log.json`、`result.json`、`seal.json`。

VIF 按逆相关矩阵对角线计算；>10 时不把 β 解释为独立贡献。相关、模型拟合和调整后关联均不作因果声称。完整案例删除可能引入选择偏差，必须在报告中保留该限制。

## 输出契约与证据

标准产物包括 `analysis_data.csv`、`excluded_rows.csv`、`statistics.json`、`group_summary.png`、`figure_manifest.json`、`report.md`、`quality.json`、`run_log.json`、`cleaning_log.json`、`outlier_flags.csv`、`exceptions.json`、`result.json`、`seal.json`；连续模式另有 `model_predictions.csv`。

契约别名覆盖 `cleaned_data/cleaned_table`、`cleaning_log`、`outlier_flags`、`statistics/stats`、`figure/figures`、`figure_manifest/figures_manifest`、`report`、`quality_evidence`、`code`、`exceptions/exclusions` 等。语义字段 `cleaning`、`descriptive`、`hypothesis_test`、`effect_size`、`confidence_interval`、`interpretation` 会填入真实计算对象。`figures` 为路径数组，`quality_evidence` 为证据路径数组，`exceptions` 在无路径声明时为实际异常数组。

验证器会重算：

- 清洗行数、排除原因、重复血缘和 IQR 标记；
- 分组描述统计、图源聚合、报告指标；
- 连续模式描述统计、相关、OLS、VIF、诊断、影响点和逐行预测；
- 契约字段、路径安全、源文件/图/图底数据 SHA-256、PNG 结构、seal 精确覆盖。

hash 只证明封验后字节一致，不证明科研设计、独立性、外部来源真实或因果性。

## 依赖与失败处理

需要 Python 3.10+、NumPy、pandas、SciPy、Matplotlib Agg。版本写入实际运行产物；缺依赖时明确失败并保留 partial，不静默近似。无网络、个人目录或付费软件依赖。参见 [requirements.txt](requirements.txt)。

空表、重复/空列名、缺列、非数值、全缺失、常量/秩亏、除零、SQLite 连接/表失败、编码错误、路径逃逸、输出碰撞均明确拒绝。失败时保留已有真实产物和错误，不删除失败记录。

## 合成示例与回归

`examples/` 全部为 **SYNTHETIC / 合成示例**，不是正式案例或成绩。

```bash
PYTHONDONTWRITEBYTECODE=1 python3 examples/run_synthetic.py --sandbox /tmp/ac-single-example
PYTHONDONTWRITEBYTECODE=1 python3 examples/run_multivariate.py --sandbox /tmp/ac-multi-example
PYTHONDONTWRITEBYTECODE=1 python3 examples/run_regression.py --sandbox /tmp/ac-final-regression
```

完整回归真实执行分组、无表头、SQLite、连续建模、20 字段契约、确定性重跑、报告篡改拒绝/恢复、原多终点回归，以及缺列、秩亏、SQLite 失败等 honest partial 分支；若环境有 statsmodels，还会独立交叉核对 OLS 系数、p 与 R²。测试目录必须位于 bundle 外。
