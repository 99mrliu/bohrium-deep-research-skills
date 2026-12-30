# LaTeX Semantic Guard

## 好任务

LaTeX 修订常在公式、表格列宽、标签、引用、文档类和模板必填项之间产生非预期连锁变化。统一文本 diff 能显示字符变化，却不能回答“这次修改是否只动了任务允许的科学对象”。本作品聚焦已有稿件或给定模板/材料片段的限定修订与迁移：把允许变化显式声明，用结构化比较拦截未授权的公式、行内公式、表格单元格/列规格、题注、正文数值、标签、引用、文献条目、文档类、宏包、环境和工程文件变化，同时检查断引、重复标签与文献键闭包。

## 好作品

Agent 读取 `/input` 的实际任务与工程，冻结原始 TeX，按 `references/intent-protocol.md` 写 `intent.json`，最小编辑后调用：

```bash
python3 /skills/weekly-skill/scripts/semantic_guard.py \
  --original /app/work/original --revised /app/work/revised --main main.tex \
  --intent /app/work/intent.json --case /input/case.json --output /app/output

python3 /skills/weekly-skill/scripts/latex_compile.py \
  --project /app/work/revised --main main.tex --work /app/work/build-work \
  --output /app/output --engine auto --expected-class synthconf \
  --require-command '\title' --require-command '\author'

# 人工目检 PDF/PNG 后：
python3 /skills/weekly-skill/scripts/semantic_guard.py \
  --original /app/work/original --revised /app/work/revised --main main.tex \
  --intent /app/work/intent.json --case /input/case.json --output /app/output \
  --compile-status passed --compile-evidence build_receipt.json \
  --result-supplement /app/work/result_supplement.json
```

产物包括可编辑 `main.tex` 与 `project/`、结构化审计、逐项修改及来源、`source_diff.txt`、文件清单、真实编译回执/报告/环境/诊断/文本日志，以及工具可用时的 PDF/PNG。完成状态要求结构通过、声明全部发生、引用/文献闭包、模板预检通过、输出契约无待填字段，且 schema v2 回执的源码与产物哈希全部匹配；伪造、缺失或篡改回执不能得到 `complete`。脚本只依赖 Python 3 标准库，编译器与渲染器使用环境已声明工具。

## 好效果

随包两个合成正例均真实运行：

- 单文件公式/表格例：Tectonic 0.17.0 两轮返回 0、辅助文件收敛并生成 PDF；2 项授权变化通过，未授权、断引、重复标签、缺失文献键和未发生声明均为 0。首页目检确认行内公式、块级公式、编号、三线表和 0.43/0.50 正常。
- 多文件模板迁移例：本地 `synthconf.cls` 与 `refs.bib` 随工程交付；8 项授权变化通过，模板类/标题/作者预检通过，文献引用与参考文献 [1] 闭合，公式、列宽和 0.42/0.50 目检正常。
- 失败构建例：故意使用未定义命令，脚本返回 3、状态 `partial`，并把根因定位到 `failure.tex:3`，没有伪称成功。
- 28 项回归覆盖：伪造/缺失/篡改回执、未声明行内公式、文档类、表格列宽、源文件删除、文献键缺失、重复标签、声明漏改、断引和输出契约待填；supplement 可补全任务特有字段，多文件交付与语义产物确定性也有自动检查。
- 本轮先复现再修复 8 个合成适配/交付缺陷：多文献列表、仅有 `.bbl`、无扩展名图形、多键 `\cref`、括号式 BibTeX、嵌套 `PENDING`、错误差异文件路径，以及变更记录合法 `null` 端点的误报。修复后新增用例与继承回归均通过；真实编译结果以 `VALIDATION.md` 当次记录为准。

这些是确定性功能证据，不是正式案例成绩，也未声称相对基础 Agent 的量化提升。创新点在于“先声明范围、后核对科学对象、再验证真实构建与产物哈希”的可执行闭环，并补上旧方案仅凭文本回执自称编译成功、忽略模板/文献/文件变化的漏洞。边界包括自定义环境、复杂宏和深层嵌套表格；这些情况必须保留人工复核与不确定性说明。
