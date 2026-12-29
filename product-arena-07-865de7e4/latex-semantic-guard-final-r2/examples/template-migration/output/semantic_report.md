# LaTeX semantic audit

Status: **PASS**

Declared/observed changes: 8
Undeclared changes: 0
Declared but unobserved changes: 0
Unresolved references: 0
Duplicate labels: 0
Citations missing from .bib: 0

This is a synthetic example report.
## Approved changes

- `math` at `main.tex:M001`: `\alpha+\beta=1\label{eq:balance}` → `\alpha+\gamma=1\label{eq:balance}`; reason: 合成任务要求修正公式第二项符号; source: `task.md:L6`.
- `table_cell` at `main.tex:T01R02C02`: `0.41` → `0.42`; reason: 合成任务要求修正表格单元格; source: `task.md:L7`.
- `table_layout` at `main.tex:T01`: `{lcc}` → `{p{2.2cm}cc}`; reason: 合成任务要求调整第一列宽; source: `task.md:L7`.
- `environment` at `environment`: `None` → `begin:abstract`; reason: 会议模板要求补充摘要环境; source: `task.md:L5`.
- `environment` at `environment`: `None` → `end:abstract`; reason: 会议模板要求补充摘要环境; source: `task.md:L5`.
- `documentclass` at `documentclass`: `article` → `None`; reason: 合成任务要求迁出 article 文档类; source: `task.md:L5`.
- `documentclass` at `documentclass`: `None` → `synthconf`; reason: 合成任务要求使用随案本地会议模板; source: `task.md:L5`.
- `package` at `package`: `booktabs` → `None`; reason: 本地模板已加载 booktabs，移除导言区重复加载; source: `revised/synthconf.cls.txt:L4`.

## Undeclared changes


## Reference integrity

- Broken references: none
- Duplicate labels: none
- Missing citation keys: none

## Scope

Structural conservation is not a proof of scientific correctness or compilability. Review the source and compile independently.
