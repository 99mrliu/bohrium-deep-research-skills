---
name: synthesis-renderer
description: 将 Agent 阅读实际论文或工单后填写的多文档语义 JSON 校验并渲染为离线、可访问、可筛选、证据可展开的 HTML、Markdown 和 JSON；适用于共同字段矩阵、六维可比性、结论关系及复核队列的下游展示，不用于 PDF 来源抽取或自动定量合并。
---

# Synthesis Renderer

## 边界与触发

当用户要求把多篇论文的共同字段、可比性、结论关系和证据整理成便于阅读、筛选、复核的交付物时，使用本 Skill。**本 Skill 是语义记录的渲染器，不是来源抽取管线。** Agent 必须先阅读实际 PDF、页面渲染、文本提取结果和工单，再填写语义 JSON；脚本不会阅读论文、猜测缺失值、归一化科学数值、自动池化或生成新的定量结论。

语义记录格式见 `references/semantic-schema.json`，字段解释见 `references/renderer.md`，人工复核见 `references/review.md`。公开三篇论文、JSON 与输出全部是 `examples/SYNTHETIC.md` 所声明的合成示例，不是正式案例答案。

## 运行时路径与输入

- 实际案例：`/input/case.json`。读取真实 `case_id` 与原始 `output_contract`，不得改键或用示例合同替代。
- 实际任务：`/input/task.md`，以及材料目录内实际提供的说明。先识别问题边界、论文集合与预算。
- 实际工单：`/input/comparison-workorder.json`。读取全部声明论文及其 `document_id`；实际 PDF/工单材料是事实依据，不能按文件名或领域标签补造内容。
- 工作区：`/app/work`。在这里保存阅读笔记、定位清单和 `/app/work/synthesis.json`，不要写 `/input`。
- 最终目录：`/app/output`。最终实际结果与可编辑产物只放这里。
- Skill 安装目录：`/skills/weekly-skill`。以下命令以该安装位置为准；本地运行时可替换为本 bundle 的 `skill` 目录。

工单文档列表可使用 `documents`、`papers` 或 `source_documents`，文档 ID 键可为 `document_id`、`source_document_id` 或 `id`。语义记录必须逐一覆盖工单声明的全部论文，不多不少；每篇都有七字段，每格都有 `source_document_id + paragraph_id + quote + locator`。

## Agent 执行流程

1. **先保全合同。** 读取 `/input/case.json`、`/input/task.md`、`/input/comparison-workorder.json` 和资源说明，记录实际 case ID、输出合同、全部来源 ID 与材料路径。不要假设示例中的科学内容会在正式案例出现。
2. **读实际材料。** 对每篇 PDF 使用运行环境已有的文本/页面工具读取正文；版式、图、表或公式含糊时渲染对应页核对。保留稳定 `paragraph_id`（例如 `p04-para03`）与页码、章节、表/图位置组成的 `locator`，复制短而充分的逐字 `quote`。不得将 OCR 猜测写成确定事实。
3. **填写而非生成科学记录。** 按 schema 在 `/app/work/synthesis.json` 填写：研究对象、数据来源、方法、实验条件、评价指标、主要结论、局限性七字段；逐格来源；六维 task/metric/units/material/pollutant/budget 可比性；一致、部分一致、冲突、不可比、证据不足关系；条件差异解释；不确定性与变更记录。
4. **诚实标记空缺。** 值确实出现才用 `reported`。检索范围内未见用 `not_reported` 且 `value: null`；文字有但无法判定用 `unclear`。二者仍须引用所查章节或最近相关段落并写清检索范围，quote 不是“全文绝对没有”的证明。
5. **不做越界综合。** `quantitative_synthesis.status` 固定为 `not_performed`。保留不同数据集、污染物、材料、指标、单位和预算，不能为得到统一数字而平均、排序或拼接。完全不可比可以是合法 `success`，只要记录完整、证据与不可比解释通过校验。
6. **先渲染 partial，再迭代。** 时间紧或材料异常时，尽早填入已核实部分、未知项、复核队列和 `partial_file_access` 后运行脚本。验证失败也会写 partial 产物并非零退出；根据队列修复语义 JSON 后重跑，不要绕过校验。

## 渲染命令

```bash
python3 /skills/weekly-skill/scripts/render_synthesis.py \
  --case /input/case.json \
  --workorder /input/comparison-workorder.json \
  --synthesis /app/work/synthesis.json \
  --output-dir /app/output
```

仅需 Python 3 标准库；无安装、网络、CDN、外部字体、浏览器或 JavaScript 依赖。返回码：`0` 为结构与来源校验通过；`2` 为验证错误或 output_contract 未知字段，已写 partial；`3` 为输入/渲染异常，已尽力写应急 partial。命令摘要只用于运行诊断，科学内容以输出文件为准。

本地完整合成演示（从 `skill` 目录运行）：

```bash
python3 -B scripts/run_example.py
python3 -B -m unittest discover -s tests -p 'test_*.py' -v
```

`run_example.py` 用相对路径定位 bundle，默认重新生成 `examples/output`，不把任何作者机器路径写入 Skill。

## 输出与 result.json 动态合同

每次成功进入渲染流程会生成：

- `comparison.html`：完全离线单文件；内嵌 CSS 与少量渐进增强 JS；无 JS 时全部内容仍可读，details 可原生展开；搜索、全量/冲突/待复核筛选、共同字段矩阵、六维卡片、关系卡、来源、复核队列和完整证据索引。
- `comparison-matrix.md`：七字段矩阵、六维可比性、关系解释、来源与证据附录。
- `review-queue.md`：验证错误、冲突、未报告、不清楚和 Agent 自定义事项的人工接管顺序。
- `evidence-index.json`：稳定证据 ID、语境、文档、段落、quote、locator、验证结果。
- `result.json`：精确使用实际 `case_id`，保留原 `output_contract` 的全部顶层字段，不增加额外顶层字段（`case_id` 除外）。

合同字段名忽略大小写、连字符、下划线和空格后映射：`status/state`、sources、uncertainty、change_records、html、matrix、answer/report、review、evidence、comparability、conflicts、artifacts 及文档列出的别名。路径值使用输出目录内的相对文件名，便于交付。直接键值模板与带 `properties` 的 object JSON Schema 均可读取。未知字段按模板类型留空（string→`""`、array→`[]`、object→`{}`、boolean→`false`、number/null→`null`；无类型模板→空字符串），加入 uncertainty 和复核队列，并将 status 降为 `partial`。若合同不存在或为空，使用十个默认字段只为保证可接管交付，同时记录错误、保持 `partial` 并非零退出；不得用默认合同伪装成原合同。

## 异常与 partial

- **PDF 不可解析或图表不可读：** 不猜内容；能核实的字段照常填，受影响单元格用 `not_reported` 或 `unclear`，locator 写明页码/工具问题，review_queue 指明人工接管的论文与页。
- **来源缺失、论文 ID 不符或错来源：** 验证失败，输出 partial，返回 2。每格来源必须等于所属语义文档，且必须在工单声明中。
- **非法关系、缺六维、漏论文对：** 输出 partial，返回 2。合法关系只有 consistent、partially_consistent、conflict、noncomparable、insufficient_evidence。
- **JSON 损坏或路径不存在：** 尽力生成五个应急/部分文件，非零退出；修复输入后重跑，不能将空结果当科学结论。
- **输出合同存在未知键：** 保留键并按类型留空，附 uncertainty，状态 partial；不能擅自丢弃原字段。
- **全部不可比或存在未报告：** 不自动判失败。结构、覆盖和引用合法时仍可 success，同时保留不确定性、不可比理由及必要复核项。
- **未处理异常：** 返回 3，应急 result.json 仍标 partial；stderr 给出异常类型与消息。

渲染状态只说明语义记录的结构和引用检查，不证明科学主张真实。完成后必须打开 HTML/Markdown 目检，抽查 quote、段落与 locator，并确认冲突与复核筛选可用；核验方法见 `references/review.md`。
