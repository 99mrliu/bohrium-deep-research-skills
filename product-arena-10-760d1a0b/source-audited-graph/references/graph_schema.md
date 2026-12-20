# Agent graph and query schema

本文件定义 `/app/work/graph.json` 与 `queries.json`。示例值均为 **SYNTHETIC / 合成示例**，不是正式案例答案。

## graph.json 顶层

```json
{
  "nodes": [],
  "edges": [],
  "alignment_decisions": [],
  "conflicts": [],
  "uncertainty": [],
  "result_overrides": {}
}
```

五类语义记录由 Agent 写；`finalize` 不代替 Agent 猜实体、关系、同一性或冲突。所有实质节点和边都必须有证据，空列表适用于确实未发现的对齐或冲突，但不能用来隐瞒已见问题。

## Evidence（节点、边、merge 决策共用）

```json
{
  "source_id": "synth-a",
  "paragraph_id": "a-p02",
  "quote": "连续且逐字来自该段 text 的短引",
  "evidence_mode": "author_result"
}
```

- `source_id`、`paragraph_id` 必须在 prepare 的段落索引中成对存在。
- `quote` 为对应段落经脚本空白归一化后的 `text` 的精确子串，长度 1–600 字符。不要跨段拼接，不要仅匹配 DOI 或节点标签。
- `pdf_page` 始终为空；定位类型只有 JATS 段落。不能虚构页码、图号或补充材料。
- 四种 `evidence_mode`：
  - `author_result`：本论文作者直接报告的身份、观测或结果；
  - `author_interpretation`：作者解释、推测或机制诠释；
  - `reported_prior_work`：论文对他人工作的转述，不等于本论文复现；
  - `background`：背景陈述或共现语境，不支持作者直接结果。

## Node

```json
{
  "id": "n-stable-id",
  "label": "原文规范名称",
  "type": "material | method | task | metric | researcher | result_value | other_explicit_type",
  "aliases": ["原文别名"],
  "evidence": ["Evidence objects"]
}
```

`id` 在节点与边全集唯一。别名必须真实出现或有明确同一性证据。跨篇合并后使用一个 canonical node，并把两篇证据都附在该节点；门禁同时检查 canonical 节点与 merge 决定均保留双来源证据。不要同时保留两个同概念节点制造重复。

## Edge

```json
{
  "id": "e-stable-id",
  "source": "n-subject",
  "target": "n-object",
  "type": "reduces",
  "direction": "directed",
  "conditions": ["样品/模型", "剂量", "温度", "数据范围；未报告则写 not reported"],
  "claim_type": "direct_fact",
  "evidence_mode": "author_result",
  "attribution": "仅 prior_work 必填，按原文写转述对象",
  "evidence": ["Evidence objects"]
}
```

- `source/target` 必须指向已声明节点；`direction=directed` 表示严格按 `source -> target`，无方向关系才用 `undirected`。
- `conditions` 必填，可用数组、对象或字符串。无适用条件或未报告时用 `[]` 或 `not reported`，不能从另一篇借条件。
- `claim_type` 与 `evidence_mode` 必须匹配：

| claim_type | 唯一允许的 evidence_mode | 语义 |
|---|---|---|
| `direct_fact` | `author_result` | 原文直接陈述的作者结果，仍需保留条件 |
| `interpretation` | `author_interpretation` | 作者解释 |
| `hypothesis` | `author_interpretation` | 假设/推测，不是直接事实 |
| `prior_work` | `reported_prior_work` | 转述前人，另填 attribution |
| `background` | `background` | 背景关系 |
| `cooccurrence` | `background` | 仅共现；不得改称直接事实 |

## Alignment decision

跨篇 merge：

```json
{
  "id": "align-1",
  "decision": "merge",
  "canonical_node_id": "n-stable-id",
  "candidate_labels": ["全称", "缩写"],
  "rationale": "两篇各自给出的明确定义/标识为何相同；样品和条件不合并",
  "evidence": ["至少两条、来自至少两个 source_id 的 Evidence"]
}
```

不得合并或无法确定：

```json
{
  "id": "align-2",
  "decision": "keep_distinct",
  "node_ids": ["n-object-a", "n-object-b"],
  "rationale": "同名但类型、定义、样品或上下文为何不同"
}
```

`uncertain` 使用同样的 `node_ids + rationale`，并说明缺什么判别证据。双来源图至少需要一个跨篇对齐决定；脚本不会强迫所有同名或通用术语 merge。

## Conflict

```json
{
  "id": "conflict-1",
  "kind": "value | edge | node | condition",
  "item_ids": ["e-result-a", "e-result-b"],
  "description": "冲突范围及未报告项",
  "status": "retained",
  "resolution_reason": "未解决原因；resolved 时必须解释裁决依据"
}
```

`item_ids` 至少引用两个仍存在的节点/边。`status` 为 `retained`、`uncertain` 或 `resolved`。没有源内裁决依据时不要选择 resolved，更不要删除不利一边。

## uncertainty 与 result_overrides

`uncertainty` 是字符串数组：记录缺文、抽取失败、同名无法判别、未报告、冲突、无 PDF 页码等。`result_overrides` 是对象，把任务实质答案填入 `case.json/output_contract` 声明的字段，例如：

```json
{
  "answer": "依据已验证图回答当前任务，而非预写通用答案",
  "graph_summary": {"nodes": 2, "edges": 1},
  "unknowns": ["具体未报告项"]
}
```

保留字段 `case_id/status/sources/uncertainty/change_records/output_files/validation_status` 不可覆盖。

## queries.json

顶层可以是查询数组，也可以是 `{"queries":[...]}`。每项需稳定 `id` 和 `mode`；至少三项，finalize 对最终图实际执行。

| mode | 字段 | 行为 |
|---|---|---|
| `find` | `q`，可选 `node_type` | 在 id/label/aliases 不区分大小写查找，返回匹配点及关联边、邻居和证据 |
| `neighbors` | `node_id` 或唯一 `node_id_q/q`，`depth:1..3`，`direction:both/in/out` | 遍历邻域，返回相关子图与证据 |
| `path` | `from`、`to`（或 `from_q/to_q`），可选 `respect_direction` | 返回一条最短路径；默认尊重有向边 |
| `evidence` | `node_id` 或 `edge_id`，或 `source_id+paragraph_id` | 回查指定对象/段落的全部相关证据和子图 |

示例：

```json
{"queries": [
  {"id":"q1","mode":"find","q":"L7"},
  {"id":"q2","mode":"neighbors","node_id":"n-l7","depth":1,"direction":"out"},
  {"id":"q3","mode":"path","from":"n-a","to":"n-b","respect_direction":true},
  {"id":"q4","mode":"evidence","source_id":"synth-b","paragraph_id":"b-p02"}
]}
```

每项输出都有 `status(hit/empty)`、`matches`、`subgraph.nodes/edges`、`evidence`、`unknowns` 和 `explanation`。空结果不会导致 complete 失败，但会保留 warning；不得把“图里没查到”写成“科学上不存在”。
