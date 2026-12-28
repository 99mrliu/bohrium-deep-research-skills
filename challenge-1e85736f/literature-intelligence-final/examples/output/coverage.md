# 检索覆盖与遗漏审计：synthetic-quality-001

本报告只覆盖保留的查询响应；不推断全球文献覆盖率。

| Run | 来源 | 查询族 | 状态 | 候选数 | 查询 |
|---|---|---|---|---:|---|
| crossref-main | Crossref | material_stability | success | 4 | perovskite AND (moisture stability OR humidity) |
| crossref-repeat | Crossref | material_stability | success | 1 | perovskite moisture stability |
| europepmc-citations | EuropePMC | citation_expansion | timeout | 0 | REF:SYNTHETIC-SEED |

## 已知文献回召探针

- known-seed-1：未回召，需检查覆盖（无匹配）。

## 遗漏边界与未完成项

- Run europepmc-citations (EuropePMC) was timeout; its result set is not claimed complete.
- Known-item probe known-seed-1 was not found; inspect query/source coverage without claiming global absence.
- Expected source EuropePMC has no successful retained run.
- Expected query family citation_expansion has no successful retained run.
- Some records require relevance review because metadata or scope evidence is insufficient.

## 查询族设计与覆盖说明

### 查询族 `citation_expansion`
- 运行 `europepmc-citations`（EuropePMC）：`REF:SYNTHETIC-SEED`
  - 目的：Synthetic citation expansion along the case seed SYNTHETIC-SEED; only retained graph edges would be followed.
  - 覆盖概念：["citation neighborhood of the known seed"]
  - 预期补充作用：Citation-network papers missed by the core concept query.

### 查询族 `material_stability`
- 运行 `crossref-main`（Crossref）：`perovskite AND (moisture stability OR humidity)`
  - 目的：Synthetic core-concept query: intersect the perovskite material facet with the moisture-stability facet.
  - 覆盖概念：["MATERIAL", "STABILITY"]
  - 来源语法：Crossref boolean query over title/abstract fields
  - 预期补充作用：Primary candidate set for both declared facets.
- 运行 `crossref-repeat`（Crossref）：`perovskite moisture stability`
  - 目的：Synthetic compact-query variant without boolean grouping; checks duplicate workload and query-form sensitivity.
  - 覆盖概念：["MATERIAL", "STABILITY"]
  - 预期补充作用：Duplicate suppression evidence for the same review unit.

## 来源 × 查询族覆盖矩阵

| 来源 \ 查询族 | citation_expansion | material_stability |
|---|---|---|
| Crossref | 未运行（预期缺口） | 成功(5 候选) |
| EuropePMC | timeout（缺口） | 未运行（预期缺口） |

## 窗口一致性

- 运行 `crossref-main`：窗口与案例一致（2026-12-08T00:00:00Z → 2026-12-16T00:00:00Z）。
- 运行 `crossref-repeat`：窗口与案例一致（2026-12-08T00:00:00Z → 2026-12-16T00:00:00Z）。
- 运行 `europepmc-citations`：窗口与案例一致（2026-12-08T00:00:00Z → 2026-12-16T00:00:00Z）。
- 延迟入库说明：窗口关系优先使用保留的入库/索引日期（indexed/deposited/created），出版日期另行保留；两者不一致时不互相覆盖。

## 候选身份证据完整度

- doi：5/5 条候选具备（缺失只登记为身份缺口，不补造）。
- authors：3/5 条候选具备（缺失只登记为身份缺口，不补造）。
- venue：3/5 条候选具备（缺失只登记为身份缺口，不补造）。
- publication_date：3/5 条候选具备（缺失只登记为身份缺口，不补造）。
- indexed_date：2/5 条候选具备（缺失只登记为身份缺口，不补造）。

## 追踪时间线

- window_start：2026-12-08T00:00:00Z
- [2026-12-16T08:00:00Z] 运行 `crossref-main`（Crossref/material_stability）：success，候选 4。
- [2026-12-16T08:05:00Z] 运行 `crossref-repeat`（Crossref/material_stability）：success，候选 1。
- [2026-12-16T08:10:00Z] 运行 `europepmc-citations`（EuropePMC/citation_expansion）：timeout，候选 0。
- window_end：2026-12-16T00:00:00Z
- 快照比对：状态 loaded；新增 3、已见 1、基线未知 0、精确重复抑制 1。
