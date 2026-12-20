# 最小端到端示例（合成）

本例包含四个虚构节点和三条虚构关系，只用于验证箭头、T 形抑制端、分组、竖版和结果契约，不构成科学结论。

在本目录执行：

```sh
sh run_example.sh example_run
```

脚本会真实生成 `figure.svg`、`corrected.png`、`layout_report.json`、`render_report.json`、`modification_notes.md` 和 `result.json`。几何报告状态与 PNG 文件头由脚本检查；初次结果的 `partial` 是预期行为。使用者必须打开 `corrected.png` 目检三条边的端点、文字与排版，确认后再运行 `sh run_example.sh example_run --pixel-inspected`，才会在其余检查通过时定稿为 `complete`。

渲染依赖 CairoSVG（含底层 cairo）、rsvg-convert、Inkscape 或 macOS Quick Look 至少一种；全部缺失时脚本返回非零并如实报告，不能用空文件替代。

`example_run/` 是本地测试产物，不属于可复用 Skill 资源，正式提交前不要打进 bundle。隐藏案例必须重新转写规格，不得沿用合成标签。
