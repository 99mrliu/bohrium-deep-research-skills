---
name: asset-fidelity-ledger
description: 面向系列科研示意图、机制图和流程图的素材复用与保真风格统一。输入已有图稿、指定对象素材、参考样式及新增或替换要求时，用不可变素材登记和逐图保留清单指导生图模型编辑，核对对象数量、科学文字、连接关系与原始版式，并生成实际系列图、可复用映射和契约完整的 result.json。不用于从零创造论文结论、计算科学数据或只做通用数据图表美化。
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

### 1. 写两份不可替代的控制文件

在 `/app/work/asset_ledger.json` 按 `references/ledger_schema.md` 登记：

1. 每个素材的 `asset_id`、原始路径、角色和 SHA-256；哈希只在首尾核验，不改变素材身份。
2. 每张原图的对象总数、文字全集、连接／分组／方向、画布方向、需保持局部区域。
3. 每张输出必须使用哪些资产、各出现几次；新增对象只在任务明确许可时列入。
4. 案例未提供某个数字时标为待观察，不自行编造数量。

在 `/app/work/style_config.json` 冻结全局样式：参考图路径与哈希、色板 HEX、字体候选栈、字号层级、描边宽度、圆角、箭头端型、视图／投影、背景、禁止项。一个对象角色只能映射到一个规范画法；跨图不得改色表达同一对象，除非原科学编码要求如此。

把通用风格片段冻结到 `/app/work/style_prompt.txt`。之后所有生图提示词逐字复用此片段；不要每次临时发明“高级感”“顶刊风”等宽泛目标。

### 2. 选择参考图并实际调用生图模型

细节见 `references/generation_protocol.md`。使用当前宿主提供的 `generate_image` 工具，不能只写提示词或只输出配置。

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
| 跨图风格 | 同角色对象、图标配色、字体、描边、背景和光照 | 用已确认的代表图作风格参考，更新全系列而不是单图自成风格 |

将观察结果真实写回 ledger：`observed_asset_counts`、`node_count.observed`、`text_checks`、`layout_preserved`、`visual_inspection`。这些是**代理目检记录**，不是脚本的计算机视觉识别。PNG 不得只检查文件头就交付。

若案例要求可编辑 SVG：优先编辑输入已有 SVG 的样式层，或把确认后的版式重建为保留文本与对象分组的 SVG；位图包进 `<image>` 不算对象的矢量可编辑替代。无法真实交付时保留 PNG，并在结果限制中说明，不能伪造 `.svg` 后缀。

### 4. 机械审计与导出登记

```bash
python3 "$SKILL_DIR/scripts/series_guard.py" audit \
  --case /input/case.json \
  --ledger /app/work/asset_ledger.json \
  --input-root /input --output-dir /app/output \
  --report /app/output/verification_report.json
```

非零退出表示至少一项失败。打开报告逐项修复，不得把失败报告删除后重跑。脚本自动检查原图／素材／输出是否存在、素材哈希、PNG 解码方向、源图与输出方向、XML 可解析性，以及声明的数量和视觉检查；它不替代第 3 步目检。

把最终可复用配置保存为：

- `/app/output/asset_mapping.json`：素材 ID → 原始来源／哈希 → 各图节点及数量；同一 ID 的意义跨图固定。
- `/app/output/style_config.json`：冻结后的完整样式，附参考图、适用对象和禁止变化项。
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
- 最小可运行合成示例见 `examples/minimal_example.md`；示例资产与图稿不代表真实实验结果。
