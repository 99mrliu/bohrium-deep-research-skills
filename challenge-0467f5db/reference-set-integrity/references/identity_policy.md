# 参考集身份与分母治理政策

规则版本：`reference-identity-v3.1`；canonical schema：`canonical-reference-audit-v3.1`。本政策只处理本地材料中的身份、去重、查询响应、候选筛选登记、抽检与命中证据；不推断远程数据库状态，不自动主题裁决，不代替全文纳排。

## 1. 分母来源与祖先隔离

只有处于显式已知相关上下文的记录才可进入原始参考池：`reference_set`、`known_references`、`known_reference_set`、`seed_references`、`retained_references`、`known_related_references`、`known_relevant_references`、`included_references`、`reference_graph`、`known_reference_graph`、`eligible_references`。CSV 还接受逐行显式 `context=reference_set`（或上述等价上下文）、`record_role=known_reference`、`known_relevant=true`。

扫描器携带祖先角色。位于 `query/queries/response/hits/candidates/search_results/screening/screening_results/local import` 等子树下的 `included_references`、`eligible_references` 或其他参考样式字段，**不得隐式进入分母**。Blocked 在显式 `reference_graph/known_references` 容器内部递归收集时也全程传播，不能被更深层的参考字段名重置。只有独立的真实已知相关上下文，或通过角色、原始定位和原文摘录完整验证的 canonical sidecar 才能加入。同一记录同时出现在 `case.reference_set` 与 `queries.response.included_references` 时只保留前者的 provenance，不制造第二次 raw 观察。

`queries`、`iterations`、Crossref/Europe PMC/publisher 响应和 local import 只提供查询证据。即使其中出现一条从未见过的论文，也只能列为候选，绝不反填已知相关分母。没有文件命名规则可以替代内容判定。

显式 `eligible=false`、`include=false`、`relevant=false`、`excluded=true` 可排除一条参考；案例级 `reference_policy.exclude_retracted=true` 或 `exclude_fulltext_unavailable=true` 也可排除。排除原因入 ledger。其余情况下，撤稿与全文不可用只是 usability 标志。

### Canonical sidecar 的证据门槛

PDF 或私有结构必须先由 Agent 用平台实际提供的 PDF 工具或人工结构映射检查。Sidecar 写入 `/app/work`，参考记录必须有：

- `record_role=known_reference` 与 `known_relevant=true`；查询则有 `record_role=query`；
- `original_provenance` 或 `source_provenance` 字典；
- 原始 `source_file`、源文件实际 `sha256`；
- `page/page_number/pages` 或 `json_locator/locator`；
- 能支持角色与身份的原文 `excerpt`。

脚本保留 sidecar 自身 locator 和上述原始定位。缺角色、原始文件、哈希、定位或摘录的记录不得进入分母，并列作审计问题。每条 sidecar 参考/查询的 `source_file+sha256` 必须共同匹配 input_dir 中同一真实文件；错误路径、错误哈希、路径与哈希分别来自不同文件均排除该参考/查询并 partial。普通 `case.reference_set` 记录上的 original provenance 不具备 sidecar 角色验证，不得解除 PDF blocker。不得按文件名、领域标签或“看起来相关”补造角色和值。PDF 无工具、读取失败或无已验证 sidecar 时必须 partial。

## 2. 规范化与强标识

- **DOI**：Unicode/URL 解码后转小写；去 `doi:`、`https://doi.org/`、`https://dx.doi.org/` 等前缀、空白与常见句末标点；须匹配 `10.<4–9 位数字>/<非空后缀>`。匹配使用规范值，原始记录仍可通过 provenance 回查。
- **PMID**：去 PMID 前缀或明确的 PubMed URL 前缀后，仅接受完整数字串；含其他字母或混杂字符的值不通过删除字符“修复”为标识符。
- **PMCID**：去 PMC/PMCID 前缀或明确的 PubMed Central URL 前缀后，仅接受 `PMC<digits>`；异常值保持未规范状态，不得静默改写。
- **arXiv**：去 arXiv URL、`arxiv:` 和 `.pdf`，保留版本号（如 `v3`）；不同版本不自动合并。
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
- `denominator_upper_bound = 下界 + eligible unresolved shared-ID cluster 中额外兼容元数据身份变体数`；
- before/after 在两个分母上的覆盖敏感性，其中 `coverage_lower_bound = strict numerator / denominator_upper_bound`。

Ledger 的 `identity_variant_count` 由兼容元数据变体而非 `raw_record_count` 计算；coverage 与 manifest 调用同一上分母函数。同 DOI 的两条标题 A 兼容重复与一条标题 B 应为 raw=3、unique=1、identity_variant_count=2、upper=2。兼容重复不会抬高上界；已分开的同标题不同 DOI 冲突已各自计入下界。上界是“变体可能代表不同作品”的敏感性口径，不是身份裁决，也不能据此改写正式 frozen denominator。

## 4. 查询 run 与命中证据等级

每个 canonical query 有稳定 `run_uid`：对 `source + phase + iteration + query_id` 做 SHA-256，取前 24 个十六进制字符并加 `RUN-`；只有缺 query_id 时才加入 definition locator。内部 cells、候选、矩阵和 repair 全部以 `run_uid` 为键；`query_id` 仅用于展示。相同 query_id 可安全出现在不同 phase/iteration；若同一 phase 内确有重复执行，材料必须给出不同 iteration，不能把定义与响应误当成两次执行。

仅回显 `query_id+status+hits` 的简略响应可连接同 ID 的唯一兼容定义（已提供的 source/phase/iteration/query_text 必须一致）；响应同时携带相同 query_text 而省略 source/phase/iteration 时，也可连接唯一兼容定义。多个可能定义时不得猜测，保留 ambiguity issue 并 partial。显式 query_text 不同即为冲突：即使 query_id/source/phase/iteration 全同，也必须隔离为独立 ambiguous run、保留 issue + partial，不得静默合并，hits 不得计入定义 run。合并后所有 hit 重绑到最终 query。跨 JSONL fragment 的 `returned_hit_count` 按最终全局 hits 重算，空 fragment 不得覆盖有 hit fragment；同一 run 先 200 后 500 必须保留 error 并 partial。

每 run 记录实际响应状态/错误（来自 `error/status/response_status` 等）、是否 definition-only、返回候选数、真正空结果、strict IDs、repeat IDs 和 candidate-only IDs。`error:null`、`response_status:null` 本身不是响应；HTTP 400/401/403/404/429/5xx、error 和 timeout 是 error，pending/queued/running/not_run 不是实际响应。Timeout/error 不是空结果；只有查询定义或 pending 状态也不是观测到的空响应。纯 CSV 无 DOI/title 的行也可形成真实空查询，但必须有有效最终状态，空占位/pending 不得当成功。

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

Before 集合来自 baseline 的严格命中参考 ID；After 集合来自 baseline + supplemental/local import 的严格命中参考 ID。`after-before` 必须等于唯一新增 strict ID 集，每个 ID 只产生一条 delta=1 repair。多个 supplemental 命中同一参考时，后续 run 是 repeat，delta=0；每个 new ref 的 `repairs.primary` 必须属于 per_run 中包含该 ref 的 `new_strict_reference_ids` 且 run.delta>=1 的 run，其余严格命中仅列为 confirming_hits。同一 supplemental run 可新增多个参考，run.delta 可大于 1；总 delta 仍为唯一新 ID 数。重复 baseline 确认、空补检和 candidate-only 也都 delta=0，并在 `repair_register.per_run` 留账。

Directed supplemental run 必须满足至少一项：

1. `target_reference_ids` 或 `reference_ids` 显式指向 ledger/raw reference ID；
2. `query_text` 含目标规范 DOI/PMID；
3. `query_text` 含目标完整精确标题。

每条 baseline miss 都登记 `repair_run_uids`、`repair_outcome`、`closure_state/blocker` 和实际响应证据：

- after 已覆盖：`repaired/closed`；
- 残余有实际定向响应但没有严格命中：`targeted_empty/closed_empty`、`targeted_candidate_only/closed_candidate_only`，或响应仅有无关 hits 时的 `targeted_nonmatching_response/closed_nonmatching`；最后一种 `empty_result=false`；
- 没有任何定向 run：`untargeted/open`；只有定义或 pending 类状态没有响应：`targeted_no_response/open`；只有错误/超时：`targeted_source_error/open`。

只要存在 residual 没有任何定向 supplemental run，状态就是 partial。无残余时无需补检即可 complete。所有残余都有实际定向空响应、未验证候选或明确无关响应且无其他 blocker 时可以 complete；unresolved identity、查询冲突、响应错误、合同映射/类型失败、简略响应歧义、PDF/解析问题等仍使结果 partial。仅生成补检建议、查询文本或计划绝不算闭环。

`result.validation_report` 必须复算并通过五组不变量：矩阵 reference/run 外键及完整网格、after-before=new IDs、repair 与 per_run delta 所有者一致、residual 与 omission_closure 一致、query returned/empty 与最终全局 hits/strict IDs 一致。任一失败必须 partial。

## 7. 候选去重与主题相关性筛选

`candidate_screening.json` 是独立正式产物，`result.candidates`、`result.candidate_screening`、`result.screening_results` 和合同 `screening_results` 均使用其去重记录；hit_matrix 只表达参考×run 的身份匹配，不得冒充主题筛选。

- 兼容 hits 以规范强标识，或标题+第一作者+年证据去重；`candidate_uid` 由规范身份/标题/版本等稳定指纹 SHA-256 生成。聚合全部 sources、run_uids、query_sources 和精确 provenance，保留 DOI/PMID/PMCID/arXiv、title/authors/year、实际存在的 abstract 及 matched reference IDs 与 strict/candidate/no_match 状态。
- 同 DOI 但标题或版本冲突时保留一个显式 unresolved/conflicted 变体簇及全部 title_variants/provenance，`identity_conflict=true`、高优先级；这不是静默合并，也不自动变成 strict。同标题不同强标识仍按身份政策分开。
- Strict 命中冻结 eligible known-reference 时，可标 `known_relevant/include`，`relevance_basis=frozen_reference_inclusion_reason`，rationale 必须引用 ledger inclusion_reason，evidence 同时包含 hit 与 reference 定位。这仅沿用冻结分母的已知相关角色，不是新主题推断。
- 其他候选一律默认 `not_assessed/pending`，包括 candidate match 与 no match。Query hit、标题相似、数据库返回或无参考匹配均不得自动推出 relevant/irrelevant。默认 rationale 必须明确“未评估”。
- 原始 hit 若带显式 relevance/screening decision、rationale 与证据，可按 `input_record` 来源保留；值必须合法且一致。冲突或不完整判断保持 pending 并列限制。
- 每条记录必须有 relevance_status、screening_decision、relevance_basis、rationale、evidence_locator、audit_priority、review_status、decision_source。Summary 给 total、各 decision/relevance/review status 数和 pending；无候选为 not_applicable，有 pending 为 pending，全部有决策为 complete。

Agent 人工判断只从 `work_dir/review_overrides.json` 的 `candidate_decisions` 读取，字段为 candidate_uid、relevance_status、screening_decision、rationale、evidence_locator。合法组合为 `known_relevant|relevant + include`、`irrelevant + exclude`、`not_assessed + pending`；rationale 必须是非空字符串，evidence_locator 必须是非空字符串或含真实定位字段的非空对象，明确拒绝 bool、数字和空容器。非法值、未知 UID 不应用并列限制；同一 candidate_uid 或 review_uid 出现多条 override 时，不论内容一致或冲突，该 UID 的全部 override 均不应用，保持 pending 并记录 uncertainty，绝不保留首个。冻结 strict known-reference 不允许被 override 改写。Overrides 不属于原始 input sources，source manifest 仅以独立 `review_overrides` 元数据披露其角色和哈希。

## 8. 分层闭环抽检与 reviewer agreement

`review_register.json` 的抽样种子由所有原始输入的相对路径+SHA-256 共同生成。六层分别为 strict、candidate、no_match、identity_conflict、time_field_source_error、repair_delta；各层按稳定哈希排序，最多取 2，总样本最多 12。no_match 池只从 baseline 单元或 directed_toward 该 reference 的 supplemental 单元抽取；例如“Zeta directed 对 Gamma 无匹配”属于无关单元，不得入池。登记 `selection_rule/review_uid/stratum/script_decision/evidence_locator/reviewer_label/agreement/rationale/review_status`，并明确 sampling_not_exhaustive，不得把全量矩阵称为抽检。

Agent 在同一 overrides 文件的 `review_decisions` 中以 review_uid 写 reviewer_label、rationale、evidence_locator。Reviewer label 使用脚本决策词表；rationale/evidence_locator 遵循与 candidate override 相同的非空字符串/有效定位对象门槛。重复 review_uid 的全部 override 作废，样本保持 pending；合法且非重复的记录才应用，重跑保留。`agreement = (reviewer_label == script_decision)`，仅表示 reviewer-vs-script：

- `review_summary.selected/reviewed/agree/disagree` 按实际有效复核计数；
- `observed_agreement = agree/reviewed`，reviewed=0 时为 null；
- 未复核样本 agreement=null、review_status=pending；整体无抽样为 not_applicable，有未复核为 pending，全部复核为 complete；
- `inter_reviewer_agreement` 永远 null，因为当前材料没有第二复核者，不能把脚本当成第二人。

Screening/review pending 不改变核心 coverage status。覆盖 complete 不能声称筛选或人工抽检也 complete；筛选/抽检 complete 也不能掩盖核心 identity、response、contract 或 closure blocker。

## 9. 可执行补检计划与最终结论

`repair_plan.json` 对 omission_closure 中每条 baseline miss 生成稳定 plan_uid，保存 reference_id、规范 DOI/PMID 或完整标题查询、target_reference_ids（canonical + raw IDs）、phase/suggested_phase=supplemental、suggested_iteration、response_work_path、executed/status/outcome、run_uids 和 closure。

- 没有实际 directed response 时必须 `executed=false/status=planned/outcome=planned`，即使已有定义/pending run；计划、查询文本和空目录都不是执行。
- 有实际 directed response（包括真实 error response）才 `executed=true/status=executed`，outcome 使用 repair_register 的实际结局，并连接 run_uid/closure。
- response_work_path 指向 `work_dir/audit_input/materials/repair_responses/<plan_uid>.json`。Agent 先复制原始输入到 work_dir/audit_input，只把平台本地接口的真实 canonical response 写到该路径，再以 `--input work_dir/audit_input` 重跑；不得创建假响应来把 planned 改 executed。

`output_contract` 的 JSON Schema 风格 required 只要求字段存在。字段存在且值为 null 时，声明 type 为 null 或包含 null 即通过；只有字段缺失，或声明类型不允许 null，才产生嵌套错误。合法的 nullable 字段不得导致整个父对象被清空。

`result.user_conclusion` 必须简洁给出冻结分母、before/after、实际新增命中文献、残余数量和 empty/candidate/nonmatching 等实际结局、screening pending、review agreement 以及唯一下一步。Closed residual 不再显示泛化“请补检”；planned/open residual 才指向 executed=false 的计划。Directed 500 等已执行但失败的计划仍 executed=true，结论必须列出其现有 plan_uid，按 blocker 建议重试或更换实际本地接口并关联真实响应，不得指示“仅执行 executed=false”或伪造成功。Markdown 顶部并列 coverage/screening/review 状态和 user_conclusion，残余详情只展开 directed、有候选、有错误或明确 time/field 归因的 run，其余通过完整 JSON 底稿回查。正式产物总数为 10：原 7 个加 candidate_screening、review_register、repair_plan；review_summary 内嵌于 result 和 review_register，不另算第 11 个文件。
