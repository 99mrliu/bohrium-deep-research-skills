# 计划 Schema（manuscript-contract-plan/v1）

计划是 Agent 可编辑的 UTF-8 JSON。初始化器生成 `draft`；Agent 读完任务、填入真实安排并实际写作后改为 `ready`。除 `output_contract` 快照外，不得假定任何学科、期刊或官方案例有固定内容。若原契约使用通用字段 `deliverables`、`required_sections`、`required_declarations`、`citation_style`（含 numeric）或 `requires_binary_preview=true`，验收器还会核对这些要求没有在计划编辑中被删除。

## 顶层字段

| 字段 | 类型与要求 |
| --- | --- |
| `schema_version` | 固定为 `manuscript-contract-plan/v1`。 |
| `status` | `draft` 或 `ready`；只有 `ready` 可能完整通过。 |
| `case_id` | 与 case.json 完全一致。 |
| `task_path` | 任务来源说明；验收器还会独立读取 `--task`。 |
| `task_summary` | Agent 对当前实际任务的非空概括。 |
| `output_contract` | 原契约深拷贝；验收时逐值比较，不得改写。 |
| `plan_notes` | 可选执行说明，不代替任何结构字段。 |
| `artifacts` | 非空产物数组，见下表。 |
| `figures`、`tables` | 图表声明数组；每项含 `artifact`、`label`。 |
| `numeric_references` | 数字引用规则数组；无数字引用时为空数组。 |
| `bilingual` | 双语文件对与术语保持配置。 |
| `previews` | PDF/PNG 预览到可编辑 artifact 的映射。 |
| `manual_review` | 人工目检状态，不是自动视觉判断。 |
| `contract_values` | 当前任务编译后的实际值，至少覆盖原契约每个顶层键。 |
| `sources` | 数字参考文献书目对应：`{"id": 1, "text": "..."}`；不是证据台账。 |
| `uncertainty` | 数组；诚实记录内容或适用边界，非空本身不导致 partial。 |
| `delivery_gaps` | 数组；任何非空缺口都导致 partial。 |
| `change_log` | 非空数组；字符串或含非空 `summary` 的对象。 |

## artifacts

每项包含：

- `id`：计划内唯一字符串，供图表、引用、双语和预览映射使用。
- `path`：相对输出目录的路径；禁止绝对路径、`..` 和解析后越界。
- `role`：建议 `primary` 或 `secondary`。
- `required`：布尔值。必需文件缺失会失败；可选文件缺失不会仅因此失败。
- `media_type`：Markdown 用 `text/markdown`，JSON 用 `application/json`。
- `language`：如 `zh-CN`、`en-US`，用于人读计划；不声称自动识别语言。
- `min_words`、`max_words`：必需 Markdown 必须提供有效上下限。中文字符逐字计数，拉丁字母/数字连续串逐词计数，围栏代码不计；标题、图注、声明、参考文献计入。
- `require_single_h1`：默认 true。
- `required_headings`：精确 ATX 标题文本数组，如 `摘要`，不带 `#`。
- `required_declarations`：精确标题数组；每个标题下必须有非空且无显式未完成标记的正文。

Markdown 解析忽略围栏代码中的标题。显式未完成标记包括独立英文 TODO、TBD、FIXME、XXX、PLACEHOLDER、LOREM IPSUM，以及 `待补`、`待填写`、`此处插入`、`【占位】`、`[占位]`、`<占位>`、`【缺失】`、`[[MISSING]]` 等。正常讨论不确定性不会仅因词语“局限”而失败。

## 图表与数字引用

图表项示例：

```json
{"artifact": "manuscript-zh", "label": "图1"}
```

标签必须在对应 Markdown 中恰好有一行非空注释，行首形如 `图1 图注正文`、`表1：表注正文`，并在其他正文行至少出现一次。围栏代码中的标签不算。

数字引用项示例：

```json
{
  "artifact": "manuscript-zh",
  "reference_heading": "参考文献",
  "continuous": true,
  "require_first_appearance_order": true,
  "min_references": 1
}
```

正文支持 `[1]`、`[1,2]`、`[1，2]`、`[1-3]`。参考文献节条目形如 `[1] 书目文本`。默认要求参考文献按 1..N 排序且无重复，正文引用集合与条目集合完全一致，首次出现顺序为 1..N。每个编号还必须在 `sources` 中有同号书目文本；该对应不判断来源是否支持论断。

## 双语与结构化产物

```json
{
  "enabled": true,
  "pairs": [{"source": "manuscript-zh", "target": "summary-en"}],
  "retain_terms": [
    {"source": "输出契约", "target": "output contract"}
  ]
}
```

启用后至少有一对文件和一个术语。默认所有术语应用到第一对文件；多文件对可在术语中加入 `source_artifact`、`target_artifact`。检查只验证指定字符串存在，不宣称全篇语义等价。若交付结构化 JSON，将其列入 `artifacts` 并使用 `application/json`，验收器会真实解析。

## 预览与目检

```json
{
  "source_artifact": "editable-diagram",
  "path": "previews/figure-1.png",
  "format": "png",
  "required": true
}
```

`format` 只能是实际检测到的 `pdf` 或 `png`。PDF 必须以 `%PDF-` 开头，PNG 必须以标准八字节签名开头，文件还必须非空。Office/独立图示后缀（如 docx、pptx、xlsx、odt、svg、drawio、mmd、puml、dot、gv）会强制要求一个有效预览映射。此检查不验证文件内部完整性，更不验证视觉外观。

`manual_review.status` 可为 `pending`、`passed`、`failed`、`not_required`。有预览或 Office/图示 artifact 时，只有 `passed` 且 `reviewer`、`notes` 非空才可能完整；无预览时用 `not_required`，或如实记录已经完成的 `passed`。

## result.json 与退出码

装配结果递归保留原 `output_contract` 的全部字段与嵌套键，并以 `contract_values` 的实际值替换字段说明；任何缺失、null、空字符串或 `PENDING` 叶值都会触发 partial，结果中保留 `PENDING`。`case_id` 始终取真实案例标识。结果另含顶层 `status`、`partial`、`sources`、`uncertainty`、`change_log` 与 `_delivery`，并生成 `delivery_report.md` 汇总失败原因和产物状态。`_delivery.status` 只能是 `complete` 或 `partial`。strict 模式遇 partial 返回 1；非 strict 模式完成验收运行返回 0；输入案例或结果写入等操作错误返回 2。
