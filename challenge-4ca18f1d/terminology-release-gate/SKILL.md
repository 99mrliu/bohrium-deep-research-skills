---
name: terminology-release-gate
description: 面向科研写作中英术语库的事务化 release compiler 与质量门禁；审核旧表、从原始材料建表、按 change-requests 维护，生成可重跑、可审计、失败不覆盖旧版的发布产物。
---

# 专业领域中英术语库：事务化发布门禁

本 Skill 位于**下游发布工程 / 过程质量控制**。上游 Agent 负责阅读材料并提出 `release-plan.json`；本 Skill 的编译器负责 schema、稳定 ID、引用完整性、同 DOI 入口去重、逐字短引文复核、change-request 覆盖、old/new 字段级 diff、pending 合理化、发布清单及原子换入。不要用门禁替代专业来源判断，也不要把未读材料写成已读。

仅使用 Python 3 标准库，离线运行。`scripts/release_compiler.py` 是可独立调用的入口。

## 路径约定

- `/input`：只读输入。默认读取 `/input/input.json`；可含 `old_table`、`raw_materials`、`change_requests` 和任意 `output_contract` 字段。
- `/app/work`：Agent 工作区。保留原始 `/app/work/agent-output.json`，修订另写 `/app/work/release-plan.json`；不得覆盖原始输出。`SKILL_DIR` 指本 bundle 的解包目录。
- `/app/output`：发布目录。编译器先在同文件系统建立暂存目录，完整写入后原子换入。不要手工编辑其中产物。

本地公开案例的 `outputs/final` 对应 `/app/output`，其 `input.json` 是公开、可重跑输入。

## 三种固定业务

1. **C01 旧表审核**：输入非空 `old_table`。保留稳定 ID；重复项合并必须在 `merges` 写明 `from`、`into`、`reason`，字段差异由编译器生成。无法确认的候选只能进入 `pending`。
2. **C02 原始材料建表**：输入非空 `raw_materials`。先读实际可及文本，再提出术语、来源和逐条证据。同论文不同 URL/DOI 入口只保留一个来源，并记录来源合并。没有数量指标，不补造条目。
3. **C03 按 change-requests 维护**：每个请求有唯一 `request_id`。计划的 `changes` 必须恰好覆盖全部请求一次；已应用项要落到目标术语，合并项要有去向，pending/rejected 要有理由。编译器输出 old/new 字段级 diff，而非只给摘要。

## 正式数据契约

每个正式术语必须包含：

```text
stable_id, zh, en, subfield, definition, usage_boundary,
aliases, evidence_ids, status
```

`stable_id` 使用与名称无关的稳定格式，如 `STAT-0001`；`status` 为 `active` 或 `deprecated`。来源包含 DOI/URL 等文献标识。每条 evidence 包含 `evidence_id`、`source_id`、真实短引文 `quote`、具体 `locator` 和诚实 `read_scope`。详见 `references/contracts.md`。

计划顶层为：

```text
schema_version, case_id, agent_notes, terms, sources, evidence,
pending, changes, merges
```

计划的 `case_id` 必须等于输入。真实来源的引文会按 DOI 与 `raw_materials` 中保存的阅读文本逐字匹配；无对应阅读文本会警告，引文不匹配会失败。合成 fixture 必须显式标记 `synthetic`，不得冒充真实积累。

## Agent 工作流

1. 读取输入并记录真实 `case_id`、业务类型及 `output_contract`。不要假定契约字段固定。
2. 在 `/app/work/agent-output.json` 写初稿，保留失败或不足之处。
3. 审核后另写 `/app/work/release-plan.json`。C02 只收录证据足够者；C03 逐项建立请求覆盖；任何候选无法确认都写 `pending` 的原因和所需证据。
4. 执行：

```bash
python3 "$SKILL_DIR/scripts/release_compiler.py" \
  --input /input/input.json \
  --plan /app/work/release-plan.json \
  --output-dir /app/output \
  --logical-output /app/output
```

5. 阅读 `release_report.json` 和 `result.json`。退出码 `0` 为发布（可能有警告），`2` 为业务门禁失败，`1` 为 JSON/I/O 等运行错误。
6. 成功后核对 `manifest.json` 的 SHA-256 和文件字节数。相同输入与计划产生相同 release ID 和发布字节；维护时修改计划后重跑，不直接改发布表。

## 门禁、状态与失败语义

- `pass` + `complete`：无错误、无警告，所有契约产物已发布。
- `warning` + `partial`：发布有效但有 pending、rejected 请求、无法复核的阅读文本或无生产者的契约字段；警告不可隐藏。
- `fail` + `blocked`：schema、ID、引用、覆盖等失败。新输出目录只得到 `release_report.json` 与 `result.json`，不得到术语表或 manifest。
- 若 `/app/output` 已有 manifest，失败计划不会改动它，错误写往 stderr；保留 last-known-good。需要独立失败报告时，先对新的 `/app/work` 子目录执行失败计划。
- 换入期间旧目录先成为同文件系统备份；若候选换入抛错，编译器恢复旧目录。发布成功后如需回到旧内容，用旧 input/plan 重跑，而不是声称保留无限历史。

`result.json` 动态遍历输入 `output_contract` 的每个键，并始终含真实 `case_id`。已知字段填入状态、路径、错误和警告；未知字段保留为 `null` 并产生警告，不虚报已生产。

## 发布产物

成功发布包含公开 `input.json`、修订后 `release-plan.json`、`terms.json`、`pending.json`、`sources.json`、`evidence.json`、`changes.json`、`release_report.json`、`result.json`、`manifest.json`。`changes.json` 同时含请求处理、字段级 diff 与合并去向。`release_report.json` 给出门禁逐项 pass/warning/fail、覆盖矩阵和计数。

## 本地真实回归与最小示例

```bash
python3 scripts/run_cases.py
python3 scripts/validate_bundle.py
```

`examples/synthetic` 是明确的 **SYNTHETIC** 最小 C01，不是真实文献成果。C02/C03 的统计科研写作案例使用实际读取的公开摘要记录；实际阅读范围逐条写在 evidence。原始 C03 Agent 输出保留于 `inputs/c03-agent-output.json`，其稳定 ID 和请求漏项构成真实失败测试；修订版单独保存并通过。详见 `references/runbook.md` 与 `outputs/final/summary.md`。

未使用官方 Wenyon 数据；没有 Vouch 凭据时不得声称运行官方案例。
