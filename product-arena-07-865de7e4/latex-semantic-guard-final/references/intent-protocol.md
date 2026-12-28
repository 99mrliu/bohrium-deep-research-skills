# 变更意图、语义审计与编译回执协议

## 1. intent.json

```json
{
  "allowed_changes": [
    {
      "kind": "math",
      "before": "\\alpha + \\beta = 1",
      "after": "\\alpha + \\gamma = 1",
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

`kind` 可取 `math`、`inline_math`、`table_cell`、`number`、`label`、`reference`、`citation`、`environment`。删除时 `after` 为 `null`，新增时 `before` 为 `null`。正文数值替换表示为删除和新增，两项都要声明。行内公式可写 `$...$`、`\(...\)` 或 `\[...\]`，匹配时去除定界符。

`math`、`inline_math` 与 `table_cell` 按规范化值匹配；每次出现消耗一条授权，重复对象不能用一条授权无限放行。授权未发生也会使审计失败，以防漏改。`source` 必须回到实际任务或材料；intent 是范围声明，不是科学证据，也不得使用 `"before":"*"` 批量放行。

## 2. 对象提取与规范化

- 排除未转义 `%` 后的注释。
- 块级公式覆盖 `equation`、`align`、`gather`、`multline`、`eqnarray`、`displaymath` 及星号环境；去除空白与纯展示命令，保留符号、上下标、正斜体和对齐结构。
- 行内公式覆盖 `$...$`、`\(...\)`、`\[...\]`，与块级公式分开序列比较。
- 表格覆盖 `tabular`、`tabular*`、`tabularx`、`longtable`、`array`；按未转义 `\\` 分行、`&` 分列，生成 `T01R02C03` 一类标识，并去除常见显示包装和横线命令。
- 标签与引用来自 `\label`、`\ref`、`\eqref`、`\autoref`、`\cref` 等；重复标签及不存在标签的引用使审计失败。
- 引用键覆盖常见 `\cite`、natbib 与 biblatex 命令；脚本不联网验证文献真实性。
- 公式和表格之外的正文数字按多重集合比较；环境变化须精确声明。
- `--original` 与 `--revised` 可为文件或目录。目录模式按相对路径读取全部 `.tex`，公式/表格位置加文件前缀，标签/引用全工程汇总，非 TeX 配套文件原样复制到 `project/`。

## 3. 编译回执

`latex_compile.py` 在工程副本上调用已有 Tectonic 或 latexmk，输出 `build_receipt.json`，schema 为 `latex-semantic-guard/build-receipt-v1`。关键字段：

- `source_tree_sha256`：对相对路径与文件内容哈希；单文件即文件 SHA-256。
- `engine`、`engine_version`、`platform`、`passes[].command/returncode`。
- `converged`：至少两轮返回 0，且辅助文件哈希与上一轮相同。
- `pdf_present`、`undefined_references`、`undefined_citations`、`status`。

审计器验证回执相对路径、schema、源码树哈希、两轮成功、收敛、PDF/引用闭包，并确认 `build_report.json`、`build.log.txt`、`main.pdf` 存在。任一条件不满足则 `compilation.status=failed`、整体 `partial`。回执仍须由 Agent 如实生成；不能用文本编辑器伪造产物。

## 4. result.json 与 PASS 边界

脚本从 `case.json` 的 `output_contract` 对象键或列表字段创建结果，先填 `PENDING`，再填充已知别名：`deliverable`、`change_log`、`sources`、`evidence_map`、`uncertainty`、`status`、`semantic_audit`、`compilation`。非标准字段保留 `PENDING`，由 Agent 按任务补全。顶层始终保留 `case_id`、主产物、来源、修改记录、不确定性与状态。

结构 PASS 与整体完成分开：只有结构通过、所有声明均发生且编译回执验证通过时才写 `complete`。默认 `not-run`、显式 `failed` 和回执无效均为 `partial`。材料缺口或人工确认项存在时仍应降级。

PASS 不证明 intent 符合科学事实、自由文本无语义扭曲、宏包/模板/字体正确、复杂自定义环境被完整解析或科学内容真实。Agent 必须另行通读 diff、检查材料来源、真实编译并目检 PDF/PNG。
