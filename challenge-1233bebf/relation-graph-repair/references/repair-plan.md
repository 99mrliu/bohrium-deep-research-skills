# 修复计划与视觉审计格式

## repair_plan.json

```json
{
  "case_id": "synthetic-G02-local-repair",
  "synthetic": true,
  "source_image": "/input/original.png",
  "target": {"orientation": "portrait", "aspect_ratio": "3:4"},
  "allowed_changes": ["edge endpoints", "arrow direction", "node positions"],
  "locks": ["exact node labels", "node colors", "title", "legend"],
  "nodes": [
    {"id": "receptor", "label": "Receptor", "bbox": [0.06, 0.36, 0.30, 0.58]},
    {"id": "kinase", "label": "Kinase", "bbox": [0.39, 0.36, 0.63, 0.58]},
    {"id": "response", "label": "Response", "bbox": [0.72, 0.36, 0.96, 0.58]}
  ],
  "edges": [
    {"id": "e1", "source": "receptor", "target": "kinase", "kind": "activation", "label": "", "observed_fault": "reversed"},
    {"id": "e2", "source": "kinase", "target": "response", "kind": "activation", "label": "", "observed_fault": "none"}
  ]
}
```

`bbox` 为 `[left, top, right, bottom]`，均取 0–1 的归一化坐标，且左小于右、上小于下。原图不可读时可省略单个 `bbox`，但提示中必须给出可辨认的位置描述。`source_image` 必须实际存在。`observed_fault` 只描述旧图，不改变权威 `source`/`target`。

允许修改范围之外的元素写入 `locks`。如果输入明确禁止移动某些节点，在相应节点增加 `"fixed": true`，图像编辑提示和审计都必须遵守。

## visual_audit.json

```json
{
  "image": "corrected.png",
  "synthetic": true,
  "nodes": [
    {"id": "receptor", "status": "pass", "label_exact": true, "visible": true, "evidence": "top node; label read at full size"}
  ],
  "edges": [
    {"id": "e1", "status": "pass", "tail_node": "receptor", "head_node": "kinase", "marker": "arrow", "unobstructed": true, "evidence": "vertical shaft ends in arrowhead at Kinase upper boundary"}
  ],
  "layout": {
    "status": "pass",
    "orientation_match": true,
    "aspect_ratio_match": true,
    "overlaps": [],
    "unreadable_labels": [],
    "unintended_junctions": [],
    "out_of_scope_changes": []
  },
  "limitations": []
}
```

审计对象是最后选定的实际图片，不是原图、提示词或计划。`tail_node` 与 `head_node` 是审计者在图片中实际追踪所得，不得机械复制计划；生成器会将其与权威端点比较。无向边的 `head_node` 仍填写另一端，`marker` 填 `none`；双向边填 `double_arrow`，抑制关系填 `T_bar`。

任何节点、边或版式失败都可保留真实记录；生成器会据此输出 `partial`。`limitations` 记录工具失败、不可读区域或无法确认的输出字段，不得用空泛免责声明代替具体检查。
