# QC、输出契约与哈希门禁

## 1. Partial 优先和退出码

渲染器读取 case 与非空 output contract 后，首先写 `result.json`：`status=partial`、`contract_status=initialized`，每个契约字段均为：

```json
{"status":"unknown","value":null,"reason":"Run initialized; field is not yet resolved.","mapping":null}
```

只有全部门禁评估后才写最终状态。

| exit | result.status | 含义 |
|---|---|---|
| 0 | `complete` | 渲染完成；所有原 output contract 字段 resolved，无 severity=error。允许 warning 和显式 pending。 |
| 2 | `partial` | 至少一个 QC error，或字段 unknown/partial；可用产物仍保留。 |
| 3 | `partial` + `contract_status=failed` | case/JSON、output contract、映射结构、路径或写入等使运行契约无法执行。尽量保留 failure result/QC。 |

“complete”仅描述本地渲染和 QC 契约，不表示人工筛选全部完成、检索穷尽或身份正确。warning 包括未提供 merged identity、pending 项缺少人工理由、title/case_id unknown 等；error 包括阻断复核或契约的缺口。

## 2. 卡片 QC

每张卡在 HTML、Markdown 与 evidence cards 中显示决定、筛选理由、相关性依据和 provenance。

- include/exclude 未提供 screening 或 relevance reason：error。
- pending 未提供人工理由：warning；界面仍显示“等待筛选”或 MISSING 文本。
- 无 provenance：`missing_provenance` error。
- source 未提供：`missing_source` error；未注册：`dangling_source` error。
- query 未提供：`missing_query` error；未注册：`dangling_query` error；query 注册的 source 与卡片 source 不同：`query_source_mismatch` error。
- raw locator 未提供：`missing_raw_locator` error；文件不在已加载 input 或 JSON Pointer 不可解析：`dangling_raw_locator` error；路径逃逸：exit 3。source 注册 snapshots/raw adapter origins 不含 locator 文件：`source_locator_mismatch` error，locator 不得 verified。
- query 以 `(source_id,query_id)` 注册；跨 source 同 qid 合法，同 key 文本冲突：`query_registration_conflict` error。缺少 raw query metadata 时不猜测唯一全局 query。
- 非法 screening/annotation decision、annotation 非唯一匹配、自动 ID annotation 无持久 fingerprint 核对、重复输入 evidence_id：error。
- 多个可能 active state files 未选择：`ambiguous_active_materials` error，active cards 为空且运行 partial。
- 无 merged identity：`merged_identity_absent` warning，并在每张卡明示 `not_performed_no_merged_identity`。
- 无可渲染记录：`no_evidence_records` error。

`qc_manifest.checks` 独立列出 `dangling_query_references`、`dangling_source_references`、`dangling_raw_locators`、`source_locator_associations`、`missing_provenance` 和 `contract_fields`。缺失 source/query/locator 也保留在总 `issues`，不会因为不是 dangling 而被忽略。

## 3. Review queue

每个 pending 卡片进入 queue；每个带 card-level error 的卡片也进入 queue，即使决定已经 include/exclude。每项有 evidence_id、identity_id、title、reasons 和 HTML deep link。无 evidence_id 的全局 error 放入 `global_qc_items`。`item_count` 是两者之和。

warning-only pending 可存在于 complete run 的 queue；这表示渲染完成但人工筛选未完成，不是隐瞒。

## 4. Output contract 提取

以下来源按可用性读取：

1. `case.json.output_contract`；
2. 若 case 未内嵌，则同目录 `output_contract.json`。

contract 可以是字段数组、字段对象、`{"fields": ...}`，或带 `properties` 对象的 JSON-Schema 形字段声明。数组项为字段名字符串，或含 `name/field/key/id` 的对象。任何非法 item、缺失、空或重复 contract 都是 exit 3，不会跳过坏 item 后继续。

`result.json` 固定含 `case_id/status/sources/uncertainty/change_log/output_contract`。每个原字段在 `output_contract` 中有：

```json
{
  "status": "resolved | partial | unknown",
  "value": "实际 JSON 值或 null",
  "reason": "unknown/partial 的原因，否则 null",
  "mapping": "实际映射或 null"
}
```

非保留字段也写到 result 顶层；unknown 顶层值仍是含 reason 的 explicit unknown 对象。保留运行字段由渲染器权威值占据，不能被自定义 map 覆盖。

## 5. Contract map

映射可从 `case.contract_map`、`output_contract.contract_map/field_map`、字段 spec 的 `map/mapping`，或独立 `contract_map.json` 提供。`--contract-map` 显式指定独立文件；独立文件优先级最高。字段优先级为：独立 map / case map 中的字段、字段 spec map、默认 alias；无规则则 explicit unknown，而非猜测。

内置 alias：

- `case_id`、`status`（`run_status` 同义）、`sources`、`queries`、`uncertainty`、`change_log`；
- `evidence_cards`（candidates/records/results/papers/literature 同义）与 `evidence_cards_document`；
- `review_queue`（queue items）与 `review_queue_document`；
- `coverage`（counts/coverage_summary 同义）、`qc_issues`；
- `render_manifest_name`、`qc_manifest_name`、`evidence_html_name`、`evidence_markdown_name`；
- `process_ledger`/`process_ledger_document`（完整 ledger）、`process_ledger_name`（产物文件名）。

字符串 `/...` 是对整个 context 的 JSON Pointer。`artifact:evidence_cards.json` 等 artifact map 返回经过允许列表检查的产物文件名，而不是伪称已经上传。

对象 map：

```json
{
  "field_name": {"source": "evidence_cards_document", "path": "/cards"},
  "other_field": {"literal": "fixed contract label"}
}
```

`source` 可为内置 context alias，或 `evidence_cards.json`、`review_queue.json`、`render_manifest.json`、`qc_manifest.json`、`process_ledger.json` 的文件形 alias。`path/pointer` 为 JSON Pointer。无 source/literal 或未知 alias 会使该字段 unknown 并产生 QC error；map 本身不是对象则是 contract failure。

`partial` 表示已有实际值但基础证据存在 QC error。是否 evidence-derived 由解析 mapping 的 source（alias、artifact 或 context pointer）判断，绝不按字段名；因此自定义字段映射到 `evidence_cards_document` 也会 partial，而名叫 `records` 的 literal 不会。`no_evidence_records` 使所有 evidence-derived 字段 partial。`unknown` 表示无法映射或无值。二者均使 run partial。`run_status` 在最终状态计算后同步，partial run 中其 resolution 也为 partial。

## 6. SHA-256 范围与循环规避

- `render_manifest.input_sha256`：所有发现的输入 JSON、实际存在的 task.md、显式 annotations；含 bytes 与 sha256。
- `render_manifest.output_sha256`：HTML、Markdown、cards、SVG、review queue、process ledger 六个主产物。
- `qc_manifest.output_sha256`：六个主产物加 render manifest。
- `result.artifacts`：六个主产物加 render manifest、QC manifest。
- `work/run_state.result_sha256`：最终 result.json。

manifest 不包含自身或递归包含下游 result，以免自哈希循环。验证时按各文件声明的范围重算，不要假设某个 manifest 包含所有其他文件。输出覆盖后旧 hash 失效，必须完整重渲染。

## 7. 失败处理与限制

- JSON 非 UTF-8、 malformed JSON、缺失 case/output contract、非法 contract item、预算超限、locator 逃逸 input root、输出不可写：exit 3，不声称 complete；failure `run_state.json` 仍写最终 failure result 的 `result_sha256`。
- 可适配但 provenance/理由/引用缺失：exit 2，视图和 QC 保留。
- 空 raw result 是零张卡，并产生 `no_evidence_records` error，不补造文献。
- 科学有效性、身份评分、远程覆盖、全球新颖性、全文/引用/权限状态不在本地渲染 QC 的证明范围内。
