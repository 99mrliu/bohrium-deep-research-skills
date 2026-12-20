---
name: orthogonal-layout-lab
description: 用端口分配、正交路由和几何验收校正科研关系图箭头并完成横竖版重排。适用于节点—边结构可明确转写、需要保留全部标签和关系、要求实际输出清晰图片的流程图/框架图/简化机制图；重心是候选版面搜索、交叉与碰撞检测、确定性成品渲染。不适用于无法枚举节点的绘画级插画、需要从论文推断新机制，或必须原样保留复杂位图纹理且禁止重建的场景。
---

# 端口—路由驱动的关系图重排

## 任务分工

Agent 负责逐字提取输入的权威节点、边、方向、标签、分组和允许修改范围，并根据目标版面指定主流程层级。编译器负责节点尺寸、同层顺序候选、边界端口、正交路由、交叉/碰撞检查和 SVG 发射。图像模型只用于可选的外观迁移，不能改变科学内容。

与在原图上反复涂抹不同，本 Skill 将“连到哪个对象”和“线在何处通过”显式建模。不得为了降低交叉计数删除边，也不得用生图模型输出代替几何与像素验收。

## 运行契约

- 输入：`/input/case.json`、`/input/task.md`、原图及关系清单；可用工具以 `environment/resources.yaml`（若提供）为准。先读真实文件，不根据文件名补全关系。
- 工作目录 `/app/work`，最终目录 `/app/output`，Skill 目录 `/skills/weekly-skill`（以下 `$SKILL_DIR`）。所有中间候选留在工作目录。
- `/app/output/result.json` 必须包含原样 `case_id` 和当前案例 `output_contract` 的全部字段。字段名由案例决定，使用 `scripts/write_result.py` 收齐；未知字段保留 `null` 并将状态降为 `partial`，不得虚构值。
- 实际图片、修改说明和验收报告必须真实存在。几何检查通过但仍未目检 PNG 时，不得宣称全部验收完成。

## 执行步骤

### 0. 输入盘点与先行结果

```bash
mkdir -p /app/work /app/output
```

记录目标方向、精确尺寸或宽高比、允许移动/改色/重建范围，以及 `output_contract` 全键清单。保留原图不变。若后续工具失败，仍须尽可能写含全部键的诚实 `partial` 结果。

### 1. 转写权威几何规格

按 `references/layout-spec.md` 写 `/app/work/layout_spec.json`。每个节点的 `label` 和每条边的 `source`、`target`、`kind`、`label` 均来自输入；原图只用于确认视觉样式和待修正状态。

- 竖版通常以流程先后为递增 `rank`，横版使用相同层级，编译器自动转置主轴。
- 同层 `order` 只控制排版，不改变科学关系。回路或跨层关系仍需完整列出。
- 输入禁止移动的节点使用 `fixed: true` 和明确中心坐标；若无法同时满足固定位置与无交叉，报告冲突，不擅自移动。
- 长标签可以换行但不能删字。节点分组、标题和图例只有在输入中存在或允许时才加入。

### 2. 编译候选并计算几何门禁

```bash
python3 "$SKILL_DIR/scripts/route_layout.py" \
  --spec /app/work/layout_spec.json \
  --svg /app/work/figure.svg \
  --report /app/work/layout_report.json
```

脚本评价有限数量的同层排列，依次最小化出界/节点重叠、边穿非关联节点、边交叉和总路径长度。输出 SVG 中每条边具有 `data-edge`、`data-source`、`data-target`、`data-kind`，报告记录实际折线点。

若状态为 `fail`，按报告定位具体边和节点：调整同层顺序、增加画布间距/尺寸，或设置合法显式位置后重跑。不得忽略失败，也不得从规格中删掉引发失败的合法关系。自环与超出自动路由能力的复合图须明确降级为 `partial`。

### 3. 渲染实际 PNG

```bash
python3 "$SKILL_DIR/scripts/render_preview.py" \
  --svg /app/work/figure.svg --png /app/work/corrected.png \
  --report /app/work/render_report.json
```

后端按 CairoSVG、rsvg-convert、Inkscape、Quick Look 顺序探测；Quick Look 仅在 macOS 可用，并用等比嵌入与裁回避免竖图裁切。后端全部缺失时报告失败，不伪造 PNG；可保留 SVG 并将结果标为 `partial`。

### 4. 目检像素并修正规格

打开 `/app/work/corrected.png`，逐项完成 `references/acceptance.md`：节点文字逐字对照、沿每条线检查箭头头部、检查 T 形/双向/无向端、边标遮挡、字体缺字、边裁切、目标方向和尺寸。文字缺字或标签碰撞不能由几何报告发现，必须回到规格或字体环境修正后重新渲染。

### 5. 可选的图像模型风格迁移

仅当输入要求保留原图复杂配色或风格、且几何蓝图已通过检查时，调用平台图像编辑模型：原图作风格参考，`figure.svg` 的渲染图作几何参考，提示中逐条给出精确标签和边端点。模型候选仍需完整目检；任何拓扑、标签或集合闭合失败都回退到确定性 PNG。详细边界见 `references/acceptance.md`。工具不可用时直接使用确定性成品，不伪造模型调用。

### 6. 输出结果

将通过检查的 PNG 放到 `/app/output/corrected.png`，然后运行：

```bash
python3 "$SKILL_DIR/scripts/write_result.py" \
  --case /input/case.json --spec /app/work/layout_spec.json \
  --layout-report /app/work/layout_report.json \
  --render-report /app/work/render_report.json \
  --image /app/output/corrected.png --output-dir /app/output \
  --pixel-inspected
```

`--pixel-inspected` 只能在实际打开最终 PNG 并完成上一步后使用；缺少该确认时结果为 `partial`。额外契约字段的真实值可写入 `/app/work/contract_values.json` 并追加 `--values`。若有意交付不完整结果，追加 `--allow-partial`，同时在限制中点名缺失图片、几何失败、未目检或未提供字段。

## 资源与限制

- `scripts/route_layout.py`：纯标准库候选布局、正交路由、SVG 与几何报告。
- `scripts/render_preview.py`：多后端真实 PNG 渲染及文件头/尺寸检查。
- `scripts/write_result.py`：产物门禁、修改说明和动态结果字段。
- `references/layout-spec.md`：规格、关系端点和固定节点规则。
- `references/acceptance.md`：像素审计与图像模型使用边界。
- `examples/`：完整可运行的合成示例，不代表科学证据。

自动路由针对中小规模节点—边图；自环、大量平行边和高度复杂嵌套区室需要显式人工布局或诚实降级。预算接近上限时优先交付无拓扑错误的确定性图片，而不是未经审计的风格化候选。
