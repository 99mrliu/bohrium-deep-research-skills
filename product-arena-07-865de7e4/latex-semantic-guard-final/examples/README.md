# 合成示例：LaTeX 科学对象守恒

本目录全部内容均为**合成示例**，不是正式测试案例、真实科研数据或平台评分结果。

## 端到端运行

从 `examples/` 执行结构审计：

```bash
python3 ../scripts/semantic_guard.py \
  --original input/original.tex --revised input/revised.tex \
  --intent input/intent.json --case input/case.json \
  --output output --note "Synthetic example; not an official case result"
```

预期退出码 `0`、结构 `PASS`，但 `result.json` 为 `partial`。真实编译修订稿：

```bash
python3 ../scripts/latex_compile.py \
  --project input/revised.tex --work ../../_runtime/work \
  --output output --engine auto --max-passes 4
```

预期退出码 `0`，回执 `status=complete`、`converged=true`、两轮成功。工具可用时生成 `main.pdf` 与 `preview.png`；这些二进制仅用于本地目检，不属于提交资源。确认公式、表格和引用正常后，补全 `output/preview_inspection.md`，再运行：

```bash
python3 ../scripts/semantic_guard.py \
  --original input/original.tex --revised input/revised.tex \
  --intent input/intent.json --case input/case.json \
  --output output --compile-status passed --compile-evidence build_receipt.json \
  --note "Synthetic example; not an official case result"
```

此时 `result.json` 才为 `complete`。回执校验会核对 schema、源码哈希、两轮返回码、辅助文件收敛、PDF 与文本日志；不能仅凭参数自称成功。

随包 `output/` 保存上述流程的**文本**结果：可编辑 `main.tex`、语义报告、修改记录、编译回执/报告/日志、目检记录和契约完整结果。PDF、PNG 与工作副本不随包。

## 负例自测

```bash
cd ..
python3 -m unittest discover -s tests -v
```

9 项回归覆盖：伪造编译回执不得 complete、缺失回执不得 complete、未声明行内公式必须返回 3、精确声明行内公式应通过、重复标签失败、声明未发生失败、断引失败、多文件跨文件引用与工程交付、语义产物逐字节确定性。测试在临时目录运行，不修改随包示例。

## 人工目检

打开本地生成的 `preview.png`，确认 `y=2x+1`、`α+γ=1`、编号 (1)、表格 0.43/0.50 和三线表版式正常，无 `??` 或裁切。对照 `semantic_report.md` 检查两项授权来源，再阅读 `preview_inspection.md`。语义 PASS、编译成功和科学真实性是三个不同判断。
