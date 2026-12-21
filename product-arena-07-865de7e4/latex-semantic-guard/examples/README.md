# 合成示例：LaTeX 科学对象守恒

本目录全部内容均为**合成示例**，不是正式测试案例、真实科研数据或平台评分结果。

## 端到端运行

先执行结构审计：

```bash
cd examples
python3 ../scripts/semantic_guard.py \
  --original input/original.tex --revised input/revised.tex \
  --intent input/intent.json --case input/case.json \
  --output output --note "Synthetic example; not an official case result"
```

预期退出码为 `0`、报告 `PASS`，但因为没有编译回执，`result.json` 此时为 `partial`。本机有 Tectonic 时，继续真实编译：

```bash
mkdir -p compile
tectonic output/main.tex --outdir compile --keep-logs
cp compile/main.log output/compile.log
```

确认退出码为 0 并目检 PDF 后，按实际引擎和命令更新 `output/compile_receipt.json`，再运行：

```bash
python3 ../scripts/semantic_guard.py \
  --original input/original.tex --revised input/revised.tex \
  --intent input/intent.json --case input/case.json \
  --output output --compile-status passed --compile-evidence compile_receipt.json \
  --note "Synthetic example; not an official case result"
```

最终 `result.json` 才为 `complete`。脚本不会自行验证回执，使用者不得在未编译时直接复制第二段命令宣称成功。

产物包括可编辑 `main.tex`、语义报告、逐项机器记录、保留对象、编译日志/回执、目检记录和契约完整的 `result.json`。本地随包结果已按上述流程真实生成；PDF/PNG 目检后按纯文本资源要求移除。

## 负例自测

在临时目录把 `revised.tex` 中另一个单元格 `0.50` 改为 `0.99`，但不增加 intent。重跑结构审计应返回 `3`，`semantic_report.md` 列出一条 `table_cell` 未授权变化，`result.json` 为 `partial`。不要修改随包原始示例来执行负例。

## 人工目检

打开 `output/main.tex`，确认只改变 `\beta` 与指定单元格；对照 `semantic_report.md` 检查两项原因和来源，再阅读 `preview_inspection.md` 核对真实编译后的公式、表格和引用。语义 PASS、编译成功和科学真实性是三个不同判断。
