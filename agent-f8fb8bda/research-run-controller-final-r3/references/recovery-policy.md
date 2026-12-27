# 恢复、停止、预算与诚实 partial

## 重放恢复

`events.jsonl` 是事实来源，每行包含 event_id、动作、真实发生/记录时间、工具、精确参数、规范 cache key、artifact/hash、错误和证据映射。`record` 先完整校验事件，再以一次 append、flush、fsync 追加账本，随后用临时文件加 `os.replace` 原子替换 checkpoint。

若进程在两次写入之间中断，不依赖 checkpoint 猜测状态：`status`、`record` 和 `finalize` 都从 JSONL 重放，修复 checkpoint，并重算 next_actions。重复 event_id、重复 ledger 记录或损坏 JSON 会非零报错，不静默丢弃。

恢复步骤：

1. 保留 work 与 output，不重新 init。
2. 运行 `status --work ...`，检查 `last_event_id`（checkpoint）、event_count、ledger hash 和 unresolved_failures。
3. 若动作已 success/empty/cache_hit，不重复执行。若最后为可重试失败，next_actions 会含 retry_at/next_attempt；未退避就 record 会非零。
4. cache_available 存在时优先记录复用。替代源必须新建/执行计划动作，并用 resolves_action_id 连接原失败。
5. 若 status 无 ready 且未饱和，检查 blocked_actions；在 answer 与 uncertainty 中说明缺口，以 partial finalize，而非捏造结果。

## 边际覆盖停止

饱和是 **每个 SQ 独立计算** 的联合条件，不以固定文献数、工具调用数或固定波次替代：

- 角色覆盖：每个关键 evidence role 达到 min_sources 个不同来源，并有真实 record/locator 映射。
- 查询多样性：该 SQ 声明的 required_query_families 均出现实际 success/empty；rate_limited/error/cache_hit 不算完成该查询族。
- 零边际：最近 consecutive_zero_gain_queries 个实际完成查询，对该 SQ 均无新 record identity。一次结果可服务多 SQ，但只对真正新增的 SQ 计新增。

达到饱和只代表“此任务定义的范围和查询策略内继续检索未见边际新增”，不能推出全局系统综述完整性、全球新颖性或不存在反例。若新证据推翻既有映射，应新增有依赖和 acceptance 的动作，并保留 change record。

## 预算与输出保留

研究动作可用额度为 `max_calls - reserve_synthesis_calls - reserve_final_output_calls`。达到后检索/解析/计算不再 ready，综合与最终输出仍可执行。cache_hit 不计 calls；同一查询真实 retry 计 calls 和 failures（若失败），但不新增 unique_queries。

本次可报告指标只有：

- calls：success/empty/error/rate_limited/permission/parse_failed 的真实外部动作数；
- unique_queries：实际查询的不同规范 cache key 数；
- cache_hits：未调用外部工具的复用数；
- new_eligible：按 `source::record_id` 首次出现的合格证据数；
- failures：五类失败事件数，即使后来恢复也保留该事实。

这些是运行描述而非对照实验；无基线时禁止换算“节省百分比”或“质量提升”。

## partial 判定

以下任一情况必须 partial：answer/contract 必需字段缺失、关键角色未覆盖或 SQ 未饱和、未解决失败、研究预算耗尽且未饱和、Agent 自己声明 partial。已重试成功或由明确替代动作解决的失败可保持 success，但 failures 与恢复过程仍在报告中。

partial result 保留原 case_id、output_contract 全字段、现有 research_output/sources/uncertainty/change_records、真实 metrics、coverage 和 next_actions。`run_report.md` 说明未完成原因、降级影响和恢复入口。缺 answer.json 时 finalize 仍先写 partial 与报告，然后非零退出。

## 最终化失败与复现

- finalize 前重新计算 `/input` 的 case/task/materials manifest。任一字节变化都会拒绝把 answer 绑定到旧账本，并输出 partial。
- 每个事件 artifact 必须在 work 内存在且 SHA-256 匹配。篡改、删除或越界均记录在 `audit.json.artifact_errors`，不会静默通过。
- 回链、冲突、空白或来源审计失败时退出 2，但保留 `result.json`、`audit.json`、`run_report.md` 和未完成 next_actions，便于修复后重跑。
- 仅回归测试使用 `RRC_FIXED_TIME=2026-01-01T00:00:00Z`（必须带时区）固定全部控制器时间；正常科研运行不得设置。合成 runner 会在两个独立目录完整复跑并逐字节比较核心交付与事件账本。
