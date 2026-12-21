# LaTeX Semantic Guard

## 好任务

LaTeX 修订常在公式、表格、标签和引用之间产生非预期连锁变化。统一文本 diff 能显示字符变化，却不能回答“这次修改是否只动了任务允许的科学对象”。本作品聚焦已有稿件的限定修订与模板迁移：把允许变化显式声明，再用结构化比较拦截未授权的公式符号、表格单元格、正文数值、标签和引用变化，同时检查断引与重复标签。

## 好作品

Agent 先读取 `/input` 的实际任务与工程，冻结原始 TeX，按 `references/intent-protocol.md` 写 `intent.json`，然后最小编辑并调用：

```bash
python3 /skills/weekly-skill/scripts/semantic_guard.py \
  --original /app/work/original.tex --revised /app/work/revised.tex \
  --intent /app/work/intent.json --case /input/case.json --output /app/output
```

产物包括可编辑 `main.tex`、审计报告、逐项修改及来源、保留对象、异常与 `result.json`。结果保留 `case_id` 和 `output_contract` 全字段；未通过审计时诚实降级。结构审计后仍须真实编译与目检，PASS 不被表述为科学正确或编译成功。脚本只依赖 Python 3 标准库。

## 好效果

随包合成正例已端到端运行：两项声明变化均通过，未授权变化、断引和重复标签均为 0；随后以 Tectonic 0.17.0 真实编译并目检，公式、表格与引用显示正常，保留文本编译回执。合成负例额外把一个未声明单元格从 0.50 改为 0.99，脚本返回 3，报告定位到 `T01R03C02`，结果为 `partial`。这些是确定性功能测试，不是正式案例成绩，也未声称相对基础 Agent 的量化提升。

创新点在于“先声明变更范围、后核对科学对象”的可执行约束，而非通用写作建议。边界包括行内公式、自定义环境和复杂嵌套表格；这些情况必须保留人工复核与不确定性说明。
