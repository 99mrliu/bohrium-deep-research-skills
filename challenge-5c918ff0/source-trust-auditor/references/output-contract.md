# 输出契约与 result.json

## 独立产物

| 文件 | 内容 |
|---|---|
| `candidates.json` | identity_candidates 与 candidate generation method |
| `records.json` | records、record_count、展示选择声明 |
| `coverage.json` | per-source 与 merged-record 字段存在性，分母仅限快照 |
| `source_only.json` | 只在所给一个 source_id 出现的记录 |
| `conflicts.json` | 标识符、字段和撤稿冲突 |
| `review_queue.json` | 开放的 identity/version/retraction/transitive-chain 复核项 |
| `query_ledger.json` | source、query、request、hash、状态、观察数 |
| `evidence_observations.jsonl` | 每行一条完整 observation，含逐字段 raw/origin 和 `reference_assertions` |
| `reference_graph.json` | 有向 reference assertion edges、record/content hashes、明确标识符链接及 unresolved target 节点 |
| `report.md` | 可读审计报告 |
| `import_state.json` | 内容 hash、observation/identifier aliases 和 added/changed/unchanged/not_observed |
| `result.json` | 状态、契约字段与所有产物入口 |

`/app/work/import_state.json` 是下一次运行的持久状态；`/app/output/import_state.json` 是本次交付副本。

## result 核心字段

`case_id`、`status`、`sources`、`uncertainty`、`change_log` 永远存在。`output_contract` 描述 required_fields、unresolved_fields、contract_map 和解析规则。`artifacts` 给出输出目录相对文件名；`reference_graph` 给出 assertion/unresolved 计数及入口。input root 内 `source_path` 也默认相对保存，root 外运行时输入则明确标外部路径。

为避免重复超大量证据，result 中 `records`、`candidates`、`evidence_observations` 和 `import_state` 默认是 compact count/reference；完整数组位于独立文件。若原始契约显式要求同名字段且内置解析为数组，则按契约给出数组。`records.json` 是合并记录规范载体。

`status=partial` 时，`partial_reasons` 区分输入错误、契约未解析、开放 review 和大输入 blocking 限制。`uncertainty` 包含机器可定位的 code/message/source_id。

## output_contract 提取

支持：

- 字符串数组；
- `{ "properties": {field: schema} }`；
- `{ "fields": [...] }` 或 field 对象；
- `{ "required": [...], "optional": [...] }`；
- 简单 field-to-schema 对象；`title`、`type` 等字段名会保留，只有 `$schema` 或明确 JSON Schema envelope 才把同名 key 当 metadata。

核心字段总是加入。未知字段不会用相似名称猜测，而写为：

```json
{
  "status": "unresolved",
  "field": "original_field_name",
  "reason": "No built-in value or agent contract-map entry; not guessed."
}
```

## Agent contract map

map 的 key 是原始契约字段，value 可以是点分路径：

```json
{
  "provenance_file": "artifacts.evidence_observations",
  "paper_count": "record_count"
}
```

也可用对象：

```json
{
  "merged_records": {
    "from": "records",
    "select": ["record_id", "identity", "content_hash"],
    "limit": 100
  },
  "open_reviews": {"from": "review_queue", "count": true},
  "titles": {"from": "records", "field": "fields"}
}
```

可用内置 from：`candidates`、`records`、`sources`、`coverage`、`source_only`、`conflicts`、`review_queue`、`query_ledger`、`evidence_observations`、`reference_graph`、`import_state`、`change_log`、`uncertainty`、`record_count`、`observation_count`、`reference_count`、`artifacts`、`report`、`case_id`。

`literal` 仅用于 Agent 明确提供的常量，不应填入科学事实。`unresolved` 可显式说明不能映射的原因。映射路径、select、limit 或 count 失败同样产生 unresolved 和 partial。`field`/`select` 对每个对象严格取 key；任何对象缺 key 都使整个映射 unresolved+partial，绝不以 null 补齐并声称 complete。核心状态字段由程序保留，不允许 map 把失败覆盖成 complete。

## 写入与退出码

程序在 initialized、ingested、merged 阶段都先写 partial result，再写 final。文件采用同目录临时文件加原子替换。初始/最终契约不能序列化或写入时返回 3；可恢复数据问题返回 2；全部完成且无开放复核才返回 0。
