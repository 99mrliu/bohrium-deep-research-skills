# deck_plan.json 绑定格式

```json
{
  "case_id": "与 case.json 完全一致",
  "mode": "create | edit | adapt",
  "template_path": "/input/...pptx（可为 null）",
  "research_question": "论文自身的问题",
  "mainline": ["问题", "方法", "最关键证据", "边界与结论"],
  "source_limitations": ["改变解释的来源限制"],
  "audience": "任务指定听众",
  "duration_sec": 600,
  "slides": [
    {
      "slide_id": "s01",
      "source_slide": null,
      "role": "title | question | context | method | result | limitation | conclusion | backup",
      "title": "短标题",
      "claim": "唯一、完整、强度匹配的主张；仪式页可为空",
      "strength": "established | preliminary | contextual | not_applicable",
      "bullets": [
        {"text": "含数值时必须逐字来自所引原句", "evidence_ids": ["S1-p001-b000"]}
      ],
      "evidence_ids": ["支撑 claim 的记录"],
      "visual": null,
      "speaker_notes": {
        "explanation": "页外的解释，不复制可见文字",
        "transition": "引向下一页的口播句",
        "caveat": "必要限制；没有则为空"
      },
      "layout_name": null,
      "time_sec": 60
    }
  ]
}
```

`visual` 使用：

```json
{
  "source_path": "与索引一致的绝对路径",
  "page": 2,
  "bbox": [40, 80, 520, 430],
  "caption_evidence_id": "S1-p002-b003",
  "label": "Fig. 2（原编号）",
  "crop_note": "保留坐标轴、图例、单位和面板标签"
}
```

坐标是 PDF 点，原点位于左上，顺序为 `[x0,y0,x1,y1]`。裁切范围必须覆盖完整证据，而不是只截一条曲线。文本页/纯文本来源没有可靠几何时 `visual: null`，不要伪造 bbox。

## 角色与证据

- `title` 可为仪式页，但论文题目和作者仍须来自来源。
- `question/context/method/result/limitation/conclusion` 均须至少一个 claim 级证据；项目符号另有自己的证据。
- `result` 的 `strength` 不得高于原文；作者仅提出可能解释时用 `preliminary` 或 `contextual`，不写成已证实机制。
- `limitation` 优先引用讨论或方法中明确限制。Agent 根据证据作出的推断必须标为推断，不能与作者原述混写。
- `backup` 计入 slides，但是否计入规定页数由 contract 中的任务约束决定。
- 叙事顺序只检查两条高置信度约束：首个 `result` 必须在某个 `method` 之后；最后一个非备份页必须是 `conclusion`。不要求新增章节 ID 或 storyboard 字段。
- `visual.caption_evidence_id` 必须同时出现在该页 `evidence_ids` 或至少一个 bullet 的 `evidence_ids` 中，确保图注与页级主张闭包。
- `edit/adapt` 中每个计划页都要有正整数 `source_slide`，值必须唯一且按原 deck 顺序递增；不要用追加页绕过编辑约束。

## 备注与时间

每条非标题页备注必须有 `explanation` 和 `transition`；最后一页的 transition 可以是收束句。`caveat` 在限制页必填。`time_sec` 为正数，总和应等于任务规定的讲述时间；若任务未给时长，可合理分配但不声称是任务要求。

## 输出中的 storyboard

构建器从现有计划派生 `evidence_map.json.storyboard`，含 `narrative_order`、`mainline` 和逐页 `slide_number/slide_id/role/title/evidence_ids`。它是审阅摘要，不是新的输入契约；Agent 仍只填写上面的基线计划字段。
