---
name: relation-graph-repair
description: 对已有科研流程图、机制图和框架图执行保留原图的箭头校正与横竖版重排。适用于输入同时提供原图、权威节点/关系/方向清单、目标版面和允许修改范围，并要求实际生成改后图片的场景；重点是局部图像编辑、原标签与风格锁定、逐边视觉对账。不适用于从文献推断新机制、仅凭文字新建统计图表，或允许删除科学内容来换取排版空间的情形。
---

# 原图保留式关系图修复

## 核心原则

输入的关系清单是唯一拓扑事实源，原图只提供视觉样式、节点外观和待修正状态。逐条执行权威清单，不根据箭头在旧图中的位置推测科学关系，也不增删节点、标签或关系。优先生成式局部编辑；目标版式无法通过局部修复实现时才整体重排，但仍须保留全部科学内容和可辨识的视觉语言。

最终交付是实际生成并重新打开检查过的图片，不是提示词、修改建议或未渲染的草案。

## 固定运行契约

1. 读取 `/input/case.json`、`/input/task.md` 和实际图片文件；若存在 `environment/resources.yaml`，先确认图像编辑工具及渲染后端。不得只按文件名猜内容。
2. 中间文件放 `/app/work/`，最终文件放 `/app/output/`。Skill 安装目录为 `/skills/weekly-skill`，以下记作 `$SKILL_DIR`。
3. `/app/output/result.json` 必须原样包含输入的 `case_id`，并包含该案例 `output_contract` 声明的全部字段。用 `scripts/finalize_delivery.py` 动态收齐字段，不要套用固定字段名。
4. 首个可用图片生成后立即写一版诚实 `partial` 结果，再继续修复。只有实际图片存在、节点和边审计全部通过、版式检查通过时才写 `complete`；否则保留可用图片并逐项写明 `partial` 原因。
5. 图像工具名称因运行环境而异。调用平台提供的图像生成/编辑能力，将原图作为 reference image；不得假装已经调用。若工具不可用，交付已有可验证部分并报告阻塞。

## 执行流程

### 0. 建目录并锁定契约

```bash
mkdir -p /app/work /app/output
```

记录：`case_id`、`output_contract` 的逐键清单、原图路径、目标方向/尺寸/宽高比、允许与禁止修改项。原图保持只读，所有候选图写入 `/app/work/`。

### 1. 建立权威修复计划

将输入清单逐字转写为 `/app/work/repair_plan.json`，格式见 `references/repair-plan.md`。节点 `label` 不得改写、翻译或缩写；每条边必须有稳定 `id`、明确的 `source`、`target`、`kind`，以及适用时的原始边标签。`kind` 只表达输入给定语义，例如 `activation`、`inhibition`、`binding`、`directed`、`undirected`、`bidirectional`，不可擅自把双向改成两个单向关系。

随后目检原图，为节点补充归一化 `bbox`，为边记录 `observed_fault`：`reversed`、`wrong_source`、`wrong_target`、`missing`、`ambiguous` 或 `none`。无法从原图判定故障时写 `ambiguous`，但目标关系仍严格取自权威清单。

```bash
python3 "$SKILL_DIR/scripts/validate_repair_plan.py" \
  --plan /app/work/repair_plan.json \
  --report /app/work/plan_report.json
```

校验失败必须先修计划，不得带错误端点进入生图。随后机械编译完整提示，避免转述时漏掉某条边：

```bash
python3 "$SKILL_DIR/scripts/compile_edit_prompt.py" \
  --plan /app/work/repair_plan.json --out /app/work/edit_prompt.txt
```

### 2. 第一次图像编辑

将 `/app/work/edit_prompt.txt` 的完整内容用于一次图像编辑调用；`references/edit-and-audit.md` 说明其组织原则。提示中同时给出：

- 原图是必须保留的视觉参考，而非关系正确性的来源；
- 全部节点的精确文字及禁止新增文字要求；
- 每条边的 `source → target`、端点语义和线型；
- 目标版面、画布方向、留白与允许修改范围；
- 需要锁定的节点外观、颜色、图例、标题和非目标区域。

优先只改错误连线和必要的节点位置。局部编辑时，明确禁止重画未锁定区域；整体横竖转换时，明确禁止丢项和缩字到不可读。保存为 `/app/work/candidate_1.png`（或工具实际支持的图片格式），不要用候选 SVG 代替已生成图片。

### 3. 对实际候选图逐边审计

重新打开候选图，以足够分辨率检查。每条有向边必须从尾端追踪到头部：

- 尾端接触权威 `source` 的边界，箭头头部接触权威 `target` 的边界；不能仅凭附近节点判断。
- 抑制端、双向端、无向端与输入语义一致；边标签逐字保留。
- 连线不得穿过第三节点、被标签遮断，或在交叉处形成虚假的连接/箭头。
- 所有节点标签完整、无乱码、无遮挡；不得新增输入中不存在的科学名词。
- 整体方向、宽高比和指定尺寸符合目标；边与节点不重叠，交叉和视觉拥挤已处理。

把结果写为 `/app/work/visual_audit.json`，格式见参考文档。每个计划节点和计划边恰好有一条审计记录，坐标或可见特征作为 `evidence`，不能整批写一个“通过”。

### 4. 只修失败项，再全量复审

将**当前候选图**作为编辑参考，同时保留原图作样式参考。只列失败边/标签的坐标与目标关系，锁定已通过区域，生成 `candidate_2.png`。每次编辑都可能使其他文字或箭头漂移，因此每轮都要重新生成覆盖全清单的审计，不能沿用上一轮 pass。

最多三轮图像编辑。若仍有失败，选择通过项最多的真实候选，标为 `partial` 并列出具体失败；不得把未通过的审计改成通过，也不得无休止消耗预算。

### 5. 无裁切适配目标画布

若科学内容和排版已通过、仅画布宽高比或尺寸不符，使用 `scripts/fit_canvas.py` 加边适配；它只缩放等比内容并居中补边，绝不裁切或拉伸节点。优先使用输入明确给出的精确宽高：

```bash
python3 "$SKILL_DIR/scripts/fit_canvas.py" \
  --input /app/work/candidate_2.png --output /app/output/corrected.png \
  --width 1200 --height 1600 --report /app/work/canvas_report.json
```

仅有宽高比时改用 `--aspect 3:4`。适配后重新打开实际 PNG 检查并更新审计；背景补边不能遮盖内容，工具强制水印等剩余偏差仍须披露。Pillow 不可用时脚本返回非零，不得声称已完成适配。

### 6. 定稿与结果文件

将选定的实际图片复制为 `/app/output/corrected.png`（保持真实格式，必要时用实际后端转换）。把最终图片路径、最终全量审计、计划和案例交给结果生成器：

```bash
python3 "$SKILL_DIR/scripts/finalize_delivery.py" \
  --case /input/case.json \
  --plan /app/work/repair_plan.json \
  --audit /app/work/visual_audit.json \
  --image /app/output/corrected.png \
  --output-dir /app/output \
  --require-complete
```

生成器会验证图片文件头、审计覆盖率、端点回写值和版式断言，写 `modification_notes.md` 与 `result.json`。若案例需要额外字段，在 `/app/work/contract_values.json` 中给出真实值并追加 `--values /app/work/contract_values.json`；未识别的字段会保留为 `null` 并触发 `partial`，绝不编造内容。`--require-complete` 在不完整时返回非零，但结果文件仍保留。

## 失败与降级

| 情况 | 处理 |
|---|---|
| 权威清单内部冲突或节点缺失 | 不猜测；计划校验失败，结果说明冲突 |
| 图像编辑工具缺失或调用失败 | 保留计划与已有产物，`partial`，写明未完成实际生图 |
| 文字反复被改坏 | 回退到文字最完整的候选，针对单标签局部修复；仍失败则逐项披露 |
| 某条边交叉或端点含混 | 调整路由/端口，而不是删除关系或把箭头移到空白处 |
| 版式与内容冲突 | 扩大画布或增加间距；不得删节点、缩成不可读文字 |
| 审计不覆盖全部清单 | 结果生成器判不完整，补审后再交付 |

## 资源

- `scripts/validate_repair_plan.py`：计划结构、端点、坐标和重复项校验，纯标准库。
- `scripts/compile_edit_prompt.py`：将全部节点、边、端标、锁定项机械编译进每次编辑提示。
- `scripts/fit_canvas.py`：Pillow 等比缩放与补边，处理精确尺寸/宽高比而不裁切内容。
- `scripts/finalize_delivery.py`：真实图片检查、全量审计门禁、修改说明和动态结果契约。
- `references/repair-plan.md`：计划字段与视觉审计格式。
- `references/edit-and-audit.md`：图像编辑提示模板、复审清单和预算分配。
- `examples/`：明确标注的合成案例；输入原图自带故意反转的箭头，不含真实科学结论。
