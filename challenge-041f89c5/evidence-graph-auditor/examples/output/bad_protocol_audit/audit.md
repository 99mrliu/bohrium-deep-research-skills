# Evidence audit

Status: **failed**

Exact-text and graph audit only; semantic support and global novelty require Agent review.

## Counts

- source_records: 0
- unique_identities: 0
- passages: 0
- claims: 1
- conflicting_claims: 0

## Question and decision coverage

- Missing question fields: none
- Missing core decision areas: none
- Search mode: prospective
- Search limits: Invalid fixture: planned-only protocol with fabricated outcomes and an executed entry.
- Search `planned` synthetic future database: synthetic future query; hits=7; date=2026-01-01
- Search `executed` synthetic contradictory executed channel: synthetic query inserted to contradict prospective mode; hits=0; date=2026-01-02

## Source identity and hashes

| source | identity | text SHA-256 | artifact SHA-256 |
|---|---|---|---|

## Claims and conflicts

- `C-PLANNED` (unknown): roles={}; verified_support=False

## Errors

- search.entries[0] planned query cannot report hits_observed
- search.entries[0] planned query cannot report date_executed
- search.entries[0] planned query cannot report results_summary
- search.entries[0] planned query cannot report retrieved_titles
- prospective search cannot contain executed entries; use mixed mode

## Warnings

- C-PLANNED: novelty claim lacks nearest_work or no_nearest_work_reason

Machine validation does not establish semantic support or global novelty.
