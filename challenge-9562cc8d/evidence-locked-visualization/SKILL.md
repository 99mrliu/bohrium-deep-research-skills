---
name: evidence-locked-visualization
description: 从实际科研任务、CSV/TSV/JSON/SQLite原始数据和数据字典生成可逐值复算的统计与89mm图件；保留来源SHA256、双源对账、逐面板行级证据和独立验证。适用于需要分布、分组比较、任务点名散点与连续变量Pearson热图的可复核数据可视化。
---

# Evidence-locked visualization

## 目标与边界

先证明数据是什么，再决定画什么。此 Skill 不是固定“五图模板”：任务语义、实际列名、数据字典和源表审计共同决定 `analysis_plan.json`；无法确定的映射进入 `uncertainty`，不以猜测补齐。

适用于单张主要矩形数据表的描述统计、分布、分组比较、明确变量对散点与连续测量相关概览。不是因果推断、自动假设检验、实验设计或任意数据库 ETL 工具。默认不插补、不删除缺失/重复/IQR 异常，不自动做显著性声明，不把无序数字编码当成连续测量。

## 唯一入口

```bash
python3 scripts/run_case.py \
  --case /input/case.json \
  --input-dir /input \
  --task /input/task.md \
  --work /app/work \
  --out /app/output \
  --width-mm 89
```

依赖仅为 Python 3 标准库、numpy、matplotlib；无需也不应安装依赖。所有原始表通过程序实际读取。SQLite 使用 URI `mode=ro` 和 `PRAGMA query_only=ON`，只执行元数据查询与 `SELECT`，并列出表/视图。

启动时先写 `result.json`，状态为 `partial`。脚本动态保留 `case_id` 和原始 `output_contract`，支持字段列表、字段字典及 JSON Schema `properties`；产生的字段不会被占位符覆盖。没有可用数据、来源不一致或失败时仍写契约兼容的 partial 结果，并以非零状态退出。

## 执行顺序

1. 读取真实 `case.json`、`task.md`、case 内数据字典；`case.files` 优先用于发现与元数据，随后扫描输入目录中的 CSV/TSV/JSON/SQLite 作为遗漏检查。
2. 将每个源文件逐字节复制到 `work/snapshots/`，记录原始与快照 SHA256、编码、表名、行数、列名和列语义。快照位于工作目录，不改原始文件。
3. 同时存在 CSV 与 SQLite 时，按同名表或相同列结构配对，检查结构、行数并按源行顺序逐单元格比较。数值采用 `rtol=1e-9, atol=1e-12`；不一致全部进入审计和不确定性，停止自动选边。
4. 从任务句、精确列名字符偏移和语义推断生成分析计划。分组、目标列、散点 x/y、图型和变换均附理由或 unresolved 说明。只有任务明确“去重/删除重复/deduplicate”等才允许删除完全重复行。
5. 计算全部可解析数值列的 n、mean、SD(ddof=1)、SEM、median、Q1、Q3、min、max，分类频数以及识别出的分组统计。Q1/Q3 使用 numpy 线性百分位数。
6. 按实际计划生成：全数值变量分布分页、分组箱线图叠全部散点并独立叠加 mean±SD、关键散点、连续测量候选的 Pearson 热图。散点优先使用任务点名列；若任务仅要求“关键散点”而未给列名，则按连续变量对的 |Pearson r| 确定性选择并在计划中标注该描述性规则。右偏（偏度>1）且全正的关键散点 x 变量追加明确标注的 log10 x 面板；保留线性面板。
7. 每张图输出 300dpi PNG、TrueType 字体嵌入 PDF（`pdf.fonttype=42`）及活文本 SVG（`svg.fonttype=none`）。默认 89mm 单栏，每页最多 4 个直方图或 3 个箱线图；热图按最多 8×8 变量分块，并输出全部行块×列块组合以覆盖完整矩阵。长列名映射到 `V##_CODE`，映射同时写入图件证据和中文图注。
8. 重新打开原始来源，用独立标量循环复算均值、SD、n、Pearson r，并重算直方图边界和计数。将结果写入 `verification.json`，不把“文件存在”当作“数值正确”。

详细不变量、证据粒度及失败语义见 [references/method_contract.md](references/method_contract.md)。

## 输出

- `result.json`：case 标识、原始动态契约、状态、来源、主结果、不确定性、变更记录。
- `analysis_plan.json`：可追溯的任务匹配、字段角色、图形/变换/排除理由。
- `source_audit.json`：文件 SHA256、编码、SQLite 表清单、结构/行数/逐值对账。
- `cleaning_report.json`：缺失、重复、IQR 异常和源行到分析行的映射。
- `statistics.json`：总体数值统计、分类频数、分组统计及定义。
- `figures/`：每个图页的 PNG、PDF、SVG。
- `figure_data.json`：每面板来源、过滤、源行索引、是否抽样/种子、精确绘图值或汇总、热图逐对 n/r。
- `verification.json`：独立源重读和复算检查。
- `captions.md`：可独立阅读的中文图注，包含 n、已证实单位或 null、SD/箱须含义、来源、清洗与变换。
- `analysis_snapshot.csv`：带来源行索引的分析表，不改变原值。
- `reproduce.py`、`run_manifest.json`：真实可执行复跑入口、命令、环境和版本。

`partial` 表示产物可能存在但仍有不确定性；`unable_to_determine` 写明不能判断的具体原因。无数据/来源冲突/异常失败退出非零；完成绘图但有任务映射等未决项时可带诚实 `partial` 状态返回零，必须阅读 uncertainty。

## 最小合成示例

`examples/` 内全部为小型自造“合成示例”，不是 UCI 或正式案例答案，也不包含预生成图件。从任意当前目录运行：

```bash
python3 /path/to/evidence-locked-visualization/scripts/run_case.py \
  --case /path/to/evidence-locked-visualization/examples/case.json \
  --input-dir /path/to/evidence-locked-visualization/examples \
  --task /path/to/evidence-locked-visualization/examples/task.md \
  --work /user/chosen/work \
  --out /user/chosen/output \
  --width-mm 89
```

随后检查 `result.json`、`verification.json`、`source_audit.json` 并用图像阅读器检查至少一张 PNG。接口和预期检查见 [examples/minimal_example.md](examples/minimal_example.md)。

## 人工复核下限

1. `verification.json.status` 必须为 `passed`，所有 check 必须通过；若为 partial/failed，不宣称完成。
2. `source_audit.json` 的 CSV/SQLite 对账必须为 match；mismatch 不可发布自动结论。
3. 图中数值、颜色、坐标变换须能在 `figure_data.json` 通过源行索引回查。
4. 单位只来自 case 数据字典、列名括号或明确单位后缀（如 `_cm`）；无法提取时显示 null，不猜。
5. PDF/SVG 的活文本与字体设置只是导出配置证据；投稿前仍须用目标环境的 PDF 字体检查器验证实际嵌入。
6. 自动列角色存在歧义时（尤其低基数整数）须人工确认；Pearson 仅是线性相关描述，不证明因果或正态性。
