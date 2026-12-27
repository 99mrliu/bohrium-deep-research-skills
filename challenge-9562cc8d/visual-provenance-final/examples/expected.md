# 合成示例的预期文字性结果

以下只描述本合成测试应满足的可检查性质，不是官方答案，也不应复制到真实任务报告中。

1. `result.json` 的 `case_id` 应为 `synthetic-visual-provenance-001`，原始字典形式的 `output_contract` 四个字段均保留，最终 `status` 为 `success`。
2. `verification.json` 应显示 `status: passed`，且错误列表为空。这表示复算一致，不表示合成数据具有现实真实性。
3. 来源清单应记录 `materials/synthetic.csv` 的 SHA-256、12 行、5 列。清洗表仍应有 12 行，`rows_dropped=0`。
4. `class` 频数为 A=5、B=7；应选 `class` 为分组列，并产生分组统计、箱线图、相关热图和按类别着色的散点图。
5. 应至少审计出：`value` 的一个空缺失、含 `bad` 的混合类型、两组完整重复行（行 1/4 与行 6/11），以及高值观测引起的 IQR 异常标记。异常仅标记，不被称为已证实错误。
6. `value` 的数值统计只使用可转换的有限数值；空值和 `bad` 不进入数值统计，`bad` 不得变成 0。不同相关的 n 由两列共同有效行决定。
7. `length`、`width`、`value` 的单位分别来自 case 元数据；不得从列名额外推断。
8. 每张图都应存在非空的 PNG、PDF、SVG；`figure_data.json` 应能把直方图 bin、箱线图组、散点、热图单元映射回 `materials/synthetic.csv` 的列和原始行号。
9. `chart_data.csv` 应含 histogram_bin、boxplot_stat、boxplot_flier、scatter_point、heatmap_cell；`figure_index.html` 和 `provenance_links.json` 应能回到图件、SVG 锚点和 `source_snapshot/materials/synthetic.csv`。
10. `layout_audit.json` 与 `export_audit.json` 均应为 passed；PNG 为 300 dpi，PDF 含嵌入字体，SVG 含活文本，画布宽度在 89–183 mm。
11. 同一输入在两个空输出目录重复运行，所有最终产物（含 PDF/SVG）应逐字节一致。

若要测试诚实失败，可把 `--input-dir` 指向只有 `case.json` 和 `task.md`、没有数据的目录。此时应保留 `result.json`，最终状态为 `unable_to_determine`，不得生成貌似正常的统计结论。
