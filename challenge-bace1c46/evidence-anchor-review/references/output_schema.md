# appraisal.json 输入格式

以下是完全合成的结构模板。字段名是脚本接口，不是平台固定案例的答案。可以删除没有材料
支持的候选或评价，但不得为了让校验通过而虚构引文；缺失应保留为不确定项。

```json
{
  "schema_version": "evidence-anchor/v1",
  "candidates": [
    {
      "candidate_id": "cand01",
      "title": "原文标题",
      "authors": ["作者"],
      "year": "2024",
      "doi": "10.xxxx/xxxxx",
      "source": " snapshots/response.json 中的 JSON 路径或引用图节点 ",
      "relevance": "与 PICO/研究范围的具体对应",
      "decision": "included|excluded|uncertain",
      "exclusion_reason": null
    }
  ],
  "search_trace": {
    "scope": "研究问题、数据库/快照、日期和语言限制",
    "queries": [
      {"iteration": 1, "query": "实际查询字符串", "source": "本地响应文件", "hit_count": 0, "notes": "无结果也要记录"}
    ],
    "screening": [{"stage": "title/abstract", "rule": "预先说明的规则", "included": 0, "excluded": 0}],
    "reference_tracking": [{"from": "cand01", "action": "backward|forward|none", "result": "实际结果或未执行"}],
    "iterations": [{"iteration": 1, "change": "根据结果改变查询或筛选", "rationale": "原因"}]
  },
  "appraisals": [
    {
      "document_id": "doc01",
      "source_id": "src01",
      "identified_design": "按 Methods 原文识别",
      "items": [
        {
          "item_id": "doc01.design",
          "dimension": "research_design",
          "checkpoint": "设计与问题是否相称",
          "judgment": "low|some_concerns|high|insufficient_evidence|not_reported|not_applicable",
          "rationale": "解释证据如何支持该标签，不复述摘要",
          "evidence": [
            {"passage_id": "src01:p001:l0010", "quote": "从该 passage 复制的连续原文"}
          ],
          "absence_scope": null
        }
      ]
    }
  ],
  "omissions": [
    {"kind": "unsearched_source|no_result|metadata_missing|permission|possible_duplicate", "detail": "具体遗漏或冲突", "impact": "对候选集/评价的影响"}
  ],
  "uncertainties": ["材料或判断限制"],
  "change_records": [{"step": "semantic_appraisal", "action": "实际做过的操作", "reason": "原因"}]
}
```

## 校验行为

`index_sources.py` 为每个非空文本行生成稳定 `passage_id`，并记录 PDF 页码、页内行号、
章节和文本层 SHA-256。`finalize_appraisal.py` 检查：

1. `source_id` 与 `passage_id` 是否属于索引；
2. `quote` 是否在对应 passage（或显式连续 passage 组）中存在；
3. 每个文档是否有四个核心维度，以及每个非不适用判断是否有证据或缺失范围；
4. 标签是否来自受控词表，总体风险是否按 `rubric.md` 重算；
5. 案例声明的每个 `output_contract` 字段是否有值或明确的 `null` 原因。

校验错误不会让脚本静默修正引文，而是写入 `validation.errors`，最终状态为 `partial`。
