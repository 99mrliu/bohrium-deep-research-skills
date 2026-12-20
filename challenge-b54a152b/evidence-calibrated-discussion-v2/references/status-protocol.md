# 提纲来源状态与合法动作

## 判定原则

显式来源标签优先于句子的语法形式。研究记录回答“观察到什么”；提纲回答“作者准备怎样组织讨论”。提纲中的推测、合作者疑问或头脑风暴不因为语气肯定就升级为研究事实。

| `source_status` | 含义 | 合法 `action` | 正文去向 |
|---|---|---|---|
| `established_finding` | 可由研究记录直接支持的观察或结果 | `use_as_finding`、`use_as_context`、`omit_with_reason` | 清晰陈述对象、条件、比较基准；省略必须有范围理由 |
| `design_boundary` | 实际设计与样本决定的适用条件 | `preserve_as_boundary` | 写成具体边界，不笼统贬低研究 |
| `negative_result` | 已测量但未观察到差异/效应的结果 | `preserve_as_negative_result` | 保留终点和比较，不改写为“无效”或“等效” |
| `reported_limitation` | 材料明确报告的真实限制 | `preserve_as_limitation` | 说明它限制哪一结论及其原因 |
| `unverified_question` | 待核实疑问、可能解释或合作者设问 | `exclude_unverified`、`future_only_if_requested` | 排除；仅在授权展望中保留为未来问题 |
| `future_recommendation` | 后续研究建议 | `future_only_if_requested`、`omit_if_out_of_scope` | 只写建议，不反推为本研究缺陷 |
| `locked_text` | 指定必须原样保留的文本 | `preserve_verbatim` | 原样保留，不做去设防改写 |
| `scope_instruction` | 语言、文体、篇幅或内容范围 | `follow_scope` | 约束交付，不写成科学事实 |

## 不允许的状态跃迁

- 待核实问题 → 已存在偏倚、样本不足、测量误差、机制缺陷。
- 未来建议 → 本研究“没有完成”该建议所述工作，因此存在缺陷。
- 阴性结果 → 证明无效应、证明等效、证明机制不存在。
- 特定样本/条件结果 → 未给依据的普遍结论。
- 设计边界 → 连续多句可能性退让。保留一次具体边界即可。

## 省略与合并

范围明确排除某类内容时，可用 `omit_with_reason` 或 `omit_if_out_of_scope`，并在 `reason` 写明逐案依据。设计边界、阴性结果和已报告限制没有省略动作。相同根因的真实限定可合并，但必须保留不同终点、不同条件和不同结论范围。

## 最小计划结构

```json
{
  "case_id": "与输入完全一致",
  "record_registry": ["R1"],
  "outline_dispositions": [
    {
      "outline_id": "O1",
      "source_status": "unverified_question",
      "action": "exclude_unverified",
      "reason": "研究记录没有测量该因素，案例也未要求展望"
    }
  ],
  "claims": [
    {
      "claim_id": "C1",
      "kind": "observation",
      "text": "在指定条件下观察到……",
      "evidence_ids": ["R1"],
      "evidence_quotes": {"R1": "从实际记录复制的连续原文"}
    }
  ],
  "unresolved": []
}
```

计划是写作约束，不进入干净正文。结构校验检查 ID、状态转移、锁定文本和逐字摘录；摘录存在不代表它真正支持句子，仍须逐句语义核对。`unresolved` 非空时只能交付部分状态。
