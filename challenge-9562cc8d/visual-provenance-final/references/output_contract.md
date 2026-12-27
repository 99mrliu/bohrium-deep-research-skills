# 输出契约

所有产物位于调用者指定的 `/app/output`，主入口不会把最终结果写进 `/app/work`。

## 立即写入与状态

`result.json` 在读取数据之前立即写入，初始：

- `status: "partial"`、`success: false`；
- 原始 `case_id`（缺失时为 null）和原始 case 的其他字段；
- 原样 `output_contract`，不假定其为 list 或 dict；
- 空 `sources`、非空 `uncertainty`、初始化 `change_records`；
- `contract_fields` 与 `artifacts`。

完成后 `status` 只能是：

- `success`：至少一个数据源完成，所有可解析来源完成，独立复算通过，且没有未决快照冲突；
- `partial`：已有部分分析但存在来源解析错误或独立复算失败；
- `unable_to_determine`：没有可用数据，或早期失败导致没有可核验结果。

`success` 是布尔值，不与状态字符串混用。失败返回非零进程码，但保留结果和已生成产物。

## 动态保留原契约

程序先深拷贝 case，因此 `case_id` 和 `output_contract` 的原始结构、字段和值均保留。不会预先规定某次任务的输出字段列表。

`contract_fields` 与原 `output_contract` 同形：若契约中的字符串指向已生成相对路径或文件名，解析为实际产物路径；不能解析的值保持原样，不捏造文件。若原契约是字典，还对每个顶层 key 动态设置同名结果字段；核心状态字段不会被契约覆盖。列表契约保持列表，不擅自改成字典。

## 核心产物

- `result.json`：状态、原 case/contract、来源、产物、不确定性、变更、验证摘要。
- `report.md`：实际任务与实测结果的中文说明。
- `source_manifest.json`：SHA-256、路径、字节、表、行列及快照交叉检查。
- `statistics.json`：完整统计及行号、过滤、计算式。
- `figure_data.json`：每个图形元素的行级来源与数值。
- `chart_data.csv`：可编辑长表，含直方图 bin、箱线图五数/离群点、散点、热图与条形图数值，以及 mark/gid、来源文件和 SHA-256。
- `figure_index.html`、`provenance_links.json`：图件、SVG 锚点、可编辑数据与原始来源快照的相对回链。
- `source_snapshot/`：实际读取的原始文件副本；独立验证器核对其 SHA-256。
- `layout_audit.json`、`export_audit.json`：真实文字边界、最小字号、固定栏宽、PNG dpi、PDF 嵌入字体和 SVG 活文本预检。
- `verification.json`：独立验证器的检查列表、错误与通过状态。
- `captions.md`：每图标题、图注、源文件、哈希和三种格式路径。
- `figures/`：每图 `.png`、`.pdf`、`.svg`。
- `tables/source_manifest.csv`：便于查看的来源清单。
- `tables/numeric_summary.csv`：总体数值摘要。
- `tables/categorical_frequencies.csv`：类别频数与对应行号。
- `tables/grouped_statistics.csv`：分组统计；无自然分组时只有表头。
- `tables/correlations.csv`：pairwise-complete Pearson；无列对时只有表头。
- `tables/audit_issues.csv`：缺失、混合类型、重复、IQR 异常聚合记录及行号。
- `tables/row_retention.csv`：清洗前后行数与删行数（正常均为 0）。
- `tables/cleaned_<dataset>.csv`：保留原顺序和全部行的标准化表及审计标记。
- `code/run_case.py`、`code/verify_case.py`：本次实际运行的主代码和独立验证代码。`scripts/regression_test.py` 是技能树内的合成回归测试入口，不属于单次运行产物。

CSV 使用 UTF-8 with BOM 便于表格软件识别，JSON/Markdown 使用 UTF-8。`table` 或数值对不存在时使用 null；不强行填 0。

## 不确定性及变更记录

`sources` 只列实际成功读取的文件/表及真实哈希。`uncertainty` 包括不可解析来源、快照候选不一致、无自然分组、验证失败等。`change_records` 至少说明初始化、每个清洗表的保留行策略和最终状态；原始文件从不修改。

统计或图形中的“有限数值”过滤是逐项计算规则，不是全局清洗删行。pairwise-complete 的不同 n 是明确语义，不应被报告为整表统一删除缺失后的结果。
