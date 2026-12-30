# 变更意图、语义审计与编译回执协议

## 1. intent.json

```json
{
  "allowed_changes": [
    {
      "kind": "math",
      "before": "\\alpha + \\beta = 1\\label{eq:relation}",
      "after": "\\alpha + \\gamma = 1\\label{eq:relation}",
      "reason": "任务要求修正第二项符号",
      "source": "task.md:L8"
    },
    {
      "kind": "table_cell",
      "before": "0.42",
      "after": "0.43",
      "reason": "依据给定勘误表修正单元格",
      "source": "materials/corrections.csv:L3"
    },
    {
      "kind": "inline_math",
      "before": "$y=2x+1$",
      "after": "$y=3x+1$",
      "reason": "依据材料修正行内关系",
      "source": "task.md:L9"
    }
  ]
}
```

`kind` 可取：

- 科学对象：`math`、`inline_math`、`table_cell`、`table_layout`、`caption`、`number`。
- 结构/引用：`label`、`reference`、`citation`、`environment`、`documentclass`、`package`、`bibliography_style`、`bib_entry`。
- 工程文件：`source_file`（`.tex`/`.bib` 增删，值为相对路径）、`asset`（其他配套文件哈希变化）。

删除时 `after` 为 `null`，新增时 `before` 为 `null`。集合类变化（文档类、宏包、标签、引用、环境）当前以“删除 + 新增”两项表示；正文数值替换也要声明删除和新增。行内公式可写 `$...$`、`\(...\)` 或 `\[...\]`，匹配时去除定界符。

`math`、`inline_math`、`table_cell`、`table_layout`、`caption` 和 `bib_entry` 按规范化值匹配；每次出现消耗一条授权，重复对象不能用一条授权无限放行。授权未发生也会使审计失败，以防漏改。`source` 必须回到实际任务或材料；intent 是范围声明，不是科学证据，不得使用 `"before":"*"` 批量放行。

## 2. 对象提取与规范化

- 排除未转义 `%` 后的注释。
- 块级公式覆盖 `equation`、`align`、`gather`、`multline`、`eqnarray`、`displaymath` 及星号环境；去除空白与纯展示命令，保留符号、上下标、正斜体和对齐结构。
- 行内公式覆盖 `$...$`、`\(...\)`、`\[...\]`，与块级公式分开序列比较。
- 表格覆盖 `tabular`、`tabular*`、`tabularx`、`longtable`、`array`；按未转义 `\\` 分行、`&` 分列，并单独保护列规格（如 `{p{2.2cm}cc}`）。题注作为 `caption` 对象保护。
- 标签与引用来自 `\label`、`\ref`、`\eqref`、`\autoref`、`\cref` 等；`\cref{sec:a,sec:b}` 等多键引用逐项核对。重复标签及不存在标签的引用使审计失败。
- 引用键覆盖常见 `\cite`、natbib 与 biblatex 命令；工程含 `.bib` 时，正文引用键必须存在于文献条目键集合中。BibTeX 条目同时接受 `@entry{key,...}` 与 `@entry(key,...)`。脚本不联网验证文献真实性。
- 文档类、宏包和参考文献样式作为模板指令保护；`.bib` 条目按完整条目保护，工程源文件增删与配套资源哈希变化也必须声明。
- 公式和表格之外的正文数字按多重集合比较；环境变化须精确声明。
- `--original` 与 `--revised` 可为文件或目录。目录模式按相对路径读取全部 `.tex`，公式/表格/题注位置加文件前缀，标签/引用/文献键全工程汇总，非 TeX 配套文件原样复制到 `project/`。
- 自动生成 `source_diff.txt`、`file_manifest.json`、`review_checklist.md`。自由文本变化不会被结构审计自动放行或判定为科学正确，Agent 必须通读 diff 并补充来源。

## 3. 编译预检与回执

`latex_compile.py` 在工程副本上调用已有 Tectonic 或 latexmk，输出 schema 为 `latex-semantic-guard/build-receipt-v2` 的 `build_receipt.json`。关键字段：

- `source_tree_sha256`：对相对路径与文件内容哈希；忽略 `.git`、`__pycache__`、构建目录等非源目录。
- `engine`、`engine_version`、`engine_executable`、`platform`、`passes[].command/returncode/state_sha256`。
- `preflight.status`：模板必填命令、预期文档类和工程依赖闭包必须通过。`\bibliography{a,b}` 逐项检查 `.bib` 或既有 `.bbl`；`\addbibresource` 检查 `.bib`；无扩展名 `\includegraphics` 检查常见 PDF/PNG/JPEG/EPS 后缀。
- `converged`：至少两轮返回 0，且辅助文件哈希与上一轮相同。
- `pdf_present`、`undefined_references`、`undefined_citations`、`fatal_diagnostics`、`status`。
- `artifact_sha256`：绑定 PDF、日志、stdout/stderr、构建报告、环境清单、诊断和目检记录。

配套文本产物：

- `build_report.json` / `build_report.md`：状态、轮数、收敛、预检和诊断摘要。
- `diagnostics.json`：所有可解析错误、首个根因、文件/行号和级联错误计数。
- `environment.json`：引擎/渲染器版本、平台、源码哈希、类/宏包解析路径与版本。
- `build.log.txt`、`build_stdout.txt`、`build_stderr.txt`：真实运行文本证据。
- `preview_inspection.md`；工具可用时另有运行时 `preview.png`。

审计器验证回执相对路径、schema、源码树哈希、两轮成功、收敛、预检、PDF/引用闭包、报告一致性及全部产物哈希。任一条件不满足则 `compilation.status=failed`、整体 `partial`。回执仍须由 Agent 如实生成；不能用文本编辑器伪造产物。

## 4. result.json 与 PASS 边界

脚本从 `case.json` 的 `output_contract` 对象键或列表字段创建结果，先填 `PENDING`，再填充已知别名：主稿/工程路径、审计路径、构建回执路径、修改记录、来源、不确定性、状态等。非标准字段保持 `PENDING`，Agent 必须用 `--result-supplement /app/work/result_supplement.json` 提供真实值，例如：

```json
{
  "custom_evidence": "evidence/task-specific.txt",
  "sources": [{"source": "materials/table.csv:L4", "reason": "修正表格数值"}],
  "uncertainty": ["一处单位需要作者确认"],
  "change_records": [{"kind": "prose", "location": "main.tex:L18", "reason": "按任务改写", "source": "task.md:L12"}]
}
```

supplement 不得覆盖 `case_id` 或伪造编译状态。任一契约字段为 `PENDING`/顶层 `null`，或其嵌套对象/数组中含 `PENDING` 时，整体状态保持 `partial`，并在 `output_contract_pending` 列出顶层字段。变更记录中表示新增或删除的 `before:null`/`after:null` 是合法端点，不属于待填占位。
材料缺口、冲突或必须人工确认的内容放入 supplement 的 `completion_blockers` 数组；该数组非空时整体状态强制为 `partial`，并逐项进入 `uncertainty`。

结构 PASS 与整体完成分开：只有结构通过、所有声明均发生、引用/文献闭包、编译回执验证通过且输出契约无待填字段时才写 `complete`。默认 `not-run`、显式 `failed` 和回执无效均为 `partial`。材料缺口或人工确认项存在时仍应降级。

PASS 不证明 intent 符合科学事实、自由文本无语义扭曲、宏包/模板/字体正确、复杂自定义环境被完整解析或科学内容真实。Agent 必须另行通读 diff、检查材料来源、真实编译并目检 PDF/PNG。
