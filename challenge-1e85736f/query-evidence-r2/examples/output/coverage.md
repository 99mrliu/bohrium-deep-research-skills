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
