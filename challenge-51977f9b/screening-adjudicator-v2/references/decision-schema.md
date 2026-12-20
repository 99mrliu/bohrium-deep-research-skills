# 决策 JSONL 与 Schema 操作说明

> 本文件中的字段值均为结构说明；示例取值均为**合成示例 / synthetic, illustrative**，不代表真实研究结论。

## 1. records.jsonl

每行一个去重后的题录：

```json
{"record_id":"R01","title":"synthetic title","retrieval_status":"available","source_locator":"synthetic-database:1"}
```

`record_id` 必须唯一且稳定。`retrieval_status`：

- `not_applicable`：尚未进入全文获取阶段；TA 排除记录使用此值。
- `available`：全文确实可读，允许进入 FT。
- `not_retrieved`：TA 拟纳入但全文未获取；只能进入 PRISMA 未获取计数。

不得为了完成计数把 `not_retrieved` 改成 `available`。其他书目信息、去重来源、获取失败原因可作为附加字段保留。

## 2. reviewer decisions JSONL

两名 reviewer 各用一个文件，每行：

```json
{
  "decision_id": "A-TA-R01",
  "record_id": "R01",
  "stage": "TA",
  "reviewer_id": "reviewer_a",
  "decision": "include",
  "protocol_version": "1.0.0",
  "criterion_id": null,
  "reason_code": null,
  "rationale": "依据冻结定义作出的合成判定",
  "decided_at": "2026-01-01T09:00:00Z"
}
```

必需字段：`decision_id`、`record_id`、`stage`、`reviewer_id`、`decision`、`protocol_version`、`rationale`、`decided_at`。`decision` 为 `include`、`exclude` 或 `unclear`。`unclear` 是评审状态，不是 final 纳入状态。

排除时必须填写：

```json
{"decision":"exclude","criterion_id":"TA-DESIGN","reason_code":"E-DESIGN","rationale":"主排除理由"}
```

`criterion_id` 必须属于相同 stage，`criterion_type=exclusion`，且 reason_code 与该条款一致。include/unclear 通常将 criterion_id 和 reason_code 置 null；如果 include 主动引用条款，两者须同时提供且必须是 inclusion 条款。不得让脚本自动从标题生成这些值。

同一记录、阶段、评审和协议版本只能有一条有效判定。纠错不要覆盖旧行；应建立明确的新协议/纠正流程并保留审计上下文。本最小引擎拒绝同版本重复有效行，以避免无法判断哪条生效。

## 3. arbitrations.jsonl

仅对实际分歧（包括双方 unclear）提供：

```json
{
  "arbitration_id": "ARB-FT-R03",
  "record_id": "R03",
  "stage": "FT",
  "arbitrator_id": "arbitrator_x",
  "protocol_version": "1.0.0",
  "reviewer_decision_ids": ["A-FT-R03", "B-FT-R03"],
  "final_decision": "include",
  "criterion_id": "I-FT-REPORT",
  "reason_code": "IN-REPORT",
  "rationale": "独立仲裁理由与条款定位（合成）",
  "decided_at": "2026-01-01T12:00:00Z"
}
```

无论仲裁纳入还是排除，都必须有理由和条款定位。纳入引用 inclusion 条款，排除引用 exclusion 条款。仲裁者必须在 case 的 arbitrators 中且不得属于 reviewers。`reviewer_decision_ids` 必须恰好指向该记录、阶段、协议版本的两条原始判定。

一致判定不需要也禁止仲裁；无对应分歧的“孤儿仲裁”会使运行失败。两个 reviewer 一致 include，或以相同 `criterion_id`/`reason_code` 一致 exclude，才可直接 final；一致 unclear 仍需仲裁。两人同为 exclude 但主排除条款或理由码不同，也属于分歧，必须仲裁，不能自动采用第一位评审的理由。

## 4. final_decisions.jsonl

引擎输出的每一行包括：

- `final_decision_id`、`record_id`、`stage`、`decision`、`protocol_version`；
- `basis=reviewer_agreement|independent_arbitration`；
- 两条 `reviewer_decision_ids` 与完整 `reviewer_decisions`；
- `criterion_id`、`reason_code`、`primary_reason`；
- 若经仲裁，`arbitration_id` 与完整 `arbitration` 对象。

因此 final 不只是一个标签，而可回到两人判定、冻结版本和必要仲裁。脚本仅执行以下组合逻辑：

```text
两人一致 include，或以相同主排除条款/理由码一致 exclude -> final
否则 + 合规独立仲裁 -> final
否则 -> 非零失败，不形成 final
```

## 5. disagreements.jsonl 与 agreement_metrics.json

每个实际 TA/FT 分歧一行，保存两名 reviewer 原始决定和仲裁对象。agreement metrics 按 stage 分开，包含 n_pairs、三类混淆矩阵、双方边际分布、observed_agreement、expected_agreement 与 kappa。所有类别都进入 kappa 计算；final 不是 kappa 的输入。

## 6. 阶段不变量

1. 所有 records 必须有两人的 TA 判定。
2. TA final exclude：不得存在任何 FT 判定。
3. TA final include + available：必须有两人的 FT 判定；分歧必须仲裁。
4. TA final include + not_retrieved：不得有 FT 判定，不进入 included。
5. 只有 FT final include 进入 studies_included。
6. final exclude 必须有主理由、criterion_id 和 reason_code。
7. 仲裁角色独立；reviewer 文件不混写；所有决策引用已加载协议版本。
