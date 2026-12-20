# 几何规格说明

`layout_spec.json` 是唯一渲染输入。科学内容来自当前案例，布局参数来自目标版面；不要把示例实体复制到新案例。

```json
{
  "case_id": "synthetic-G02-routing",
  "synthetic": true,
  "canvas": {"width": 900, "height": 1200, "orientation": "portrait", "margin": 64},
  "title": "Synthetic pathway",
  "nodes": [
    {"id": "r", "label": "Receptor", "rank": 0, "order": 0, "group": "upstream"},
    {"id": "k", "label": "Kinase", "rank": 1, "order": 0},
    {"id": "a", "label": "Response A", "rank": 2, "order": 0},
    {"id": "b", "label": "Response B", "rank": 2, "order": 1}
  ],
  "edges": [
    {"id": "e1", "source": "r", "target": "k", "kind": "activation"},
    {"id": "e2", "source": "k", "target": "a", "kind": "activation"},
    {"id": "e3", "source": "k", "target": "b", "kind": "inhibition", "label": "block"}
  ]
}
```

## 字段规则

- `nodes[].id` 与 `edges[].id` 在各自集合内唯一；标签逐字来自输入。`rank` 是主流程层级，`order` 是同层顺序，均从 0 开始。缺省时脚本会估计，但复杂图应由 Agent 根据输入明确设置。
- `canvas.orientation` 为 `portrait`、`landscape` 或 `square`。主流程在竖版中自上而下，在横版中自左而右。`width`、`height` 为正整数，`margin` 不小于 24。
- `kind` 支持 `activation`/`directed`（实心箭头）、`inhibition`（T 形端）、`binding`（空心圆端）、`undirected`（无端标）、`bidirectional`（双箭头）。
- 可选 `nodes[].width`、`height` 指定节点尺寸；`fixed: true` 搭配以画布左上角为原点的中心坐标 `x`、`y`，锁定节点位置。
- 可选 `group` 将同组节点放入浅色容器；组名属于输入内容，不是自动添加的科学分类。
- 边 `label` 逐字保留。自环、重复平行边和特殊复合节点需在交付说明中披露；首版编译器对自环直接报错，不得静默丢弃。

## 路由与候选评分

编译器在同层节点顺序的有限候选集合中搜索，固定主流程方向，为边分配节点边界端口。跨层短边走层间通道，回边和跨多层边走向外通道，避免把线穿过第三节点。评分依次惩罚：节点出界/重叠、边穿非关联节点、边间交叉、路径长度。报告中的计数来自实际几何计算，不是视觉猜测。

脚本不推断科学方向，不删边，不缩略标签。若自动候选仍有失败，优先调整同层 `order`、增加画布尺寸或给节点显式位置；不得通过删除失败边获得 pass。
