---
name: reference-set-integrity
description: >-
  当任务给出 reference_set、known_references、seed/retained references、参考图、综述/指南清单或本地查询迭代，并要求核对检索覆盖率、去重、身份冲突、撤稿/全文不可用或逐条漏检时触发；特别适合防止用 query hits/candidates 反填分母，以及需要 run 级归因和定向补检闭环的审计。仅做主题扩检、没有已知相关参考证据的新颖性检索、一般文献问答、全文系统综述纳排、PDF 内容提取或纯文献计量可视化不要触发；只要求补检轮数优化、边际收益或停止规则也不是本 Skill 的用途。
---

# Reference Set Integrity v3

先治理“哪些作品本来就知道相关、它们是不是同一作品、证据来自哪里”，再计算覆盖率。核心产物是冻结分母、逐参考逐 run 证据、可复算的 before/after 和每条漏检的真实补检闭环，而不是一份看似完整的候选清单。

## 1. v3 第一阶段：正确性修复

- 显式参考容器内的 `search_history/queries/response/hits/candidates/screening` 等后代全程继承 blocked，即使藏在 `reference_graph/known_references` 内也不进入 raw records。
- 响应状态机区分实际最终响应、HTTP/timeout/error、pending/queued/running/not_run 与 definition-only；`error:null` 或空状态本身不是响应。Directed 查询返回无关 hit 时为 `targeted_nonmatching_response/closed_nonmatching`，不是空结果。
- 稀疏响应只在同 `query_id` 且 source/phase/iteration/query_text 等已提供条件兼容、定义唯一时合并；响应省略 source/phase/iteration 时，相同 query_text 可帮助确认唯一定义。多个可能定义保留 ambiguity + partial；显式 query_text 不同即冲突，哪怕其余 run 键全同也不合并、不串账，hits 留在独立 ambiguous run。跨 JSONL fragment 按全局 hits 重算数量，任一后续 error 优先；重复执行仍须不同 iteration。
- 普通参考记录上的 `original_provenance` 不能解除 PDF blocker。Canonical sidecar 必须角色、定位、摘录完整，且 `source_file+sha256` 共同匹配 input_dir 中同一真实文件；失配参考/查询排除并 partial。
- 纯 CSV 空结果行无需 DOI/title 即可形成查询，但必须有真实最终响应；空占位和 pending 类行不算成功响应。
- `output_contract` 增加 JSON Schema 风格 `properties/required/type` 递归验证及 canonical 嵌套路径；mapping report 增加 `type_valid/nested_errors`。required 字段存在且值为 null 时，只要其 type 允许 null 就合法；只有缺失或声明类型不允许 null 才失败。类型或必需嵌套字段失败为 null + uncertainty + partial。
- 每个 new strict ref 都从其 `new_strict_reference_ids` 所属的 supplemental run 取得 primary（该 run.delta>=1），不要求 run.delta==1；同一 run 可同时新增多个 ID。`repairs.primary` 与 per_run 一致，其余严格命中仅为 confirming_hits，总 delta 始终是唯一新 ID 数。
- Unresolved cluster 的 `identity_variant_count` 按兼容元数据变体计数；coverage 与 manifest 共用同一上分母函数，兼容重复不抬高上界。
- `result.validation_report` 统一复算矩阵外键、after-before=new IDs、repair delta 所有者、residual/closure 和 query returned/empty/hits；任一失败强制 partial。
- 原有身份冲突、严格命中、唯一 delta、定向闭环和未知合同字段规则保持不变。

### v3 第二阶段：候选筛选、闭环抽检与补检交接

- `candidate_screening.json` 将 hits 去重为稳定 `candidate_uid`，聚合 run/source/provenance；同 DOI 的标题/版本冲突显式保留为 identity conflict，不静默合并。Strict 命中冻结已知参考可沿其 `inclusion_reason` 标为 `known_relevant/include`；其他候选默认 `not_assessed/pending`，query hit 不等于 relevant，no match 不等于 irrelevant。
- Agent 只通过 `work_dir/review_overrides.json` 的 `candidate_decisions` 复核 pending 候选。合法判断必须有一致的 relevance/decision；rationale 必须是非空字符串，evidence_locator 必须是非空字符串或有效非空定位对象，bool/数字/空容器均拒绝。非法或不完整输入不应用并列限制，重跑保留；同一 candidate_uid 或 review_uid 只要出现多条 override，不论内容是否一致，该 UID 的全部 override 均作废并保持 pending，绝不保留首个。脚本不自动做主题裁决。
- `review_register.json` 以输入路径+SHA-256 为种子，在 strict、candidate、no-match、identity conflict、time/field/source-error 和 repair delta 六层稳定哈希抽样；每层最多 2、总数最多 12，绝不把全量矩阵冒充抽检。no-match 池只含 baseline 单元及 directed_toward 该参考的 supplemental 单元，排除无关 directed 组合。`review_decisions` 写入同一 overrides 文件；agreement 仅是 reviewer-vs-script，`inter_reviewer_agreement` 始终为 null。
- `repair_plan.json` 为每条 baseline miss 提供精确 DOI/PMID/完整标题查询、target IDs、supplemental phase/iteration 和真实响应应保存的 work 路径。没有实际响应时只能是 `planned/executed=false`；已有 directed run 才连接 run_uid 与实际 closure。
- `result.screening_results`、合同 `screening_results` 和 `candidates` 均使用去重候选筛选记录，不再把 hit_matrix 当主题筛选。`screening_status` 与 `review_summary.review_status` 独立于核心覆盖 status；pending 不强制把核心 complete 改 partial。
- `result.user_conclusion` 和 Markdown 顶部同时披露覆盖、筛选、抽检和唯一下一步。Closed residual 显示实际 empty/candidate/nonmatching 结局，不再泛化建议补检；已执行但 HTTP 500 等失败的计划保持 executed=true，下一步按 blocker 重试或更换实际本地接口并沿用现有 plan_uid，不误写“仅执行 executed=false”，也不伪造成功。完整逐 run 底稿仍在 JSON。

完整规则见 [references/identity_policy.md](references/identity_policy.md)。

## 2. 不可违反的判定顺序

1. **先读真实输入**：实际读取 `/input/case.json`、`/input/task.md` 和材料内容，检查原始 output_contract、参考上下文、查询/迭代、本地导入状态及响应结构。不得按文件名猜内容，不得用合成示例代替正式案例。
2. **PDF/私有结构不能一见 no refs/no queries 就停**：先实际检查 PDF、附件和私有 JSON 结构；按第 3 节生成 sidecar 后再跑。没有 PDF 工具或提取失败必须 partial。
3. **分母只来自显式已知相关上下文或验证过的 sidecar**：查询 hits、candidates、Crossref/Europe PMC/publisher 响应永不反填分母。祖先角色隔离优先于字段名称。
4. **先冻结身份再匹配**：规范 DOI/PMID/PMCID/arXiv，处理重复和冲突，保存 ledger 与 manifest 后才解释查询候选。
5. **严格命中优先强标识且要求兼容**：规范强标识精确一致且标题/版本/其他标识无冲突；或标题 + 第一作者 + 年规范化后完全一致且无冲突。标题近似、标题单字段、未决身份均只是 candidate。
6. **冲突优先于覆盖数字**：同 DOI 标题冲突形成一个未决簇并保留双方；同标题强标识冲突保持分开。Eligible unresolved 留在分母、严格命中为 0，并使结果 partial。
7. **撤稿/全文不可用不等于不相关**：默认只记 usability 标志；只有记录或 case 的显式排除规则才移出 eligible 分母。
8. **补检只认唯一新验证匹配**：`after-before` 是唯一新增 strict ID 集。重复确认、多个 supplemental 重复命中、近似候选和空响应均不增加 delta。
9. **建议不是执行**：residual 没有实际 directed supplemental run 时必须 partial；只有真实响应才能关闭证据缺口。
10. **身份命中不是主题筛选**：strict/candidate/no-match 只说明检索证据；除冻结已知参考的 strict 命中外，候选必须保持 pending，直到有原始显式判断或合法 Agent override。
11. **三类状态分开**：核心 coverage status、screening_status、review_status 分别报告。筛选或抽检 pending 不掩盖、也不强行改变核心覆盖结论，更不能虚构人工复核。

## 3. 真实 PDF / 私有材料适配

通用扫描器支持常见 JSON/JSONL/CSV 结构，但**扫描结果为 no refs/no queries 不是停止规则**。Agent 必须实际检查材料：

1. 对 PDF 使用平台实际提供的 PDF 工具读取相关页；对私有结构人工识别 reference/query 的真实语义。没有工具、工具失败或内容不可读时保留 partial，不能声称全文核阅。
2. 在 `/app/work` 创建工作副本和 canonical sidecar，例如 `/app/work/audit_input/materials/canonical_sidecar.json`；不要覆盖原始材料。
3. 每条参考明确 `record_role=known_reference`、`known_relevant=true`；每条查询明确 `record_role=query`。保留原始 `source_file`、页码或 JSON locator、支持判断的原文摘录、源文件实际 SHA-256。
4. `original_provenance` 与 `source_provenance` 均可；脚本同时保留 sidecar 自身 source/locator 和原始定位。缺显式角色或定位的记录不会进入分母；`source_file+sha256` 必须作为一对共同匹配同一输入文件，不能分别匹配不同文件。普通 `case.reference_set` 记录即使附 `original_provenance`，也不会被当作已验证 sidecar。
5. 不得按文件名、领域标签或主题相似性补造已知相关角色、DOI、作者、年份、查询或响应。

Sidecar 结构示例（仅是结构说明，值必须来自真实材料）：

```json
{
  "canonical_sidecar": true,
  "records": [
    {
      "record_role": "known_reference",
      "known_relevant": true,
      "reference_id": "原始记录ID",
      "doi": "实际规范DOI",
      "title": "实际标题",
      "authors": ["实际作者"],
      "year": "2024",
      "inclusion_reason": "原文显示的已知相关依据",
      "original_provenance": {
        "source_file": "原始文件相对路径",
        "sha256": "实际64位SHA-256",
        "page": 7,
        "excerpt": "支持身份与已知相关角色的原文摘录"
      }
    }
  ],
  "queries": [
    {
      "record_role": "query",
      "query_id": "原始查询ID",
      "phase": "baseline",
      "query": "实际查询",
      "source": "实际本地来源",
      "hits": [],
      "source_provenance": {
        "source_file": "原始文件相对路径",
        "sha256": "实际64位SHA-256",
        "json_locator": "$.private.path[0]",
        "excerpt": "支持查询角色和响应状态的原文摘录"
      }
    }
  ]
}
```

输入中的每个 PDF 都需能由已验证 sidecar 的相对路径与源 SHA-256 共同对应；否则脚本保持 partial。路径或哈希失配的 sidecar 参考/查询不进入计算。Sidecar 是证据适配，不是绕过身份和覆盖规则的捷径。

## 4. 运行契约与首选工作流

平台运行目录固定为：

- 输入：`/input`，真实案例通常为 `/input/case.json` 与 `/input/task.md`；材料可嵌套。
- 中间文件：`/app/work`，包括 `source_manifest.json`、本地接口原始响应和 canonical sidecar。
- 最终产物：`/app/output`，必须包含下述十个文件。

采用**两阶段工作流**，控制 Agent 只处理必要项：

**阶段一：先跑。** 实际检查材料后执行：

```bash
python3 /skills/weekly-skill/scripts/freeze_reference_set.py \
  --input /input --work /app/work --output /app/output
code=$?
```

先核阅冻结分母、身份、覆盖和闭环，再只打开 `candidate_screening.json` 中 `screening_decision=pending` 的记录及 `review_register.json` 中最多 12 条抽样。无需逐条人工复核全部 no-match 矩阵，也不需复核已经由冻结参考确定 `known_relevant/include` 的候选。

**阶段二：仅写 pending 判断并重跑。** 将真实 Agent 复核写入 `/app/work/review_overrides.json`，然后执行同一命令。结构示例（UID 必须来自本次产物，理由与定位必须来自实际复核；示例值不可照抄为事实）：

```json
{
  "candidate_decisions": [
    {
      "candidate_uid": "CAND-实际UID",
      "relevance_status": "relevant | irrelevant | not_assessed",
      "screening_decision": "include | exclude | pending",
      "rationale": "实际主题判断理由",
      "evidence_locator": "实际摘要/标题/JSON/页码定位"
    }
  ],
  "review_decisions": [
    {
      "review_uid": "REV-实际UID",
      "reviewer_label": "strict | candidate | no_match | identity_conflict | time_window_excluded | identifier_field_excluded | source_error | repair_delta",
      "rationale": "实际抽检理由",
      "evidence_locator": "实际矩阵/响应/归因定位"
    }
  ]
}
```

`relevant/include`、`irrelevant/exclude`、`not_assessed/pending` 必须一致；冻结参考的 `known_relevant/include` 由脚本保留，不能被 override 改写。rationale 必须是非空字符串，evidence_locator 必须是非空字符串或含真实定位字段的非空对象；bool、数字、空容器不是人工证据。非法值、未知 UID 均不应用并列入 uncertainty；重复 UID 的全部记录均不应用，相关候选/抽样保持 pending，顺序交换结果不变。合法复核重跑保留；脚本不会根据 query hit、标题相似度或 no-match 自动主题裁决。Overrides 是 work 中的 Agent 输入，不进入原始 input sources，也不被伪装成人工第二复核者。

随后按此顺序核阅：

1. 打开 `denominator_manifest.json` 和 `reference_ledger.json`，确认每条参考都有已知相关上下文与来源定位，候选没有进入分母；检查上分母敏感性。
2. 打开 `identity_decisions.json`，逐条检查冲突、未决、版本和重复合并；未决簇的全部 provenance/title_variants 必须仍在。
3. 打开 `candidate_screening.json`，核对去重聚合、identity conflict、pending 数量、decision_source 与证据；再看 `review_register.json` 的 selected/reviewed/agree/disagree。未复核时 agreement 必须为 null。
4. 在 `hit_matrix.csv` 以 `reference_id + run_uid` 回查抽样 strict、candidate 和 no match；特别检查同名 query_id 没有跨 run 合并，近似标题没有变成 verified hit。
5. 在 `repair_register.json` 核对 `after-before=new_strict_reference_ids`、每条 delta 的 before=false/after=true、run_uid、match_rule 和响应定位；检查 per_run 中重复/空补检 delta=0。
6. 逐条检查 residual 的 `per_query_attribution`、directed `repair_run_uids`、outcome、closure_state/blocker；对仍需补检者按 `repair_plan.json` 交接，建议不能冒充实际补检。
7. **必须检查 `result.json.validation_report` 与 `contract_mapping_report`**：前者复算矩阵外键、唯一新增 ID、delta 所有者、residual/closure 和全局 query/hit 一致性，失败即 partial；后者逐字段核对 field/recognized/type_valid/nested_errors/value_source/value_type。对 unrecognized、类型失败或语义不正确的字段，Agent 必须回到真实输入按真实语义补齐，不得猜值；在 `change_log` 记录实际修改、证据 locator 和仍需人工处理的内容。无法可靠补齐则保留 null + partial。

参数均为显式路径；省略时默认分别是 `/input`、`/app/work`、`/app/output`。只依赖 Python 3 标准库，无安装步骤、无网络调用。退出码：`0=complete`，`2=partial`，`3=无法写契约/输出目录等致命错误`。退出 2 不是可掩盖的运行成功，也不是进程崩溃；读取 uncertainty、mapping report 和 blocker 并完成可做的复核。

### 定向残余补检

对每条 baseline miss 使用平台实际提供的本地接口：有 DOI/PMID 时做规范标识精确查询；无标识时做完整精确标题查询并核对第一作者和年。将真实原始响应按 canonical query 保存到工作副本，显式 `target_reference_ids` 最稳妥；也可让 query_text 含规范 DOI/PMID 或完整精确标题：

```bash
mkdir -p /app/work/audit_input
cp -R /input/. /app/work/audit_input/
# 把真实本地响应和 sidecar 写入 /app/work/audit_input/ 后：
python3 /skills/weekly-skill/scripts/freeze_reference_set.py \
  --input /app/work/audit_input --work /app/work --output /app/output
```

补充查询需有 `query_id`、`phase=supplemental`、原始 `query`、`source`、`searched_fields`、`time_window`、真实 `response_status/error` 和 `hits`，建议加 `target_reference_ids`。没有本地接口或没有新响应时保留残余和 blocker，不得编造响应闭环。

## 5. 输入与 canonical schema

递归解析 `.json`、`.jsonl`、`.csv`，每个来源计算 SHA-256。JSON 证据定位使用 `$...` 路径，JSONL 增加行号，CSV 使用含表头的实际行号。支持 Crossref `message.items`、Europe PMC `resultList.result`、publisher response、reference graph、queries/iterations 和 local import states；依据内容路径识别，不依据文件名。JSONL 仅是运行时输入兼容能力；随包不包含任何 `.jsonl` 资源。

推荐参考记录字段：`reference_id`、DOI/PMID/PMCID/arXiv、`title/authors/year/version`、`inclusion_reason`、`eligible/exclusion_reason`、retracted/fulltext flags，以及 sidecar 需要的 original provenance。真实参考置于第 2 节允许的显式上下文；CSV 参考行需显式角色。

Canonical query：

```json
{
  "query_id": "q1",
  "phase": "baseline | supplemental",
  "iteration": "0",
  "query": "doi:\"10.xxxx/...\" 或完整精确标题",
  "source": "实际本地来源",
  "searched_fields": ["doi", "title"],
  "time_window": "实际窗口，未知则留空",
  "response_status": 200,
  "error": null,
  "target_reference_ids": ["原始参考ID"],
  "hits": [{"doi": "...", "title": "...", "authors": ["..."], "year": "..."}]
}
```

脚本生成 `run_uid`，展示用 `query_id` 保持原值。每 run 的 `repeat_reference_ids` 表示此前 run 已验证，或本 run 内重复 strict 观察的参考 ID。仅含 `query_id+status+hits` 的响应可连接唯一兼容定义；响应同时携带相同 query_text 而省略 source/phase/iteration 时也可连接唯一定义。同 ID 多定义时不猜测；query_text 不同必须保留 conflict/ambiguity + partial，hits 不得计入定义 run。所有 fragment 的 hits 在连接后统一重算 `returned_hit_count/empty_result`，`response_status_history` 保留状态且任何 error 优先。

纯 CSV 查询日志可只有 `query_id/phase/iteration/query/source/response_status/target_reference_ids`；真实 2xx 空行可形成 `targeted_empty`，但空状态、pending、queued、running、not_run 均不是成功响应。Directed 响应若只有无关 hits，则 `empty_result=false`，闭环状态为 `targeted_nonmatching_response/closed_nonmatching`。

`output_contract` 支持 `required_fields/required/fields/properties/list/items` 的数组或字典形式，也支持直接字段字典和字段列表。JSON Schema 风格对象可用嵌套 `properties/required/type`，并支持 `coverage.after.strict.coverage` 这类 canonical 点路径。required 只额外要求字段存在；存在的 null 在其 type 为 null 或包含 null 时合法，不会因该字段失败而清空整个父对象。安全别名包括 `miss_list/omissions`、`known_reference_set`、`search_history`、`search_results/candidate_papers`、`screening_results`、`supplemental_search`、`status_notes/limitations`、`summary/conclusion`、`run_status`、`evidence_records` 等；新增 `candidate_screening/candidate_screening_summary/screening_status`、`review_register/review_summary/review_status`、`repair_plan/user_conclusion`。合同 `screening_results` 映射到 canonical `candidate_screening`，不是 hit_matrix。Result 保留原始 `output_contract` 和逐字段 mapping report（含 `type_valid/nested_errors`）；不会采用合同示例值充当事实。未知字段、类型失败或缺少必需嵌套字段均保留 null、加入 uncertainty 并置 partial。

## 6. 十个最终产物

| 文件 | 内容 |
|---|---|
| `result.json` | case/status、coverage 与敏感性、去重 candidates/candidate_screening、screening/review 独立状态、review_summary、repair_plan、user_conclusion、residual、sources、合同与 validation_report |
| `coverage_report.md` | 顶部三类状态和 user_conclusion；严格 before/after、raw_naive 对照、逐 run/逐参考状态、精简残余证据入口、闭环和限制 |
| `reference_ledger.json` | JSON 数组，每个元素一个冻结身份簇；title_variants、eligibility、usability、全部 sidecar/原始 provenance |
| `denominator_manifest.json` | 输入 SHA-256、v3 schema/规则/generator、raw/unique/eligible/unresolved、上分母、覆盖下界敏感性、ledger 哈希 |
| `identity_decisions.json` | 合并、同簇冲突、分开的冲突、未决、显式排除和查询—参考冲突证据 |
| `hit_matrix.csv` | 每条 eligible 参考 × 每个 run；含 run_uid/query_id、响应、verified_hit、match_rule、定位和证据 |
| `repair_register.json` | before/after/new strict ID 集、唯一 delta、per_run 账、逐遗漏 closure、逐残余归因与补检证据 |
| `candidate_screening.json` | 稳定 candidate_uid、聚合身份/摘要/来源/run/provenance/reference match、主题筛选决策/理由/定位/优先级/复核状态与 summary |
| `review_register.json` | 输入哈希种子、六层最多 12 条抽样、script/reviewer 决策、agreement、精确定位及 review_summary |
| `repair_plan.json` | 每条 baseline miss 的稳定计划、精确查询、target IDs、phase/iteration、响应 work 路径、executed/outcome、directed run/closure |

严格覆盖率：`resolved strict verified unique works / frozen eligible unique works`。Eligible unresolved 包含在分母但不进分子。`raw_naive` 是原始候选观察数（保留重复且纳入近似候选）/ 同一分母的对照，可能高于严格值或大于 1；必须同时报告 `strict_minus_raw_naive`。分母为 0 时覆盖率为 null。

## 7. Complete / partial 规则

满足基础数据与证据要求，且符合以下任一条件时可 complete：

- 没有 residual，无需补检；
- 有 residual，但每条都有实际 directed supplemental 响应，结局为 `targeted_empty`、`targeted_candidate_only` 或 `targeted_nonmatching_response`，且没有 blocker。Residual 仍是 residual，不能写成已检索到；无关 hit 不是空结果。

以下情况必须 partial：

- 空参考池、eligible 分母为 0、没有可识别查询；
- 任一 residual 没有 directed supplemental run、只有定义/pending 类状态没有真实响应，或只有 error/timeout；同 run 任一 fragment 为 HTTP 400/401/403/404/429/5xx 也保持 error；
- eligible 身份未决、查询—参考身份冲突、重复来源纳排冲突；
- 输入解析错误、缺真实 case、未知必需合同字段、嵌套类型/必需字段失败或无法可靠投影；
- PDF 无工具、读取失败、缺 sidecar 或 `source_file+sha256` 不共同对应；sidecar 角色/定位不完整；
- 简略响应定义不唯一、query_text 冲突/ambiguity、统一 validation_report 任一检查失败，或其他会妨碍复算的响应错误与证据 blocker。

Candidate screening 或 sampled review 的 pending 只决定各自 `screening_status/review_status`，不加入上述核心 blocker，不虚构人工工作，也不把核心 complete 强行改 partial；核心 partial 时也不能被筛选/抽检 complete 掩盖。

脚本在完整计算前先写早期 partial。运行异常会保留异常类型和说明，并尽力保存当前产物，不将未完成步骤写成完成。权限或本地接口失败时记录实际错误，不把空响应写成“来源未收录”。元数据不全时保留空值/null 和定位；不生成猜测 DOI、论文、作者、年份或撤稿状态。

## 8. 合成示例与自检

**以下均为“合成示例，非正式案例结果”。** 随包原始输入在 `examples/input/`，真实运行产物在 `examples/run/output/`，来源清单与显式合成 `review_overrides.json` 在 `examples/run/work/`。Overrides 是主例第二阶段输入，不属于原始 `/input`，不进入 source manifest 的 sources。主例包含 7 条原始参考、1 个兼容重复、6 个 eligible unique works，以及 Delta/Zeta 各自的定向补检响应。

```bash
mkdir -p /app/work/example-work
cp /skills/weekly-skill/examples/run/work/review_overrides.json \
  /app/work/example-work/review_overrides.json
python3 /skills/weekly-skill/scripts/freeze_reference_set.py \
  --input /skills/weekly-skill/examples/input \
  --work /app/work/example-work --output /app/work/example-output
python3 /skills/weekly-skill/scripts/self_check.py
```

上述复制命令复现主例第二阶段的 documented screening/review complete；首轮不提供 overrides 时，Delta lookalike 候选与未复核抽样保持 pending 属正常，核心 coverage complete 不受影响。

主例实测 strict before `3/6=0.5`，本地补检后 `4/6=0.6666666666666666`，delta=1，residual=2，核心 status complete。Delta 是 directed candidate-only，Zeta 是 directed empty；二者不增加 delta，但都有真实闭环证据。7 条原始 hit 去重为 5 个候选：4 个 known_relevant/include，1 个由显式合成标题级 override 判为 relevant/include，exclude=0、pending=0、screening complete。抽样 selected=7、reviewed=7、agree=7、disagree=0、observed_agreement=1.0，inter_reviewer_agreement=null。详见 [examples/EXAMPLE.md](examples/EXAMPLE.md)。

扩展 self-check 共 62 项（61 个合成子进程案例 + 1 个随包资源守卫，另有同案例确定性/override 重跑）：保留原有 52 项身份、run、闭环、归因、合同、候选筛选和抽检检查，新增 10 项 v3.1 发布阻断回归，覆盖单 run 双新 ID、query_text 双向连接/冲突、false 证据、重复 override 顺序无关、nullable required schema、directed 500 结论和 no-match 定向抽样池。运行时 JSONL 仅写入临时目录；临时文件位于 `examples/.self_check_tmp`，结束后删除。

## 9. 已知限制

- 通用扫描器不能保证识别所有专有结构；Agent 必须实际检查并适配，不能以 no refs/no queries 停止。
- 标题相似度只用于发现候选，不做自动身份裁决；精确三元组仍可能受错误元数据影响。
- 上分母只是冲突变体敏感性，不替代人工身份裁决。
- 没有联网验证、远程覆盖率、全文结论或系统综述正式纳排能力；脚本不自动主题裁决。Candidate overrides 的质量取决于 Agent 实际证据，抽样 agreement 不是 inter-reviewer reliability。
- 查询缺字段、时间窗或失败原因时只能标未知；time-window 和 identifier-field 原因是显式推断，不是数据库行为陈述。
- 合成 DOI/PMID 仅测试规范化和计算，不对应真实文献或真实服务状态。
