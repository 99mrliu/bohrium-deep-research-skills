# 参考集身份与分母治理政策

规则版本：`reference-identity-v1.0`。本政策只处理本地材料中的身份、去重、可用性与命中证据；不推断远程数据库状态，不代替全文纳排。

## 1. 分母来源的硬边界

只有处于显式已知相关上下文的记录才可进入原始参考池：`reference_set`、`known_references`、`seed_references`、`retained_references`、`known_related_references`、`known_relevant_references`、`included_references`、`reference_graph`、`known_reference_graph`、`eligible_references`。CSV 还接受逐行显式 `context=reference_set`（或上述等价上下文）、`record_role=known_reference`、`known_relevant=true`。

`queries`、`iterations`、`hits`、`candidates`、Crossref/Europe PMC/publisher 响应和 local import 只提供查询证据。即使其中出现一条从未见过的论文，也只能列为候选，绝不反填已知相关分母。没有文件命名规则可以替代这一内容判定。

显式 `eligible=false`、`include=false`、`relevant=false`、`excluded=true` 可排除一条参考；案例级 `reference_policy.exclude_retracted=true` 或 `exclude_fulltext_unavailable=true` 也可排除。排除原因入 ledger。其余情况下，撤稿与全文不可用只是 usability 标志。

## 2. 规范化与强标识

- **DOI**：Unicode/URL 解码后转小写；去 `doi:`、`https://doi.org/`、`https://dx.doi.org/` 等前缀、空白与常见句末标点；须匹配 `10.<4–9 位数字>/<非空后缀>`。匹配使用规范值，原始记录仍可通过 provenance 回查。
- **PMID**：去 PMID 前缀或明确的 PubMed URL 前缀后，仅接受完整数字串；含其他字母或混杂字符的值不通过删除字符“修复”为标识符。
- **PMCID**：去 PMC/PMCID 前缀或明确的 PubMed Central URL 前缀后，仅接受 `PMC<digits>`；异常值保持未规范状态，不得静默改写。
- **arXiv**：去 arXiv URL、`arxiv:` 和 `.pdf`，保留版本号（如 `v2`）；不同版本不自动合并。
- 标识符规范化不等于远程验证。材料没有返回的 Crossref、PubMed 或出版商状态必须写“未核实”，不能补造。

## 3. 合并、冲突与版本

按以下顺序处理：

1. **兼容的共享强标识**：规范 DOI/PMID/PMCID/arXiv 相同，且没有标题、同类标识或版本冲突，可合并为同一 work。
2. **精确元数据三元组**：规范化标题 + 第一作者 + 年完全一致，且无标识/版本冲突，可作为重复合并证据。
3. **冲突隔离**：同 DOI 但标题不同，或同标题但 DOI/其他同类强标识不同，写入 `identity_decisions.json`，记录双方 provenance，保持分开并标为 unresolved。不得为了得到较高覆盖率而静默合并或任选一个标识。
4. **版本隔离**：preprint、accepted manuscript、VOR 等版本不自动合并。只有材料给出明确身份关系且通过上述无冲突检查时，才可保留为同一 work；否则分别保留并要求人工裁决。
5. **证据不足**：既无标题又无强标识的记录标为 unresolved。只有标题或不全元数据的记录可进入分母，但通常只能产生候选，不能自动成为严格命中。

重复合并后的 ledger 只有一个 `reference_id`，但 `provenance` 数组保留每一次出现的来源文件、JSON 路径或 CSV 行号和原始记录 ID。合并不会丢弃来源。

Eligible unresolved work **保留在分母**，严格命中固定为 0；这使身份问题不能被用来抬高覆盖率，并触发 `status=partial`。

## 4. 命中证据等级

严格命中只有两类：

1. `doi_exact`、`pmid_exact`、`pmcid_exact`、`arxiv_exact`：已解决身份与候选的规范强标识一致，且无冲突。
2. `title_first_author_year_exact`：标题、第一作者、年均规范化后完全一致，且无冲突。这是本地元数据证据，不冒充人工全文裁决。

以下来只能是 candidate，`verified_hit=false`：

- 标题编辑相似度达到脚本阈值 0.88，且作者或年份提供支持；
- 只有精确标题，作者/年不全；
- 精确标识对应的是 unresolved/conflicting 身份；
- 同标题但标识冲突。

`raw_naive` 特意把重复候选观察和近似候选都计入原始观察数，用于展示宽松口径与严格口径的差异；它不是正式覆盖率，也可能大于 100%。

## 5. 可用性、相关性与遗漏

- `retracted=true`、`fulltext_unavailable=true` 会进入 `usability_flags`，但默认不删除、不排除、不自动判不相关。
- 未命中不等于不相关；空查询结果只说明所给本地响应中没有可验证匹配。
- 不把“数据库未收录”“全文不支持”等写成事实，除非材料给出直接证据。残余项应绑定已有 query_id、字段、时间窗和候选定位；没有证据时明确写“无法归因”。
- 对残余参考，优先建议使用规范 DOI 精确查询；无 DOI 时使用精确标题并核对第一作者和年。只能调用平台提供的本地接口，保存原始响应，再复跑脚本。

## 6. 补检增量与复核

Before 集合来自 baseline 的严格命中参考 ID。After 集合来自 baseline + supplemental/local import 的严格命中参考 ID。只有 `after - before` 中、且本次 supplemental 响应有严格证据的参考，才在 repair register 中 `delta=1`。重复确认和近似候选均 `delta=0`。

复核时必须检查：

- `after.strict.numerator = before.strict.numerator + delta_verified_hits`；
- 分母等于 frozen eligible unique ledger 行数，包含 eligible unresolved；
- 每条 delta 都有此前未覆盖证明、query_id、match_rule 和原始响应定位；
- 每条残余都在 missed/residual 清单中，且近似候选没有被当作严格命中。
