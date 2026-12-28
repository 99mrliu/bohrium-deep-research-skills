---
name: latex-semantic-guard
description: 修订、纠错或迁移已有 LaTeX 稿件，且必须保留公式、表格数值、标签和引用语义时使用。先把任务允许的变更写成机器可核对的 intent.json，再对 original/revised 源码做结构化差异审计，交付可编辑 main.tex、逐项修改记录、未授权变更与断引报告，并通过真实编译与哈希绑定回执验证完成状态。适合公式符号修正、表格纠错、模板迁移和最小编辑；不适用于从零撰写且无原始 TeX 基线的任务，也不能用结构相同代替科学真实性审查。
---

# LaTeX Semantic Guard

在修改源码之前声明“什么可以变”，修改之后证明“其他科学对象没有变”，最后用真实编译证明“交付的源码确实能构建”。本 Skill 聚焦已有稿件的限定修订，不做通用论文写作。

## 运行契约

- 读取 `/input/case.json`、`/input/task.md` 和实际工程；以材料而非文件名作为事实依据。
- 中间文件放 `/app/work`；可编辑源码、审计报告与真实构建产物放 `/app/output`。
- `/app/output/result.json` 保留输入原样的 `case_id`、`output_contract` 全部字段，以及 `status`、`sources`、`uncertainty`、`change_records`。未知值填 `PENDING`，不得编造完成状态。
- 主产物为 `main.tex`。多文件工程保留原结构到 `project/`，并以 `--main` 指定相对入口。配套 `.bib`、类文件、样式和图像保持相对路径。
- 只有结构审计通过、声明变更全部发生、无断引/重复标签，且**真实编译回执验证通过**时才写 `complete`；其余情况为 `partial`。

## 执行顺序

1. **盘点并冻结基线。** 找主文件及 `\input`/`\include` 依赖，阅读任务、原文、参考文献和材料。单文件保存为 `/app/work/original.tex` 与 `revised.tex`；多文件分别冻结为 `original/` 与 `revised/`。
2. **先写意图再编辑。** 按 `references/intent-protocol.md` 创建 `/app/work/intent.json`。每项含 `kind`、`before`、`after`、`reason`、`source`；来源须指向真实任务行或材料位置。不要使用通配符或事后补造授权。
3. **最小编辑。** 保留文档类、宏包顺序、标签、注释和结构，除非任务明确要求。公式按整体比较，表格按单元格比较；行内 `$...$`、`\(...\)`、`\[...\]` 也受保护。同步修复正文、公式、表格与引用中所有受影响位置。
4. **运行结构审计。** 见下方命令。`PASS` 仅表示受保护对象变化均被声明、声明均已发生、无断引和重复标签。`FAIL` 时恢复意外改动或修正源码，不能为通过而扩大 intent。
5. **真实编译。** 用 `latex_compile.py` 在工程副本上调用 Tectonic 或 latexmk；至少两轮成功且辅助文件哈希收敛。脚本生成 `build_receipt.json`、`build_report.json`、`build.log.txt`、stdout/stderr 文本日志，并在工具可用时生成 PDF/PNG。
6. **验证回执并目检。** 检查公式、表格宽度、编号、引用和模板必填项，记录 `preview_inspection.md`，再以 `--compile-status passed --compile-evidence build_receipt.json` 重跑审计。校验回执 schema、源码树 SHA-256、两轮成功、收敛、PDF 与日志产物；缺失、篡改或不匹配均降级为 `partial`。
7. **交付。** 尽早写诚实 `partial`，迭代为 `complete`。提交 Skill 资源只保留文本；运行时 PDF/PNG 不属于提交 bundle。

## 调用

```bash
# 1) 结构审计；默认 partial，因为尚未验证编译
python3 /skills/weekly-skill/scripts/semantic_guard.py \
  --original /app/work/original.tex --revised /app/work/revised.tex \
  --intent /app/work/intent.json --case /input/case.json --output /app/output

# 2) 单文件真实编译（多文件时 --project /app/work/revised --main main.tex）
python3 /skills/weekly-skill/scripts/latex_compile.py \
  --project /app/work/revised.tex --work /app/work/build-work \
  --output /app/output --engine auto --max-passes 4

# 3) 人工目检 preview.png / main.pdf 后，验证回执并完成审计
python3 /skills/weekly-skill/scripts/semantic_guard.py \
  --original /app/work/original.tex --revised /app/work/revised.tex \
  --intent /app/work/intent.json --case /input/case.json --output /app/output \
  --compile-status passed --compile-evidence build_receipt.json
```

目录模式在结构审计中加 `--main main.tex`。任务指定引擎时传 `--engine pdflatex|xelatex|lualatex`；不要为规避错误擅自换引擎。回执路径必须相对且位于 `/app/output` 内。

退出码：`semantic_guard.py` 的 `0`=结构 PASS（不单独保证整体 complete），`2`=输入/JSON/IO 错误，`3`=未授权变化、声明未发生、断引或重复标签；`latex_compile.py` 的 `0`=构建收敛，`2`=输入/工具错误，`3`=编译失败、未收敛或仍有未解析引用。

## 异常与边界

- **无编译器/缺宏包/字体/超时**：保留源码、环境与日志，状态 `partial`；不得生成伪 PDF 或声称成功。
- **错误级联**：先修首个根因再完整重跑；不得用删公式、缩放、硬编码编号掩盖问题。
- **持续不收敛**：检查交叉引用循环、手写辅助文件、日期/随机内容；最多 8 轮，仍不稳定则 `partial`。
- **声明未发生**：返回任务核对是否漏改；不能用未使用的授权填充完成状态。
- **解析缺口**：自定义环境、复杂宏和深层嵌套表格需人工复核；不得声称全量验证。脚本不证明自由文本语义、科学真实性或 intent 的证据可靠性。
- **材料冲突/缺失**：保留原值并在 `uncertainty` 说明，或按任务标为待确认，不自行选择更方便的数字。

## 合成示例与自测

`examples/` 是合成示例，非正式案例或真实科研结论。完整命令和预期结果见 `examples/README.md`。运行回归：

```bash
cd /skills/weekly-skill
python3 -m unittest discover -s tests -v
```

测试覆盖伪造/缺失回执、行内公式漏检、声明与未声明变更、声明未发生、断引、重复标签、多文件交付和字节级确定性。所有脚本仅依赖 Python 3 标准库；编译器与渲染器为外部运行时工具。
