# event JSON schema

每次真实工具返回后立即把一个 UTF-8 JSON 对象写入临时事件文件，再调用 `controller.py record`。事件追加进 `work/events.jsonl`；checkpoint 可由其重放。

## 通用字段

```json
{
  "event_id":"evt-unique-001",
  "action_id":"a-search",
  "occurred_at":"2026-12-12T08:00:00Z",
  "tool":"paper_search",
  "status":"success",
  "parameters":{"query":"exact actual query","source":"paper_search","query_family":"cross_source","limit":10},
  "attempt":1,
  "sq_ids":["sq-effect"],
  "result":{"artifact_path":"artifacts/a-search.json","sha256":"实际文件 SHA-256","record_count":1},
  "eligible_records":[],
  "error":null
}
```

- `occurred_at` 是工具实际完成时间，必须带时区；控制器另写真实 `recorded_at`。合成 runner 会在每次运行时填当前时间，不沿用手写时间戳。
- 实际返回但不符合 acceptance 的记录写入 `screened_out_records`，每项含 record_id/source/title/locator/exclusion_reason；不得只保留支持预设结论的材料，也不得把排除记录当 eligible。同一事件内 eligible record_id 不得重复，重复会在入账前被拒绝。
- `parameters` 是实际精确参数，不是计划名的复述。artifact path 必须相对 work、位于 work 内且 hash 匹配；没有 artifact 时两个字段均为 null。error 也必须显式存在。
- `attempt` 从 1 开始，是同一 action 的实际外部调用序号。`cache_hit` 不消耗 attempt/calls。
- `result` 可放工具返回数量等真实附加数据。eligible 只放符合 acceptance 的记录，空结果不能塞入合格记录。

## eligible_records[]：一次命中，多 SQ 复用

```json
{
  "record_id":"R1",
  "source":"local_catalog",
  "title":"材料中的真实标题",
  "locator":"catalog.json#records/0 或论文页码/章节/记录路径",
  "mappings":[
    {"sq_id":"sq-baseline","roles":["problem_context"]},
    {"sq_id":"sq-comparison","roles":["method_baseline"]}
  ]
}
```

映射的 SQ 必须属于该 action/event，role 必须已在该 SQ 声明。一个记录可覆盖多个角色；同一来源/record_id 后续再次出现不会增加全局 `new_eligible`，但仍可为新的 SQ/角色提供覆盖。locator 是结果定位，不要求在本 Skill 中做逐句引文审计。

## 状态与 error

| status | 含义 | 后续 |
|---|---|---|
| success | 工具正常返回；可有 0 个合格记录 | 保存 artifact，记录真实合格映射 |
| empty | 正常完成但无结果/无合格结果 | eligible_records 为 `[]`，可换查询族或来源 |
| error | 其他工具/服务错误 | error.retryable 决定是否有限重试 |
| rate_limited | 明确限流 | 指数退避，可用 retry_after_seconds 延长 |
| permission | 无权限/付费墙/拒绝访问 | 通常不重试，换合法替代源并记降级 |
| parse_failed | 已取得内容但解析失败 | 换解析器/格式或有限重试，保留原 artifact |
| cache_hit | 未调用外部工具，复用规范 key 相同的成功/空结果 | cache_reuse=true，reused_event_id 指向原事件 |

失败事件必须写：

```json
"error":{"type":"http_429","message":"真实错误摘要","retryable":true}
```

可另写 `retry_after_seconds`。成功/empty 的 error 为 null。失败重试需 `retry_reason`，且满足：

`delay = min(backoff_base_seconds * 2**(已实际尝试数-1), backoff_max_seconds)`，再与上一失败的 retry_after_seconds 取较大值。达到 max_attempts 或 retryable=false 后不能重试。

## 缓存、替代和降级

规范 key 是 `tool + 排序后的 action.sources + 递归排序参数` 的 canonical JSON SHA-256；其中 query 先做 Unicode NFKC、casefold、空白折叠。不同来源、限制或语义参数不会误合并。

- 执行前从 status 的 `cache_available` 取原 event_id/result；cache_hit 的 result 必须与原件完全一致。
- 真实重复调用若没有 retry_reason 会被 `DUPLICATE_QUERY` 拒绝。有意的时效性/故障重试可带理由执行，不会虚增 unique_queries。
- 替代动作成功后写 `"resolves_action_id":"原失败动作"`，可将其从未解决失败中解除；若缩小来源范围或降低精度，另写 `"degradation":{"from":"...","to":"...","impact":"..."}`。
- 这些字段保留失败事实，不允许删除旧事件或将 error 改成 success。
