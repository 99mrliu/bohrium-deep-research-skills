---
name: relation-graph-repair
description: 对已有科研流程图、机制图和框架图执行保留原图的箭头校正与横竖版重排。适用于输入同时提供原图、权威节点/关系/方向清单、目标版面和允许修改范围，并要求实际生成改后图片的场景；重点是局部图像编辑、原标签与风格锁定、逐边视觉对账、工具附加画布处理和可编辑交付。不适用于从文献推断新机制、仅凭文字新建统计图表，或允许删除科学内容来换取排版空间的情形。
---

# 原图保留式关系图修复

## 核心原则

输入的关系清单是唯一拓扑事实源，原图只提供视觉样式、节点外观和待修正状态。逐条执行权威清单，不根据旧图推测科学关系，也不增删节点、标签或关系。优先生成式局部编辑；目标版式无法通过局部修复实现时才整体重排，但仍须保留全部科学内容和可辨识的视觉语言。

最终交付包括实际生成并重新打开检查过的图片、逐边路径审计，以及由最终几何生成的可编辑 SVG/JSON。可编辑 SVG 重建节点、文字和连线，不宣称把原图全部装饰自动转成原生矢量。

## 固定运行契约

1. 读取 `/input/case.json`、`/input/task.md` 和实际图片文件；若存在 `environment/resources.yaml`，先确认图像编辑工具及渲染后端。不得只按文件名猜内容。
2. 中间文件放 `/app/work/`，最终文件放 `/app/output/`。Skill 安装目录为 `/skills/weekly-skill`，以下记作 `$SKILL_DIR`。
3. `/app/output/result.json` 必须原样包含输入的 `case_id`，并包含该案例 `output_contract` 声明的全部字段。用 `scripts/finalize_delivery.py` 动态收齐字段，不套用固定字段名。
4. 首个可用图片生成后尽快保存一版诚实 `partial` 结果。只有实际图片、全部节点/边路径、目标尺寸、工具水印检查、审计与最终图片字节的 SHA256 绑定以及可编辑源均通过时才写 `complete`；否则保留可用产物并逐项说明。
5. 调用平台实际提供的图像生成/编辑能力，将原图作为 reference image；不得假装调用。工具不可用时交付已有可验证部分并报告阻塞。

## 执行流程

### 0. 建目录并锁定契约

```bash
mkdir -p /app/work /app/output
```

记录：`case_id`、`output_contract` 全键、原图路径、目标方向、精确尺寸或宽高比、允许与禁止修改项。若同时给出精确宽高与比例，以精确宽高为准，并校验二者不矛盾。原图保持只读，所有候选图写入 `/app/work/`。

### 1. 建立权威修复计划

将输入清单逐字转写为 `/app/work/repair_plan.json`，格式见 `references/repair-plan.md`。节点 `label` 不得改写、翻译或缩写；每条边必须有稳定 `id`、明确的 `source`、`target`、`kind` 和适用时的边标签。支持 `activation`、`inhibition`、`binding`、`directed`、`undirected`、`bidirectional`，不可擅自改变关系语义。

目检原图，为节点补充归一化 `bbox`，为边记录 `observed_fault`：`reversed`、`wrong_source`、`wrong_target`、`missing`、`ambiguous` 或 `none`。原图故障不确定时写 `ambiguous`，目标端点仍严格取自权威清单。目标有精确像素要求时，在 `target` 同时填写 `width`、`height`，不要只写方向。

```bash
python3 "$SKILL_DIR/scripts/validate_repair_plan.py" \
  --plan /app/work/repair_plan.json --report /app/work/plan_report.json
```

### 2. 第一次图像编辑

按 `references/edit-and-audit.md` 的模板组织完整调用：给出全部精确节点文字、每条边的 `source → target` 和端标、目标尺寸、允许修改范围及锁定内容。要求科学主体直接位于目标画布内，四周留安全边距；如果工具会在目标画布外追加署名带，主体不得延伸到该附加区域。

优先只改错误连线和必要的节点位置。保存为 `/app/work/candidate_1.png` 或工具实际支持的格式，不要用提示词或未渲染草案代替图片。

### 3. 对实际候选图逐边路径审计

重新打开候选图，以足够分辨率检查并写 `/app/work/visual_audit.json`：

- 顶部 `image_size` 填实际像素 `[width, height]`。
- 每个节点记录最终 `bbox=[left,top,right,bottom]`，归一化到 0–1；精确标签、可见性、形状和颜色分别核对。
- 每条边记录完整 `points=[[x,y],...]`，首点必须在 source 边界，末点必须在 target 边界。沿整条路径检查第三节点遮挡、交叉误接和端标，不得只复制计划中的端点 ID。
- `marker` 使用 `arrow`、`T_bar`、`circle`、`none`、`double_arrow`，并与关系类型一致。
- `layout.tool_watermark_present` 按实际观察填写；附加水印、比例或尺寸不符时不得判 complete。
- 复审结束后用 `scripts/seal_visual_audit.py` 把审计绑定到当前图片的 SHA256；只凭相同尺寸不能继承另一张图片的审计。

格式和示例见 `references/repair-plan.md`。每个计划节点和计划边恰好有一条审计记录。

### 4. 只修失败项，再全量复审

将当前候选图作为编辑参考，同时保留原图作样式参考。只列失败边/标签的位置和目标关系，锁定已通过区域。每轮编辑都可能使其他元素漂移，因此每轮都重新生成覆盖全清单的路径审计，不能沿用上一轮 pass。最多三轮图像编辑。

### 5. 处理工具附加带与目标画布

若工具在科学主体下方额外追加水印带，先目测量其像素高度，确认该带不含科学内容，再运行：

```bash
python3 "$SKILL_DIR/scripts/finish_canvas.py" \
  --input /app/work/candidate_2.png --output /app/work/finished.png \
  --crop-bottom 62 --confirm-tool-watermark \
  --aspect 3:4 --audit-in /app/work/visual_audit.json \
  --audit-out /app/work/finished_audit.json --report /app/work/canvas_report.json
```

`62` 仅是合成示例实测值，正式案例必须换成当前图片的实际附加带高度。`--confirm-tool-watermark` 只能在亲眼确认后使用；水印与科学内容重叠或无法判断时不得裁切，应重新生成或诚实降级。精确尺寸用 `--width W --height H` 替代 `--aspect`。除确认的底部工具带外，脚本不裁内容，只等比缩放和补边，并同步变换节点框与边路径。

脚本会把 `canvas_reaudit_required` 设为 true，并写入新图片的 SHA256。**重新打开 finished.png，全量复审后才可改为 false**；同时确认 `tool_watermark_present=false`、实际 `image_size`、比例和尺寸。不得直接沿用变换前审计结论。复审完成后运行：

```bash
python3 "$SKILL_DIR/scripts/seal_visual_audit.py" \
  --audit /app/work/finished_audit.json --image /app/work/finished.png \
  --confirm-visual-reaudit --report /app/work/seal_report.json
```

该命令只在布局状态、水印和问题清单均已如实通过时解除待复审标记。

### 6. 定稿与可编辑交付

将通过复审的图片复制为 `/app/output/corrected.png`，然后运行：

```bash
python3 "$SKILL_DIR/scripts/finalize_delivery.py" \
  --case /input/case.json --plan /app/work/repair_plan.json \
  --audit /app/work/finished_audit.json --image /app/output/corrected.png \
  --output-dir /app/output --require-complete
```

定稿器独立核验实际尺寸/方向/宽高比、审计集合、审计 SHA256 与图片字节、端标、首末点所在节点边界、节点重叠、边穿过无关节点和水印状态，生成：

- `editable_layout.svg`：节点、活文本和边路径分层，带稳定 ID 与 `data-source`/`data-target`；
- `edit_manifest.json`：最终画布、节点框、边路径和原始标签；
- `visual_audit.json`、`modification_notes.md`、`result.json`。

额外契约字段的真实值可放 `/app/work/contract_values.json` 并追加 `--values`。`case_id` 与真实 `status` 不允许被 `--values` 覆盖，其他字段会检查类型。无法确认的字段保留 `null` 并触发 `partial`，不得编造。`--require-complete` 在失败时返回非零，但结果文件仍保留；失败重跑会先删除旧的可编辑文件，避免误用过期产物。

## 失败与降级

| 情况 | 处置 |
|---|---|
| 权威清单冲突或节点缺失 | 不猜测；计划校验失败并说明冲突 |
| 图像工具缺失或失败 | 保留已有产物，`partial`，写明未实际生图 |
| 工具带与科学内容重叠 | 不裁切；重新生成或保留并披露 |
| Pillow 不可用 | 画布脚本返回非零；保留实际候选并说明未完成处理 |
| 端点/路径审计不完整 | 不生成 complete；补齐最终几何后再交付 |
| 版式与内容冲突 | 扩大画布或增加间距；不得删内容或缩成不可读文字 |
| 可编辑重建无法覆盖复杂装饰 | 保留节点/边 SVG 与原始图片，说明装饰重建限制 |

## 资源

- `scripts/validate_repair_plan.py`：计划结构、端点、坐标和重复项校验，纯标准库。
- `scripts/finish_canvas.py`：确认后的工具带裁除、无裁切尺寸适配和审计坐标变换，依赖 Pillow。
- `scripts/seal_visual_audit.py`：复审后绑定最终图片 SHA256，并检查解除待复审标记的条件。
- `scripts/finalize_delivery.py`：实际尺寸、全路径和端标门禁，生成可编辑 SVG/JSON 与动态结果契约。
- `scripts/regression_test.py`：纯合成端到端回归，覆盖裁带、精确尺寸、过期审计、第三节点穿线、契约类型和确定性；运行 `python3 "$SKILL_DIR/scripts/regression_test.py"`。
- `references/repair-plan.md`：计划、最终几何审计和水印字段。
- `references/edit-and-audit.md`：图像编辑提示与逐边复审清单。
- `examples/`：明确标注的合成案例，不含真实科学结论。
