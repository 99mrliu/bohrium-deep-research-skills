# 图形、报告与验证契约

## 1. 来源与可移植路径

`result.json` 的 `case_id` 必须与输入 case.json 完全相同；`output_contract` 的每个字段均须出现在 result 顶层。`outputs` 和已知契约字段使用相对 `/app/output` 的路径，防止路径逃逸。`sources` 保存实际输入的绝对路径、文件 SHA256、格式和 SQLite 表名。源文件改变后 verifier 会失败。

`statistics.json` 是报告唯一数值来源。`cleaning_log.json` 必须与其中 cleaning 对象一致。`run_manifest.json` 记录实际参数、运行时版本和 `code/` 中代码副本的 SHA256；`quality_evidence` 字段以路径数组引用这些证据。所有 JSON 使用严格有限数值：NaN/Inf 变成 null，并应在邻近字段保留 reason。

## 2. 图形契约

- 使用 matplotlib Agg，`savefig(..., dpi=150)`。
- grouped 每个 feature 一张箱线图并叠加所有原始散点；固定种子只控制 x 方向 jitter，y 值不改变。箱线表示 median/IQR，散点不聚合。
- continuous 每个 feature 一张 target 散点/单变量可视化拟合图；OLS 可估计时另出 fitted-residual 图，以颜色表示 Cook distance。
- 每个 manifest 条目必须有 `path`、`sha256`、`figure_data`、`figure_data_sha256`、`dpi`、`source_sha256`、`kind`、`feature`、`n`、`x_axis`、`y_axis`、`aggregation`。
- 分组图另有 `n_by_group` 与 seed。`effect_size_ranking.png` 按 feature 的 omnibus 描述效应量降序绘制，图底 CSV 保留每行的方法、原始/校正 p 与效应量定义名。
- figure_data 包含实际绘制值和 `__source_row`；分组图还包含 x_position/x_jitter，连续拟合图包含 `univariate_visual_fit`，残差图包含 fitted/residual/Cook。

## 3. 单一模板与字节一致性

`evidence_report.py::render_report(statistics)` 是唯一报告模板。管线对写入 statistics.json 的同一结构渲染 report.md；verifier 从磁盘重新读取 statistics.json，再渲染并比较 UTF-8 字节。不得手工回填、四舍五入后另存、改报告措辞而不改模板，或从 result.json 另取数字。

## 4. Verifier 检查

`verify_evidence.py` 返回非零即失败，并尽量输出 `verification_summary.json`。检查包括：

1. case_id、全部 output contract 字段、固定产物和相对路径。
2. result 的 status/sources/uncertainty/change_records；源文件 SHA256 与 statistics/manifest 一致。
3. 从原始 CSV/TSV/SQLite 重算重复/缺失后的行数与 `__source_row` 顺序，检查逐步台账首尾和相邻行数。
4. grouped 逐组重算 n/mean/sd/median，并按所记方法重算 classic、Welch 或 Kruskal omnibus p；连续重算 Spearman，OLS 可估计时重算 beta/R²/adjusted R²。默认浮点容差 `rtol=1e-7, atol=1e-10`。
5. cleaning_log 与 statistics 一致；manifest 与 statistics 中图形索引一致。
6. PNG 与 figure_data 文件 SHA256；PNG 签名/IHDR、非空字节及合理尺寸；150 dpi、源哈希、轴与聚合元数据。
7. report.md 与同一模板输出逐字节相同。

summary 含 `status=pass|fail`、`checks_passed`、`checks_total` 和逐项 `checks`。验证通过不是科学有效性的保证，只证明约定范围内的计算和证据链一致。

## 5. 失败与局限

缺依赖、输入读取失败或产物缺失时，verifier 可能只能记录一个总失败，不能把它误读为通过。管线先创建 partial result；失败时 exceptions 追加异常类型和消息，已生成产物继续保留，未生成契约路径保持 null。

SQLite 以只读 URI 打开并查询指定表；表名作为标识符转义，不执行任务外 SQL。数据库文件 SHA256 是文件级来源证据，不证明上游真实性、采样质量或数据字典正确性。本 Skill 明确不做上游双源真实性审计。

示例输出和所有正式运行 PNG 都属于运行产物，不放入 skill/。正式成绩、平台 native trace 和白板由组织方提供；本包不生成或宣称 Benchmark 分数。
