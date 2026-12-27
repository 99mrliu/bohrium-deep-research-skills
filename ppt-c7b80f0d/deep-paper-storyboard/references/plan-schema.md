# deck_plan.json 绑定格式

```json
{
  "case_id": "与 case.json 完全一致",
  "mode": "create | edit | adapt",
  "template_path": "/input/...pptx（可为 null）",
  "research_question": "论文自身的问题",
  "mainline": ["问题", "方法", "最关键证据", "边界与结论"],
  "paper_structure": [
    {"section_id": "S1-p002-b000", "evidence_id": "S1-p002-b000", "title": "Results", "page": 2, "role_hint": "result"}
  ],
  "storyboard": {
    "narrative_order": ["title", "question", "method", "result", "limitation", "conclusion"],
    "argument_beats": [
      {"beat_id": "beat-s02", "slide_ids": ["s02"], "evidence_ids": ["S1-p001-b002"], "purpose": "提出可检验问题"}
    ],
    "omitted_sections": [{"section_id": "S1-p004-b000", "rationale": "次要稳健性结果，页数预算不足且不改变主结论"}]
  },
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
      "storyboard": {
        "section_ids": ["该页映射的论文章节 ID"],
        "narrative_function": "该页在论证中执行的动作，而非章节名",
        "source_evidence_ids": ["该章节中已在本页引用的记录"],
        "coverage": "primary | supporting | omitted",
        "coverage_rationale": "省略或降级时必须说明"
      },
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
  "crop_note": "保留坐标轴、图例、单位和面板标签",
  "asset_id": "可选：source_index.json sources[].assets 中的原图 ID",
  "supports_evidence_ids": ["本页 claim 或 bullets 已引用的证据"],
  "relationship": "该图如何直接支撑或限定本页主张"
}
```

坐标是 PDF 点，原点位于左上，顺序为 `[x0,y0,x1,y1]`。裁切范围必须覆盖完整证据，而不是只截一条曲线。文本页/纯文本来源没有可靠几何时 `visual: null`，不要伪造 bbox。

## 角色与证据

- `title` 可为仪式页，但论文题目和作者仍须来自来源。
- `question/context/method/result/limitation/conclusion` 均须至少一个 claim 级证据；项目符号另有自己的证据。
- `result` 的 `strength` 不得高于原文；作者仅提出可能解释时用 `preliminary` 或 `contextual`，不写成已证实机制。
- `limitation` 优先引用讨论或方法中明确限制。Agent 根据证据作出的推断必须标为推断，不能与作者原述混写。
- `backup` 计入 slides，但是否计入规定页数由 contract 中的任务约束决定。
- 主页面序必须满足 title → question → method → result → limitation → conclusion；同角色可连续，但不可回退。主章节必须在某页映射，或在 `storyboard.omitted_sections` 给出理由。
- 每个非标题、非备份页恰好出现在一个 argument beat；beat 的证据必须由该 beat 的页面实际引用。

## 备注与时间

每条非标题页备注必须有 `explanation` 和 `transition`；最后一页的 transition 可以是收束句。`caveat` 在限制页必填。`time_sec` 为正数，总和应等于任务规定的讲述时间；若任务未给时长，可合理分配但不声称是任务要求。
