# 合成示例，非正式案例结果

> 本目录所有记录、DOI、PMID/PMCID、查询、响应和结果都是为测试而构造的合成数据；不对应正式测评案例，不证明任何真实数据库覆盖，也不代表全文已经核阅。本页数字来自下列命令的实际 v3 运行，不是手工目标值。

## 输入结构

- `input/case.json`：6 条显式已知相关种子参考、3 个 baseline 查询定义、混合形式 output_contract。
- `input/materials/reference_graph.json`：`seed-alpha` 的一个兼容重复记录；规范 DOI 相同、标题/作者/年兼容。
- `input/materials/query_responses.json`：合成 Crossref 风格 `message.items`、Europe PMC 风格 `resultList.result` 和一个空结果。
- `input/materials/local_supplemental.csv`：已有本地导入状态，精确 DOI 挽回 `seed-epsilon`。
- `input/materials/targeted_supplemental.json`：Delta 的定向 candidate-only 响应和 Zeta 的定向空响应，均显式给出 `target_reference_ids` 与 `response_status=200`。
- `run/work/review_overrides.json`：第二阶段显式写入的合成复核输入，含 1 条 Delta lookalike 标题级 relevant/include candidate decision 和 7 条 reviewer labels；不是原始 `/input`，不对应真实人工、真实文献主题裁决或全文裁决。

六条唯一参考各有明确的测试作用：

| 参考 | 测试点 | 实测结局 |
|---|---|---|
| Alpha | 参考图中另有一个兼容重复；baseline 响应也重复出现 | 分母只计 1；两个参考 provenance 保留；run 内重复进入 repeat IDs |
| Beta | `fulltext_available=false` | 不自动排除；DOI 严格命中 |
| Gamma | `retracted=true` | 不自动排除；PMID 严格命中 |
| Delta | baseline 和 directed supplemental 都是近似标题、不同 DOI | 两轮均 candidate；补检后仍 residual，`targeted_candidate_only/closed_candidate_only` |
| Epsilon | baseline 未覆盖，本地 supplemental CSV 有规范 DOI 匹配 | delta=1，after 变为 verified，`repaired/closed` |
| Zeta | baseline 未覆盖，directed supplemental 为真实空响应 | 仍 residual，`targeted_empty/closed_empty`，delta=0 |

## 实际运行命令与退出码

在 bundle 根目录运行：

```bash
python3 scripts/freeze_reference_set.py \
  --input examples/input --work examples/run/work --output examples/run/output
# 实测退出码：0；stdout 中 status=complete

python3 scripts/self_check.py
# 实测退出码：0；check_count=62
```

## 实测数值

来源：本次生成的 `run/output/result.json`、`denominator_manifest.json`、`repair_register.json` 和 `hit_matrix.csv`。

| 项目 | 实测值 |
|---|---:|
| 原始参考记录 raw | 7 |
| 冻结唯一 works | 6 |
| eligible / countable | 6 / 6 |
| eligible unresolved | 0 |
| denominator lower / upper bound | 6 / 6 |
| strict before | 3 / 6 = 0.5 |
| strict after | 4 / 6 = 0.6666666666666666 |
| after coverage lower bound | 4 / 6 = 0.6666666666666666 |
| raw_naive before（仅对照） | 5 / 6 = 0.8333333333333334 |
| raw_naive after（仅对照） | 7 / 6 = 1.1666666666666667 |
| strict_minus_raw_naive（before / after） | -0.3333333333333333 / -0.5 |
| verified delta | 1 |
| after residual | 2 |
| canonical runs / hit_matrix 数据行 | 6 / 36 |
| supplemental per_run delta | 1 / 0 / 0 |
| 原始 hits / 去重 candidates | 7 / 5 |
| candidate include / exclude / pending | 5 / 0 / 0 |
| screening_status | complete |
| review selected / reviewed | 7 / 7 |
| review agree / disagree / observed_agreement | 7 / 0 / 1.0 |
| inter_reviewer_agreement | null |
| review_status | complete |
| repair plans planned / executed | 0 / 3 |
| 最终核心覆盖状态 | complete |

复算关系：

```text
before verified IDs = {REF-0001, REF-0002, REF-0003}
after  verified IDs = {REF-0001, REF-0002, REF-0003, REF-0005}
after - before = new strict IDs = {REF-0005}
delta = 1
residual = {REF-0004 Delta（定向近似候选未验证）, REF-0006 Zeta（定向空响应）}
after numerator = before numerator + delta = 3 + 1 = 4
```

`raw_naive before=5` 来自 Alpha 的两条重复原始候选观察、Beta 一条、Gamma 一条、Delta 一条近似候选。`raw_naive after=7` 又加入 Epsilon 的一条补检观察和 Delta 的一条定向近似候选观察；Zeta 空响应不增加观察数。它不是七个唯一严格命中，也不代表全覆盖。

v3 按 source + phase + iteration + query_id 区分 run。Case 中 3 个 baseline 定义与材料中的 3 个 baseline 响应合并，再加 1 个 CSV supplemental 和 2 个 directed supplemental，共 6 个 run。矩阵为 6 参考 × 6 run = 36 行；定义中的占位状态不会覆盖真实响应，同名 query_id 跨 phase 仍保持分离。

Candidate screening 将 Alpha 的两次原始观察和 Delta lookalike 的跨 run 观察分别聚合，得到 5 个稳定 candidate_uid。Alpha/Beta/Gamma/Epsilon 因 strict 命中冻结参考而沿用 inclusion_reason 为 known_relevant/include；Delta lookalike 首轮默认 pending，第二阶段由明确标注为合成的 override，仅基于合成标题中的 Delta Transport 与给定 transport 范围作标题级 relevant/include 判断，不是全文裁决，也不以 DOI 不同推断主题不相关，故 include=5、exclude=0、pending=0。这个候选主题判断不改变 Delta 参考本身仍为 residual。首轮不复制 overrides 时 pending 属正常。

Review register 按输入哈希稳定抽取 strict=2、candidate=2、no_match=2、repair_delta=1，共 7 条，不是全量 36 行。no_match 只从 baseline 或 directed_toward 该参考的 supplemental 单元抽样；本次两条分别来自 Beta 的 baseline 空查询与 Epsilon 在 Gamma baseline PMID 查询中的无匹配，不再抽“Zeta directed 对 Gamma 无匹配”等无关单元。主例实际写入 7 条合成 reviewer labels，全部与 script_decision 一致，故 observed_agreement=7/7=1.0；它不是 inter-reviewer agreement，后者保持 null。

## 定向闭环证据

| reference | directed run | outcome | closure_state | delta |
|---|---|---|---|---:|
| REF-0004 Delta | `RUN-7c17bf1254179d1eb0132ebf` / `q-delta-directed` | targeted_candidate_only | closed_candidate_only | 0 |
| REF-0005 Epsilon | `RUN-7e88d5c137fe177ee65aa751` / `q-epsilon-doi` | repaired | closed | 1 |
| REF-0006 Zeta | `RUN-33b7b9b82bb50e291341f82f` / `q-zeta-directed` | targeted_empty | closed_empty | 0 |

Delta/Zeta 虽仍为 residual，但各自有实际定向响应且没有身份冲突、响应错误或合同 blocker，所以主例可以 complete。Complete 不表示 residual 已变成 strict hit，也不表示数据库未收录 Zeta。

## 产物核阅

- `run/output/reference_ledger.json`：6 个数组元素，每个元素有“合成示例，非正式案例结果”；Alpha 元素有两个参考来源定位。
- `run/output/denominator_manifest.json`：5 个输入文件的 SHA-256、v3 规则版本、计数、上分母敏感性与 ledger SHA-256。
- `run/output/identity_decisions.json`：1 条 `shared_identifier_cluster`，无身份冲突。
- `run/output/hit_matrix.csv`：含 `run_uid`；6 参考 × 6 run；Delta 对应规则为 `near_title_candidate_not_strict`，`verified_hit=false`。
- `run/output/repair_register.json`：只有 Epsilon 为 delta=1；per_run 记录 Delta candidate-only 和 Zeta empty 的 delta=0；`omission_closure` 覆盖全部 3 条 baseline misses。
- `run/output/result.json`：保留原始 output_contract，10 个合同字段均有 mapping report（含 type_valid/nested_errors）且无未知字段；统一 validation_report 五组检查全通过；每条 residual 完整保留 6 个 run 的 `per_query_attribution`；另有 screening/review 独立状态、review_summary、repair_plan 和 user_conclusion。
- `run/output/candidate_screening.json`：5 条去重筛选记录；include=5、exclude=0、pending=0，Delta 标题级 override 的 rationale/evidence/source 可回查。
- `run/output/review_register.json`：7 条稳定抽样及 7 条实际合成复核，agree=7、disagree=0、observed_agreement=1.0、inter_reviewer_agreement=null。
- `run/output/repair_plan.json`：3 条 baseline miss 计划均连接已有 directed run，executed=3、planned=0；没有创建任何假响应文件。
- `run/output/coverage_report.md`：顶部并列 coverage/screening/review 状态和 user_conclusion；Delta 只展开 candidate/directed run，Zeta 只展开 directed run，其余完整底稿由 JSON 回查。
- `run/work/source_manifest.json`：仅 5 个原始输入文件进入 sources；review_overrides 以独立角色和哈希披露，不伪装成 `/input`，并注明未联网。

正式输出恰为 10 个文件：原 7 个加 `candidate_screening.json`、`review_register.json`、`repair_plan.json`。`review_summary` 是 result/review_register 内字段及 artifacts 别名，不是第 11 个文件。

## 自检范围（62 项：61 个合成子进程案例 + 1 个随包资源守卫，另有同案例重跑）

`self_check.py` 实际启动主脚本并断言：

1. 同 DOI + 标题冲突为一个 unresolved cluster：raw=2、unique/eligible=1、strict=0，保留两个 title variants/provenance，上界分母为 2。
2. 同标题 + 不同 DOI/版本保持两个 unresolved works，不自动合并 preprint/VOR。
3. 兼容共享 ID 重复正常合并并 strict，且不抬高上分母。
4. 空参考集 partial、分母为 0、覆盖率 null。
5. 异常 PMID 不通过删除字母制造严格命中。
6. 扩展合同别名、原始合同与逐字段 mapping report；未知字段 null + partial。
7. 同 query_id 跨 baseline/supplemental 形成不同 run_uid，重复确认 delta=0。
8. 分离保存的查询定义与响应合成一个 run，真实状态、查询文本和 hits 均保留。
9. 多个 supplemental 命中同一参考，after-before 是唯一新增 ID 集，per_run delta 为 1、0；repairs.primary 属于 delta=1 的 run，其余为 confirming_hits。
10. 有漏检无补检 => partial/open。
11. 两条漏检只补一条 => partial。
12. 所有漏检有定向空响应（DOI 或完整精确标题）=> complete，空补检 delta=0。
13. 本来无漏检且无 supplemental => complete；统一 validation_report 的五组不变量全部通过。
14. 定向 candidate-only => residual 仍未验证，但证据闭环可 complete。
15. 同一记录放 case.reference_set 与 query response 的 included/eligible_references，只计一次。
16. 合成 sidecar provenance：显式角色、真实源文件路径+SHA-256、页码和摘录保留；缺角色/定位的记录排除。
17. 年份在显式窗口外 => inferred `time_window_excluded`。
18. 精确目标 DOI 且 fields 仅 title => inferred `identifier_field_excluded`。
19. 实际 timeout => observed `source_error`，不写成空结果。
20. 查询候选同标题不同 DOI => candidate-only 和 observed identity conflict。
21. PDF 无实际提取 sidecar => partial，即使表格覆盖已完整。
22. Bundle 无任何随包 `.jsonl` 资源；JSONL 仅为运行时输入兼容。
23. 显式 reference_graph 内 search_history/queries/response/hits/candidates/screening 后代仍被 blocked，不增加 raw records。
24. `error:null + response_status:null` 且无 hits/最终状态保持 definition-only、非 empty、partial。
25. HTTP 400/401/403/404/429/5xx 全部为 error，不得写成空结果。
26. Directed 返回无关 hit => `targeted_nonmatching_response/closed_nonmatching` 且 empty=false。
27. Directed pending => 无实际响应、open、partial。
28. 普通 reference_set 记录的 original_provenance 不得解除 PDF blocker。
29. Sidecar 错误路径排除对应参考和查询并 partial。
30. Sidecar 错误哈希排除对应参考和查询并 partial。
31. Sidecar 路径来自 A、哈希来自 B 仍不匹配。
32. 角色、定位、路径和哈希均合法的 canonical sidecar 可正常计算并 complete。
33. 唯一兼容定义与仅 query_id/status/hits 的响应合并，所有 hits 使用最终 run。
34. 同 ID 多个可能定义时不猜测，保留 ambiguity issue + partial。
35. JSONL 先有 hit 后空 fragment 仍按全局 hits 得到 returned=1、empty=false、strict IDs 一致。
36. 同 run 先 200 后 500 => error + partial。
37. 正确的 coverage.after.strict.coverage 嵌套合同与 canonical 点路径通过。
38. summary 声明 object 却得到 string、缺 must_exist => type failure/null/uncertainty/partial。
39. 纯 CSV 无 DOI/title 的真实 200 空行可形成 targeted_empty。
40. CSV 空占位和 pending/queued/running/not_run 均不是成功响应。
41. 同 DOI 的 A/A 兼容重复与 B 冲突得到 raw=3、unique=1、identity_variant_count=2、upper=2。
42. Unmatched hit 默认 not_assessed/pending，不自动 irrelevant；strict 冻结参考 known_relevant/include；screening pending 不改变核心 complete。
43. 合法 candidate override 生效并完成筛选；work overrides 独立披露且不进入原始 sources。
44. 非法或缺 evidence 的 candidate overrides 不应用、列限制，核心覆盖不变。
45. 兼容 hits 去重为稳定 candidate_uid，聚合两个 run 和精确 provenance，保留实际 abstract。
46. 同 DOI 标题/版本变体显式 identity conflict、高优先级且保留全部变体，不静默合并。
47. 未复核抽样 reviewed=0、agreement=null、review_status=pending，inter_reviewer_agreement=null。
48. 两次重跑的 candidate_screening 与 review_register 完全一致，样本总数≤12、每层≤2。
49. 合法 reviewer override 产生 reviewer-vs-script agreement=1.0，不冒充第二复核者。
50. 不同但合法 reviewer label 产生 disagreement 和 observed_agreement=0.0。
51. Baseline miss 生成精确查询、target 和 work 路径，但无响应只能 planned/executed=false。
52. 已有 directed empty 的计划 executed=true 并连接 closure；报告收敛无关 run，closed residual 不泛化建议补检。
53. 单个 supplemental run 同时新增 2 个 strict ID：run.delta=2、两条 repairs 均归属该 run、总 delta=2，complete 且 validation passed。
54. 响应与唯一定义携带相同 query_id/query_text、但省略 source/phase/iteration 时正常合并，hits 使用最终 run。
55. 稀疏响应 query_text 与定义不同时保留 conflict/ambiguity + partial，hits 不计入定义 run。
56. query_id/source/phase/iteration 全同但 query_text 冲突时仍拒绝静默合并并隔离 hits。
57. rationale=false/evidence_locator=false 的 candidate/review override 均不应用，不形成 reviewed 或 agreement。
58. 重复 candidate_uid/review_uid 的全部 override 作废并保持 pending，uncertainty 明确，不保留首个。
59. 交换重复冲突 override 顺序后候选和抽检结果完全相同，仍 pending、agreement=null。
60. `review_register.review_summary.inter_reviewer_agreement` 为 required 且 `type:null` 时合法 complete，父 review_register 不被清空。
61. Directed HTTP 500 的计划保持 executed=true，结论提供现有 plan_uid 和重试/更换本地接口的下一步，不出现“仅执行 executed=false”。
62. 所有 no_match 抽样均属于 baseline 或 directed_toward 该 reference 的 supplemental 单元，无关 directed 单元不入池。

自检临时目录在结束后删除；其中运行时生成的 JSONL 不作为随包资源，也不会留下正式案例或隐藏测试答案。
