# LaTeX semantic audit

Status: **PASS**

Declared/observed changes: 2
Undeclared changes: 0
Declared but unobserved changes: 0
Unresolved references: 0
Duplicate labels: 0
Citations missing from .bib: 0

This is a synthetic example report.
## Approved changes

- `math` at `M001`: `\alpha+\beta=1\label{eq:relation}` → `\alpha+\gamma=1\label{eq:relation}`; reason: 合成任务明确要求将第二项符号改为 gamma; source: `task.md:L5`.
- `table_cell` at `T01R02C02`: `0.42` → `0.43`; reason: 合成任务明确要求修正该单元格; source: `task.md:L6`.

## Undeclared changes


## Reference integrity

- Broken references: none
- Duplicate labels: none
- Missing citation keys: none

## Scope

Structural conservation is not a proof of scientific correctness or compilability. Review the source and compile independently.
