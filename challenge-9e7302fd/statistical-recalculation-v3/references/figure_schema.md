# 图形重建与对账输入

`figure_audit.py` 接收 JSON：

```json
{
  "figure_id": "F2",
  "title": "Change by group (numerical reconstruction)",
  "x_label": "Group",
  "y_label": "Mean change (mmHg)",
  "series": [
    {"label": "Treatment", "kind": "bar", "x": ["Week 12"], "y": [-8.0], "yerr": [1.2]}
  ],
  "comparisons": [
    {"comparison_id": "F2-C1", "label": "Treatment week 12", "unit": "mmHg",
     "location": "Figure 2 and Results 3.2", "source_quote": "verbatim source sentence",
     "reported_value": -8.0, "plotted_value": -8.2, "tolerance": 0.25}
  ],
  "original_figure": "/path/to/rendered/original.png",
  "visual_comparison": "Agent's actual comparison after inspecting both images"
}
```

- `series.kind` 为 `bar` 或 `line`；`x` 与 `y` 等长，`yerr` 可选。yerr 必须按原文识别为 SD、SE 或 CI；不能仅凭外观判定。
- `reported_value` 是正文/表格标称值；`plotted_value` 是原图标注或可靠的数字化读数。数字化读数必须给出符合像素精度的容差。`source_quote` 必须是实际材料中的逐字引文，可加 `source_file` 限定输入目录内相对路径。
- 输出 `comparison.json` 记录每项差值、容差和引文锚定；`reconstruction.png` 仅用于核验组序、方向、单位和相对量级。使用该比较的 finding 应填写 `figure_comparison_ids`，例如 `["FIG1-C1"]`；缺失、重复或未锚定的比较会使该 finding 降为 `pending_review`。
- 若需与论文原图比较，先用 PDF 渲染工具生成原图 PNG，再由 Agent 实际查看两图。哈希只识别文件版本，不证明图形内容一致。
- 无原图、图像无法解析或数值未标出时，将对应面登记为 `partially_checked/unable_to_check`，不要虚构 plotted_value。
