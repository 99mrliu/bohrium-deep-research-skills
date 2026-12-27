---
name: agent-visual-digitizer
description: 科研曲线图片的数据恢复与可编辑重绘。平台 Agent 必须先用自身视觉查看 PNG/JPG，结合 meta.json 目检坐标框、刻度像素和每条系列，写出带图像 SHA256 的 agent_review.json；纯 Python 标准库脚本随后只做坐标映射、data.csv、活文字/真实矢量 figure.svg 和 result.json 导出。没有 Agent 审阅文件时明确失败，绝不退回自动图像识别。适用于二维折线或竖棒、线性横轴、线性/对数/比例纵轴；不处理双轴、三维、严重遮挡或同色不可区分系列。
---

# Agent-Visual Digitizer

恢复值是图片中可辨认内容的估读，不是遗失的实验记录。本 Skill 的成功路径是 **Agent 先真正看图并留下审阅证据，脚本再做确定性映射与导出**。脚本不读取像素颜色、不识别曲线、不调用 OCR，也不嵌入原图。

## 1. 读取真实输入

平台通常给出 `/input/case.json`、它引用的图片和 `meta.json`。先读取 case、meta 和实际图片；坐标、系列名称、颜色、类型以 meta 为准，像素位置以你看到的原图为准。不要读取或推测任何 truth/answer 文件。

必须用你的图像查看能力打开原图，至少确认：

- 图像尺寸与坐标框四条边；
- 横轴方向、纵轴方向、线性/对数/比例类型；
- 每个系列的颜色、线型/柱形、可见端点与明显极值；
- 图例、遮挡、同色交叉等可能影响判读的区域。

**如果没有可用的图像查看能力，停止并诚实报告无法完成；不要只凭 meta 编造数据。**

## 2. 生成审阅骨架

以下命令只绑定图像 SHA256、尺寸和 meta 中的系列/刻度，不会自动填像素：

```bash
python3 "$SKILL_DIR/scripts/review_template.py" \
  /input/chart.png /input/meta.json /app/work/agent_review.json
```

打开生成的 JSON，按 `references/review-schema.md` 填完它。`reviewed_by` 写实际审阅者，`visual_notes` 写你实际看到的坐标框、系列形状和歧义；不得保留 `TODO` 或空占位。

## 3. Agent 目检并推导数据

像素坐标以原图左上角为 `(0,0)`，x 向右、y 向下；坐标框使用 `[left, top, right, bottom]`。刻度使用 `[数值, 像素]`，至少两条且必须包含横纵轴的上下端。

优先记录 **series pixel points**：

- 折线：沿可见线中心读取约 8–20 个点，包含端点、拐点和极值；按 x 递增排列。不要为了光滑而添加原图没有的点。
- 竖棒：每根柱记录中心 `x_px`、柱顶/值边 `value_px` 和可见宽度 `width_px`。

若像素读数不稳定，可改为直接数据估计 `points` 或 `bars`，但仍必须提供坐标框和刻度像素，且数值必须落在 meta 轴范围内。对数轴必须使用正值。

审阅文件示例：

```json
{
  "schema_version": 1,
  "image_sha256": "由 review_template.py 填入",
  "image_size": [640, 480],
  "reviewed_by": "platform-agent",
  "visual_notes": "看到闭合坐标框；蓝色实线先升后降，橙色虚线较低；图例在右上角。",
  "plot_box": [80, 40, 600, 420],
  "axes": {
    "x": {"ticks": [{"value": 0, "pixel": 80}, {"value": 10, "pixel": 600}]},
    "y": {"ticks": [{"value": 0, "pixel": 420}, {"value": 10, "pixel": 40}]}
  },
  "series": [
    {"name": "signal", "pixel_points": [[80, 400], [340, 180], [600, 300]], "points": []}
  ]
}
```

## 4. 运行固定入口

```bash
python3 "$SKILL_DIR/digitize.py" /input/chart.png /input/meta.json /app/output
```

脚本按以下顺序寻找审阅文件：`DIGITIZE_AGENT_REVIEW`、meta 的 `agent_review_file`、输出目录、图片目录、meta 目录、`/app/work/agent_review.json`。通常 `/app/work/agent_review.json` 会被自动找到。审阅文件的图像 SHA256 和尺寸必须与输入完全一致。

脚本只做：刻度在线性/log10 空间拟合、像素到数值映射、CSV/SVG/result 导出。它不会自动探测坐标框或曲线；缺少审阅、哈希不符、刻度不覆盖轴端、系列缺失时返回 `failed`。

## 5. 检查并修正

```bash
python3 "$SKILL_DIR/scripts/audit_output.py" /app/output
```

重新打开 `/app/output/figure.svg`，目检轴范围、刻度、轴名、图例、颜色、线型和柱方向。若发现偏差，回到原图修正 `agent_review.json` 后重跑；不要手改 `data.csv` 或 SVG 来掩盖审阅错误。

必需产物：

- `data.csv`：表头逐字为 `series,x,y`；
- `figure.svg`：活 `<text>`、逐系列 `<g>`、真实 `<path>`/`<rect>`，不得含 `<image>`；
- `result.json`：保留真实 `case_id`，并满足 sibling `case.json`/`output_contract.json` 的字段约定。

退出码：`0` 完整，`2` 合同未完全满足的部分结果，`3` 致命失败。失败时不得伪造 CSV/SVG。

## 适用边界

支持二维折线/竖棒、线性横轴、线性/对数/按框高比例纵轴、多颜色系列。不处理双轴、三维/透视、无坐标信息、同色不可区分多线、严重遮挡、无可见基线堆叠柱，或 meta 与图片冲突。无法唯一恢复时保留可辨认部分并明确说明，不外推、不插造。
