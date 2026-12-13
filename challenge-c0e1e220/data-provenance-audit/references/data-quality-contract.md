# 数据质量方法合同

## 1. 范围与可复现性

本合同固定上游来源、结构和描述性清洗审计方法，不规定统计检验。核心程序只使用 Python 3 标准库。输入为 `case.json`、`task.md` 和 CSV/SQLite；输出均为 UTF-8 文本。运行时 SQLite 可以是二进制，但 bundle 不保存数据库或预制答案。

CLI：

```bash
python3 scripts/provenance_pipeline.py --input-dir /input --work-dir /app/work --output-dir /app/output
```

可选 `--source PATH` 可重复，仅在需要覆盖发现/声明来源时使用。不可恢复错误（没有可用数据、输入合同不可读等）写出 `failed` 的 `result.json` 并返回非零；部分来源失败但仍可分析时返回零且状态为 `partial`。

## 2. 来源发现、哈希和 SQLite 安全

- `case.sources` 或 `case.materials` 可以是路径字符串列表，也可含 `{"path": ..., "dataset": ..., "tables": [...]}`；相对路径以 input 目录为基准。没有声明时递归发现 `.csv`、`.sqlite`、`.sqlite3`、`.db`，忽略符号链接。
- 读取前对 case、task 和每个数据文件计算 SHA256。来源台账保存绝对路径、哈希、类型、模式、原始行数及读取异常。
- SQLite 只用 URI `mode=ro` 打开并设置 `query_only=ON`。仅从 `sqlite_master` 盘点表，用双引号转义标识符后执行 `SELECT *`；不执行写操作，不使用输入提供的 SQL。
- CSV 依次严格尝试 UTF-8-SIG、UTF-8、GB18030；均失败时用 UTF-8 replacement 并明确告警。分隔符从逗号、分号、制表符、竖线中嗅探，失败回退逗号并告警。原始行数包含标题之后的所有 CSV 记录。

## 3. 缺失、重复和异常值

默认缺失标记为 `""`、`NA`、`N/A`、`null`、`NULL`、`None`、`NaN`、`nan`；`case.missing_tokens` 或 `case.constraints.missing_tokens` 增补标记。比较前仅对标记匹配做首尾空白清理；缺失在清洗 CSV 中写为空字段，统计时排除，绝不填零。

精确重复按同一数据集内原始值的完整行判定。报告重复组数、涉及行数和首次出现之后的额外行数。默认全部保留；仅以下任一路径显式为布尔 `true` 时删除额外重复行：

- `case.constraints.remove_exact_duplicates`
- `case.policy.remove_exact_duplicates`
- `case.cleaning_policy.remove_exact_duplicates`

也可在顶层或上述三个策略对象中设置 `duplicate_policy: drop_beyond_first`（兼容 `drop/remove/exclude/deduplicate`）。删除的是额外出现行，首次出现保留。所有决定写入 `changes.jsonl`，并同步到 `result.change_records`。

数值识别使用十进制解析并排除非有限值；原始文本不因分析而改写。描述统计在应用重复策略后的行上计算：原始/分析行数、缺失数与比例、有效数、推断类型；数值字段另报 n、均值、中位数、最小/最大值、样本标准差（n<2 时为 null）、Q1、Q3、IQR 和异常值数。分位数采用线性插值 `(n-1)p`（常用 type 7）；异常值为 `< Q1-1.5*IQR` 或 `> Q3+1.5*IQR`，只写入 QA 标记，不删除。

单位只从 `case.units` 或 `case.field_units` 的字段映射读取。未记录时 `unit=null`、`unit_status=undocumented`，不能根据字段名猜单位。

## 4. CSV 与 SQLite 对照

列名集合相同的 CSV 数据集与 SQLite 表被视为“候选同数据集”，不是仅凭行数判定。对照按 CSV 列序重排，缺失标记统一，数值与数值 TEXT 用十进制规范形式比较，行按多重集合比较（保留重复计数）。结果分为 `match` 或 `mismatch`，给出双方原始行数、共有/独有行计数及规范化规则；mismatch 使总体为 `partial`。相同列集合也可能只是碰巧，因此报告使用“候选”并保留不确定性。

主数据集默认是第一个成功读取的 CSV，否则是第一个 SQLite 表；可用 `case.primary_dataset` 匹配声明的 dataset 或关系名。每个数据集均生成清洗 CSV；主数据集固定为 `cleaned.csv`，其余使用带序号的文件名。QA 列为 `__source_row__`、`__exact_duplicate__`、`__outlier_fields__`，如有重名会安全改名。

## 5. 结果合同、状态与台账

程序在读取 case/task 后立即写早期 `partial` 的 `result.json` 和 work 状态。最终包括：

- `case_id`、`status`、`sources`、`uncertainty`、`exceptions`、`limitations`；
- `cleaning`、`descriptive`、`datasets`、`reconciliations`、清洗/来源/质量/变更台账路径；
- `hypothesis_test`、`effect_size`、`confidence_interval` 均为带理由的 `not_applicable`；
- `interpretation` 只解释数据质量，不作推断结论。

`output_contract` 支持内嵌对象、相对 case 的外部 JSON 路径，以及 `/input/output_contract.json` 自动发现；字段结构支持 `required_fields`/`required` 列表、`fields` 列表或映射、JSON-Schema 风格 `properties`（可包在 `schema` 中）、`outputs` 及简单字段到说明的映射。合同列出的每个字段都会成为 result 顶层字段；尚无诚实映射的字段保留 `null`，加入限制并使状态至多为 `partial`，不以空泛文字冒充满值。

`complete` 表示所有来源可读、至少一行可分析、候选同数据集对照一致且合同无未知字段；来源损坏、无行数据集、必需列缺失、对照不一致或未知合同字段导致 `partial`；完全无可用数据导致 `failed`。`case.constraints.required_columns` 可声明必需列。缺失值和异常值本身是质量发现，不自动令任务失败。

`cleaned.csv` 保留原值（缺失写空）并附 QA 列；`sources.jsonl`、`quality.jsonl`、`changes.jsonl` 分别记录来源、质量问题和实际变更；`quality.svg` 是可审计的文本矢量图；`report.md` 为人类摘要。所有产物均可独立检查，不包含官方答案。
