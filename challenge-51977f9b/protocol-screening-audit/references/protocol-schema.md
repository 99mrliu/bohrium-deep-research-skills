# 协议与判定数据结构

## protocol.json

必填字段：

- `protocol_id`、`version`、`question`：稳定标识、版本和结构化问题。多概念问题用 `question.concepts` 列出概念块。
- `screening_state_at_lock`：首次冻结必须为 `not_started`。这是过程声明，真正的时间顺序还需原始文件和会话记录佐证。
- `searches`：每项含 `query_id`、`database`、`expression`、`fields`、`intent`、`execution_status`、`date`、`hits`、`language`、`time_limits` 和可选 `controlled_terms`。执行成功才有真实日期和非负命中数；未执行/失败时 `hits` 必须为 null。
- `eligibility.criteria`：`code`、`definition`、`stage`（TA/FT/BOTH）；`eligibility.priority` 必须恰好覆盖全部代码。
- `reviewers`：两个不同的判定通道 ID；`adjudicator` 与二者不同。`reviewer_mode` 说明是人类双人、人机复核还是同一 Agent 两通道。
- `quality_dimensions`：按预期研究设计预先列出的评价维度。实际设计超出预期时通过版本变更补充。

`lock` 对规范化 JSON 计算 SHA-256。规范化学术协议仍应保留可读原文；哈希只用于发现文本变化，不证明协议本身科学充分。

## decisions.jsonl

每行一位判定者对一条记录在一个阶段的判定：

```json
{"record_id":"R1","stage":"TA","reviewer":"primary_pass","decision":"exclude","criterion":"E_POP","rationale":"摘要对象为住院患者，不符合社区对象条款。","protocol_version":"v1.0","evidence_locator":null}
```

- `decision` 为 include/exclude/unclear；include 的 criterion 可为 null。
- exclude/unclear 必须给适用于该阶段的已冻结 criterion。
- FT 排除必须有 `evidence_locator`，例如 `Full text p. 4, Eligibility`。
- 同一记录和阶段，两位 reviewer 各一行。保留原始行，不因讨论而覆盖。

## adjudications.jsonl

仅对意见不一致的记录写：

```json
{"record_id":"R3","stage":"TA","final_decision":"include","criterion":null,"resolver":"reconciliation_pass","rationale":"摘要明确包含对照组，保留到全文核实。","protocol_version":"v1.0"}
```

最终决定只能 include 或 exclude；排除给 criterion。裁决者、版本与理由必填。裁决解决流程分歧，不保证科学判断必然正确。

## quality_appraisals.json

```json
{"appraisals":[{"record_id":"R1","dimensions":[{"name":"selection","judgment":"some_concerns","basis":"原文依据","locator":"p. 2 Methods"}],"overall":"some_concerns","effect_on_synthesis":"限定结论强度，不机械排除。"}]}
```

每个最终纳入研究必须覆盖全部协议维度。评价依据应来自实际全文；案例量表与本结构不同时保留案例维度名称，不能伪造标准化分数。

## changes.json

```json
{"changes":[{"from_version":"v1.0","to_version":"v1.1","affected_stages":["TA"],"rationale":"明确对象条款。","impact_assessments":[{"record_id":"R2","stage":"TA","action":"rescreen","rationale":"原判定使用该条款。"},{"record_id":"R1","stage":"TA","action":"not_affected","rationale":"对象在旧版和新版均明确符合。"}]}]}
```

`change-audit` 要求旧版本全部受影响记录都有影响评估；选择 rescreen 的记录必须存在新版本两位判定者记录。主 audit 针对一个冻结版本运行，变更后需用新版本锁和当前版本判定重新审计。
