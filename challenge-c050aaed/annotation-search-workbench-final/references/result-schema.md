# result.json 与证据合同

## 核心记录

`search_report.json.questions[]` 每题包含：

- `question_id/query/mode/fields/filters`；
- `query_plan` 与同义扩展、`tried_forms`；
- `hits[]`：document_id、相对 path、source_path、sha256、field、field_scores、matched_terms、score、snippet_id、snippet、标准化定位、版本/重复信息；
- `suppressed_hits[]`：匹配但被过滤的候选及具体原因；
- `retrieval_status` 为 hits/zero_hits，零命中另有 `broadening`；
- Agent 定稿的 `status`（supported/unanswered）、`answer`、`evidence[]`。

`search_report.json` 还有 `annotations[]`、`knowledge_cards[]`、`annotation_issues[]`、`limits[]` 与 `search_policy`。`annotation_issues` 是 `needs_review` 轨迹，不是构建失败列表。`coverage_matrix[]` 对每题给 visible_hits、suppressed_hits、retrieval_status、status 和 evidence_count。

`documents.jsonl` 每行一份已抽取来源文档，含全文/字段、源路径与 SHA-256、版本/重复关系及 `annotation_ids`/`knowledge_card_ids`。`annotations.jsonl` 每行含 annotation_id、来源文档/path/hash、声明的 source hash 与核对状态、类型/颜色/标签、quote、note、container_pointer 和 locator（status、extracted_body 字符偏移/行列、标准化范围、JSON pointer、声明 locator、hint/excerpt）。未抽取来源的批注 `source_document` 可为 null。`knowledge_cards.jsonl` 每行以 card_id 回链 annotation_id 及同一 path/hash/quote/locator；`unresolved`/`mismatch`/`source_not_extracted` 只是审阅警告，记录与卡片保留。

`index_manifest.json` 对 documents/index/annotations/knowledge_cards 给 SHA-256；`change_records.jsonl` 以 `sequence`、`previous_hash`、`event_hash` 封链。`result.json` 的 `change_records`（若合同/默认上下文包含）应与文件一致；build 与 finalize 的 `metadata.change_chain` 在合同选择 metadata 时给出 `{valid, events, head_event_hash, problems}`。独立复算时对去掉三个封装字段后的对象补回正确 sequence/previous_hash，按 canonical JSON（`ensure_ascii=False, sort_keys=True, separators=(",",":")`）UTF-8 编码后取 SHA-256。

## 动态 output_contract

`case.output_contract` 支持：

1. object：每个 key 都是结果字段，value 是嵌套结构/类型提示，不把提示文字当运行事实；
2. list of strings：每项是顶层字段名；
3. list of objects：每项以 `field` 或 `name` 指定顶层字段，可选 `value`/`template` 提供结构。

无合同时装配默认完整上下文。`case_id` 总从 case 实际 `case_id`（兼容 `id`）写入。已知字段从真实上下文填：status、summary、results/answers、sources/documents/files、coverage、change_records、annotations、knowledge_cards/cards、failures/skipped、limits/uncertainties、duplicates、version relations、artifacts、manifest/report、metadata 和 extraction。未识别的空字段保持 `null`、`[]` 或 `{}`，不根据名称编内容。

若提供 result draft，显式标量、嵌套对象、list 和额外 key 保留；合同缺失字段才由运行上下文补齐。草稿作者因此必须保证其状态诚实，不能用 draft 把失败伪装为 complete。重复 finalize 若要保持逐字节稳定，应传同一份 answers 与 result-draft；未传 draft 时会按合同重建，不会猜测旧草稿值。

finalize 前验证 manifest 中 documents/index/annotations/knowledge_cards 的制品哈希；篡改后拒绝定稿。这是“输出是否仍是 build 的那个文件”的完整性检查，不会因为某条批注 locator 为 `unresolved`、来源 hash 为 `mismatch` 或来源未抽取而阻断定稿；这些仍是 warning/partial 原因。

## 答案证据约束

Agent answers 是独立 JSON/JSONL，不由搜索器生成。supported 必须有非空 answer 和至少一个**本题可见 hit** 的 snippet_id；定稿器从 hit 复制 path/hash/field/snippet/locator 以及 `annotation_ids` / `knowledge_card_ids`，防止答案文件伪造证据细节。关键回链对象在同次运行的 `annotations.jsonl`、`knowledge_cards.jsonl` 和 `result.json` 顶层（若合同包含）可查。unanswered 不允许挂 supporting evidence，可写未答原因。脚本验证的是引用存在性，不声称自动验证语义。

总体 `complete` 仅用于无限制且所有问题 supported；其余为 partial。零命中、PDF 跳过/失败、无问题、未答均进入 limits 或明确状态。所有路径在 result 的 artifacts 中使用输出目录相对路径，source_path 提供复核用实际绝对来源。
