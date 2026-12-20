# appraisal.json 输入格式

以下是完全合成的结构模板。字段名是脚本接口，不是平台固定案例的答案。材料不支持的语义字段
应保留为不确定项；不得为了让校验通过而虚构引文，也不得删除台账中尚未筛选的实际候选。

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

## 离线检索台账与候选补丁

`index_sources.py` 递归读取实际 JSON，生成 `evidence_index.json/search_ledger`：

- `candidates`：标题、作者、年份、DOI/PMID/PMCID、刊名、`source` 和逐来源 `source_records`；
  DOI 等强标识相同，或规范化标题与年份相同的记录合并，`metadata_conflicts` 保留不同值；
- `queries`：输入中实际存在的查询字符串及 JSON Pointer；
- `reference_edges`：引用/图路径下明确给出的 source→target；
- `import_states`：输入中明确给出的本地导入字段及其位置，不据此推断导入已经成功。

当台账非空时，`appraisal.json/candidates` 可以只写补丁：`candidate_id`、`relevance`、`decision`、
`exclusion_reason` 和实际排序信息。finalize 按 `candidate_id`（也接受 DOI 或标题加年份匹配）合并
原始元数据与全部来源。每条台账候选都必须有决定；`excluded` 必须写 `exclusion_reason`。若补充
台账外候选，必须提供实际标题、来源和相关性，不得用虚构记录凑数。

## 校验行为

`index_sources.py` 为每个非空文本行生成稳定 `passage_id`，并记录 PDF 页码、页内行号、
章节和文本层 SHA-256。`finalize_appraisal.py` 检查：

1. `source_id` 与 `passage_id` 是否属于索引，每个已索引全文是否有评价；
2. `quote` 是否在对应 passage（或显式有序、连续 passage 组）中存在，禁止隔行拼接；
3. 每个文档是否有四个核心维度，以及每个非不适用判断是否有证据或缺失范围；
4. 每条候选是否有标题、来源、相关性和有效决定，台账候选是否全部完成筛选；
5. 标签是否来自受控词表，总体风险是否按 `rubric.md` 重算；
6. 案例声明的每个 `output_contract` 字段是否有值或明确的 `null` 原因。

校验错误不会让脚本静默修正引文，而是写入 `validation.errors`，最终状态为 `partial`。
