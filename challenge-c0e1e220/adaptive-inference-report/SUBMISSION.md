# Estimand 驱动的统计推断与 SVG 报告 Skill

## 好任务

统计报告容易把检验名称和 p 值当作结论，却没有说明目标估计量、差值方向、区间、原始观测与设计结构。本作品面向独立两组、配对、Pearson 相关和简单线性回归，将设计、estimand、估计值、置信区间、诊断图与解释绑定到同一结果对象，避免报告数字与计算输出脱节。

## 好作品

核心入口为 `scripts/estimand_report.py`，仅依赖 Python 3 标准库。平台运行时执行：

```bash
python3 /skills/weekly-skill/scripts/estimand_report.py \
  --case /input/case.json --task /input/task.md --data /input/data.csv \
  --work-dir /app/work --output-dir /app/output
```

独立两组默认 Welch 均值差及区间并报告 Hedges g；配对分析使用个体内差值及 dz；相关报告 Pearson r 与 Fisher-z 区间；回归报告斜率、截距、R² 和残差诊断。只有实际检验多个结局时执行 Benjamini–Hochberg 调整。缺失按分析字段排除，完全重复依明确政策处理，异常值不自动删除。报告和文本 SVG 从同一结果对象渲染，组图同时显示原始点与效应区间，回归图显示拟合线和残差。另交付去重后原值快照、来源哈希、运行版本、异常和变更记录；不支持的 k 组整体检验或未知合同字段会诚实降级为 `partial`。

## 好效果

`examples/run_example.py` 通过子进程真实调用 CLI，验证 t/正态分布参考值、独立组、配对、相关、回归、SQLite 只读、多结局、零方差边界、缺失输入和未知合同字段。合成独立组例的均差为 1、SE 为 1、df 为 8，p≈0.3465935071，95% CI 约为 [-1.306004135, 3.306004135]；合成回归例恢复斜率 2、截距 1，R²=70/74。测试同时核对 JSON、报告、SVG 数值绑定和文件哈希，并已用浏览器原生尺寸目检图形。上述数值均为合成示例的实测结果，不是正式案例成绩；未声称完成平台基础 Agent 对照或获得特定分数。
