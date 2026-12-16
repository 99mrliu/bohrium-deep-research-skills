---
name: manuscript-contract
description: "将已有 case.json 与 task.md 中的下游论文写作和输出契约编译为可执行计划，撰写真实可编辑交付物，并验收结构、篇幅、图表、数字引用、双语术语与 PDF/PNG 预览；不用于上游证据台账、哈希或语义溯源，也不用于只做提纲、通用聊天或脱离契约的自由写作。"
---

# Manuscript Contract：下游输出契约编译与可编辑交付验收

## 何时使用

当任务要求根据 `/input/case.json` 的 `output_contract` 和 `/input/task.md` 实际完成论文、报告或双语伴生产物，并需要可重复验收时使用。典型触发词包括“输出契约”“可编辑主稿”“交付验收”“引用与参考文献对应”“图表交叉引用”“完整/部分交付”。

以下近邻任务不要触发：仅做文献检索或证据台账、计算文件哈希、建立语义溯源、只做写作提纲、没有交付契约的自由写作，或只检查一个已有 PDF 的视觉效果。本 Skill 不替代科学内容审查和语言润色。

## 路径与责任

- 输入：`/input/case.json`、`/input/task.md`。
- 工作区：`/app/work`；计划固定为 `/app/work/plan.json`，中间修改也留在这里。
- 交付区：`/app/output`；实际产物与 `/app/output/result.json` 放在这里。
- Agent 负责阅读任务、把计划从 `draft` 改为 `ready`，并**写出完整实际论文或结构化产物**。初始化脚本只生成骨架，不能生成论文，只提交提纲属于失败。
- 验收器负责确定性机械检查，不负责创作，不宣称科学有效性、翻译语义等价或视觉质量。

本 Skill 不建立上游证据台账，不计算哈希，不做语义溯源。计划中的 `sources` 只是数字参考文献的书目对应表。

## 标准流程

### 1. 初始化计划

```bash
python3 -B /skills/weekly-skill/scripts/init_plan.py \
  --case /input/case.json --task /input/task.md --work /app/work
```

已有计划时先编辑；确需重建才使用 `--force`。初始化只从契约推断文件路径、通用章节和声明骨架。Agent 必须按当前任务补齐实际 artifact、字数范围、图表、引用、双语术语、预览映射及记录字段，不能依赖任何固定官方案例内容。

### 2. 实际写作并完善计划

按 `references/plan-schema.md` 编辑 `/app/work/plan.json`，按 `references/adaptation-and-exceptions.md` 适配学科、期刊和异常。主稿必须是完整成文，图表须有注释和正文引用，数字引用与参考文献一一对应，声明须有实质内容。

所有产物路径必须是 `/app/output` 内的相对路径。双语交付要声明文件对和保留术语。`contract_values` 必须覆盖原 `output_contract` 的每个顶层键；`uncertainty` 可记录真实不确定内容；`delivery_gaps` 记录未满足交付；`change_log` 至少记录一次 Agent 的实质修改。

### 3. 渲染与目检（仅契约要求时）

Office 文档和独立可编辑图示若被生成，必须同时给出真实 PDF 或 PNG 预览，并在 `previews` 中映射到其可编辑源 artifact。渲染工具不存在或转换失败时写入 `delivery_gaps`，不得创建空壳、改扩展名或伪造预览。验收器只检查非空与 PDF/PNG magic bytes；真实人工目检按 `references/rendering-and-visual-review.md` 另行记录，不能把魔数通过写成目检通过。纯 Markdown 且契约无二进制要求时，`previews` 可为空。

### 4. 验收并装配结果

```bash
python3 -B /skills/weekly-skill/scripts/validate_delivery.py \
  --case /input/case.json --task /input/task.md \
  --plan /app/work/plan.json --output /app/output --strict
```

验收器实际检查：文件存在与非空、UTF-8 Markdown、唯一 H1（可配置）、章节与非空声明、透明字数规则、显式未完成标记、数字引用连续性与首次出现顺序、正文引文和参考文献及 `sources` 对应、图表注释与正文交叉引用、双语术语保持，以及预览存在和真实 PDF/PNG 类型。JSON 产物会被解析。路径逃逸也会被拒绝。

`result.json` 顶层保留原 `output_contract` 的**全部字段及嵌套键**，并递归填入 `contract_values` 的真实值；缺失叶值写 `PENDING` 且判定 partial。另含真实 `case_id`、顶层 `status`、`partial`、`sources`、`uncertainty`、`change_log` 和保留字段 `_delivery`，同时生成人读 `delivery_report.md`。`_delivery` 包含逐检查项、产物摘要、声明缺口与部分交付原因。若契约使用 `_delivery`，工具会明确报错；契约中的 `case_id` 描述不会被误当成实际案例标识。

## 完整与部分交付

- `complete`：所有声明的检查通过；所有必需文件存在；无显式未完成标记；`delivery_gaps` 为空；需要预览时预览类型有效且人工目检记录为通过。
- `partial`：任一检查失败、计划未就绪、必需文件缺失、存在声明缺口，或渲染/目检未完成。仍然写 `result.json`，诚实列出原因，不得把部分交付改成完整。
- 非 strict 模式下，一次成功运行的验收即使得到 `partial` 也退出 0，便于收集报告；`--strict` 下 `partial` 退出 1。案例不可读、结果不可写等操作性错误退出 2。

先阅读合成示例 `examples/README.md` 可了解完整命令和预期结果。示例不是正式案例结果，也不是平台分数。
