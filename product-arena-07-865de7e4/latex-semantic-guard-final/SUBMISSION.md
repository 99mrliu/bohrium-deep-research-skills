# LaTeX Semantic Guard

## 好任务

LaTeX 修订常在公式、表格、标签和引用之间产生非预期连锁变化。统一文本 diff 能显示字符变化，却不能回答“这次修改是否只动了任务允许的科学对象”。本作品聚焦已有稿件的限定修订与模板迁移：把允许变化显式声明，用结构化比较拦截未授权的公式、行内公式、表格单元格、正文数值、标签和引用变化，同时检查断引、重复标签和声明漏改。

## 好作品

Agent 读取 `/input` 的实际任务与工程，冻结原始 TeX，按 `references/intent-protocol.md` 写 `intent.json`，最小编辑后调用：

```bash
python3 /skills/weekly-skill/scripts/semantic_guard.py \
  --original /app/work/original.tex --revised /app/work/revised.tex \
  --intent /app/work/intent.json --case /input/case.json --output /app/output
python3 /skills/weekly-skill/scripts/latex_compile.py \
  --project /app/work/revised.tex --work /app/work/build-work --output /app/output
# 人工目检 PDF/PNG 后：
python3 /skills/weekly-skill/scripts/semantic_guard.py \
  --original /app/work/original.tex --revised /app/work/revised.tex \
  --intent /app/work/intent.json --case /input/case.json --output /app/output \
  --compile-status passed --compile-evidence build_receipt.json
```

产物包括可编辑 `main.tex`、结构化审计报告、逐项修改及来源、保留对象、真实编译回执/文本日志/PDF/PNG（运行时）和契约完整 `result.json`。完成状态要求结构通过、声明全部发生、引用闭包，以及源码哈希绑定的两轮收敛编译回执；伪造或缺失回执不能得到 `complete`。脚本只依赖 Python 3 标准库，编译器与渲染器使用环境已声明工具。

## 好效果

随包合成正例真实运行：Tectonic 0.17.0 两轮返回 0、辅助文件收敛并生成 PDF；两项声明变化通过，未授权变化、断引、重复标签和未发生声明均为 0。渲染首页目检确认行内公式、块级公式、编号、三线表和 0.43/0.50 数值正常。9 项回归还证明：伪造/缺失回执、未声明行内公式、重复标签、声明漏改和断引均被拦截；多文件交付正确；语义报告与结果逐字节确定。这些是确定性功能证据，不是正式案例成绩，也未声称相对基础 Agent 的量化提升。

创新点在于“先声明范围、后核对科学对象、再验证真实构建”的可执行闭环，尤其补上旧方案仅凭文本回执自称编译成功的漏洞。边界包括自定义环境、复杂宏和深层嵌套表格；这些情况必须保留人工复核与不确定性说明。
