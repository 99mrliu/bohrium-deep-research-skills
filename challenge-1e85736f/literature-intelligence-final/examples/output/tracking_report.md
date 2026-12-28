# 文献追踪与新颖性报告：synthetic-quality-001

- 研究问题：Which synthetic studies address both perovskite materials and moisture stability?
- 时间窗：2026-12-08T00:00:00Z → 2026-12-16T00:00:00Z（UTC，左闭右开）
- 上一快照：loaded（sha256 162a02dd8d0325ecca788583d09560945a96abc7669b1aedfc7f9ac470cff6e3，1 条记录）
- 运行状态：partial；算法版本：search-quality-auditor-1.1

> 新颖性仅相对上一快照判定：`new_relative_to_snapshot` 不等于全球首次发表；预印本与正式版不做版本等价推断。

## 汇总

- 原始候选 5 条 → 精确审查单元 4 个；精确重复抑制 1 条。
- 相对快照新增 3；已见 1；基线未知 0。
- 纳入 2；排除 1；待复核 1。

## 新增文献（相对上一快照）

### Moisture stability of a synthetic perovskite
- DOI：[10.1000/synth.included](https://doi.org/10.1000/synth.included)
- 标题：Moisture stability of a synthetic perovskite
- 作者：Ada Lovelace; Grace Hopper
- 期刊/来源：Journal of Synthetic Perovskite Studies
- 出版日期：2026-12-10（保留字段 `issued`）
- 入库/索引日期：2026-12-12T00:00:00Z（保留字段 `indexed_at`）
- 记录类型：journal-article
- 纳排判定：**include**（MATERIAL; STABILITY）
- 判定理由：All required declared facets matched in retained source text.
- 新颖性依据：Exact review key doi:10.1000/synth.included absent from previous snapshot (sha256 162a02dd8d0325ecca788583d09560945a96abc7669b1aedfc7f9ac470cff6e3); novelty is snapshot-relative, not global first publication.
- 窗口关系：within_window（使用 indexed_at）
- 证据定位：`search_runs.json#/runs/0/candidates/0`（运行 `crossref-main`，来源 Crossref）

### Synthetic catalyst kinetics
- DOI：[10.1000/synth.excluded](https://doi.org/10.1000/synth.excluded)
- 标题：Synthetic catalyst kinetics
- 作者：Edsger Dijkstra
- 期刊/来源：Synthetic Catalysis Reports
- 出版日期：2026-12-11（保留字段 `issued`）
- 入库/索引日期：未提供
- 记录类型：journal-article
- 纳排判定：**exclude**（REQUIRED_FACET_ABSENT）
- 判定理由：Required facet(s) absent from declared searchable text: MATERIAL, STABILITY
- 新颖性依据：Exact review key doi:10.1000/synth.excluded absent from previous snapshot (sha256 162a02dd8d0325ecca788583d09560945a96abc7669b1aedfc7f9ac470cff6e3); novelty is snapshot-relative, not global first publication.
- 窗口关系：within_window（使用 issued）
- 证据定位：`search_runs.json#/runs/0/candidates/2`（运行 `crossref-main`，来源 Crossref）

### Perovskite moisture stability metadata-only record
- DOI：[10.1000/synth.review](https://doi.org/10.1000/synth.review)
- 标题：Perovskite moisture stability metadata-only record
- 作者：未提供
- 期刊/来源：未提供
- 出版日期：未提供
- 入库/索引日期：未提供
- 身份缺口：authors, venue, publication_date
- 纳排判定：**review**（ABSTRACT_REQUIRED_FOR_INCLUSION）
- 判定理由：Title/keyword facets matched, but this case requires abstract evidence for inclusion.
- 新颖性依据：Exact review key doi:10.1000/synth.review absent from previous snapshot (sha256 162a02dd8d0325ecca788583d09560945a96abc7669b1aedfc7f9ac470cff6e3); novelty is snapshot-relative, not global first publication.
- 窗口关系：date_unknown（无可用日期）
- 证据定位：`search_runs.json#/runs/0/candidates/3`（运行 `crossref-main`，来源 Crossref）

## 已见文献（上一快照已收录）

### Humidity response of a previously seen synthetic perovskite
- DOI：[10.1000/synth.old](https://doi.org/10.1000/synth.old)
- 标题：Humidity response of a previously seen synthetic perovskite
- 作者：Alan Turing
- 期刊/来源：Synthetic Humidity Letters
- 出版日期：2026-12-05（保留字段 `issued`）
- 入库/索引日期：2026-12-10T00:00:00Z（保留字段 `indexed_at`）
- 记录类型：journal-article
- 纳排判定：**include**（MATERIAL; STABILITY）
- 判定理由：All required declared facets matched in retained source text.
- 新颖性依据：Exact review key doi:10.1000/synth.old present in previous snapshot (sha256 162a02dd8d0325ecca788583d09560945a96abc7669b1aedfc7f9ac470cff6e3).
- 窗口关系：within_window（使用 indexed_at）
- 证据定位：`search_runs.json#/runs/0/candidates/1`（运行 `crossref-main`，来源 Crossref）

## 基线未知（快照缺失或损坏）

（本组为空。）

## 精确重复抑制

| 重复出现 | 链接到首个审查单元 | 去重键 |
|---|---|---|
| `search_runs.json#/runs/1/candidates/0` | `search_runs.json#/runs/0/candidates/0` | `doi:10.1000/synth.included` |

## 待复核队列

- `search_runs.json#/runs/0/candidates/3` Perovskite moisture stability metadata-only record：Title/keyword facets matched, but this case requires abstract evidence for inclusion.

## 已知文献回召探针

- known-seed-1：未回召，需检查查询词/来源/时间过滤/权限（无匹配）。

## 查询族设计与来源覆盖

逐运行的查询族设计说明、来源 × 查询族覆盖矩阵、窗口一致性与身份证据完整度见 `coverage.md`；逐次运行的完整查询、窗口、状态与响应定位见 `replay.json`。

## 追踪时间线

- window_start：2026-12-08T00:00:00Z
- [2026-12-16T08:00:00Z] 运行 `crossref-main`（Crossref/material_stability）：success，候选 4。
- [2026-12-16T08:05:00Z] 运行 `crossref-repeat`（Crossref/material_stability）：success，候选 1。
- [2026-12-16T08:10:00Z] 运行 `europepmc-citations`（EuropePMC/citation_expansion）：timeout，候选 0。
- window_end：2026-12-16T00:00:00Z
- 快照比对：状态 loaded；新增 3、已见 1、基线未知 0、精确重复抑制 1。

## 边界声明

- 本报告只覆盖保留的查询响应与上一快照；不推断全球召回、不声称全球首次发表。
- 去重键定义：Exact review key = 'doi:' + normalized DOI (NFKC casefold, URL/doi: prefix stripped) when a DOI exists; otherwise 'title:' + NFKC-casefolded alphanumeric-only title; otherwise the response locator. Exact keys only reduce duplicate screening workload; no preprint/version equivalence is inferred.
- 窗口关系定义：Window relation compares the retained indexing/deposit date (preferred) or publication date against [window.start, window.end) in UTC. Partial dates (year/month) are compared as full intervals; overlap with a window edge is reported as boundary_ambiguous, never silently rounded.
- 下一窗口追踪：把本次输出的 `snapshot.json` 作为下一次运行的 `previous_snapshot`，即可复算增量。
- 遗漏与未完成项见 `result.json` 的 `omissions` 与 `coverage.md`。
