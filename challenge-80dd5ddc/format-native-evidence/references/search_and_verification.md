# 字段感知检索与一键验证产物

## 1. 检索边界

`evidence_search.py` 是确定性候选发现工具，不是语义答案器。schema 1.1 保留原有 `--query`、`--limit`、`--path-contains`、`--format` 和 `--output`，新增输出均为解释性字段，不改变原生 locator、evidence ID 或引文审计规则。

检索只尝试以下形式，不做同义词、嵌入、推测实体或隐藏查询扩展：

1. `literal`：原始查询字符串；
2. `casefolded`：Unicode 大小写折叠形式；
3. `whitespace_normalized_casefolded`：折叠连续空白后再大小写折叠；
4. `lexical_tokens`：确定性的英文/数字/下划线 token 与逐字 CJK token。

这些形式逐项记录在每个 `searches[*].tried_forms`。归一化只帮助发现候选，最终 quote 仍必须是索引 `text` 的精确非空白子串。

## 2. 原生字段候选

| 格式 | 参与匹配的显式字段 | `matched_fields.kind` |
|---|---|---|
| JSON / JSONL | 完整 RFC 6901 Pointer、解码后的非数组字段名 | `json_pointer`、`json_field` |
| CSV / TSV | 当前列的表头 | `column_header` |
| XLSX | 工作表名、单元格地址 | `sheet`、`cell` |
| Markdown | 标题上下文、当前标题 | `heading_context`、`heading` |
| TXT / PDF / DOCX | 无额外字段；仍检索抽取正文 | — |

例如查询 `administrative_note` 可以因 JSON 字段名命中而返回 pointer `/administrative_note` 对应的值。此时 `match.literal_substring` 可以为 false，而 `match.matched_fields` 会列出字段、原值、匹配类型和分数。引用时必须从返回的 `text` 复制实际原文，不能把字段名当作值原文。

## 3. 搜索报告字段

- 顶层 `schema_version: "1.1"`、`method`、`matching_policy`、`semantic_answer_claimed: false`；
- `index_sha256`、`index_case_id`：绑定实际索引；
- `searches[*].scope`：`path_contains`、允许格式和过滤后的 `eligible_units`；
- `tried_forms`：上述四种实际形式；
- `status`、`result_count`、`total_matching_units`、`results`、`message`；
- 每个结果的 `score_components`：精确子串、大小写折叠子串、空白归一化子串、正文 token 覆盖/频率、最佳原生字段分数；
- `match.exact_substring`、`literal_substring`、`whitespace_normalized_substring`、`matched_tokens`、`token_coverage`、`matched_fields`。

分数只用于当前词法候选排序，不是置信度或语义支持概率。`status: empty` 和 `results: []` 是保留检索范围的诚实无命中，不是进程错误。

## 4. `selfcheck.py` 的验证范围

```bash
python3 scripts/selfcheck.py --root /tmp/format-native-evidence-selfcheck
```

自检调用真实 CLI，不在进程内伪造退出码。它覆盖：

- TXT、Markdown、CSV、TSV、JSON、JSONL、NDJSON、真实最小 DOCX/XLSX 的索引与逐格式引文正例；
- 本机有 `pdftotext` 时的真实文本 PDF 页/段定位；没有时检查 `tool_unavailable` 和限制记录；
- JSON 字段、XLSX 单元格、空白归一化检索以及确定无命中；
- 篡改 quote、纯空白 quote、大小写/空白改写；
- 陈旧 SHA-256 与恢复原字节后的复审；
- 合规缺证、空白检索范围、缺证状态与引文冲突；
- 单文件 JSON 错误、JSONL 单行错误和其他文件继续处理。

## 5. `verification_summary.json`

摘要字段如下：

| 字段 | 含义 |
|---|---|
| `status` | 所有用例符合预期为 `pass`，否则 `fail` |
| `started_at` / `elapsed_seconds` | 实际开始时间与总耗时 |
| `python` / `pdftotext` | 实际解释器版本与工具路径或 null |
| `cases` | 每例命令、实际/预期退出码、状态、耗时、日志和产物存在性 |
| `coverage_format_matrix` | 各格式是否索引、是否验证引文、实际路径和 locator |
| `metrics` | 用例数、材料/单元/错误/重复组数、有效引文数、空检索与 PDF 指标 |
| `artifacts` | 已声明产物的存在性、大小和 SHA-256 |
| `failed_cases` / `limitations` | 失败项与未覆盖边界 |
| `logs` | 保留下来的真实日志清单 |

`coverage_format_matrix.pdf.citation_validated` 固定为 false：PDF 自检只验证抽取和页/段定位，不把它混入九格式答案正例。NDJSON 与 JSONL 在矩阵中分行，但二者都保留原生 `format: jsonl`，由文件扩展名和 locator 区分覆盖。

自检返回 0/1/2 分别表示全部通过、断言或预期退出码失败、安全参数/初始化失败。所有数据均为 SYNTHETIC，摘要不包含官方成绩、语义金标准或科学真实性结论。
