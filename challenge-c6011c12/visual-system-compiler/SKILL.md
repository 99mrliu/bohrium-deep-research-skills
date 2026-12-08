---
name: visual-system-compiler
description: 系列科研图的共享组件、样式令牌与确定性 SVG 渲染。面对已有多图、指定素材和风格参考，要求新增或替换图仍严格复用对象画法、图标、配色和字体时使用；将视觉规范冻结为 token 和组件库，用同一 symbol 跨图渲染、生成真实 SVG/PNG 并回归检查。适用于版式与科学内容已给定、重点解决跨图渲染一致性的场景。不用于推测论文结论、从数值表选择统计图或仅凭风格提示词重新发明整套图。
---

# 共享视觉系统：同一组件跨图使用同一份定义

## 核心方法

把“这套图以后还能不能画得像”转化为可执行资源，而不是聊天记录里的审美描述。本 Skill 的重心是**下游渲染工程**：一套冻结 token、一个组件库、逐图固定几何、统一导出与回归核验。科学内容只来自案例，渲染器不推断对象关系、不改变边方向、不自动重排节点。

与生图模型的分工：模型按冻结风格制作案例明确需要但缺少的对象资产；编译器把每个资产以内嵌图像或矢量 symbol 固定下来。跨图节点只引用同一 `component_id`，因此新增图不会无意获得另一套配色、透视或图标。

## 固定运行契约

- 阅读 `/input/case.json`、`/input/task.md` 和全部图稿／素材。资源与工具以 `environment/resources.yaml` 为准。
- Skill 根目录 `/skills/weekly-skill`，记为 `SKILL_DIR`；中间场景、模型资产与日志放 `/app/work`，交付放 `/app/output`。
- `/app/output/result.json` 必须含逐字复制的 `case_id` 和 `output_contract` 的所有字段；脚本接受直接映射、`properties` 和 `fields` 三种常见契约表达。
- 每个案例要求交付真实系列图：可编辑 SVG 和案例所需 PNG 预览；还必须交付 `style_tokens.json`、`component_library.svg`、`asset_stage_map.json`、`visual_system.resolved.json`。
- `complete` 只用于编译、结构验证、PNG 导出及最终目检全部通过的实际结果。任何必需资产、格式或核验缺失均写 `partial` 及原因。
- 参考预算为 64 次模型请求、900 秒。模型资产一旦确认就复用，不为同一对象反复生成备选图。

## 执行序列

### 0. 建立部分结果并读取源图

```bash
python3 "$SKILL_DIR/scripts/result_contract.py" \
  --case /input/case.json --output-dir /app/output \
  --status partial --note "intake complete; compilation pending"
```

打开每张原图和资产，记录各图原始方向、画布尺寸、节点数、边数、对象角色、全部可见文字和不可变区域。不要根据标题猜测。科学内容存疑时停止自动转写并标 `partial`，不能用新图像元素替代不清楚的对象。

### 1. 冻结视觉 token 与组件映射

按 `references/style_schema.md` 在 `/app/work/visual_system.json` 写唯一规范：

- `tokens.colors` 全部使用 HEX，固定语义色和背景色；科学编码色不能为了美观另换。
- `tokens.font_family`、三级字号、描边、圆角作为所有图的唯一样式来源。参考图只提供样式证据，不提供可增删的科学对象。
- `components` 登记规范对象画法。内置矢量类型 `reactor`、`sensor`、`cell`、`molecule` 只有在确实匹配案例对象时才使用；其他对象不能套用近似图标。
- 模型生成或案例提供的位图对象用 `kind:"image"` 和 `href` 登记；同角色只设一个 ID，禁止 `cell-new`、`cell-final2` 等漂移副本。
- `figures` 逐图转写原节点坐标、连接和文字。脚本不自动布局：这是保留版式的约束，不是缺陷。

### 2. 先生成风格板，再调用生图模型补资产

先编译矢量规范，得到真实 `style_board.svg`，再导出 PNG：

```bash
python3 "$SKILL_DIR/scripts/visual_system.py" board \
  --spec /app/work/visual_system.json --asset-root /app/work \
  --output-dir /app/output
python3 "$SKILL_DIR/scripts/export_png.py" \
  --input-dir /app/output --report /app/work/initial_export_report.json
```

对缺少且任务要求制作的对象资产，实际调用宿主 `generate_image`，不要只写提示词。请求保存到 `/app/work/assets/<component_id>.png`：

1. `reference_images` 始终含刚生成的 `style_board.png`。
2. 新增同角色资产时，同时引用此前已确认的规范资产；保持画幅、轮廓线、视角、色板与字体一致。
3. 白色／指定纯背景上的单个对象，无编号、无装饰文字、无投影遮挡、无额外对象。透明背景若工具不支持则不谎称支持。
4. 中文、微小科学标记或密集纹理使用 `detail=fine`。一个请求只画一种规范资产，便于跨图复用。
5. 立即打开返回图片目检；确认后在 spec 中登记并重新编译。同一策略失败两次，改用案例原资产或矢量组件，不反复抽卡。

具体提示和边界见 `references/generation_and_reuse.md`。若输入图本身已是适合的矢量资产，直接登记其稳定组件，不为“调用模型”而无意义地重画科学内容。

### 3. 编译系列图与可复用配置

资产更新后再次运行 `compile`。编译器将为每图生成 `/app/output/figures/<figure_id>.svg`，并生成：

- `component_library.svg`：所有图共用的 symbol 定义；位图资产以 data URI 固定，SHA-256 写入解析清单。
- `style_tokens.json`：唯一有效样式配置。
- `asset_stage_map.json`：`figure_id + stage_node_id → component_id + content hash`，新增图继续复用。
- `style_board.svg/png`：视觉规则的直接预览，可用于后续生图参考。
- `visual_system.resolved.json`：规范快照和图稿路径。

不要手改输出 SVG 来修图。对象、文字或版式错误改 `visual_system.json` 后整套重编译，避免图面与配置漂移。每图宽高可不同，但必须分别与源图方向一致；统一风格不等于强行统一长宽比。

### 4. 自动回归与真实 PNG 导出

```bash
python3 "$SKILL_DIR/scripts/visual_system.py" verify \
  --spec /app/work/visual_system.json --case /input/case.json --output-dir /app/output \
  --report /app/output/style_verification.json
python3 "$SKILL_DIR/scripts/export_png.py" \
  --input-dir /app/output --width 1600 \
  --report /app/output/export_report.json
```

`verify` 检查所有图的 defs 是否逐字同源、节点是否通过 `<use>` 引用规范组件、组件映射、字体 token、色板越界、声明文字、节点／边数量和画布。`export_png.py` 记录真实后端与 PNG 尺寸，失败返回非零；不得将另一图片改名冒充导出。

打开每张 PNG 并并排比较：文字裁切、对象重叠、边端点、空图、字体替换、素材比例失真均须修正。自动 XML 检查不能看见栅格化后的橡皮字、遮挡或错误字形。若源图对比属于本案例验收内容，额外检查节点数、阅读顺序和保留区域；不要为了通过 token 检查而删掉科学内容。

### 5. 契约收束

把 `/app/work/result_values.json` 按案例 `output_contract` 填写真实路径、映射和样式配置引用。至少同时传入结构和导出两份通过报告：

```bash
python3 "$SKILL_DIR/scripts/result_contract.py" \
  --case /input/case.json --output-dir /app/output \
  --values /app/work/result_values.json \
  --verification /app/output/style_verification.json \
  --verification /app/output/export_report.json \
  --status complete --note "compiled, exported and visually inspected"
```

必需字段为空或报告未通过时自动降为 `partial`。仍有目检问题时主动使用 `--status partial --note "具体图像问题"`。最终 `artifacts` 由脚本枚举真实文件及 SHA-256，不手写不存在的导出件。

## 新增与替换案例

- **新增图**：复制既有 token 和组件引用，仅新增任务指定节点和边；编译后比较新增与既有图的 symbol 哈希。
- **替换图**：保留未授权改变的节点 ID、文本、坐标与边；只替换指定组件或节点，再通过同一回归检查。
- **全局换样式**：修改 token 后整套重编译；禁止在单张 SVG 中添加局部色值补丁。
- **缺少源图布局**：不要从参考风格图推断拓扑。若任务仅提供文字明确拓扑，可按其固定坐标转写，并在结果注明来源；否则部分交付资产库。

最小可运行合成示例见 `examples/minimal_example.md`。脚本内的演示标签均为合成内容，不代表实验结果。
