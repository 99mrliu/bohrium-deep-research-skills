---
name: latex-semantic-guard
description: 修订、纠错、迁移或补全已有 LaTeX 工程，且必须保留公式、表格数值与列宽、标签、引用、文档类和模板必填项时使用。先把任务允许的变化写成 intent.json，再对 original/revised 源码做对象级审计，交付可编辑工程、逐项来源/修改记录、未授权变化与断引报告，并通过真实编译、预检和产物哈希回执验证完成状态。适合公式修正、表格纠错、引用闭包、模板迁移与可复现构建；不适用于无任何材料依据的从零写作，也不能用结构相同代替科学真实性审查。
---

# LaTeX Semantic Guard

先声明“什么允许变”，修改后证明“其他科学对象没有变”，最后用真实编译与目检证明“交付源码确实可用”。本 Skill 聚焦已有稿件或给定模板/材料片段的限定修改，不做通用论文代写。

## 运行契约

- 读取 `/input/case.json`、`/input/task.md` 和实际工程；以材料而非文件名作为事实依据。
- 中间文件放 `/app/work`；可编辑源码、审计报告与真实构建产物放 `/app/output`。
- `/app/output/result.json` 保留输入原样的 `case_id` 与 `output_contract` 全部字段，并有 `status`、`sources`、`uncertainty`、`change_records`。脚本无法推断的字段保持 `PENDING`，Agent 用 `--result-supplement` 填入真实值；任一契约字段为 `PENDING`/顶层 `null`，或其嵌套值含 `PENDING`，整体状态就是 `partial`；变更记录中表示新增/删除的 `before:null`/`after:null` 不是待填占位。材料缺口或待人工确认项写入 supplement 的 `completion_blockers`，同样强制 `partial`。
- 主产物为 `main.tex`。多文件工程保留原结构到 `project/`，以 `--main` 指定相对入口；`.bib`、既有 `.bbl`、`.cls`、`.sty`、`.bst`、字体和图像保持相对路径。
- 只有结构审计通过、声明变更全部发生、引用/文献闭包、模板预检通过、输出契约无待填字段，且**真实编译回执验证通过**时才写 `complete`；其余情况为 `partial`。

## 执行顺序

1. **盘点并冻结基线。** 找主文件及 `\input`/`\include`/`\includegraphics`/参考文献依赖，阅读任务、原文、参考文献和材料。单文件冻结为 `/app/work/original.tex` 与 `revised.tex`；多文件分别冻结为 `original/` 与 `revised/`。若输入只有材料片段，先用任务指定模板建立可审计基线，并在修改记录中说明片段来源；不得补造材料外事实。
2. **先写意图再编辑。** 按 `references/intent-protocol.md` 创建 `/app/work/intent.json`。每项含 `kind`、`before`、`after`、`reason`、`source`；来源须指向真实任务行或材料位置。不要使用通配符或事后补造授权。
3. **最小编辑。** 保留文档类、宏包顺序、标签、注释和结构，除非任务明确要求。公式按整体比较，表格按单元格和列规格比较；行内 `$...$`、`\(...\)`、`\[...\]` 也受保护。同步修复正文、公式、表格、题注、文档类、宏包、参考文献与引用中所有受影响位置。
4. **运行结构审计。** `PASS` 仅表示受保护对象变化均被声明、声明均已发生、无断引/重复标签/缺文献键。`FAIL` 时恢复意外改动或修正源码，不能为通过而扩大 intent。目录模式还会检查源文件增删和配套资源哈希变化。
5. **预检并真实编译。** 用 `latex_compile.py` 在工程副本上调用 Tectonic 或 latexmk。任务指定的模板类、`\title`、`\author` 等必填命令用 `--expected-class`/`--require-command` 声明；脚本同时检查 `\input`、`\include`、`\bibliography`、`\addbibresource`、`\includegraphics` 依赖。多文献列表逐项解析，`\bibliography` 接受 `.bib` 或既有 `.bbl`，无扩展名图形按常见格式解析。至少两轮成功且辅助文件哈希收敛。
6. **验证回执并目检。** 检查公式、表格宽度、编号、引用、参考文献和模板必填项，记录 `preview_inspection.md`，再以 `--compile-status passed --compile-evidence build_receipt.json` 重跑审计。回执 schema v2 绑定源码树以及 PDF、日志、报告、环境和诊断文件的 SHA-256；缺失、篡改或不匹配均降级为 `partial`。
7. **补齐契约并交付。** 尽早写诚实 `partial`，迭代为 `complete`。阅读 `source_diff.txt`、`file_manifest.json` 和 `review_checklist.md`，把任务特有证据写入 supplement。提交 Skill 资源只保留文本；运行时 PDF/PNG 不属于提交 bundle。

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
  --compile-status passed --compile-evidence build_receipt.json \
  --result-supplement /app/work/result_supplement.json
```

目录模式在结构审计中加 `--main main.tex`。任务指定引擎时传 `--engine pdflatex|xelatex|lualatex`；不要为规避错误擅自换引擎。模板迁移示例：

```bash
python3 /skills/weekly-skill/scripts/latex_compile.py \
  --project /app/work/revised --main main.tex --work /app/work/build-work \
  --output /app/output --engine tectonic --expected-class synthconf \
  --require-command '\title' --require-command '\author'
```

回执路径必须相对且位于 `/app/output` 内。`result_supplement.json` 是 Agent 按真实任务补写的 JSON 对象，可提供契约中的自定义路径、额外来源、不确定性和自由文本修改记录；不得覆盖 `case_id` 或伪造编译状态。

退出码：`semantic_guard.py` 的 `0`=结构 PASS（不单独保证整体 complete），`2`=输入/JSON/IO 错误，`3`=未授权变化、声明未发生、断引、重复标签或缺文献键；`latex_compile.py` 的 `0`=构建收敛且预检通过，`2`=输入/工具错误，`3`=编译失败、预检失败、未收敛或仍有未解析引用。

## 异常与边界

- **无编译器/缺宏包/字体/超时**：保留源码、环境与日志，状态 `partial`；不得生成伪 PDF 或声称成功。
- **错误级联**：`diagnostics.json` 保留所有可解析错误、首个根因、文件/行号和级联计数；先修首个根因再完整重跑，不得用删公式、缩放、硬编码编号掩盖问题。
- **持续不收敛**：检查交叉引用循环、手写辅助文件、日期/随机内容；最多 8 轮，仍不稳定则 `partial`。
- **声明未发生**：返回任务核对是否漏改；不能用未使用的授权填充完成状态。
- **解析缺口**：自定义环境、复杂宏和深层嵌套表格需人工复核；不得声称全量验证。脚本不证明自由文本语义、科学真实性或 intent 的证据可靠性。
- **材料冲突/缺失**：保留原值并在 `uncertainty` 说明，或按任务标为待确认，不自行选择更方便的数字。
- **模板/字体版本**：`environment.json` 记录引擎、渲染器、平台、本地类/宏包路径与版本；Tectonic 内置但未解析到磁盘的依赖明确记为 `bundled-or-unresolved`，不得虚构版本。

## 合成示例与自测

`examples/` 全部是合成示例，非正式案例或真实科研结论。`examples/README.md` 给出单文件公式/表格审计和多文件模板迁移的完整命令。运行回归：

```bash
cd /skills/weekly-skill
python3 -m unittest discover -s tests -v
```

测试覆盖伪造/缺失/篡改回执、行内公式、声明与未声明变更、声明未发生、断引、重复标签、文献键闭包、文档类、表格列宽、源文件删除、输出契约补全、多文件交付和字节级确定性；另覆盖多文献/`.bbl`/图形依赖解析、多键引用、括号式 BibTeX、嵌套待填值与审查路径。所有脚本仅依赖 Python 3 标准库；编译器与渲染器为外部运行时工具。
