# 合成示例：LaTeX 科学对象守恒与模板迁移

本目录全部内容均为**合成示例**，不是正式测试案例、真实科研数据或平台评分结果。

## 示例一：单文件公式/表格审计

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
  --intent input/intent.json --case input/case.json --output output \
  --compile-status passed --compile-evidence build_receipt.json \
  --note "Synthetic example; not an official case result"
```

此时 `result.json` 才为 `complete`。回执校验会核对 schema、源码哈希、两轮返回码、辅助文件收敛、预检、PDF、日志、环境/诊断报告及产物哈希；不能仅凭参数自称成功。

## 示例二：多文件模板迁移

`template-migration/input/original/` 与 `revised/` 含相同的本地会议类和参考文献夹具。为满足纯文本扩展名约束，夹具以 `synthconf.cls.txt` 与 `refs.bib.txt` 保存；`materialize.py` 会在新的工作目录中物化为可编译的 `.cls`/`.bib`。修订稿迁移文档类、补齐标题/作者/摘要、修正公式与表格，并调整列宽。全部内容均为合成。

```bash
cd template-migration
python3 materialize.py --work ../../_runtime/template-project
python3 ../../scripts/semantic_guard.py \
  --original ../../_runtime/template-project/original \
  --revised ../../_runtime/template-project/revised --main main.tex \
  --intent input/intent.json --case input/case.json --output output \
  --note "Synthetic template migration; not an official case result"

python3 ../../scripts/latex_compile.py \
  --project ../../_runtime/template-project/revised --main main.tex --work ../../_runtime/template-work \
  --output output --engine tectonic --max-passes 4 \
  --expected-class synthconf --require-command '\title' --require-command '\author'

python3 ../../scripts/semantic_guard.py \
  --original ../../_runtime/template-project/original \
  --revised ../../_runtime/template-project/revised --main main.tex \
  --intent input/intent.json --case input/case.json --output output \
  --compile-status passed --compile-evidence build_receipt.json \
  --note "Synthetic template migration; not an official case result"
```

预期结构审计 `PASS`、8 项授权变化、0 未授权变化、0 断引、0 重复标签、0 缺失文献键；编译两轮收敛，模板预检通过，`result.status=complete`。
随包 `template-migration/output/project/` 是文本证据副本，类/文献文件同样以 `.txt` 保存；可运行工程由 `materialize.py` 生成。

## 负例自测

```bash
cd ..
python3 -m unittest discover -s tests -v
```

28 项回归覆盖：伪造/缺失/篡改回执、未声明行内公式、精确声明行内公式、重复标签、声明未发生、断引、文献键闭包、文档类变化、表格列宽变化、源文件删除、输出契约待填与 supplement、多文件跨文件引用与工程交付、语义产物逐字节确定性。新增合成适配用例覆盖 `\bibliography{a,b}`、仅有 `.bbl` 的工程、无扩展名图形、多键 `\cref`、括号式 BibTeX、嵌套 `PENDING` 和审查清单路径。测试在临时目录运行，不修改随包示例；无 TeX 编译器时真实编译项明确跳过。

## 人工目检

- 示例一：确认 `y=2x+1`、`α+γ=1`、编号 (1)、三线表与 0.43/0.50 正常，无 `??`、裁切或缺字。
- 示例二：确认标题/作者/摘要、`α+γ=1`、编号 (1)、列宽、0.42/0.50、参考文献 [1] 和本地模板类均正常。
- 对照 `semantic_report.md`、`source_diff.txt` 和 `file_manifest.json` 检查授权来源，再阅读 `preview_inspection.md`。语义 PASS、编译成功和科学真实性是三个不同判断。
