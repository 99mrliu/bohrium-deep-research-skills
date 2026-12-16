---
name: trend-atlas-renderer
description: 用于研究前沿与趋势分析任务及其证据联动报告交付：Agent 先按题意完成文献事实核验、年度统计、阶段划分、代表作与研究空白判断，再用本技能生成 HTML/SVG/CSV 图谱并核对图数一致性；适用于时间趋势精确数表、阶段—主题有向演化、分阶段证据卡片、有界空白、证据锚点、不确定性和 output_contract 动态交付。不用于替代文献事实抽取、DOI/文献去重、日期版本归一、统计趋势推断或研究空白裁决。
---

# Trend Atlas Renderer

把**已经核验的事实与已经完成的统计**渲染成可复核的研究趋势图谱。本 Skill 的重心是下游证据联动、可访问呈现、引用完整性和图数一致性，不是上游研究判断。

## 边界

- 输入事实：`/input/case.json`、`/input/task.md`，以及 Agent 在 `/app/work/atlas.json` 整理的已核验材料。
- 渲染器只原值绘制 `annual_stats`，只原样连接 `transitions`，只展示上游给定的代表作和空白。
- 不做文献检索或事实抽取，不做 DOI/文献去重，不修正或归一年份，不计算增长率、显著性、预测或主题热度，不合并阶段，不生成语义连接，不做排除证据法庭、冲突配对或 gap 再裁决。
- 不凭空补 0、补引用或补 `output_contract` 内容。发现这些问题时修复上游 atlas，而不是让渲染器猜测。

## 正式运行流程

1. 阅读 `/input/task.md` 与 `/input/case.json`，记录 `case_id` 和 `output_contract` 的**全部原始字段**。枚举并阅读实际材料；PDF 使用平台文本、页面渲染与 OCR 工具，不能从文件名或领域标签猜内容。
2. 在事实核验和统计均完成后，按 [references/atlas_schema.md](references/atlas_schema.md) 写 `/app/work/atlas.json`。`research_context` 必须记录研究问题、材料范围、年份口径、实际来源/查询与纳排规则；未执行外部检索就明确写全量读取所给语料，不把计划写成已执行。每条结论、transition、代表作和空白都须有可解析的 `record_ids`、属性标识和不确定性；空白还须写 `boundary`。
3. 为 `case.json` 的每个合同键在 `atlas.result_fields` 提供同名的 JSON 值。`case_id` 和 `status` 由渲染器强制写入真实值。缺键不会被偷偷省略：结果会标为 `partial` 并保留原字段。
4. 从任意 cwd 运行：

   ```bash
   python3 /skills/weekly-skill/scripts/render_atlas.py \
     --case /input/case.json \
     --atlas /app/work/atlas.json \
     --output /app/output
   ```

   仅使用 Python 3 标准库。校验或渲染失败返回非零；先读 stderr 和 `/app/output/render_errors.json`（结构校验失败时），修复输入后重跑。`ok` 与带警告的 `partial` 返回 0，`blocked` 返回 2，未预期渲染错误返回 3。
5. 检查 `/app/output` 的七个正式文本产物：
   - `atlas.html`：自包含中文报告，内联 CSS/SVG，无外部 JS/CSS/字体；
   - `trend.svg`、`evolution.svg`：稳定 viewBox、可访问 title/desc；
   - `evidence_matrix.csv`：每条证据的 HTML 锚点及被引用位置；
   - `render_manifest.json`：文本产物 SHA256、图数/连接/锚点核对、零外链依赖；
   - `review.md`：可人工复核的数表、连接、卡片和不确定性；
   - `result.json`：真实 `status`、`case_id` 以及原始合同全部字段。
6. **正式运行必须使用平台浏览器/渲染工具生成 PNG 预览并目检**：至少预览 `atlas.html`，并将 `trend.svg`、`evolution.svg` 渲染为 PNG。预览放在 `/app/output`（可用 `atlas_preview.png`、`trend_preview.png`、`evolution_preview.png`），检查中文字体、溢出/裁切、箭头方向、颜色区分、数表与图一致、证据链接和卡片可读性。PNG 是正式运行产物，**不得放入 Skill bundle**。若预览发现裁切或乱码，修复后重渲染和复检。
7. 最后核对 manifest 的 `status`、SHA256 和 `external_dependency_count: 0`，并确认 `result.json` 的合同键集合与输入完全一致。不要把 `partial` 或 `blocked` 改写成 `ok`。

## 拒绝与降级规则

- 断裂 record 引用、重复 ID/引用、未知阶段或主题、缺证据、缺不确定性：阻断并非零退出。
- 年度—主题单元重复/缺失、年度集合不一致、任一年 `sum(count) != total`：阻断并非零退出。由上游显式提供完整单元和独立年度总数。
- `transitions` 的端点必须存在，每条连接只能来自输入；渲染器不会根据主题相似度或阶段相邻自动连边。
- `research_context` 缺字段、`representative_works`、`gaps` 或 `conclusions` 为空、上游声明 partial、合同字段未映射：保留产物并明确标为 `partial`。
- 输入存在实质错误时不得用空白图或默认答案伪装成功。坏例会留下 `render_errors.json` 和 `status: blocked` 的 `result.json`，不生成正式图谱。

## 快速复核

```bash
bash examples/run_example.sh
```

该脚本真实运行虚构好例、重复渲染并逐字节比较、验证 SHA256/合同字段/可访问表格/安全转义/自包含性，再验证计数不守恒与断链坏例被拒绝。所有示例均为 synthetic，记录与结论虚构，不对应真实文献。示例说明见 [examples/README.md](examples/README.md)。
