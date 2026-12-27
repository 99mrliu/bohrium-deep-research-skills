# 运行、契约与验证规则

## 输入

默认读取 `/input/case.json` 和 `/input/task.md`，工作目录 `/app/work`，输出目录 `/app/output`。CLI 可覆盖这些路径用于本地测试。`case.json` 至少要有 `case_id`；没有 `output_contract` 时按空对象处理。覆盖配置只能提供 `analysis` 和 `figure`，不能改变原始 `case_id` 或 `output_contract`。

### 共享导入字段

| 字段 | 必需 | 含义 |
|---|---|---|
| `data` | 是 | CSV、TSV、JSON records 或 SQLite；相对路径以 case 所在目录解析 |
| `table` | SQLite 时 | 实际表/视图名；只读打开 |
| `header` | 否 | `true`、`false` 或 `"auto"`（默认） |
| `column_names` | 无表头时推荐 | 与数据列数一致的非空列名数组 |
| `delimiter` | 否 | 单字符；CSV 默认逗号，TSV 默认制表符 |
| `encoding` | 否 | 默认 `utf-8-sig` |
| `duplicate_policy` | 否 | `keep`（默认，只标记）或 `drop`（保留首次） |
| `outliers` | 否 | `none`（默认）或 `flag`（1.5×IQR，只标记） |
| `artifacts` | 否 | 标准产物 role 到 output 内相对路径的映射 |

多源案例先运行 `scripts/source_audit.py --left snapshot.csv --right snapshot.sqlite --table ACTUAL_TABLE --output /app/output/source_audit.json`。退出码 0=逻辑一致，2=差异，1=失败。审计记录双方 SHA-256、形状、列、逐单元格差异与数值容差；它不证明外部真实性。Agent 必须根据实际差异显式选择主源并写入 uncertainty，无法裁决时保持 partial。

### 分组模式

| 字段 | 必需 | 含义 |
|---|---|---|
| `group_column` | 是 | 实际存在的分组列，绝不猜测 |
| `value_column` | 是 | 实际存在且可转有限数值的列 |
| `design.structure` | 是 | 仅 `between_subjects` |
| `design.independence` | 否 | `unverified`（默认）或 `declared_by_user`；均不表示机器已验证 |
| `test` | 否 | `auto`（默认）、`anova`、`welch`、`kruskal` |
| `alpha` | 否 | 默认 0.05，作为解释阈值随结果保存；当前均值区间固定 95%，auto 诊断阈值固定并写入方法 |
| `group_order` | 否 | 完整且不重复的组顺序；默认字典序 |

### 连续模式

| 字段 | 必需 | 含义 |
|---|---|---|
| `mode` | 是 | `continuous` |
| `target_column` | 是 | 实际连续结果列 |
| `feature_columns` | 是 | 至少一个、最多 50 个数值特征；列表或逗号分隔字符串 |
| `alpha` | 否 | 默认 0.05，随结果保存 |

`figure` 可含 `title`、`x_label`、`y_label`。output 路径拒绝目录穿越和指向 output 外的绝对路径。标准契约别名包括 `cleaned_data/cleaned_table`、`cleaning_log`、`outlier_flags`、`statistics/stats`、`plot/figure`、`plot_manifest/figure_manifest/figures_manifest`、`report`、`quality`、`quality_evidence`、`log`、`result`、`seal` 等。使用 `--config` 时，analyze、seal、verify 三步必须传同一个文件。

## 产物与状态

共享标准产物：

```text
analysis_data.csv
excluded_rows.csv
statistics.json
group_summary.png
figure_manifest.json
report.md
quality.json
run_log.json
cleaning_log.json
outlier_flags.csv
exceptions.json
result.json
seal.json
```

连续模式另有 `model_predictions.csv`。PNG/CSV/JSON 都是运行时产物，不放进纯文本 Skill bundle。

`result.json` 包括：

- 原样 `case_id`；完整原样 `output_contract` 对象；扁平字段及 `fields` 数组中的每个命名字段在顶层填入实际路径、数组或计算值。
- `status=success|partial|failed`、主结果摘要、产物 path/SHA-256/bytes、原始 sources、uncertainty、change_records、limitations、errors 和 exceptions。
- 语义契约字段 `cleaning`、`descriptive`、`hypothesis_test`、`effect_size`、`confidence_interval`、`interpretation` 填入真实对象。
- `success` 仅在统计、图、manifest、报告、清洗证据都生成且契约声明文件（seal 除外，它由下一步生成）存在后写出。seal/verify 仍需另行成功才可宣布最终完成。
- 初始化先写 `partial`。任何异常均非零退出，保留已生成产物和具体错误，不把未运行检查写成通过。

`output_contract` 中以 `.csv/.tsv/.json/.md/.txt/.png/.svg` 结尾的字符串视为声明路径，verify 要求它们实际存在。命名字段的说明文字只表示要求，不作为运行结果。无法生成的声明路径或无法填充的字段导致 partial/失败，而不是从契约里悄悄删除。

## seal

分组与连续模式分别使用：

```bash
python3 scripts/artifact_consistency.py seal --case /input/case.json --output /app/output
python3 scripts/continuous_workflow.py seal --case /input/case.json --output /app/output
```

seal 对 result 的产物、契约声明路径和 `result.json` 计算 SHA-256 与 bytes，按路径排序。seal 不包含自身，避免自引用。它不重新计算统计，也不把 partial 变成 success。

## verify

```bash
python3 scripts/artifact_consistency.py verify \
  --case /input/case.json --task /input/task.md --output /app/output
python3 scripts/continuous_workflow.py verify \
  --case /input/case.json --task /input/task.md --output /app/output
```

退出码 0 表示现有声明通过；1 表示任何校验失败或校验本身无法运行。stdout/stderr 是 JSON，含 `checks` 和 `failures`。success 结果必须通过：

1. `case_id`、完整 output_contract 及所有命名字段的顶层实际值与覆盖状态一致；状态合法。
2. 契约路径和 seal 路径安全、存在且非符号链接；所有 seal hash/bytes 重算一致，result 必须入封。
3. success 必须有所有标准产物。
4. 从原始输入重算清洗行数、排除原因、重复血缘与 IQR 标记；analysis_data 的源行成员和排除账簿必须一致。
5. case/task/原始数据哈希等于 quality 中的来源记录，原始数据不可用必须报错。
6. 分组模式重算描述统计、图源聚合；连续模式重算描述统计、相关、OLS、VIF、诊断、影响点和逐行预测。
7. 报告携带当前 statistics SHA-256，所有规定 data-ac 指标恰好出现且值一致。
8. `independence_machine_verified` 必须为 false。工具无法核验的内容不能被状态字段暗示为已核验。

verify 不修改 output。修改文件后必须重新 analyze 或至少重新 seal；但只有合法地从源数据重跑才能修复科学内容，不能靠手改 hash 冒充一致。

## 依赖与本地示例

Python 3.10+、NumPy、pandas、SciPy、Matplotlib。无安装器脚本，避免运行时静默联网；由执行环境预装。导入失败会列出具体包和异常并保留 partial。依赖清单见 `requirements.txt`。

```bash
PYTHONDONTWRITEBYTECODE=1 python3 examples/run_synthetic.py --sandbox /tmp/ac-example
PYTHONDONTWRITEBYTECODE=1 python3 examples/run_regression.py --sandbox /tmp/ac-regression
```

回归覆盖分组、无表头、SQLite、连续模型、20 字段契约、确定性重跑、篡改拒绝/恢复和失败 partial。测试日志及 PNG 留在 sandbox；bundle 中无二进制、缓存或运行输出。多终点规则见 `references/multivariate.md`。
