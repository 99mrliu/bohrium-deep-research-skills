---
name: research-run-controller
description: 用于需要多步检索、证据综合和可恢复执行的深度研究、文献综述、系统筛选、趋势分析与约束性选题评估；尤其适合多来源、有比较/时间/指标要求、需控制预算并诚实交付 partial 的任务。不用于单篇逐句精读、文献元数据或方法学审查、全文翻译、单纯写作润色、无需检索的一次性问答，也不替代统计计算或实验执行。
---

# Research Run Controller — evidence-closed research runs

## 目标与边界

把研究任务变成一个 **Agent 定制 DAG + 真实工具调用 + 可重放账本 + 结论回链闭环**。不按固定三篇、三轮或三波停止。控制器校验流程状态和产物闭合；Agent 必须理解题目、设计子问题并亲自调用当前环境中真实存在的检索/读取/解析工具，不得让脚本生成貌似智能的拆解或虚构检索结果。v2 保持 65.33 基线的 DAG/缓存/停止方向，只增强审计与复现，不新增无关功能。

## DeepSeek Harness 启动与尽早保存

以下命令均从已安装的 Skill 目录执行（平台通常为 `/skills/weekly-skill`），脚本只依赖 Python 3 标准库：

```bash
python3 scripts/controller.py init --input-dir /input --work /app/work --output /app/output
```

1. 读取 `/input/case.json`、`/input/task.md`，实际打开材料而不是凭文件名或领域标签猜内容。`init` 会枚举材料、写 `materials.json`、空白 `plan.template.json`，并立即在 `/app/output/result.json` 保存含原 `case_id`、原 `output_contract` 全字段的 partial。
2. 若是本地 9 来源/10 记录，建立实际来源与记录清单，说明来源数与记录数为何不同；若不是这个数量，以真实输入为准。本地检索、论文检索、网页与 PDF 工具可组合使用，但只使用本次环境实际可用的工具。
3. 已有 `events.jsonl` 时不要重新 `init` 覆盖。中断后直接运行 `status`，控制器从 JSONL 重放并恢复 checkpoint。

## Agent 必须定制计划（不可跳过）

先读 `references/plan-schema.md`。在 `/app/work/plan.json` 新建计划，不能用模板自动充当答案：

- 从真实任务识别对象、比较关系、指标、时间范围、纳排边界与证据要求；每个 SQ 必须可独立检索，并标出 SQ/动作依赖。非适用比较或指标用空数组，但问题与证据角色必须具体。
- 每个 action 写清 `depends_on`、真实 `sources`、精确 `params`、`acceptance`、`evidence_roles`、`priority`。用 DAG 表达前置术语/范围检索、可并行检索、后续抓取/抽取和综合，不要写固定波次。
- 为每个 SQ 定义关键证据角色及每角色最少不同来源数；一次命中可通过多个 `mappings` 同时覆盖多个 SQ/角色，不重复取回。
- 为每个 SQ 选择任务相关的 `required_query_families` 和 `consecutive_zero_gain_queries`。饱和必须同时满足：关键角色覆盖、声明的多样化查询族均已实际执行、最近指定数量查询均无新增合格证据。固定篇数或仅命中一篇不算饱和。
- 设置有限调用预算，给综合和最终输出保留额度。预算不是目标，不应为花完预算继续检索。

```bash
python3 scripts/controller.py validate --work /app/work
```

校验失败会非零退出并保留产物；环、缺失依赖、重复 ID、未声明的重复规范查询、角色未安排、预算无效、模板未由 Agent 完成都不能执行。

## 执行、缓存与逐事件记账

```bash
python3 scripts/controller.py status --work /app/work
```

1. 从 `next_actions` 按优先级和依赖选动作。执行前检查规范化 `cache_key` 与 `cache_available`；已有可复用结果时不再调用外部工具，记录 `cache_hit` 并引用原事件。大小写、全半角和多余空白不同的同义字符串会被规范化去重。有意重试必须写 `retry_reason`，不能借改写空白绕过缓存。
2. 用真实可用工具执行动作，保存原始/解析结果到 `/app/work/artifacts/`，计算 SHA-256。按 `references/event-schema.md` 写单个事件 JSON，填真实带时区时间、实际工具、精确参数、结果 artifact/hash、SQ/证据角色映射与 error。一次结果可映射多个 SQ，但每条记录要有真实 locator。
3. 每次工具返回后立即记录，不要最后补造流水账：

```bash
python3 scripts/controller.py record --work /app/work --event /app/work/incoming-event.json
```

4. `success`、`empty`、`error`、`rate_limited`、`permission`、`parse_failed` 必须如实区分。`empty` 是已完成但无合格结果，不是工具成功找到证据。可重试失败遵循有限次数和指数退避；权限错误通常换有权限的来源。替代源、降级与解决原失败的动作分别用 `degradation`、`resolves_action_id` 记账，不能把失败改写成成功。
5. 再运行 `status`，依据新增合格证据、角色覆盖和查询族决定下一动作。某 SQ 未饱和就继续选择有边际价值的不同查询；饱和后停止其新查询，但继续完成已计划的抓取、解析、抽取与计算。若研究额度耗尽，保留综合/最终输出额度并交付带 `next_actions` 的 partial。
6. 中断恢复时，`status` 会重放事件、重算覆盖/饱和/预算并生成 `next_actions`。不要在恢复后重复已成功动作；缓存命中与真实重试都应保留。

## 综合与最终化

检索告一段落后，由 Agent 写 `/app/work/answer.json`（结构见 `references/output-contract.md`），再执行：

```bash
python3 scripts/controller.py finalize --input-dir /input --work /app/work --output /app/output
```

- `research_output` 应含证据矩阵、有定位的综合、冲突/偏倚/空白及适用边界；`sources` 给出实际来源与定位，`uncertainty` 区分材料缺失、无法判断和运行失败，`change_records` 记录计划调整、替代源和降级。
- 前瞻筛选/检索协议只能写成**拟执行协议**（未来纳排、数据库、日期、复核步骤），不得写成已完成实验或已完成筛选。趋势只描述实际材料与时间窗，不声称全局完整。选题建议必须受题目约束，区分观察事实、推断和待验证假设，不声称已证明全局新颖性。
- 最终保留原 `case_id` 与 contract 全字段，并生成 `result.json`、`run_report.md`、`audit.json`、`reproducibility.json`。finalize 会重新核对输入指纹和每个 artifact 的 SHA-256；字段缺失、未覆盖/未饱和、未解决 error、预算提前耗尽、Agent 声明 partial 或回链审计失败都会输出诚实 partial 并非零退出；即使 finalization 出错也先保留 partial 和诊断。
- `audit.json` 检查每条 ledger 返回记录（含 screened_out）都进入证据矩阵、source/locator 与账本完全一致、每个 claim 的 `evidence_refs` 与矩阵 `supports` 双向对应、推断列明前提、冲突至少两条 claim/evidence 且六维可比。每个 gap 必须写明 `sq_id` 和非空 `basis_refs`：回链到合格记录及逐字 locator，或回链到同一 SQ 已完成的真实查询事件/动作；悬空、跨 SQ、失败查询不能支撑空白判断。审计失败不是警告，而是 partial。
- `run_report.md` 只报告本次 `calls`、`unique_queries`、`cache_hits`、`new_eligible`、`failures`。没有同输入基线时，不声称质量或效率提升。

## 最小合成复跑

`synthetic` 示例不访问网络，也不冒充正式案例。它由 Agent 预先定制的示例 DAG、合成目录和本地适配器组成，真实调用控制器的 init→validate→record（成功、限流及退避重试、缓存复用）→status→finalize：

```bash
python3 examples/run_synthetic.py
```

输出在提交目录 `outputs/final/synthetic-example/`。示例还执行 DAG 环/缺依赖、悬空 claim、缺冲突维度、遗漏排除记录、artifact 篡改、缺 answer、输入变化及三类 gap 依据失败复现，并用 `RRC_FIXED_TIME` 固定时钟独立复跑，逐字节比较 `result.json`、`run_report.md`、`audit.json`、`reproducibility.json`、`events.jsonl`。真实运行不要设置固定时钟。恢复/停止详情见 `references/recovery-policy.md`，回链字段见 `references/output-contract.md`。
