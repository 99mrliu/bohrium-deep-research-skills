# result.json 与证据合同

## 核心记录

`search_report.json.questions[]` 每题包含：

- `question_id/query/mode/fields/filters`；
- `query_plan` 与同义扩展、`tried_forms`；
- `hits[]`：document_id、相对 path、source_path、sha256、field、field_scores、全字段 `matched_terms`、最佳片段 `snippet_matched_terms`、score、`score_explanation`、snippet_id、snippet、标准化定位、版本/重复信息；
- `suppressed_hits[]`：匹配但被过滤的候选及具体原因，也保留 field_scores 与 score_explanation，便于审计被策略隐藏的候选；
- `retrieval_status` 为 hits/zero_hits，零命中另有 `broadening`；
- Agent 定稿的 `status`（supported/unanswered）、`answer`、`evidence[]`。

`coverage_matrix[]` 对每题给 visible_hits、suppressed_hits、retrieval_status、status 和 evidence_count。`documents.jsonl` 每行一份真实来源文档；`index_manifest.json` 对 documents/index/search_report 给 SHA-256（另有 `search_report_sha256`），finalize 成功重写报告后同步更新报告哈希；`change_records.jsonl` 以稳定 sequence 记录 build、检索、源不变验证和定稿。

## 动态 output_contract

`case.output_contract` 支持：

1. object：每个 key 都是结果字段，value 是嵌套结构/类型提示，不把提示文字当运行事实；
2. list of strings：每项是顶层字段名；
3. list of objects：每项以 `field` 或 `name` 指定顶层字段，可选 `value`/`template` 提供结构。

无合同时装配默认完整上下文。`case_id` 总从 case 实际 `case_id`（兼容 `id`）写入。已知字段从真实上下文填：status、summary、results/answers、sources/documents/files、coverage、change_records、failures/skipped、limits/uncertainties、duplicates、version relations、artifacts、manifest/report、metadata 和 extraction。未识别的空字段保持 `null`、`[]` 或 `{}`，不根据名称编内容。

若提供 result draft，显式标量、嵌套对象、list 和额外 key 保留；合同缺失字段才由运行上下文补齐。草稿作者因此必须保证其状态诚实，不能用 draft 把失败伪装为 complete。finalize 前验证 manifest 中 documents/index 哈希；篡改后拒绝定稿。

## 答案证据约束

Agent answers 是独立 JSON/JSONL，不由搜索器生成。supported 必须有非空 answer 和至少一个**本题可见 hit** 的 snippet_id；定稿器从 hit 复制 path/hash/field/snippet/locator，防止答案文件伪造证据细节。unanswered 不允许挂 supporting evidence，可写未答原因。

定稿先验证 manifest 记录的 documents/index/search_report 哈希，再对每个可见 hit 核对认证 document 的 path/source_path/SHA-256/field、标准化 locator 范围、精确源切片及由 question/document/field/range/snippet 共同确定的 snippet ID。负例即使同步改写报告哈希，也无法让不一致的 snippet 正文通过。以上验证保证本地证据链一致，不声称自动验证答案语义。

总体 `complete` 仅用于无限制且所有问题 supported；其余为 partial。零命中、PDF 跳过/失败、无问题、未答均进入 limits 或明确状态。所有路径在 result 的 artifacts 中使用输出目录相对路径，source_path 提供复核用实际绝对来源。
