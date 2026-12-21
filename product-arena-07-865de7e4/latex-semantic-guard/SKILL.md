---
name: latex-semantic-guard
description: 修订、纠错或迁移已有 LaTeX 稿件，且必须保留公式、表格数值、标签和引用语义时使用。先把任务允许的变更写成机器可核对的 intent.json，再对 original/revised 源码做结构化差异审计，交付可编辑 main.tex、逐项修改记录、未授权变更与断引报告，以及保留 output_contract 全字段的 result.json。适合公式符号修正、表格纠错、模板迁移和最小编辑；不适用于从零撰写且无原始 TeX 基线的任务，也不能用结构相同代替科学真实性审查或真实编译。
---

# LaTeX Semantic Guard

在修改源码之前声明“什么可以变”，修改之后证明“其他科学对象没有变”。本 Skill 的重点是**改得对**，不是通用写作、上游材料取证或编译器封装。

## 运行契约

- 读取 `/input/case.json`、`/input/task.md` 和实际工程文件；以原始材料而非文件名为事实依据。
- 所有中间文件放 `/app/work`，最终可编辑源码与报告放 `/app/output`。
- `/app/output/result.json` 必须含输入原样的 `case_id`、`output_contract` 的全部字段、`status`、`sources`、`uncertainty` 和 `change_records`。未知值填 `PENDING`，不得删字段或编造完成状态。
- 主产物为 `/app/output/main.tex`；配套 `.bib`、类文件、样式和图像路径若由案例提供，保持相对路径并一并交付。若任务要求整个工程，按原结构复制到 `/app/output/project/` 并在 `result.json` 指明入口。
- 编译器可用时，在语义审计后真实编译并记录命令与结果；不可用或失败时保持 `partial`，明确限制。不得把审计 PASS 写成编译通过。

## 执行顺序

1. **盘点与冻结基线。** 找主文件及 `\input`/`\include` 依赖，阅读任务、原文、参考文献和材料。单文件可保存为 `/app/work/original.tex` 与 `revised.tex`；多文件工程分别冻结为 `/app/work/original/` 与 `revised/`，并把两个根目录传给脚本。目录模式汇总全部 `.tex` 的标签和引用，跨文件断引与重复标签一并检查，不能只用最终 PDF 对比。
2. **先写变更意图。** 根据 `references/intent-protocol.md` 创建 `/app/work/intent.json`。每项包含 `kind`、`before`、`after`、`reason`、`source`；`source` 指向真实任务行或材料位置。只允许任务明确要求或有材料证据的变更，不得用 `"before":"*"`、事后补造理由或批量批准未知差异。
3. **最小编辑。** 保留原有文档类、宏包顺序、标签、注释和文件结构，除非任务明确要求修改。公式按环境整体比较；表格按单元格比较；正文非公式/非表格数值、标签、引用键分别比较。修复科学内容时同步修改叙述、公式、表格与引用中所有受影响位置。
4. **运行审计。** 使用下方命令；`PASS` 仅表示没有未声明结构变化、断引或重复标签。出现 `FAIL` 时，恢复意外改动或修正源码，不能为了通过而扩大 intent。声明了但未发生的变更要回到任务核对是否漏改。
5. **编译与目检。** 优先使用任务指定模板和引擎；没有指定时先用工程现有构建配置。检查公式对齐、表格溢出、引用编号和模板必填项。保存实际命令、轮次、日志和 PDF/PNG（若工具可用）；不要把预览图当作可编辑产物。
6. **交付。** 复制必要工程文件，保留审计报告与逐项来源。尽早在 `/app/output` 写入诚实的 `partial` 版本，再迭代为 `complete`。

## 命令

```bash
python3 /skills/weekly-skill/scripts/semantic_guard.py \
  --original /app/work/original.tex \
  --revised /app/work/revised.tex \
  --intent /app/work/intent.json \
  --case /input/case.json \
  --output /app/output
```

首次运行默认 `--compile-status not-run`，所以即使结构 PASS，整体 `result.status` 仍为 `partial`。真实编译并目检后，将命令、退出码和日志路径写入文本回执，再重跑并追加 `--compile-status passed --compile-evidence build_receipt.json`；编译失败则传 `failed`。脚本不执行编译器，也不验证回执内容，Agent 必须如实记录，不能仅凭参数自称成功。目录模式用 `--main <相对入口>` 指定主文件。

退出码：`0`=结构审计通过（不代表整体 complete）；`2`=输入/JSON/IO 错误；`3`=存在未声明改动、断引或重复标签。脚本只用 Python 3 标准库。

## 结果判读与异常

- **新增或删除公式/表格**：必须逐项出现在 intent；插入导致编号变化时检查所有 `\ref`/`\eqref`，不可手填编号。
- **重命名标签或文献键**：分别声明旧值删除和新值增加，并同步声明引用端变化；保持标签与引用闭包。
- **模板迁移**：版式命令变化不自动等于科学内容授权。公式、单元格或正文数字的任何实质变化仍需材料依据。
- **解析器误报**：先查看 `change_records.json` 的规范化前后值。不要关闭检查；可在保留原意的前提下采用更清晰的源码，或把实际差异精确声明并说明依据。
- **材料冲突或缺失**：保留原值并在 `uncertainty` 说明，或按任务明确标注待确认；不得自行选择更方便的数字。
- **无原始 TeX**：本 Skill 不证明从零写作的事实真实性。若案例提供原始稿，必须先建立基线；否则只交付任务要求的内容并明确“语义守恒审计不适用”。

## 合成示例

`examples/` 是合成示例，非正式案例或真实科研结论。它展示一项公式符号修正和一项表格数值修正，并保留正文、标签和引用。运行：

```bash
cd /skills/weekly-skill/examples
python3 ../scripts/semantic_guard.py \
  --original input/original.tex --revised input/revised.tex \
  --intent input/intent.json --case input/case.json \
  --output output --compile-status passed --compile-evidence compile_receipt.json \
  --note "Synthetic example; not an official case result"
```

方法、字段和边界见 `references/intent-protocol.md`。示例输出由上述命令真实生成；负例测试见 `examples/README.md`。
