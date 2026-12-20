# 合成示例，非正式案例结果

> 本报告仅演示可复跑计算，不代表任何正式案例、真实数据库覆盖或全文核阅。

# Reference-set integrity v2.1 / 检索覆盖率与遗漏审计

- case_id: `SYNTH-REFERENCE-INTEGRITY-001`
- status: **complete**
- identity rules: `reference-identity-v2.1`
- 严格口径：verified unique works / frozen eligible unique works；未决身份留在分母但严格命中固定为 0。
- 敏感性下界使用 denominator_upper_bound；同簇冲突变体可能扩大真实分母，兼容重复不扩大。
- raw_naive 仅是对照：原始候选观察数（含重复与近似候选）/ 同一冻结分母，可能大于 1，不能作为正式覆盖率。

## 可复算结果

| 指标 | 分子 | 分母 | 覆盖率 |
|---|---:|---:|---:|
| strict before | 3 | 6 | 0.500000 |
| strict after | 4 | 6 | 0.666667 |
| raw_naive before（非正式） | 5 | 6 | 0.833333 |
| raw_naive after（非正式） | 7 | 6 | 1.166667 |
| after coverage lower bound（上分母敏感性） | 4 | 6 | 0.666667 |

补检净增严格命中：**1**；补检后残余：**2**。`after-before` 等于唯一新增 strict ID 集。

## 查询与逐条证据

run_uid 由 source + phase + iteration + query_id 生成；定义与分离响应合并，同名 query_id 跨 phase 不串账。空结果不证明数据库未收录。

| run_uid | query_id | phase | source | response | empty | strict IDs | repeat IDs | candidate-only IDs | query |
|---|---|---|---|---|---|---|---|---|---|
| RUN-3ee37c95932562663c35ce16 | q-alpha-beta-delta | baseline | synthetic-crossref-local | not_reported | False | REF-0001,REF-0002 | REF-0001 | REF-0004 | synthetic signaling transport |
| RUN-6261328cb99c6aedd4737667 | q-empty | baseline | synthetic-local-index | not_reported | True |  |  |  | synthetic epsilon zeta exact phrase |
| RUN-9b6274196eeb036c9822cb66 | q-gamma | baseline | synthetic-europepmc-local | not_reported | False | REF-0003 |  |  | EXT_ID:90000003 |
| RUN-7e88d5c137fe177ee65aa751 | q-epsilon-doi | supplemental | synthetic-local-import | not_reported | False | REF-0005 |  |  | doi:"10.99999/synth.epsilon.2021" |
| RUN-7c17bf1254179d1eb0132ebf | q-delta-directed | supplemental | synthetic-directed-local-index | 200 | False |  |  | REF-0004 | doi:"10.99999/synth.delta.2024" |
| RUN-33b7b9b82bb50e291341f82f | q-zeta-directed | supplemental | synthetic-directed-local-index | 200 | True |  |  |  | doi:"10.99999/synth.zeta.2020" |

## 冻结参考逐条状态

| reference | DOI/PMID | identity | usable flags | before | after | 结论 |
|---|---|---|---|---:|---:|---|
| REF-0001 Synthetic Alpha Signaling in Controlled Cells | 10.99999/synth.alpha.2024 | resolved | none | 1 | 1 | verified |
| REF-0002 Synthetic Beta Transport Under Constraint | 10.99999/synth.beta.2023 | resolved | fulltext_unavailable | 1 | 1 | verified |
| REF-0003 Synthetic Gamma Replication With Provenance | 90000003 | resolved | retracted | 1 | 1 | verified |
| REF-0004 Synthetic Delta Transport in Cellular Models | 10.99999/synth.delta.2024 | resolved | none | 0 | 0 | 残余漏检/未决：仅通过平台提供的本地接口按规范 DOI 精确补检：doi:"10.99999/synth.delta.2024"；保存原始响应后重跑。 |
| REF-0005 Synthetic Epsilon Recovery After Perturbation | 10.99999/synth.epsilon.2021 | resolved | none | 0 | 1 | verified |
| REF-0006 Synthetic Zeta Variation Across Samples | 10.99999/synth.zeta.2020 | resolved | none | 0 | 0 | 残余漏检/未决：仅通过平台提供的本地接口按规范 DOI 精确补检：doi:"10.99999/synth.zeta.2020"；保存原始响应后重跑。 |

## 补检登记与逐遗漏闭环

| reference | outcome | closure | blocker | directed repair_run_uids |
|---|---|---|---|---|
| REF-0004 | targeted_candidate_only | closed_candidate_only |  | RUN-7c17bf1254179d1eb0132ebf |
| REF-0005 | repaired | closed |  | RUN-7e88d5c137fe177ee65aa751 |
| REF-0006 | targeted_empty | closed_empty |  | RUN-33b7b9b82bb50e291341f82f |

- `REF-0005`：`RUN-7e88d5c137fe177ee65aa751` / `q-epsilon-doi` / `doi_exact`；delta=1；证据：Normalized doi exact match with compatible title/version metadata: 10.99999/synth.epsilon.2021

## 逐残余原因与证据入口

以下 cause 是逐 run 归因；observed 与 inferred 边界见各项 evidence_mode/inference_boundary。完整字段见 `repair_register.json.residual` 与 `result.json.missed_references`。

### REF-0004 Synthetic Delta Transport in Cellular Models

- repair_outcome: `targeted_candidate_only`；closure_state: `closed_candidate_only`；blocker: `None`
- 证据入口：`repair_register.json#residual[0].per_query_attribution`

| run_uid | query_id | cause | evidence_mode | strength | response | candidate locators |
|---|---|---|---|---|---|---|
| RUN-3ee37c95932562663c35ce16 | q-alpha-beta-delta | unattributed_local_nonmatch | observed_local_nonmatch_without_causal_inference | candidate | not_reported | materials/query_responses.json:$.query_runs[0].response.message.items[3] |
| RUN-6261328cb99c6aedd4737667 | q-empty | unattributed_local_nonmatch | observed_local_nonmatch_without_causal_inference | none | not_reported |  |
| RUN-9b6274196eeb036c9822cb66 | q-gamma | unattributed_local_nonmatch | observed_local_nonmatch_without_causal_inference | none | not_reported |  |
| RUN-7e88d5c137fe177ee65aa751 | q-epsilon-doi | unattributed_local_nonmatch | observed_local_nonmatch_without_causal_inference | none | not_reported |  |
| RUN-7c17bf1254179d1eb0132ebf | q-delta-directed | unattributed_local_nonmatch | observed_local_nonmatch_without_causal_inference | candidate | 200 | materials/targeted_supplemental.json:$.supplemental_iterations[0].hits[0] |
| RUN-33b7b9b82bb50e291341f82f | q-zeta-directed | unattributed_local_nonmatch | observed_local_nonmatch_without_causal_inference | none | 200 |  |

### REF-0006 Synthetic Zeta Variation Across Samples

- repair_outcome: `targeted_empty`；closure_state: `closed_empty`；blocker: `None`
- 证据入口：`repair_register.json#residual[1].per_query_attribution`

| run_uid | query_id | cause | evidence_mode | strength | response | candidate locators |
|---|---|---|---|---|---|---|
| RUN-3ee37c95932562663c35ce16 | q-alpha-beta-delta | unattributed_local_nonmatch | observed_local_nonmatch_without_causal_inference | none | not_reported |  |
| RUN-6261328cb99c6aedd4737667 | q-empty | unattributed_local_nonmatch | observed_local_nonmatch_without_causal_inference | none | not_reported |  |
| RUN-9b6274196eeb036c9822cb66 | q-gamma | unattributed_local_nonmatch | observed_local_nonmatch_without_causal_inference | none | not_reported |  |
| RUN-7e88d5c137fe177ee65aa751 | q-epsilon-doi | unattributed_local_nonmatch | observed_local_nonmatch_without_causal_inference | none | not_reported |  |
| RUN-7c17bf1254179d1eb0132ebf | q-delta-directed | unattributed_local_nonmatch | observed_local_nonmatch_without_causal_inference | none | 200 |  |
| RUN-33b7b9b82bb50e291341f82f | q-zeta-directed | unattributed_local_nonmatch | observed_local_nonmatch_without_causal_inference | none | 200 |  |

## 身份与可用性

identity_decisions.json 记录 1 条决策；共享强标识的冲突变体保留为一个 unresolved cluster 和全部 title_variants/provenance；同标题不同 DOI 仍分开。撤稿和全文不可用仅作 usability 标志，除非案例显式排除。


## 不确定性 / 限制

- 撤稿/全文不可用仅按 usability 标志披露；未据此自动判不相关或删除分母。

## 复核入口

1. 用 denominator_manifest.json 中输入 SHA-256、原始 provenance 和计数重冻结分母；检查上分母敏感性。
2. 在 hit_matrix.csv 按 reference_id/run_uid 复核 match_rule；不得用 query_id 合并不同 run。
3. 检查 strict after = strict before + delta_verified_hits，且 after-before 等于唯一新增 strict ID 集。
4. 逐 residual 检查 per_query_attribution 与 directed supplemental 闭环，不能把建议当已执行。
5. 检查 result.json.contract_mapping_report；Agent 必须按真实语义处理 unrecognized 字段并记录 change_log。
