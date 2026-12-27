# 修复计划与最终视觉审计格式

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

计划节点 `bbox` 描述原图，最终审计节点 `bbox` 描述交付图，两者不能混用。坐标均为 `[left, top, right, bottom]` 归一化值。`source_image` 必须实际存在。固定节点增加 `"fixed": true`。精确尺寸目标写成 `"target":{"orientation":"landscape","width":1600,"height":900}`；只有比例时写 `aspect_ratio`，不要虚构像素尺寸。

## visual_audit.json

```json
{
  "image": "corrected.png",
  "image_size": [1086, 1448],
  "image_sha256": "<64-hex-sha256-of-final-image>",
  "synthetic": true,
  "nodes": [
    {"id": "receptor", "status": "pass", "label_exact": true, "visible": true,
     "bbox": [0.261, 0.193, 0.738, 0.326], "shape": "rounded_rect",
     "fill": "#dceeff", "stroke": "#3478a8", "evidence": "top node; exact label read at full size"}
  ],
  "edges": [
    {"id": "e1", "status": "pass", "tail_node": "receptor", "head_node": "kinase",
     "marker": "arrow", "points": [[0.500, 0.326], [0.500, 0.471]],
     "unobstructed": true, "evidence": "shaft starts at Receptor bottom; head touches Kinase top"}
  ],
  "layout": {
    "status": "pass", "orientation_match": true, "aspect_ratio_match": true,
    "tool_watermark_present": false, "canvas_reaudit_required": false,
    "overlaps": [], "unreadable_labels": [], "unintended_junctions": [],
    "out_of_scope_changes": []
  },
  "limitations": []
}
```

## 几何与端标规则

- `image_size` 必须等于最终文件的实际像素尺寸。节点 `bbox` 和边 `points` 全部使用最终图片的归一化坐标。
- `image_sha256` 必须等于最终图片文件的 SHA256。画布处理会更新该值，但处理后仍必须重新目检并运行 `seal_visual_audit.py --confirm-visual-reaudit`；相同尺寸不等于同一张图。
- 边路径至少有两个点。首点位于 source 节点边界，末点位于 target 节点边界；中间转折点按实际线路记录。曲线可用若干近似折点记录，不得只写两个悬空端点。
- `tail_node`、`head_node` 是审计者沿实际线路观察所得，不能机械复制计划。定稿器允许少量目测量误差，但会拒绝明显不在节点边界的首末点。
- 激活/一般有向关系为 `arrow`，抑制为 `T_bar`，结合为 `circle`，无向为 `none`，双向为 `double_arrow`。
- 定稿器会拒绝节点框互相覆盖、边路径穿过无关节点，以及首末点离权威节点边界过远的情况。路径应按实际折线或曲线近似记录，不能用两个悬空点冒充完整审计。
- 可编辑 SVG 的边标签放在按路径弧长计算的中点；节点标签在框内自动换行和缩放，但 `data-exact-label` 始终保留原始精确文字。
- 节点 `shape` 支持 `rounded_rect`、`rect`、`ellipse`；`fill`、`stroke` 用于可编辑重建，省略时使用默认色。复杂图标和纹理不被声称已完整矢量化。
- 精确尺寸目标增加 `"dimensions_match": true`，同时仍须通过定稿器的像素核验。
- 工具附加带处理后会自动写入 `canvas_reaudit_required: true`。只有重新打开最终图片并全量复审，才能改成 false 并将 `status` 置为 pass。

任何未决问题都保留在 `limitations` 并导致 `partial`。不得为了得到可编辑 SVG 而虚构节点框或边路径；几何不完整时宁可交付实际图片与限制说明。
