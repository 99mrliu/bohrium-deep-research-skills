# 原生定位与索引结构

## 1. 设计原则

原生定位回答的是“如何回到这份资料的这个位置”，不是把所有格式伪装成同一种文本块。每个证据单元都有：

```json
{
  "evidence_id": "ev_…",
  "path": "相对输入根的材料路径",
  "sha256": "整个源文件的 SHA-256",
  "format": "原生格式",
  "locator": {"path": "…", "format": "…"},
  "text": "供精确引用的抽取文本",
  "search_context": "仅供候选检索的标题、字段或行上下文"
}
```

`evidence_id` 由相对路径、整文件 SHA-256 和规范化 locator 确定性生成。源字节变化会产生新的 ID；审计还会重新散列当前源文件，以发现引用后的变化。该 ID 不是全局内容寻址存储，也不表示语义等价或版本新旧。

所有路径使用 `/` 分隔。行、列、页、段、表格、工作表索引从 1 开始；JSON 数组下标按 RFC 6901 从 0 开始。

## 2. Inventory 与材料边界

索引只排除输入根的 `case.json` 和 `task.md` 两个材料证据入口；它们仍被分别解析到 `case.metadata`、`case.output_contract` 和 `case.task_text`。同名嵌套文件不会被这条根规则误排除。

每个常规材料文件，即使不支持或不可读，也尽可能包含：

- `path`、`kind: file`、`type`、`extension`；
- `size` 字节数；
- `permissions.mode` 与 `permissions.readable_by_current_user`；
- `read_status`：`pending`、`ok`、`permission_denied`、`read_error` 等；
- `sha256`；
- `extraction_status`：`ok`、`partial`、`empty`、`error`、`skipped`、`not_attempted`；
- 可用时的 `unit_count`、`extraction_errors`、`skip_reason`。

符号链接作为 `kind: symlink` 记录并跳过，不读取目标。特殊文件也跳过。目录扫描和 `stat` 错误进入顶层 `errors`。不支持类型仍会先计算 SHA-256，再以 `unsupported_type` 跳过抽取。

目录容器也进入 inventory，记录 `kind/type: directory`、`size: null`、权限、`read_status`、`skip_reason: directory_container` 与 `extraction_status: skipped`，并计入 `stats.directories`；目录不产生证据单元或 SHA-256。

`duplicates` 仅将整文件哈希相同的路径分组，`version_inference` 固定为 `not_attempted`。mtime 不进入版本判断。

## 3. TXT 与 Markdown

单元由空行分隔的连续非空行构成；ATX Markdown 标题另成单元并更新标题栈。

```json
{
  "format": "markdown",
  "path": "notes/policy.md",
  "line_start": 8,
  "line_end": 10,
  "heading_context": ["管理说明", "有效版本"]
}
```

- 行号相对解码后的源文本，从 1 开始，包含标题和空行对后续行号的影响。
- `heading_context` 是单元之前的 ATX 标题层级标题文本，不包括当前单元自己的标题。
- 单元内部换行保留；quote 若跨行必须包含完全相同的 `\n`。
- 使用 `utf-8-sig` 严格解码，可接受 UTF-8 BOM；其他编码和解码错误不猜测转码。

## 4. CSV 与 TSV

每个非空单元格是一个证据单元：

```json
{
  "format": "csv",
  "path": "tables/results.csv",
  "row": 4,
  "column": 2,
  "header": "reported_value",
  "line_start": 4,
  "line_end": 5,
  "is_header": false
}
```

- `row` 是 CSV 逻辑记录号，不是简单的物理行号；首行默认也是第 1 行。
- `column` 从 1 开始；`header` 来自第一逻辑行同一列，越界时为 `null`。
- `line_start`/`line_end` 是读取器报告的物理行范围，可覆盖引号内换行。
- 默认 `--csv-header always`。已知没有表头时使用 `--csv-header never`，此时仍从第 1 行建立数据单元。
- 单元格文本是 CSV 解码后的值，不包含外层 CSV 引号；quote 必须匹配该解码值。
- `search_context` 保留同一逻辑行的 `header=value` 组合，可用实体名找到另一列的值；它不会进入可引用 text。

## 5. JSON 与 RFC 6901

对象成员和数组元素递归到标量，每个字符串、数字、布尔或 null 是一个单元：

```json
{"format": "json", "path": "data/record.json", "pointer": "/records/0/value", "value_type": "number"}
```

转义规则严格为：先把 `~` 换成 `~0`，再把 `/` 换成 `~1`。根标量的 pointer 是空字符串 `""`，不是 `/`。

- 字符串单元是 JSON 解码后的字符串，不包含 JSON 语法双引号。
- 数字通过专用解析钩子保留源词形，例如 `1e3` 不提前改成其他显示形式。
- 布尔文本为 `true`/`false`，null 文本为 `null`。
- 为避免 pointer 对重复键产生歧义，含重复对象键的 JSON 报错，不静默只保留最后一项。
- 空对象/数组没有标量单元，文件会标为 `empty`。
- `search_context` 保留祖先字段名与 pointer，可用 `administrative_note` 找到 `/administrative_note`；可引用 text 仍只是标量值。

## 6. JSONL / NDJSON

每个非空物理行独立解析一个 JSON 值，再递归到标量：

```json
{
  "format": "jsonl",
  "path": "data/events.jsonl",
  "line": 12,
  "pointer": "/observation/value",
  "value_type": "string"
}
```

`line` 是物理行号，空行也参与后续计数。某行 JSON 错误记录 `jsonl_line_parse_error`，其他行继续；有错误且有可用单元时文件为 `partial`，完全无可用单元时为 `error`。

## 7. PDF

仅调用本地 `pdftotext -enc UTF-8 INPUT -`，不调用网络服务。按换页符确定页，按空行确定段：

```json
{
  "format": "pdf",
  "path": "papers/article.pdf",
  "page": 3,
  "paragraph": 2
}
```

`paragraph` 是该页非空抽取文本块的顺序号，不是排版软件内部的稳定对象 ID。单元的 `extraction_tool` 为 `pdftotext`。

- 找不到工具：`tool_unavailable`，抽取状态 `error`。
- 超时：`tool_timeout`；非零退出：`tool_error`。
- 工具成功但没有任何文本：`no_text`，抽取状态 `error`。这可能表示扫描件，也可能表示其他工具/内容问题；未做 OCR，不能写成“该 PDF 没有内容”。
- 多栏、公式、表格和阅读顺序可能不理想；关键文字需回到对应 PDF 页人工核对。

## 8. DOCX（OOXML）

直接读取 ZIP 包内 `word/document.xml`，不启动 Word、不解包到文件系统。

正文顶层段落：

```json
{"format": "docx", "path": "docs/memo.docx", "paragraph": 5}
```

表格单元格：

```json
{
  "format": "docx",
  "path": "docs/memo.docx",
  "table": 2,
  "row": 3,
  "column": 1,
  "paragraphs": [1, 2]
}
```

- 正文段落号只数 `w:body` 的直接 `w:p`，包括空段落对序号的影响。
- 表格、行、列只数主文档顶层 `w:tbl` 及其直接行/单元格，包括空项对序号的影响。
- 单元格内多个非空段落以 `\n` 连接，`paragraphs` 保留其单元格内序号。
- 文本保留 `w:t`，`w:tab` 转为制表符，`w:br`/`w:cr` 转为换行。
- 表格行的 `search_context` 保留该行单元格文本组合；每个可引用单元仍是单独单元格。
- 不覆盖页眉、页脚、脚注、尾注、批注、文本框完整顺序、修订接受规则或嵌套表格的独立坐标。

## 9. XLSX（OOXML）

读取 workbook、relationships、worksheet 和可选 sharedStrings：

```json
{
  "format": "xlsx",
  "path": "tables/results.xlsx",
  "sheet": "Experiment A",
  "sheet_index": 1,
  "cell": "B12",
  "row": 12,
  "column": 2,
  "value_type": "shared_string"
}
```

- 支持普通存储值、共享字符串、内联字符串、布尔和公式缓存值；公式存在时单元额外有 `formula`。
- 不执行公式，不用当前日期重算，不把序列数自动解释为日期，不应用数字格式或样式。
- 没有缓存值的公式单元可能无证据文本；不可据此声称单元格在 Excel 中显示为空。
- 工作表 relationship 缺失或单表 XML 错误被记录，其他工作表继续。
- 宏、外链和嵌入对象不执行、不联网解析。
- `search_context` 保留工作表名、单元格地址和同一行单元格值，支持“实体在 A 列、数值在 B 列”的候选发现。

## 10. 精确 quote 与 stale 检查

有效 quote 必须满足 Python 字符串意义上的：

```text
quote 含非空白字符且 quote in indexed_unit["text"]
```

它可以是整个单元，也可以是连续片段；不能拼接两个不连续片段。省略 locator 时审计会附加；提供 locator 时必须和索引完整对象一致。当前源文件不可读、路径越界、变成符号链接或当前 SHA-256 不同，都使引用无效。

审计计算 quote 在单元中的首个字符位置 `char_start` 与 exclusive `char_end`，并记录出现次数。草稿若提供这两个字段，必须与计算值一致。字符位置是 Python Unicode 字符串索引，不是字节偏移或屏幕坐标。

这套检查不验证：答案是否遗漏限定词、引文是否断章取义、多个引文能否共同推出结论、来源是否科学可靠。上述问题必须由 Agent 或人工另行判断。
