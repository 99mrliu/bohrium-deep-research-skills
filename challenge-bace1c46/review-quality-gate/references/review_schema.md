# 复核记录接口

以下是接口模板，不是任何正式案例的答案。`review_a.json` 和 `review_b.json` 应由相互不可见
的评价通道分别生成；`adjudication.json` 在比较后生成。每个文件都可以包含 `search_trace`
等元数据，但最终以 adjudication 中的案例级检索记录为准。

## review_a.json / review_b.json

```json
{
  "schema_version": "review-quality-gate/v1",
  "reviewer_id": "channel-a",
  "reviewer_type": "model_independent_pass",
  "independence": "只看到任务书、原文和空白量表；未看到另一评价",
  "reviews": [
    {
      "document_id": "doc01",
      "source": "paper.txt",
      "identified_design": "按实际 Methods 识别",
      "items": [
        {
          "item_id": "doc01.design",
          "dimension": "research_design",
          "checkpoint": "设计与问题是否相称",
          "label": "low|some_concerns|high|insufficient_evidence|not_reported|not_applicable",
          "rationale": "该标签与原文的具体关系",
          "evidence_refs": [
            {"source": "paper.txt", "page": 1, "section": "Methods", "quote": "连续原文短句"}
          ],
          "absence_scope": null
        }
      ]
    }
  ],
  "uncertainties": ["全文、图表或元数据的实际限制"]
}
```

`reviews` 也可命名为 `appraisals`；单篇文档可以直接使用一个对象。两份评价的检查点 ID
必须一致。`evidence_refs` 不做“看起来像引用”的字符串匹配，必须能由复核者回到实际材料。
`not_reported` 和 `insufficient_evidence` 要填 `absence_scope`，`not_applicable` 要在理由中
说明设计依据。

## adjudication.json

```json
{
  "schema_version": "review-quality-gate/v1",
  "adjudicator": "channel-c",
  "adjudicator_type": "model_adjudication_pass|human",
  "decisions": [
    {
      "document_id": "doc01",
      "item_id": "doc01.design",
      "final_label": "some_concerns",
      "rationale": "针对两份分歧重新阅读后的裁决理由",
      "evidence_refs": [{"source": "paper.txt", "page": 1, "quote": "裁决所依据的连续原文"}],
      "basis": "re_read_source|additional_material|insufficient_evidence",
      "change_records": [{"from": "low/high", "to": "some_concerns", "reason": "实际原因"}]
    }
  ],
  "candidates": [{"candidate_id": "cand01", "title": "标题", "source": "快照 JSON 路径", "decision": "included|excluded|uncertain", "relevance": "相关性", "exclusion_reason": null}],
  "search_trace": {"scope": "范围", "queries": [], "screening": [], "reference_tracking": [], "iterations": []},
  "omissions": [{"kind": "no_result|permission|unsearched_source|metadata_missing", "detail": "具体限制", "impact": "影响"}],
  "uncertainties": ["尚未解决的事项"],
  "change_records": [{"step": "adjudication", "action": "实际操作", "reason": "原因"}]
}
```

没有分歧时 `decisions` 可以为空；有分歧而缺 decision 不会被脚本自动判为共识。裁决记录
只需覆盖 `disagree`、`missing_a`、`missing_b`，但可以增加对一致条目的主动复核。两次原始
文件保持只读，所有修改进入 decisions/change_records。
