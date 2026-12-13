# 上游数据溯源与清洗审计报告

- case_id：`synthetic-provenance-001`
- 状态：**complete**
- 范围：来源、结构、缺失、精确重复、1.5×IQR 异常值与清洗变更；不执行统计检验。

## 来源与 SHA256

| 来源 | 关系 | 类型 | 原始行数 | SHA256 | 状态 |
|---|---|---|---:|---|---|
| /private/var/folders/7r/mnfbx0px1j14kpqsr2bp7nyc0000gn/T/brain/data-provenance-audit-weu12svm/success_case/input/measurements.csv | measurements.csv | csv | 6 | `5faf19f143df08170f4eaee954b6b187808375ab15ff27c605c7bddb0ca88e5c` | read |
| /private/var/folders/7r/mnfbx0px1j14kpqsr2bp7nyc0000gn/T/brain/data-provenance-audit-weu12svm/success_case/input/measurements.sqlite | database | sqlite | 6 | `87e0db2fc496b83355ea11b1edfa4cd02488008e4ba9728293b2184941ca3580` | read |

## 数据集与描述统计

### measurements / measurements.csv

原始 6 行，分析 6 行；精确重复额外行 1，策略 `retained`。

| 字段 | 单位 | 类型 | 缺失 | 数值 n | 均值 | Q1 | Q3 | 异常值 |
|---|---|---|---:|---:|---:|---:|---:|---:|
| id | 未记录 | numeric | 0 | 6 | 3.16667 | 2.25 | 4 | 0 |
| group | 未记录 | text | 0 | 0 | n/a | n/a | n/a | 0 |
| value | mm | numeric | 1 | 5 | 29.6 | 11 | 13.5 | 1 |
| height | 未记录 | numeric | 0 | 6 | 111.833 | 100.5 | 105 | 1 |

### measurements / measurements

原始 6 行，分析 6 行；精确重复额外行 1，策略 `retained`。

| 字段 | 单位 | 类型 | 缺失 | 数值 n | 均值 | Q1 | Q3 | 异常值 |
|---|---|---|---:|---:|---:|---:|---:|---:|
| id | 未记录 | numeric | 0 | 6 | 3.16667 | 2.25 | 4 | 0 |
| group | 未记录 | text | 0 | 0 | n/a | n/a | n/a | 0 |
| value | mm | numeric | 1 | 5 | 29.6 | 11 | 13.5 | 1 |
| height | 未记录 | numeric | 0 | 6 | 111.833 | 100.5 | 105 | 1 |

## CSV / SQLite 候选同数据集对照

- `match`：CSV 6 行，SQLite 表 `measurements` 6 行；CSV 独有 0，SQLite 独有 0。规范化后行多重集合一致。

## 质量与变更

- **info** `missing_values`：缺失保留为空，统计排除而非填零。
- **info** `iqr_outliers`：1.5×IQR 异常值仅标记，未删除。
- **info** `iqr_outliers`：1.5×IQR 异常值仅标记，未删除。
- **info** `missing_values`：缺失保留为空，统计排除而非填零。
- **info** `iqr_outliers`：1.5×IQR 异常值仅标记，未删除。
- **info** `iqr_outliers`：1.5×IQR 异常值仅标记，未删除。
- **info** `csv_sqlite_reconciliation`：规范化后行多重集合一致。
- measurements.csv / exact_duplicate_policy：发现 1 个额外精确重复行；未配置删除，全部保留并在 QA 列标记。
- measurements.csv / missing_and_outliers：缺失在 cleaned CSV 中写空且绝不填零；1.5×IQR 异常只标记不删除。
- measurements / exact_duplicate_policy：发现 1 个额外精确重复行；未配置删除，全部保留并在 QA 列标记。
- measurements / missing_and_outliers：缺失在 cleaned CSV 中写空且绝不填零；1.5×IQR 异常只标记不删除。

## 异常、不确定性与限制

- 不确定性：SQLite 数值 TEXT 仅在比较与统计时解析；原始存储类型仍保留在模式台账中。
- 限制：字段 `id` 的单位未在 case 文档中记录，unit 保持 null。
- 限制：字段 `group` 的单位未在 case 文档中记录，unit 保持 null。
- 限制：字段 `height` 的单位未在 case 文档中记录，unit 保持 null。

## 解释

来源哈希、结构与描述性质量审计完成；重复和异常依合同处理，未进行统计推断。

假设检验、效应量和置信区间均为 `not_applicable`；本报告不提供统计显著性或因果结论。
