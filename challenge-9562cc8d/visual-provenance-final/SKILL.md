---
name: visual-provenance-final
description: 科研图表数值保真与来源回链；读取CSV/TSV/JSON/SQLite，生成可编辑图表账本、固定栏宽图件、版式/导出审计和独立复算，不依赖预置答案。
---

# Visual Provenance：数据真实性与行级可核验分析

## 目标与边界

你必须读取本次任务真实的 `/input/case.json`、`/input/task.md` 和 `materials` 中的数据，再决定分组、目标和图形。不得按 Concrete、Iris、Wine 等名称调用任何预置结论，也不得编造单位、来源或官方答案。原始数据始终只读；缺失、混合类型、完整行重复和 IQR 异常值只标记，不静默删除。单位只能采用显式元数据，不能从列名猜测。

本技能把每个统计和每个图形元素连回源文件 SHA-256、表名、列、原始行号、过滤条件和计算式。最终数值由另一份不导入主流程的脚本重读原始输入复算；生成图并不等于核验通过。

本轮在 74 分基线上只改进成图链条，不扩展分析管线：显式定义并回读箱线图四分位/须线/离群点，记录热图色标与显示文本，保留 SVG 活文本和图形锚点，输出可编辑 `chart_data.csv`、原始来源快照与 `figure_index.html` 相对回链，并检查真实 renderer 文字边界、300 dpi、PDF 嵌入字体、89–183 mm 固定画布和重复运行字节确定性。

## 安装与唯一入口

技能安装位置固定为 `/skills/weekly-skill`。在 Agent 执行环境中运行：

```bash
PYTHONDONTWRITEBYTECODE=1 python3 /skills/weekly-skill/scripts/run_case.py --input-dir /input --work /app/work --out /app/output
```

- 输入：`/input/case.json`、`/input/task.md` 及 `/input/materials/`（数据也可位于 `/input` 其他子目录）。
- 中间文件：仅 `/app/work`。主脚本会隔离 matplotlib 配置缓存，且应设置 `PYTHONDONTWRITEBYTECODE=1`，不要在技能目录生成 `__pycache__`。
- 最终交付：仅 `/app/output`。不要在其他目录寻找或写入所谓官方答案。
- 环境：Python 3 标准库、numpy、matplotlib；无需网络、R、 pandas 或数据库服务。

## 执行契约

1. **先落盘部分结果**：程序启动即创建 `/app/output/result.json`，状态为 `partial`。原样保留 `case_id` 与完整 `output_contract`，同时初始化 `sources`、`uncertainty`、`change_records`。即使随后失败，也不能留下看似成功的空结果。
2. **理解实际任务**：通读任务文本和 case 配置；递归发现 CSV、TSV、JSON/JSONL 和 SQLite。SQLite 逐表读取，优先使用真实 `rowid`；CSV/JSON 使用一基数据记录号。解析失败要记录，不得用另一来源悄悄替代。
3. **验证上游身份**：每个物理文件计算 SHA-256、字节数、行列数。若文件与 SQLite 表逻辑内容完全相同，或文件名与表名相同，则做跨格式候选快照检查。哈希相同证明字节相同；逻辑内容相同不要求哈希相同。候选不一致必须披露，不能自行选一个当“真值”。
4. **审计再统计**：检查原始类型、缺失、完整行重复和 1.5×IQR 异常。输出带 `__row_id__`、重复标记、异常列标记的清洗表，行数不得因这些审计而减少。有限数值转换失败的原字符串保留在清洗表中，不进入数值统计。
5. **按语义选统计**：输出数值摘要、类别频数、适当的分组统计和 pairwise-complete Pearson 相关。分组只来自任务提及或 2–20 水平的低基数类别/整数列；回归任务没有自然类别时不硬造分组。Concrete 类回归通常应强调分布、相关和变量与响应的关系；Iris/Wine 类分类通常按显式类别列做箱线图、散点和相关。以上只是任务语义规则，不是数据集答案。
6. **绘图并记账**：生成固定 89–183 mm 画布的 PNG（300 dpi）+ PDF + SVG、图注和代码。`figure_data.json` 记录直方图每个 bin 边界/计数、箱线图每组四分位/须线/离群点、散点每点、热图每单元及色标/显示文本的来源、行号/过滤及计算。`chart_data.csv` 是便于表格软件编辑的长表；`figure_index.html` 回链 SVG 锚点、三种格式与原始来源快照。不能只给图片而没有可复算数据。
7. **独立复算**：主流程自动调用 `scripts/verify_case.py`。验证器不导入主脚本，独立加载物理文件并核对来源快照哈希，复算统计、直方图边界、箱线图五数/须线/离群点、散点、热图文本和 SVG 锚点，写入 `verification.json`。只有复算、版式与导出审计通过、没有数据源解析错误且没有未决快照冲突时状态才是 `success`；部分数据完成、快照冲突或复算/预检失败为 `partial`；没有可用数据为 `unable_to_determine`。
8. **最终说明**：`report.md` 用简洁中文说明任务、来源、统计语义、主要实测结果、异常与限制；`result.json` 汇总所有产物路径、来源、状态、变更和不确定性。不得把“IQR异常”写成“已证实错误”，不得把相关写成因果。

## 输出契约与失败处理

详细字段见 `references/output_contract.md`，统计定义见 `references/method.md`。`output_contract` 无论是列表还是字典，都在 `result.json.output_contract` 中原样保留；程序另外在 `contract_fields` 给出同样形状的解析结果，并对字典顶层字段做动态映射，不能硬编码某次挑战的字段。

缺输入、空数据或全部格式无法解析时，保留立即写入的 `result.json`，最终状态改为 `unable_to_determine`，解释缺口并返回非零码。部分来源可读时继续分析可读部分，明确列出失败来源并标 `partial`。独立验证失败时不得宣称成功。

## 本地合成示例

`examples/` 是明确的**合成示例**，不是官方数据。复制其 `case.json`、`task.md`、`materials/` 到测试输入目录后使用同一命令。`examples/expected.md` 只描述应检查的性质和文本结果，不提供可冒充真实数据的官方答案。技能的正常运行时间应远小于 900 秒；大表仍保留完整行级账本，因此输出体积会随行数与数值列对数增长。

## 回归与目检

在装有 Python 3、numpy、matplotlib 的环境执行 `python3 scripts/regression_test.py`。九个合成测试覆盖端到端契约与回链、箱线图可编辑五数、热图 SVG 文本、版式/导出、三类图形数值篡改失败、来源快照篡改失败、重复运行逐字节一致、无数据失败和 CSV/SQLite 快照冲突。测试不访问网络、不使用正式案例，也不声称平台分数。
