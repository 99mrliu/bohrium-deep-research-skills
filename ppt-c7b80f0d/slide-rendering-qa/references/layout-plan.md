# layout_plan.json 格式

```json
{
  "case_id": "与输入一致",
  "mode": "create | edit | adapt",
  "template_path": "/input/template.pptx 或 null",
  "slide_count": 6,
  "min_body_font_pt": 16,
  "slides": [
    {
      "slide_id": "s01",
      "source_slide": null,
      "layout_name": "Title Slide",
      "title": "论文题目的准确转写",
      "claim": "本页唯一主张",
      "bullets": ["支撑短语，不搬长段落"],
      "evidence": ["paper.pdf p.2 Fig.1；保留必要条件"],
      "notes": "解释、条件和过渡，不复制页面",
      "font_family": "Arial",
      "title_font_pt": 28,
      "claim_font_pt": 20,
      "body_font_pt": 18,
      "body_placeholder_idx": null,
      "visual": null
    }
  ]
}
```

视觉对象：

```json
{
  "path": "/app/work/assets/figure-crop.png",
  "placeholder_idx": 11,
  "caption": "Fig. 1, source page 2",
  "source": "paper.pdf p.2 Fig.1 crop [x0,y0,x1,y1]"
}
```

`placeholder_idx` 必须来自 `template_report.json` 的对应 layout。双栏页通常选 `Two Content`，body 使用一个 object 占位符，visual 使用另一个。无 visual 时使用 `Title and Content` 等单栏版式。

## 模板约束

- 坐标单位在报告中为 point，在 PPTX 内部为 EMU；Agent 不手算 EMU，脚本负责转换。
- create 模式从模板版式新增页面，模板示例页会移除，母版和主题保留。
- edit/adapt 模式中 `source_slide` 为 1-based 起始 deck 页码；未列入计划的已有页保留。需要新增页时 `source_slide: null` 并指定 layout。
- 占位符不足时允许文本框回退，但必须在计划设 `allow_textbox_fallback: true`，最终门禁为 degraded，不能宣称完全使用模板占位符。

## 内容约束

- 页数严格服从 case/task；backup 只有任务允许时才能增加。
- 每页 `evidence` 至少一条，标题页至少引用论文题目所在页。
- 数值、单位、图号和方法名从原文转录；不把示意图当结果。
- `notes` 必须包含解释与过渡，不能只复制 title/claim/bullets。
- `font_family` 使用模板主题字体或任务允许字体；不要为了规避测量而选极窄字体。

## 视觉复核记录

finish 后由 Agent 写 `visual_review.json`，每页一个条目。status 只能是 `pass` 或 `fail`；fail 必须在 issues 写可见问题和修复建议。记录针对实际 Office 渲染 PNG，而非对 PPTX 计划或代码的推测。
