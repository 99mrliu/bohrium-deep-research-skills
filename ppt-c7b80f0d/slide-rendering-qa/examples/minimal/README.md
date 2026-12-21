# 合成最小示例：双导出像素回归

全部论文、图、数值与模板均为**合成示例**。运行：

```bash
bash examples/minimal/run_example.sh /tmp/template-render-demo
```

需要本机 LibreOffice（`soffice` 或 `/Applications/LibreOffice.app`）。脚本真实生成 PPTX，并使用两个隔离 profile 导出两次 PDF，再比较逐页像素。若渲染器缺失，脚本会交付 PPTX 与 partial，但不会伪造 PDF。

流程还包括实际占位符测量、字体适配、notes 写入、模板哈希对比、PDF 文字存活和超长文本负例。finish 后结果为 `awaiting_visual_review`；Agent/用户必须打开联系表与单页 PNG，填写 `work/visual_review.json` 后才运行 finalize。
