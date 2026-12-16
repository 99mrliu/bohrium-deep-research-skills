# 合成示例，非正式案例结果

本目录只演示 Skill 的本地合成用法。场景、作者、参考文献和验收数字均不是正式案例结果，不代表真实投稿、期刊认可或平台分数。

## 内容

- `case.json`：含原始 `output_contract` 的合成案例。
- `task.md`：要求实际写作的中文任务。
- `plan.json`：Agent 已按任务填写的 `ready` 计划，含真实文件绑定、章节/声明、字数、图表、引用、双语术语、预览、契约值、书目对应、不确定性和修改记录。
- `manuscript.zh.md`：完整可编辑中文短稿，不是提纲；含图1文本示意、表1 Markdown 表格、正文交叉引用、三条数字引文与参考文献、三项声明。
- `summary.en.md`：独立英文摘要产物，展示双语文件和术语保持。

本例 `requires_binary_preview=false`，产物只有 Markdown 和 JSON，因此不生成 PDF/PNG，也不伪造人工目检。实际示例运行交付位于本 bundle 的 `examples/output/`；全部是合成示例输出。

## 从骨架初始化

从 bundle 根目录（含 `SKILL.md`）执行：

```bash
python3 -B skill/scripts/init_plan.py \
  --case skill/examples/case.json \
  --task skill/examples/task.md \
  --work /app/work
```

预期生成 `/app/work/plan.json`，状态为 `draft`，中文和英文 artifact 的路径与通用章节来自契约，字数、图表、双语术语等仍需 Agent 填写。初始化器不会代写论文。已有计划时工具拒绝覆盖，除非明确传入 `--force`。

## 重放已完成的合成交付

从 bundle 根目录（含 `SKILL.md`）执行：

```bash
mkdir -p examples/output
cp examples/manuscript.zh.md examples/output/manuscript.zh.md
cp examples/summary.en.md examples/output/summary.en.md
python3 -B scripts/validate_delivery.py \
  --case examples/case.json \
  --task examples/task.md \
  --plan examples/plan.json \
  --output examples/output \
  --strict
```

已在本地实际运行，预期摘要为：

```text
delivery status: complete (76/76 checks passed; 0 failed)
```

确定性细节：2 个必需 artifact 均通过；中文主稿按文档算法计 2205 词（允许 900..2400），英文摘要计 409 词（允许 180..450）；引文及参考文献编号为 1、2、3；图1、表1 各有唯一注释和正文引用；三组双语术语均保留。`examples/output/result.json` 顶层保留合成契约的每个字段并装入实际值，包含真实 `case_id`；顶层及 `_delivery.status` 均为 `complete`。另生成 `delivery_report.md` 汇总检查和不确定项。

## 失败路径（临时副本）

不要污染正向产物。将两个 Markdown 复制到临时输出目录，在中文主稿的作者贡献声明末尾、参考文献标题前加入一行 `TODO`，然后使用同一 case 和 plan 运行：

```bash
python3 -B skill/scripts/validate_delivery.py \
  --case skill/examples/case.json \
  --task skill/examples/task.md \
  --plan skill/examples/plan.json \
  --output /path/to/temporary-output \
  --strict
```

本地临时副本实测退出码为 1，摘要为：

```text
delivery status: partial (74/76 checks passed; 2 failed)
```

失败项是 `markdown.no_placeholders`（发现 `TODO`）和 `markdown.required_declaration`（该标记位于作者贡献声明正文中）。即使 strict 失败，临时目录仍装配出诚实 `partial` 的 result.json。测试副本已删除，未作为 bundle 示例或最终交付保留。
