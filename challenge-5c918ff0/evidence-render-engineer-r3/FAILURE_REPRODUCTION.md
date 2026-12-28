# Failure reproduction and repair evidence

以下均为本地合成测试中真实出现并修复的失败，不是官方评分结果。

1. **初始测试错误期待未列入契约的字段。** `provenance` 与 `report_html` 已在脚本中实现，但测试 case 没声明，因而不应出现在 result 顶层。修复测试契约而不是放宽输出契约；未知语义必须保持 unknown。
2. **只检查记录来源会漏掉“有记录、没查询”。** 新增独立 query coverage，从 ledger 收集数据库并对比 required_sources。回归 `test_missing_database_in_query_ledger_is_reported` 验证 Europe PMC/publisher 缺口被明确列出。
3. **只验证 pointer 可解析不足以验证证据内容。** 增加 target DOI/title 对比与 scalar `expected_value` 精确核对。`test_pointer_content_disagreement_is_error` 和 `test_scalar_expected_value_is_checked` 先真实失败再修复。
4. **稳定 ID 必须跨重排保持。** `test_stable_id_survives_reordering` 验证插入 R0 后 R1 的 evidence ID 不变；annotation 不可按数组位置错绑。
5. **动态 HTML 必须转义。** 合成标题 `<script>alert(1)</script>` 在报告中必须变为转义文本，回归已通过。

r2 最终回归 14/14 通过。合成例真实生成 3 cards、4 verified pointers、0 QC errors、exit 0；两个独立输出目录 `diff -qr` 无差异。HTML/Markdown/JSON 已目检。
6. **失败查询不能算成功覆盖。** 最终复核新增 timeout/quota_exhausted 处理：记录 query_failure，且不计入 query_sources。新增回归后共 14 项。

## r3 failure-first checks

以下三项先在未修改的 r2 实现上运行，预期全部失败；它们只收紧既有 provenance/QC 语义，不新增检索、去重或报告功能。

1. `test_pointer_and_escape_helpers`：JSON Pointer 数组索引不得接受前导零或负数，`~` 后只能是 `0` 或 `1`。旧实现会把 `/items/00`、`/items/-1` 当作合法索引，并接受非法 `~2` 转义。
2. `test_expected_value_requires_same_json_type`：JSON `true` 不得与 JSON `1` 因 Python 的 `True == 1` 而被视为相同。旧实现会错误地验证通过。
3. `test_duplicate_record_key_and_evidence_id_are_qc_errors`：重复 record key 会产生歧义 annotation 绑定；完全重复记录还会生成重复 HTML 深链。旧实现不报告这两类 QC error。

复现命令：

```bash
PYTHONDONTWRITEBYTECODE=1 python3 -B -m unittest discover -s tests -v
```

修复后 r3 回归 16/16 通过；两个独立 work/output 目录再次逐字节一致。
