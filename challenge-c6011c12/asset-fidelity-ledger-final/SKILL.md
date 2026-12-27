---
name: asset-fidelity-ledger
description: 面向系列科研示意图、机制图和流程图的素材复用与保真风格统一。输入已有图稿、指定对象素材、参考样式及新增或替换要求时，用不可变素材登记、全局样式 profile、符号化 SVG 渲染和跨图机械审计指导生图或确定性重绘，核对对象数量、科学文字、连接关系、字体、配色、图例与原始版式，并生成实际系列图、可复用映射和契约完整的 result.json。不用于从零创造论文结论、计算科学数据或只做通用数据图表美化。
---

# 素材保真清单：先冻结科学内容，再统一视觉

## 责任与边界

本 Skill 的主线是**素材身份和科学内容不因风格迁移而漂移**。风格参考只能约束颜色、字体、线条、光照和图标画法；不得改变任务冻结的对象、文字、数量、方向、连接和布局。模型是图像编辑执行器，不是科学内容补充器。

不处理：缺少对象含义时的自主补全、需要重新推导科研结论、纯数值绘图任务的坐标轴重算。材料本身互相矛盾或输出要求无法满足时，交付可用的真实产物并明确 `partial`。

## 固定运行契约

- 输入：`/input/case.json`、`/input/task.md` 及它们引用的原图、素材、参考图。运行时资源以 `environment/resources.yaml` 为准。
- 本 Skill 位于 `/skills/weekly-skill`；`SKILL_DIR=/skills/weekly-skill`。
- 中间审计、提示词和版本放 `/app/work`，最终图稿和配置放 `/app/output`。
- `/app/output/result.json` 必须逐字保留输入 `case_id`，并包含 `output_contract` 的**全部字段**。辅助脚本兼容直接字段映射、JSON Schema `properties` 和 `fields` 列表／映射。
- 状态只能是实际达到的 `complete`、`partial` 或 `failed`。缺图、未目检、SVG 缺失但案例必需、任一保留项不确定，都不能声明 `complete`。
- 资源预算约 64 次模型请求、900 秒。先落盘可用版本，再针对失败项修订；同一提示策略连续失败两次后停止重复，改用更直接的参考编辑或诚实降级。

## 执行序列

### 0. 建立安全落盘点

阅读真实 `case.json`、`task.md` 和材料，不凭文件名推断内容。先创建所有契约字段的部分结果：

```bash
python3 "$SKILL_DIR/scripts/series_guard.py" init \
  --case /input/case.json --output-dir /app/output
```

逐张打开原图和素材；若工具支持图片输入，直接读原图，不只读 OCR 文本。记录做不到的导出格式，不将待办写成已完成。

### 1. 写三份不可替代的控制文件

在 `/app/work/asset_ledger.json` 按 `references/ledger_schema.md` 登记：

1. 每个素材的 `asset_id`、原始路径、角色和 SHA-256；哈希只在首尾核验，不改变素材身份。
2. 每张原图的对象总数、文字全集、连接／分组／方向、画布方向、需保持局部区域。
3. 每张输出必须使用哪些资产、各出现几次；新增对象只在任务明确许可时列入。
4. 案例未提供某个数字时标为待观察，不自行编造数量。

在 `/app/work/style_config.json` 冻结全局样式 profile（推荐 `series-style-config/v2`）：参考图路径与哈希、画布、色板 HEX、字体字族、标题／副标题／标签／图例／注记字号与字重、描边宽度、圆角、箭头端型、节点网格、图例顺序、背景和禁止项。一个对象角色只能映射到一个规范画法；跨图不得改色表达同一对象，除非原科学编码要求如此。字段契约见 `references/style-system.md`。同时冻结 `typography_roles` 与规范 symbol 几何哈希到 ledger 的 `style_contract`：仅“字号都在允许集合里”不够，标题换成标签字号仍是风格漂移；仅“都引用同一 ID”也不够，symbol 内部几何必须相同。

把通用风格片段冻结到 `/app/work/style_prompt.txt`，内容由同一 profile 逐字展开。之后所有生图提示词逐字复用此片段；不要每次临时发明“高级感”“顶刊风”等宽泛目标。字体必须写死为同一主字族和回退栈，字号使用同一比例层级；图例顺序写入 profile，不随面板临时排序。

同时生成 `/app/work/component_library.svg`：每个 `asset_id` 一个 `<symbol>`，旁边标出角色、源文件 SHA-256 和规范色。后续面板只能引用这些 symbol ID，不得为同一角色再生成 `reactor-v2` 之类近似资产。

### 2. 选择参考图并实际调用生图模型

细节见 `references/generation_protocol.md`。根据输入选择两条真实执行路径，不能只写提示词或只输出配置：

**A. 结构化可编辑路径（优先）**：若输入包含可解析 SVG、明确节点／连接／素材映射，先把科学内容整理为 `series_spec.json`，再用同一 profile 和资产目录确定性生成整套 SVG：

```bash
python3 "$SKILL_DIR/scripts/series_renderer.py" render \
  --style /app/work/style_config.json --spec /app/work/series_spec.json \
  --assets /input/assets --output-dir /app/output
python3 "$SKILL_DIR/scripts/render_png.py" /app/output/figures/*.svg \
  --output-dir /app/output/figures --backend auto --style /app/work/style_config.json \
  --require-font-match --report /app/output/render_report.json
```

渲染器把同一资产嵌入每张图的 `<defs><symbol>`，用 `<use data-asset>` 复用，文字保持 `<text>`，连接线共享 marker，图例由统一顺序生成。写图前先运行版式预检：节点越界／相撞、相邻节点标签相撞、标题或注记裁切、图例标签溢出、图例压住节点、图例超出画布、资产 ID 归一化冲突都会直接失败，并输出 `layout_preflight.json`；不要用生图请求去掩盖本可机械发现的版式错误。Pillow 与 fontconfig 可用时按实际解析字体的 TrueType advance 测量并记录字体文件 SHA-256；否则使用保守字形包络，仍不能替代真实字体排版目检。

CairoSVG 不可用时，内置预览渲染器支持本渲染器产生的 SVG 子集，以及常见 M/L/H/V/C/S/Q/T/Z 路径、圆角矩形、椭圆、多边形、简单类样式和命名色；Pillow 与宿主 TrueType 字体可用时用它排版，否则明确记录 `bitmap-preview`。遇到 SVG 弧线、transform、渐变、滤镜、裁剪等未实现特性会明确报错，绝不静默丢图后报告成功。复杂任意 SVG 应安装 CairoSVG 或使用宿主渲染器。`--require-font-match` 通过 fontconfig 核对声明字族、实际解析字族、字体文件 SHA-256 以及每个文本角色的完整字形覆盖；缺字会在写 PNG 前失败，避免静默 tofu。ledger 的 `style_contract.require_font_match=true` 时，审计会拒绝缺失或不匹配的字体证据。通用别名字族（如 `sans-serif`）记为别名匹配，具体字族不允许悄悄回退。无论后端如何，都要检查 `render_report.json` 的实际 backend、字体解析与文字渲染器，并打开 PNG 核对小元素是否清晰。

**B. 生图模型路径**：输入只有栅格图、参考图或自由版式时，使用当前宿主提供的 `generate_image` 工具。先生成一套中的代表图，确认后把它作为后续所有图的风格参考；对象资产继续使用原文件或规范联系表，不得用文字描述替代指定素材。

- **已有图风格统一**：采用编辑模式，`reference_images` 第一项是待编辑原图，第二项是冻结风格参考，其后仅放该图要求使用的对象资产。
- **新增图**：若案例给出布局草图，将其作为第一项参考；同时沿用同一风格参考和同一对象资产。没有草图时以任务给定拓扑写明确布局，仍不得增加对象。
- **替换图**：同时参考被替换原图和替换内容说明，逐项保留无须改变的对象与区域。
- 最多五张参考图是工具限制，不是可省略素材的理由。超过三张对象资产时，优先使用案例提供的素材合集；否则制作清晰标号的资产联系表作一个参考项，并在映射中保留每格来源。不得为了减少参考项而改画对象。

输出必须为真实 `/app/output/<figure_id>.png`。选择 `.png` 路径；请求横向、纵向或方形均沿原图，不在提示词中重新指定相反方向。中文、密集文字或精确小元素使用 `detail=fine`；草稿才用 `standard`。文字在提示词中用精确引号列出。

### 3. 逐图比较，不靠感觉判定

每张图生成后立即打开输出，与同一张原图逐项比较：

| 检查顺序 | 必查内容 | 失败时的处理 |
|---|---|---|
| 素材 | `asset_id`、画法、数量和对象角色 | 用该原图与正确资产再次编辑；不得改登记来迁就错图 |
| 科学内容 | 文字逐字、连接方向、抑制／激活端型、分组、局部保留区 | 精确点名错误区域和原文重试；两次仍错则保留可用原图或矢量修复，标 `partial` |
| 布局 | 原图方向、节点数、相对位置、阅读顺序 | 加强坐标／方位约束；不得擅自横竖转换、删减“重复”节点 |
| 跨图风格 | 同角色对象、图标配色、字体字族／字号／字重、描边、背景、光照和图例顺序 | 用已确认的代表图作风格参考，更新全系列而不是单图自成风格 |

将观察结果真实写回 ledger：`observed_asset_counts`、`node_count.observed`、`text_checks`、`layout_preserved`、`visual_inspection`。这些是**代理目检记录**，不是脚本的计算机视觉识别。PNG 不得只检查文件头就交付。

若案例要求可编辑 SVG：优先编辑输入已有 SVG 的样式层，或把确认后的版式重建为保留文本与对象分组的 SVG；位图包进 `<image>` 不算对象的矢量可编辑替代。无法真实交付时保留 PNG，并在结果限制中说明，不能伪造 `.svg` 后缀。

对 SVG 运行 `style_engine.py analyze` 查看计算样式签名；任一图出现独立字体、额外色值、不同描边阶梯、同一文字角色的字号／字重漂移、symbol 几何哈希变化、图例换序、外部／悬空 `<use>` 或 `<image>` 冒充对象可编辑，都必须修复或降级 `partial`。

### 4. 机械审计与导出登记

```bash
python3 "$SKILL_DIR/scripts/series_guard.py" audit \
  --case /input/case.json \
  --ledger /app/work/asset_ledger.json \
  --input-root /input --output-dir /app/output \
  --report /app/output/verification_report.json
```

非零退出表示至少一项失败。打开报告逐项修复，不得把失败报告删除后重跑。脚本自动检查原图／素材／输出是否存在、素材哈希、PNG 解码方向、源图与输出方向、XML 可解析性、计算字体、字号／字重阶梯、色板、描边、画布、图例顺序、符号引用、重复 ID，以及是否用栅格冒充对象可编辑 SVG；它仍不替代第 3 步科学内容目检。

把最终可复用配置保存为：

- `/app/output/asset_mapping.json`：素材 ID → 原始来源／哈希 → 各图节点及数量；同一 ID 的意义跨图固定。
- `/app/output/style_config.json`：冻结后的完整样式，附参考图、适用对象和禁止变化项。
- `/app/output/layout_preflight.json`：写图前的画布裁切、节点碰撞、图例边界与文字宽度检查证据。
- `/app/work/generation_log.jsonl`：每次调用的模式、完整提示词、参考图序列、输出路径、接受／拒绝及原因。
- 案例要求的其他图稿格式。只列实际生成文件。

### 5. 按原输出契约收束

把真实交付值写入 `/app/work/result_fields.json`，键名严格对应 `output_contract`，不要用自定义摘要替代必需字段。然后运行：

```bash
python3 "$SKILL_DIR/scripts/series_guard.py" finalize \
  --case /input/case.json --output-dir /app/output \
  --fields /app/work/result_fields.json \
  --report /app/output/verification_report.json \
  --status complete --source "/input/task.md"
```

只要仍有空字段、失败检查或未解决的必需产物，脚本会降为 `partial`。也可以主动用 `--status partial --limitation "具体缺失或限制"`。最后核对 `case_id` 与文件相对路径，重新打开全套图片，检查输出目录没有混入失败版本。

## 新增、替换与复用规则

- 新增图沿用现有 `asset_id` 和 `style_config`，禁止重新为同角色生成一套“相似”图标。
- 替换只修改明确授权的目标；其余对象的哈希、位置和文字进入不可变清单。
- 修改样式时修改一个全局 token 并重生整套，不逐图补丁式换色。
- 旧图新图并列目检至少一次；不能仅因是同一生成会话而假设风格一致。
- 新增面板时把旧输出目录作为只读 `--approved-dir`。渲染器按“面板规格 + 样式哈希 + 资产注册表哈希”复用未变面板，并验证其 SHA-256、series ID、symbol 几何与节点顺序；样式、资产或面板规格变化时才重编译。批准目录与输出目录不得相互包含，绝不覆盖旧批准目录。
- 替换面板只改授权节点；未变节点、文字、连接和区域继续引用原 symbol／几何。若无法保证，保留旧图并标 `partial`。
- 最小可运行合成示例见 `examples/minimal_example.md`；示例资产与图稿不代表真实实验结果。
