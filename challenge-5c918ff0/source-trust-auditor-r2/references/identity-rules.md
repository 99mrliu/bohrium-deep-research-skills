# Identity decision table

| Evidence | Decision |
|---|---|
| 任意 DOI/PMID/PMCID 相同，且其他标识符不矛盾 | merge |
| 任一标识符不同，但作品证据成立（其他 ID 相同，或标题极相似，或标题+作者+年份支持） | conflict；不自动合并 |
| 无共同 ID；标题 ≥0.92、作者 ≥0.75、年份兼容 | merge，仍保留字段 alternatives |
| 无共同 ID；不同 DOI 但主题/作者均不支持同一作品 | separate，不是 conflict |
| preprint/journal 或年份冲突 | 不自动合并；保守分开并保留 review |

所有自动合并需通过簇内 all-member guard，防止 A–B–C 传递链把互相冲突的记录合并。400 条观察以上只使用精确 ID 候选，并明确 fuzzy candidate completeness=false。

字段优先级只能来自 case 的 `field_priority`，默认按稳定 observation ID 排序。没有优先级时不声称某库天然更权威。
