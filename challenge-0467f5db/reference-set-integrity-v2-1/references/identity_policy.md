# 参考集身份与分母治理政策

规则版本：`reference-identity-v2.1`；canonical schema：`canonical-reference-audit-v2.1`。本政策只处理本地材料中的身份、去重、查询响应、可用性与命中证据；不推断远程数据库状态，不代替全文纳排。

## 1. 分母来源与祖先隔离

只有处于显式已知相关上下文的记录才可进入原始参考池：`reference_set`、`known_references`、`known_reference_set`、`seed_references`、`retained_references`、`known_related_references`、`known_relevant_references`、`included_references`、`reference_graph`、`known_reference_graph`、`eligible_references`。CSV 还接受逐行显式 `context=reference_set`（或上述等价上下文）、`record_role=known_reference`、`known_relevant=true`。

扫描器携带祖先角色。位于 `query/queries/response/hits/candidates/search_results/screening/screening_results/local import` 等子树下的 `included_references`、`eligible_references` 或其他参考样式字段，**不得隐式进入分母**。只有独立的真实已知相关上下文，或通过角色、原始定位和原文摘录完整验证的 canonical sidecar 才能加入。同一记录同时出现在 `case.reference_set` 与 `queries.response.included_references` 时只保留前者的 provenance，不制造第二次 raw 观察。

`queries`、`iterations`、Crossref/Europe PMC/publisher 响应和 local import 只提供查询证据。即使其中出现一条从未见过的论文，也只能列为候选，绝不反填已知相关分母。没有文件命名规则可以替代内容判定。

在显式 `reference_graph/known_reference_graph` 内，图节点自身的 `references`、`retained_references`、`known_references` 或嵌套 reference graph 仍是保留参考上下文，递归进入原始参考池并保留完整 locator。该递归不扩展到普通 reference_set 记录的外部引文，也不扩展到查询、响应或命中子树。

显式 `eligible=false`、`include=false`、`relevant=false`、`excluded=true` 可排除一条参考；案例级 `reference_policy.exclude_retracted=true` 或 `exclude_fulltext_unavailable=true` 也可排除。排除原因入 ledger。其余情况下，撤稿与全文不可用只是 usability 标志。

### Canonical sidecar 的证据门槛

PDF 或私有结构必须先由 Agent 用平台实际提供的 PDF 工具或人工结构映射检查。Sidecar 写入 `/app/work`，参考记录必须有：

- `record_role=known_reference` 与 `known_relevant=true`；查询则有 `record_role=query`；
- `original_provenance` 或 `source_provenance` 字典；
- 原始 `source_file`、源文件实际 `sha256`；
- `page/page_number/pages` 或 `json_locator/locator`；
- 能支持角色与身份的原文 `excerpt`。

脚本保留 sidecar 自身 locator 和上述原始定位。缺角色、原始文件、哈希、定位或摘录的记录不得进入分母，并列作审计问题。不得按文件名、领域标签或“看起来相关”补造角色和值。PDF 无工具、读取失败或 sidecar 哈希无法对应输入源时必须 partial。

## 2. 规范化与强标识

- **标题**：普通标量直接保留；Crossref 数组标题取首个非空标量。不得把数组清空后据此宣称标题兼容；原始数组仍在输入源中可回查。
- **DOI**：Unicode/URL 解码后转小写；去 `doi:`、`https://doi.org/`、`https://dx.doi.org/` 等前缀、空白与常见句末标点；须匹配 `10.<4–9 位数字>/<非空后缀>`。匹配使用规范值，原始记录仍可通过 provenance 回查。
- **PMID**：去 PMID 前缀或明确的 PubMed URL 前缀后，仅接受完整数字串；含其他字母或混杂字符的值不通过删除字符“修复”为标识符。
- **PMCID**：去 PMC/PMCID 前缀或明确的 PubMed Central URL 前缀后，仅接受 `PMC<digits>`；异常值保持未规范状态，不得静默改写。
- **arXiv**：去 arXiv URL、`arxiv:` 和 `.pdf`，保留版本号（如 `v2`）；不同版本不自动合并。
- 标识符规范化不等于远程验证。材料没有返回的 Crossref、PubMed 或出版商状态必须写“未核实”，不能补造。

## 3. 身份簇、冲突与版本

按以下顺序处理：

1. **共享强标识先成簇**：规范 DOI/PMID/PMCID/arXiv 相同的记录先保留为一个 identity cluster，再检查兼容性。
2. **兼容重复**：共享强标识且没有标题、同类标识或版本冲突，可合并为 resolved work；没有共享标识时，规范化标题 + 第一作者 + 年完全一致且无冲突，也可作为重复合并证据。
3. **同簇冲突不拆分造假**：同 DOI 但标题不同，或共享其他强标识但有标题/版本冲突，保留为**一个 unresolved identity cluster**。例如两条原始记录必须得到 raw=2、unique/eligible=1、unresolved=1、strict=0，而不是两个 residual。Ledger 保留全部 `provenance` 和 `title_variants`。
4. **同标题强标识冲突仍分开**：同标题但 DOI/其他同类强标识不同，写入 `identity_decisions.json`，保留双方 provenance，保持两个 unresolved works。不得为了提高覆盖率任选其一。
5. **版本隔离**：preprint、accepted manuscript、VOR 等版本不自动合并。共享强标识但版本冲突时成为未决簇；无共享标识且同标题版本冲突时分别保留。
6. **证据不足**：既无标题又无强标识的记录标为 unresolved。只有标题或不全元数据的记录可进入分母，但通常只能产生候选，不能自动成为严格命中。

兼容重复合并后的 ledger 只有一个 `reference_id`，`provenance` 数组保留每次出现；未决簇同样保留全部出现，不丢弃冲突标题。

Eligible unresolved work 保留在下界分母，严格命中固定为 0，并触发 `status=partial`。

### 分母上界与覆盖敏感性

Manifest 同时给出：

- `denominator_lower_bound = eligible unique identity clusters`；
- `denominator_upper_bound = 下界 + eligible unresolved shared-ID cluster 中额外 raw variants`；
- before/after 在两个分母上的覆盖敏感性，其中 `coverage_lower_bound = strict numerator / denominator_upper_bound`。

兼容重复不会抬高上界；已分开的同标题不同 DOI 冲突已各自计入下界。上界是“变体可能代表不同作品”的敏感性口径，不是身份裁决，也不能据此改写正式 frozen denominator。

## 4. 查询 run 与命中证据等级

每个 canonical query 有稳定 `run_uid`：对 `source + phase + iteration + query_id` 做 SHA-256，取前 24 个十六进制字符并加 `RUN-`；只有缺 query_id 时才加入 definition locator。这样分离保存的定义与响应合为同一 run，且定义中的 `has_response=false` 不覆盖真实响应。内部 cells、候选、矩阵和 repair 全部以 `run_uid` 为键；`query_id` 仅用于展示。相同 query_id 可安全出现在不同 phase/iteration；若同一 phase 内确有重复执行，材料必须给出不同 iteration，不能把定义与响应误当成两次执行。

每 run 记录实际响应状态/错误（来自 `error/status/response_status` 等）、是否 definition-only、返回候选数、真正空结果、strict IDs、repeat IDs 和 candidate-only IDs。Generic `status` 只有终态或 HTTP 状态码才建立响应；`pending/planned/running` 不建立响应。显式 `response_status/http_status/status_code` 表示响应状态，HTTP 4xx/5xx、timeout/error 不是空结果；只有查询定义没有响应也不是观测到的空响应。

严格命中只有两类：

1. `doi_exact`、`pmid_exact`、`pmcid_exact`、`arxiv_exact`：已解决身份与候选的规范强标识一致，且标题、版本和其他标识兼容。
2. `title_first_author_year_exact`：标题、第一作者、年均规范化后完全一致，且无标识/版本冲突。这是本地元数据证据，不冒充人工全文裁决。

以下只能是 candidate，`verified_hit=false`：

- 共享标识但标题或版本冲突；
- 精确标识对应 unresolved/conflicting 身份；
- 同标题但标识或版本冲突；
- 标题编辑相似度达到阈值 0.88，且作者或年份提供支持；
- 只有精确标题，作者/年不全。

兼容的共享标识匹配仍为 strict。冲突匹配必须写入 `identity_decisions.json` 的 query-reference 冲突决策。

`raw_naive` 把重复候选观察和近似候选都计入原始观察数，用于展示宽松口径与严格口径的差异；它不是正式覆盖率，也可能大于 100%。

## 5. 逐 run 残余归因

每条 residual 都有 `per_query_attribution`，逐 run 保存 `run_uid/query_id/query_text/source/searched_fields/time_window/response_status/error`、候选 locators、证据强度、cause、contributing causes 和 observed/inferred 边界。允许的原因仅为：

- `time_window_excluded`：参考年份明确在可解析的显式窗口外；年份和窗口是 observed facts，“窗口导致排除”是 inferred，不能冒充响应方说明；
- `identifier_field_excluded`：查询含目标规范 DOI/PMID，且显式 fields 排除相应标识字段；属于 inferred；
- `source_error`：实际 error/timeout/failure；属于 observed，不能写成空结果；
- `identity_conflict`：实际候选有标识、标题或版本冲突；属于 observed；
- `unattributed_local_nonmatch`：有本地响应但没有足够证据作上述归因；
- `unknown`：只有定义或证据不足。

未命中不等于不相关，也绝不据此写“数据库未收录”。报告给出每条 residual 的 outcome、cause 和 JSON 证据入口。

## 6. 定向补检、唯一增量与闭环

Before 集合来自 baseline 的严格命中参考 ID；After 集合来自 baseline + supplemental/local import 的严格命中参考 ID。`after-before` 必须等于唯一新增 strict ID 集，每个 ID 只产生一条 delta=1 repair。多个 supplemental 命中同一参考时，后续 run 是 repeat，delta=0；重复 baseline 确认、空补检和 candidate-only 也都 delta=0，并在 `repair_register.per_run` 留账。Repair 的主证据必须来自 `per_run.new_strict_reference_ids` 实际分配该 ID 的 run，不得按哈希型 run_uid 的字典序改选后续重复 run。

Directed supplemental run 必须满足至少一项：

1. `target_reference_ids` 或 `reference_ids` 显式指向 ledger/raw reference ID；
2. `query_text` 含目标规范 DOI/PMID；
3. `query_text` 含目标完整精确标题。

每条 baseline miss 都登记 `repair_run_uids`、`repair_outcome`、`closure_state/blocker` 和实际响应证据：

- after 已覆盖：`repaired/closed`；
- 残余有实际定向响应但没有严格命中：`targeted_empty/closed_empty` 或 `targeted_candidate_only/closed_candidate_only`；
- 没有任何定向 run：`untargeted/open`；只有定义没有响应：`targeted_no_response/open`；只有错误/超时：`targeted_source_error/open`。

只要存在 residual 没有任何定向 supplemental run，状态就是 partial。无残余时无需补检即可 complete。所有残余都有实际定向空响应或未验证候选且无其他 blocker 时可以 complete；unresolved identity、查询冲突、响应错误、未知必需合同字段、PDF/解析问题等仍使结果 partial。仅生成补检建议、查询文本或计划绝不算闭环。
