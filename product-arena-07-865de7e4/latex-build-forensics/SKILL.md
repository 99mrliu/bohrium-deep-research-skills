---
name: latex-build-forensics
description: 当已有 LaTeX 工程需要实际编译、修复报错、消除未解析引用、稳定多轮构建或记录可复现环境时使用。脚本在 /app/work 的副本上调用 latexmk 或 Tectonic，保留每轮命令、返回码和日志，区分首个根因与级联错误，检查辅助文件收敛并交付可编辑源码、可用时的真实 PDF、构建报告及含 output_contract 全字段的 result.json。适合编译错误诊断、参考文献闭包和可重复构建；不代替科学内容审校，不会为得到 PDF 而擅自换模板、删公式或硬编码引用编号。
---

# LaTeX Build Forensics

把“某次出了 PDF”转化为“指定源码在记录环境中可重复构建”。本 Skill 的重心是**编译得通、错误可定位、结果可复现**，不做通用论文写作或语义差异审批。

## 运行契约

- 输入：`/input/case.json`、`/input/task.md` 与实际 LaTeX 工程。读取案例指定的主文件、模板和引擎；不得按文件名猜测内容。
- 工作：只在 `/app/work` 复制工程并生成辅助文件，避免污染只读输入。
- 输出：`/app/output/main.tex`、`project/` 中的可编辑工程、`build_report.md/json`、`environment.json`、文本日志、`result.json`；编译真实成功时另有 `main.pdf`。可用渲染工具时生成 PNG 供目检。
- `result.json` 原样保留 `case_id` 与 `output_contract` 全字段，并有 `status`、`sources`、`uncertainty`、`change_records` 和 `build`。未知值填 `PENDING`；无编译器、编译失败、未收敛或未解析引用时不得声称 `complete`。
- 默认使用 Python 3 标准库和已安装的 `latexmk` 或 `tectonic`。版本、实际可执行文件、主源码哈希、文档类和宏包版本记录在 `environment.json`，不得虚构。

## 编译—诊断—修复闭环

1. **保存可交付底稿。** 阅读任务与工程结构，先复制必要源码到 `/app/output/project/`，并尽早写诚实 `partial` 结果。确认主文件路径在工程内，保留 `.bib`、`.cls`、`.sty`、字体和图件的相对路径。
2. **运行基线构建。** 使用下方命令。任务指定引擎时通过 `--engine pdflatex|xelatex|lualatex` 选择；仅在任务允许时使用自动检测。不要为规避错误擅自换引擎。
3. **定位根因而非只抄首条报错。** 阅读 `build_report.json` 的 `diagnoses`、对应 `build.log` 行和 `build_stdout.txt`。首个独立错误通常触发后续级联；修复后必须重跑，不能把级联错误分别盲改。分类规则见 `references/build-protocol.md`。
4. **最小修复。** 缺文件先核实路径、大小写和模板配套；未定义命令先查宏定义与宏包顺序；数学错误检查定界符和环境配对；引用问题检查标签/键及 bibliography 工具。不得用 `\vspace`、缩成小字号、删除内容或手填编号掩盖结构问题。
5. **跑到收敛。** 脚本最多执行指定轮数；成功且辅助文件（`.aux`、`.bbl`、`.toc` 等）哈希与上一轮一致时才记 `converged=true`。默认至少两次成功调用，以验证重复运行稳定性。若只有一轮成功或引用仍 undefined，状态保持 `partial`。
6. **目检并交付。** 检查 PDF 的公式换行与编号、表格溢出/裁切、浮动体、参考文献、模板必填项。有 `pdftoppm` 时渲染代表页为 PNG；无工具则记录未渲染。编译成功不证明科学内容正确，需对照实际材料复核。

## 调用

```bash
python3 /skills/weekly-skill/scripts/tex_build.py \
  --project /input --main main.tex --case /input/case.json \
  --work /app/work --output /app/output --engine auto --max-passes 4
```

本地 Tectonic 未加入 `PATH` 时可显式传 `--tectonic-bin /absolute/path/to/tectonic`；正式运行时优先使用镜像声明的工具。退出码：`0`=构建完成且收敛；`2`=契约/路径/JSON 错误；`3`=无编译器、编译失败、未收敛或仍有未解析引用。

## 异常处理

- **无编译器**：输出源码、环境探测和 `partial`，明确缺少的软件；不得生成伪 PDF 或写“编译成功”。
- **超时**：单轮默认 180 秒，记录返回码 124 与已保留日志；减少不必要的重复轮次，不删除科学内容求快。
- **缺宏包/类/字体**：记录准确名称和版本缺口；优先使用题目指定发行版及随案文件。权限或网络不足时停止安装并报告。
- **错误级联**：每轮优先修复首个可独立定位的根因，随后完整重跑；保留历史记录，不覆盖旧证据。Agent 的人工修复写入 `change_records`，脚本自身不修改 TeX。
- **持续不收敛**：检查交叉引用循环、手写辅助文件和每次变化的日期/随机内容；最多 8 轮，仍不稳定则 `partial`。
- **Overfull/Underfull 警告**：不自动把警告当成功。按任务版式要求处理并在 `uncertainty` 保留需要目检的提示。
- **部分产物**：即使 PDF 未生成，也交付可编辑修复稿、日志、根因与下一步；即使 PDF 已生成，未收敛或未解析引用仍不能标 `complete`。

## 合成示例

`examples/` 含合成的公式、表格、交叉引用与参考文献，非正式案例或真实科研结果。运行：

```bash
cd /skills/weekly-skill/examples
python3 ../scripts/tex_build.py --project input --main main.tex \
  --case input/case.json --work work --output output --engine auto
```

示例会真实生成并检查 PDF；提交资源遵循纯文本限制，因此仓库只保留文本报告与源码，不内置 PDF。复现方法、日志分类与验收边界见 `references/build-protocol.md` 和 `examples/README.md`。
