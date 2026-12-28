# 检索运行适配格式

运行适配器把实际案例约束和真实响应位置传给审计器。以下为结构说明，不是可复用的正式答案：

```json
{
  "case_id": "actual-id",
  "research_question": "actual question",
  "window": {"start": "2026-01-01T00:00:00Z", "end": "2026-01-08T00:00:00Z"},
  "scope": {
    "facets": [{"id": "OBJECT", "terms": ["actual term"], "required": true}],
    "exclude_terms": [],
    "abstract_required_for_exclusion": true,
    "abstract_required_for_inclusion": false,
    "expected_sources": ["Crossref"],
    "query_families": ["core"]
  },
  "search_runs": ["/app/work/runs.json"],
  "previous_snapshot": "/input/previous.json",
  "known_items": [{"id": "actual-seed", "doi": "actual DOI if supplied"}],
  "output_contract": {}
}
```

`runs.json` 使用以下结构：

```json
{
  "runs": [
    {
      "run_id": "stable-run-id",
      "source": "Crossref",
      "query_family": "core",
      "query": "actual complete query",
      "status": "success",
      "window": {"start": "...", "end": "..."},
      "candidates": [{"DOI": "...", "title": "...", "abstract": "..."}]
    }
  ]
}
```

运行记录可选携带设计说明与执行时间字段（进入覆盖报告，不影响判定）：`purpose`、`concept_coverage`、`source_syntax`、`expected_contribution`、`executed_at`。

候选身份字段原样保留即可被提取：Crossref 的 `DOI/title/author/container-title/issued/published-print/published-online/created/deposited/indexed/type/publisher`，EuropePMC 的 `doi/title/authorString/authorList/journalTitle/journalInfo/pubYear/firstPublicationDate/electronicPublicationDate/pmid/pmcid/id/source`，以及出版方响应中的常见 `doi/title/authors/venue/publication_date` 字段。审计器只提取已存在的值；缺失登记为 `identity_gaps`，不补造。

也可把原始 Crossref/EuropePMC 响应放在 `response` 字段。失败的运行必须保留 `status`（如 `timeout`、`rate_limited`、`permission_denied`、`schema_changed`）和真实 `error`，不能伪造 `candidates: []` 的成功语义。

需要人工/模型筛选时，在适配副本的候选中增加：

```json
{
  "screening": {
    "decision": "include",
    "criterion_ids": ["OBJECT", "METHOD"],
    "rationale": "Specific source-text reason",
    "evidence_fields": ["abstract"],
    "matched_facets": [{"facet_id": "OBJECT", "terms": ["actual matched term"]}]
  }
}
```

`decision` 仅接受 `include/exclude/review`。该判断和理由会进入 `change_records`；原始输入不修改。

## 输出定位

- `candidates` 保留每次出现的原始记录、查询和响应指针。
- `candidates[].identity` 是提取的身份证据：DOI 回链、作者、期刊、出版/入库日期（含来源字段）、来源记录号与身份缺口。
- `included/excluded/needs_review` 以精确 DOI/标题审查单元组织。
- `incremental_results` 记录与上一快照的精确成员关系，并附新颖性分类、依据、窗口关系与所用日期。
- `tracking` 汇总时间窗、上一快照散列与记录数、运行时间线、新颖性计数、去重键定义与下一快照入口。
- `screening.csv` 是逐出现记录的可审查表格。
- `coverage.md` 只陈述保留响应能支持的覆盖与遗漏。
- `coverage.md` 另附查询族设计说明、来源 × 查询族覆盖矩阵、窗口一致性、身份证据完整度与追踪时间线。
- `tracking_report.md` 是逐条可读的新颖性/相关性报告：新增、已见、基线未知分组，DOI 回链与身份证据，判定理由与新颖性依据，重复抑制与待复核队列。
- `snapshot.json` 导出本次审查单元的去重键与身份摘要，可作为下一窗口运行的 `previous_snapshot`。
- `replay.json` 固定查询、范围、窗口、输入散列、上一快照散列、运行文件散列、快照导出散列和算法版本。
