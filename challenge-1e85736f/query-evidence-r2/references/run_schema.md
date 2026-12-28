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
- `included/excluded/needs_review` 以精确 DOI/标题审查单元组织。
- `incremental_results` 记录与上一快照的精确成员关系。
- 成员关系优先 DOI；标题回退只接受旧记录无 DOI 的情况。`baseline_match_basis` 说明匹配依据，显式 DOI 冲突不会被标题相同掩盖。
- 词项按 NFKC/casefold 归一化后的词法边界匹配，避免 `art` 命中 `cart`。Crossref 的 `message.items` 与 EuropePMC 的 `resultList.result` 保留指向真实数组的 JSON Pointer；根数组运行使用 `#/0`，不虚构 `runs` 包装。
- 人工/模型筛选必须含非空 `rationale`；缺失时回退到声明规则或保守待复核，并保留原始候选。
- `screening.csv` 是逐出现记录的可审查表格。
- `coverage.md` 只陈述保留响应能支持的覆盖与遗漏。
- `replay.json` 固定查询、范围、窗口、输入散列和算法版本。
