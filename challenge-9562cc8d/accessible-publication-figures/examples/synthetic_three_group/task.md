# 合成示例任务

**这是合成示例，不是正式案例或真实实验结论。** 数据专为本 Skill 的长字段名、三组、缺失/重复/异常留痕与对数标尺压力测试而编写。

读取同目录 CSV。按 `experimental_condition_with_a_very_long_name` 分组，比较所有连续变量的分布；分组图同时显示箱线图、实际散点与 mean±SD，并说明箱须是 1.5×IQR。

关键散点使用 `positive_skewed_biomarker_concentration_in_nanograms_per_millilitre` 预测 `baseline_adjusted_response_in_milligrams_per_litre`，组别同时使用颜色和形状。对全正且明显右偏的变量使用清楚标注的 log10 显示轴，但不要改动原始统计值。

对全部连续变量计算 Pearson 相关；无序组字段不得当作连续变量。默认宽度 89 mm，输出 300 dpi PNG、嵌入字体 PDF 与活文本 SVG，完成真实 renderer 布局审计、无障碍诊断、独立导出审计和中文独立图注。
