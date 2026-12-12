# plan.json schema

控制器不做语义拆解。以下结构由 Agent 阅读真实 case、task 和材料后填写；示例见 `examples/plan.json`。

## 顶层

```json
{
  "schema_version": "1.0",
  "case_id": "与输入完全相同",
  "created_by": "agent",
  "agent_completed": true,
  "task_type": "review | systematic_screening | trend | topic_assessment | mixed",
  "research_question": "具体研究问题",
  "subquestions": [],
  "actions": [],
  "budget": {
    "max_calls": 24,
    "reserve_synthesis_calls": 2,
    "reserve_final_output_calls": 1
  }
}
```

`agent_completed` 只有 Agent 真正完成后才能为 true。预算单位是本次实际外部工具动作；`cache_hit` 不增加 calls。两个 reserve 之和必须小于 max_calls，检索额度达到 `max_calls-reserves` 后，研究动作停止，为综合与输出留空间。

## subquestions[]

| 字段 | 类型与含义 |
|---|---|
| id | 唯一 ID |
| question | 可独立检索的问题，不是原句换关键词 |
| objects | 研究对象/人群/技术/材料，至少一项 |
| comparisons | 明确比较组或基线；非适用可为 `[]` |
| metrics | 结局、性能、筛选计数、趋势指标等；非适用可为 `[]` |
| time_scope | 明确时间窗、截至日期或无时间限制的理由 |
| depends_on | 前置 SQ ID 列表，不得成环或缺失 |
| evidence_roles | 本 SQ 的关键证据角色数组 |
| saturation | 多样化查询与边际停止规则 |

每个 evidence role：

```json
{"role":"comparator_outcome","rationale":"没有对照结局就不能比较","min_sources":1}
```

`min_sources` 是不同来源的最小覆盖，不是总篇数目标。可以按任务设置大于 1；不得机械固定为三。角色应表达该判断不可或缺的证据功能，例如直接效应、对照结局、长期趋势、约束可行性、反例/冲突，而非“多找几篇”。

saturation：

```json
{
  "required_query_families":["local_catalog","cross_source","constraint_scan"],
  "consecutive_zero_gain_queries":2
}
```

只有三个条件同时成立才 `saturated=true`：

1. 每个关键角色达到不同来源覆盖要求；
2. 所有声明的查询族都有 `success` 或 `empty` 的真实调用（失败和 cache_hit 不算执行）；
3. 最近 N 个实际完成的查询对该 SQ 都没有新增合格记录。

零新增窗口只是本计划内的边际停止证据，不证明全局穷尽。查询族须随任务定制，例如机制/对照/约束/反例，而非固定三波。

## actions[]

每个动作都需以下字段：

```json
{
  "id":"a-comparator",
  "kind":"search",
  "tool":"paper_search",
  "depends_on":["a-scope"],
  "sources":["paper_search"],
  "params":{"query":"exact query","source":"paper_search","query_family":"cross_source","limit":10},
  "acceptance":{"eligible":"对象与比较关系匹配且有可用 locator","record_fields":["record_id","locator"]},
  "evidence_roles":["comparator_outcome"],
  "priority":20,
  "sq_ids":["sq-comparison"],
  "retry_policy":{"max_attempts":3,"backoff_base_seconds":1,"backoff_max_seconds":8},
  "cache_reuse_allowed":false
}
```

- `kind` 为 search/retrieve/lookup/fetch 且 params 含 query 时进入查询缓存；parse/extract/compute/synthesize 也必须有精确参数与 acceptance。
- `tool` 缺省为 kind；record 的 tool/params 必须描述实际调用。`sources` 同时约束 eligible record 的来源标签。
- `depends_on` 是动作 DAG；只有依赖动作最新状态为 success/empty/cache_hit 时才 ready。替代源可规划为后续动作，并在成功事件中写 `resolves_action_id`。
- 相同规范化 cache key 的不同动作须将后一个动作标为 `cache_reuse_allowed:true`，优先复用。相同动作的有意 retry 不需要此字段，但事件必须有理由。
- priority 越小越先执行；相同优先级仍受依赖约束。一次记录可映射多个 SQ，因此无需为每个 SQ 重查同一来源。

## 严格校验

非零校验错误包括：模板未完成、case_id 不符、SQ/action 缺失或重复 ID、缺依赖、任一成环、缺对象/时间/角色/精确参数/acceptance、未安排角色或查询族、未声明重复 cache key、非法退避与预算。`validate` 将详情写入 `work/validation.json`，不合法计划不能 record。
