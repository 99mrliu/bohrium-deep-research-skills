# 变更意图与语义审计协议

## 1. intent.json

```json
{
  "allowed_changes": [
    {
      "kind": "math",
      "before": "\\alpha+\\beta",
      "after": "\\alpha+\\gamma",
      "reason": "任务要求修正第二项符号",
      "source": "task.md:L8"
    },
    {
      "kind": "table_cell",
      "before": "0.42",
      "after": "0.43",
      "reason": "依据给定勘误表修正单元格",
      "source": "materials/corrections.csv:L3"
    }
  ]
}
```

`kind` 可取 `math`、`table_cell`、`number`、`label`、`reference`、`citation`、`environment`。删除时 `after` 为 `null`，新增时 `before` 为 `null`。正文数值的“替换”在审计中表示为一个删除和一个新增，因此两项都要声明。`math` 与 `table_cell` 按规范化后的旧值/新值匹配；每次出现消耗一条授权，重复对象不能用一条授权无限放行。

`source` 必须能回到 `/input/task.md` 或实际材料。意图文件是修改范围的声明，不是科学证据本身。允许某变化不代表该变化正确，仍须阅读来源。

## 2. 对象提取与规范化

- 注释从 `%` 到行尾被排除，转义的 `\%` 不作为注释起点。
- 公式覆盖 `equation`、`align`、`gather`、`multline`、`eqnarray`、`displaymath` 及星号环境。比较时去除空白和 `\left`/`\right` 等纯展示命令；保留符号、上下标、正斜体命令和对齐结构。
- 表格覆盖 `tabular`、`tabular*`、`tabularx`、`longtable`、`array`。按未转义的 `\\` 分行、未转义的 `&` 分列，生成 `T01R02C03` 一类位置标识；去除常见加粗/正体显示包装和横线命令后比较内容。
- 标签与引用分别来自 `\label` 和 `\ref`、`\eqref`、`\autoref`、`\cref` 等。重复标签及引用了不存在标签的情况直接使审计失败。
- 引用键覆盖常见 `\cite`、natbib 与 biblatex 命令。新增、删除均须声明；脚本不联网验证文献真实性。
- 公式和表格之外的数字按多重集合比较，避免同一表格变化被重复计数。
- `\begin`/`\end` 以 `begin:table`、`end:table` 等标记比较多重集合，环境新增或删除须用 `environment` 精确声明。
- `--original` 与 `--revised` 可同时指向工程目录。脚本按相对路径排序读取全部 `.tex`，公式和表格位置加文件前缀，标签/引用在全工程汇总；`--main` 指定交付入口。非 TeX 配套文件原样复制到 `project/`。

## 3. PASS 的边界

PASS 只证明：观察到的受保护对象变化均被精确声明，且未发现重复标签或未解析引用。它不证明：

1. intent 本身符合任务或科学事实；
2. 自由文本没有发生语义扭曲；
3. 宏包、模板、字体和版式正确；
4. 工程可以编译；
5. 行内 `$...$`、自定义公式环境或复杂嵌套表格被完整解析。

因此 Agent 必须另行通读 diff、检查自由文本、真实编译并目检。复杂自定义宏先展开为可审计标准环境，或在不确定性中明确覆盖缺口，不能声称全量验证。

## 4. result.json 装配

脚本从 `case.json` 的 `output_contract` 对象键或列表字段创建结果，先填 `PENDING`，再填充已知别名：`deliverable`、`change_log`、`sources`、`evidence_map`、`uncertainty`、`status` 和 `semantic_audit`。非标准字段保留为 `PENDING`，由 Agent 按任务补全。顶层始终保留 `case_id`、主产物、来源、修改记录、不确定性与状态。

结构 PASS 与整体状态分开：只有结构通过且 `--compile-status passed` 时，脚本才写 `complete`。默认 `not-run` 和显式 `failed` 均为 `partial`。`--compile-evidence` 指向实际文本回执；脚本不执行编译器，也不独立验证回执，Agent 对命令、退出码和预览记录的真实性负责。材料缺口或人工确认项存在时，Agent 仍应降级并说明原因。合成示例的 `note` 明确其非正式性质。
