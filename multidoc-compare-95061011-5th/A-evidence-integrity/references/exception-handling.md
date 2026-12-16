# 异常处理与接管参考

## 总原则

先保留 `/app/work` 诊断，再写 `/app/output` 四个文件；不要用猜值换取 success。prepare 和 audit 的准备/验证错误返回 2，成功返回 0。返回 2 时仍应存在 partial 结果；修复指定输入后重跑，不直接手改 result.json 掩盖错误。完整但 noncomparable 是有效科学结果，可 success。

## 来源发现与身份

| 情况/诊断 | 处理 |
|---|---|
| `missing_input`、`declaration_read_failed` | 修复 workorder/case 路径、UTF-8 或 JSON；不要改用文件名猜 ID。 |
| `unbound_files_present` | 为每个实际论文添加精确 source_document_id + path；不删除、不忽略未声明文件。仅题面声明的 `resources.yaml` / `environment/resources.yaml` 作为控制元数据排除，其他非论文文件仍需人工确认。 |
| `declared_files_missing` | 对照声明相对路径与实际递归文件；修正路径或补齐材料。 |
| `conflicting_ids_for_path`、`source_document_id_reused` | 回到输入声明解决一对多/多对一冲突，保留精确 ID，不能自动加后缀。 |
| `unsafe_or_unresolvable_declaration`、`symlink_source_rejected` | 使用输入目录内真实文件和安全相对路径。 |
| `unsupported_declared_file_type` / `unsupported_files` | 转为由平台提供的可读真实材料并显式声明；不安装依赖，不丢弃文件。 |
| `no_bound_source_documents` | 无可审计论文，写 partial，人工补齐声明和材料。 |

## PDF/文本抽取

- `pdftotext_not_found`：使用平台已提供的 PDF 工具环境；本 Skill 不安装软件。记录失败并 partial。
- `pdftotext_failed`、`pdftotext_timeout`、`pdf_text_not_utf8`：查看 source-audit 中对应文件，使用平台渲染/OCR接管；不能换一篇同名材料。忠实转录后按 SKILL.md 运行 `recover_source.py`，再让 Agent 使用新的 `r` 锚点填写 ledger。
- `pdf_no_text_blocks`：通常为扫描件或纯图 PDF。Agent 应渲染真实页面并 OCR；恢复成功仍须对照原页抽查，并在 uncertainty 保留 source_recovered。若仍不可读，七字段用 not_reported/unknown + 检索范围，来源抽取错误仍使 partial。
- `empty_pages`：可能是封面/空白页，也可能含图。只要内容相关，Agent 必须查看真实 PDF 页；不可因为无文本块就断言无信息。
- `text_not_utf8`、`text_no_paragraphs`：修复输入编码或提供真实 UTF-8 文本；不得猜测乱码内容。
- PDF 多栏/表格抽取顺序不理想：`pdftotext -layout` 只提供锚点文本，Agent 需对照渲染页理解栏序、表头和脚注。quote 仍须落在一个页内块中；必要时缩小 quote，不跨块拼接。

## Agent ledger 验证错误

| 错误码 | 含义与修复 |
|---|---|
| `ledger_case_id_mismatch` | ledger 的 case_id 与原 case 不完全一致。 |
| `unknown_ledger_source` / `missing_ledger_document` / `duplicate_ledger_source` | 语义记录未恰好覆盖声明论文集合。 |
| `missing_identity` / `identity_not_object` / `invalid_identity_status` | 补齐 title、DOI、version_relation；只能 reported/unknown。 |
| `unknown_has_value` / `missing_search_scope` | unknown 或 not_reported 必须 value=null 并写实际检索范围。 |
| `missing_field` / `missing_fields` | 补齐七组共同字段；unknown 不是七字段状态，文献未写用 not_reported。 |
| `invalid_field_status` / `missing_reported_value` / `not_reported_has_value` | 修正字段状态与 value 的一致性。 |
| `missing_evidence` / `evidence_not_list` / `evidence_not_object` | reported 必须至少一条完整 evidence。 |
| `unknown_evidence_source` | 引文 source 不在声明清单；恢复原精确 ID，不自动接受。 |
| `source_mismatch` | 把另一论文的 quote/paragraph 放到了当前论文；找回当前论文自己的证据。 |
| `paragraph_not_found` | 段落不属于所引 source，或源文件已改变导致锚点失效；重跑 prepare 并由 Agent 重读，不能只替换 ID。 |
| `missing_quote` / `quote_mismatch` | quote 不是该段落连续原文。复制精确连续片段；仅空白换行可归一，禁止跨段拼接。 |
| `version_relation_missing_own_evidence` | 版本声明至少需要本论文一条证据；仅凭相似标题则改 unknown。 |
| `invalid_relation_sources` / `relation_source_mismatch` / `relation_source_not_evidenced` | relation 至少两篇已声明论文，引文必须来自涉及论文且逐篇覆盖。 |
| `invalid_relation` | 只用五种 relation 状态，不把 not_comparable 当 conflicting。 |
| `missing_comparability_dimension` / `missing_comparability` | 补齐 task/metric/units/material/pollutant/budget 六项。 |
| `extra_comparability_dimension` | 比较门控只允许题目指定六维；额外信息可留在七字段语义值中，不新增门控。 |
| `invalid_comparability_status` / `comparability_scope_mismatch` / `comparability_source_not_evidenced` | 修正每维状态、完整来源列表和逐篇证据。 |

多个错误会一次列出。`source-audit.md` 的 path 是可直接定位的 ledger/corpus JSON 路径；`evidence-ledger.json` 保留相同机器可读错误。修复 Agent ledger 后重跑 audit，不需要改审计器来绕过错误。

## 输出契约与状态

- `missing_output_contract` / `invalid_output_contract`：原 case 契约缺失或不可解析，result=partial 并退出 2。
- 未识别契约键不是引文验证错误：按模板留空、记 uncertainty、status=partial；若其他验证通过则退出 0。不得为追求 success 把未知科学字段映射成猜测答案。
- 任何证据/来源验证错误：四个输出仍写，status=partial，退出 2。
- 完整检索后的 not_reported/unknown：写 uncertainty，可不阻断 success。
- `not_comparable` 或 `partially_comparable`：保留原始分行值和证据，不自动汇总；字段与引文完整时可 success。
- 脚本未处理异常：最后保障分支尝试读取原 case_id/契约，写四个简化 partial 文件，报 `audit_unhandled_error` 并退出 2。

## 人工接管检查

1. 从 prepare-report 确认所有文件已声明、哈希存在、PDF 页数合理。
2. 对 source-audit 逐条清零验证错误；抽查每篇至少一个数字、单位和结论 quote。
3. 打开真实 PDF 对应物理页，确认页内块没有因多栏/表格造成语义误读。
4. 确认标题/DOI/版本关系有证据或明确 unknown，多版本未被自动合并。
5. 确认六维各自存在，不可比数字未平均、未换算后拼接、未排名。
6. 检查 result 的 case_id、原 output_contract 全键、status、sources、uncertainty、change_records。
