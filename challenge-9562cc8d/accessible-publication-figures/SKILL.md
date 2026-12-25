---
name: accessible-publication-figures
description: 将 CSV、TSV、JSON 或 SQLite 科研表转换为可复算的发表级分布图、分组箱线散点图、关键散点与 Pearson 热图，并独立检查色觉可读性、真实渲染布局、300 dpi PNG、PDF 字体嵌入和 SVG 活文本。适用于需要物理栏宽、中文独立图注、清洗留痕、自动布局修复及诚实 partial 失败结果的科研可视化任务。
---

# Accessible Publication Figures

## 目标与边界

本 Skill 的重心是**成图之后的发表级渲染工程与可核验预检**，不是上游“图数审计”，也不替代研究设计、统计推断、论文写作或领域专家判断。它从实际任务和数据字典出发，保留清洗依据，生成图件与绘图数据，再分别用渲染器、颜色模型和二进制/XML 读取器检查产物。

默认处理单个主表；多个可读表存在时按数据量和数值字段覆盖选择主表，并在 `run_manifest.json` 留下其他表及读取失败，不擅自拼接。默认保留所有源记录，不删除重复、缺失或 IQR 异常行，不修改源文件。若任务要求其他清洗口径，应先由调用者明确规则，再扩展脚本并记录变更。

## 何时使用

- 需要全数值变量分布、分组箱线图+原始散点+mean±SD、关键散点、连续变量 Pearson 热图。
- 需要默认 89 mm 单栏图、至少 300 dpi PNG、嵌入字体程序的 PDF 和活文本 SVG。
- 需要检查画布越界、同轴 tick 重叠、裁剪，记录自动修复前后，而不是仅凭肉眼声称“排版正常”。
- 需要灰度及 protanopia/deuteranopia 模拟诊断、颜色与形状冗余编码、中文独立图注和完整复跑证据。

不适用于：复杂实验设计、因果推断、空间/网络专用图、交互式仪表板、多表关系建模、没有可用连续变量的数据。小样本、离群点和分布形态必须由研究者解释；本 Skill 不自动执行显著性检验，也不生成未经请求的 p 值或星号。

## 标准调用

```bash
python3 scripts/accessible_publication_figures.py \
  --case /input/case.json \
  --input-dir /input \
  --task /input/task.md \
  --work /app/work \
  --out /app/output \
  --width-mm 89
```

依赖仅为 Python 3 标准库、NumPy 和 Matplotlib；不得为运行本 Skill 安装额外包。`--width-mm` 可设为 60–500，默认 89。命令可从任意工作目录执行，脚本路径与输入/输出路径均由调用者给出。

可复用的最小合成示例见 `examples/synthetic_three_group/minimal_example.md`。示例不是正式案例答案，也不使用任何外部 benchmark 数据。

## 执行流程

1. **立即落盘 partial**：解析 `case.json` 后即在输出目录写 `result.json`。`case_id` 来自实际 case；`output_contract` 原样保留。契约是 list、dict、嵌套字段或 JSON-schema-like properties/required 时均动态提取字段，不写死案例 ID、字段值或数据结果。
2. **只读载入**：支持带表头 CSV/TSV、行对象列表 JSON、SQLite 只读 URI。SQLite 枚举用户表并选择主表。源文件计算 SHA-256，主表复制到 work 的只读流程快照；源记录不改不删。
3. **任务驱动识别**：从实际 `task.md` 的直接列名提及、按某列分组表达和通用字段语义推断分组与关键散点。低基数无序 class/group/species 等作为类别，不纳入连续变量 Pearson。变量与组别在图内使用 V01/G1 等稳定 ASCII 代码，中文图注给完整映射。
4. **清洗与统计留痕**：记录缺失、非法数值、整行重复、逐变量 IQR 界线和异常源行；输出保留源行的 cleaned table 与 row audit。计算 n、缺失数、均值、样本 SD、SEM=SD/√n、分位数、极值、偏度、分类频数、分组统计及 pairwise-complete Pearson r/n。
5. **实际绘图**：
   - 全部连续数值变量直方图，标注均值；每页最多四个变量。
   - 分组箱线须严格为 1.5×IQR 的非异常极端值；叠加全部实际散点，并用黑色十字误差线表示 mean±SD，避免把 SD 误当箱须。
   - 关键散点优先使用任务点名的目标/预测列，否则用任务提及和绝对相关强度选列。全正、显著右偏且动态范围足够的变量自动使用清楚标注的 log10 轴；统计仍在原始值上计算。
   - Pearson 色标固定 −1 到 +1，给每对 n；多变量分块覆盖全部上三角行块×列块组合，从而覆盖所有不重复变量对，完整对称矩阵另存，不靠缩小字号塞入一页。
6. **渲染预检与修复**：每图用 Matplotlib Agg renderer 的实际 text window extents 检查画布越界、clip-enabled 文本裁剪和同轴 tick 交叠。失败时旋转 x tick、减少连续 y tick 密度并重新 tight layout；不降低字号。保存 before/after、动作和 issue 数。
7. **独立导出检查**：PNG 直接解析 pHYs chunk；PDF 直接搜索字体程序嵌入标记；SVG 解析 XML 的活文本和物理宽度。颜色报告计算相对亮度/对比、灰度距离和两类色觉模拟距离；低距离只作为警告，不宣称普适可分。多组必须另有形状冗余，文本对比或冗余硬检查失败则整体 partial。
8. **交付与退出**：写统计、清洗、逐图数据、中文图注、manifest、复跑脚本与最终 result。任何布局/导出/无障碍硬失败均令 `status=partial` 并非零退出；无可读数据同样保留契约有效的 partial result 并非零退出。

## 输出结构

```text
result.json                 状态、case_id、原契约、结果、来源、不确定性、变更
statistics.json             描述统计、分组统计、Pearson r 与 pairwise n
cleaning.json               缺失/重复/IQR/类型推断及默认保留规则
cleaning/cleaned_data.csv    全源行；数值规范化，不删重复或异常
cleaning/row_audit.csv       源行号到重复、缺失和异常标记
figure_data/                每张图对应的 tidy CSV 与完整相关矩阵
captions.md                 中文独立图注、n、单位、SD/箱须、色标、映射和来源
style_contract.json         物理宽、字号/线宽下限、面板间距、色板与形状
accessibility_report.json   亮度/对比/灰度/CVD 距离和冗余编码硬检查
layout_audit.json           renderer 实测 before/after、修复与残余问题
export_audit.json           PNG pHYs、PDF 字体程序、SVG 活文本/尺寸
run_manifest.json           参数、版本、源哈希、输出清单、失败和变更
reproduce.py                本次运行脚本的自包含副本，重新传参即可复跑
*.png / *.pdf / *.svg        实际图件，固定物理宽度
```

`work/` 保存输入快照和过程 manifest；正式可复核产物在 `--out`。所有相对路径均相对于输出目录。结果状态只能解释为：

- `success`：数据和图件已生成，全部硬预检通过；不代表颜色在所有条件下普适可分，也不代表科学结论已获验证。
- `partial`：仍在启动、无可用数据、运行异常，或至少一个硬预检失败。阅读 `errors`、`uncertainties` 和各审计文件，不得改写为成功。

## 复跑与自查

```bash
python3 reproduce.py --case CASE.json --input-dir INPUT_DIR --task TASK.md \
  --work WORK_DIR --out NEW_OUTPUT_DIR --width-mm 89
```

至少核对：

1. `result.json.status`、退出码和 `errors` 是否一致。
2. `run_manifest.json` 的源 SHA-256 是否对应实际输入，其他表/读取失败是否被解释。
3. `cleaning.json` 是否显示 `rows_removed=0`，图注 n 是否与统计和 figure data 一致。
4. 分组箱线图是否同时有散点与 mean±SD；箱须是否明确为 1.5×IQR。
5. log10 轴是否有轴标和图注，原始值与统计是否未偷偷变换。
6. Pearson 是否排除无序 class；热图色标是否固定 −1…+1，跨块是否完整。
7. `layout_audit.json` 的 after 是否无 issue，修复是否记录；不得用缩小字体掩盖问题。
8. `export_audit.json` 是否逐一通过 PNG/PDF/SVG 检查；SVG 是否仍有 `<text>`。
9. `accessibility_report.json` 是否只作条件化诊断，并确认多组有形状冗余。
10. `captions.md` 不看正文是否能理解变量、组别、n、单位、统计定义、色标、来源和清洗口径。

详细渲染规范与验收阈值见 `references/rendering_spec.md`。该规范是默认工程约束，不冒充特定期刊要求；实际投稿时应按目标期刊更新栏宽、字体和色彩策略，并重新运行全部预检。
