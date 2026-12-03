# 合成示例，非正式案例结果

> 本报告仅演示可复跑计算，不代表任何正式案例、真实数据库覆盖或全文核阅。

# Reference-set integrity / 检索覆盖率与遗漏审计

- case_id: `SYNTH-REFERENCE-INTEGRITY-001`
- status: **complete**
- identity rules: `reference-identity-v1.0`
- 严格口径：verified unique works / frozen eligible unique works；未决身份留在分母但严格命中固定为 0。
- raw_naive 仅是对照：原始候选观察数（含重复与近似候选）/ 同一冻结分母，可能大于 1，不能作为正式覆盖率。

## 可复算结果

| 指标 | 分子 | 分母 | 覆盖率 |
|---|---:|---:|---:|
| strict before | 3 | 6 | 0.500000 |
| strict after | 4 | 6 | 0.666667 |
| raw_naive before（非正式） | 5 | 6 | 0.833333 |
| raw_naive after（非正式） | 6 | 6 | 1.000000 |

补检净增严格命中：**1**；补检后残余：**2**。补检增量仅来自此前未覆盖且本轮有严格匹配的参考。

## 查询与逐条证据

查询定义及响应定位保存在 `result.json` 与 `hit_matrix.csv`。空结果只表示本地材料无命中，不证明来源库未收录。

| query_id | phase | iteration | source | query |
|---|---|---|---|---|
| q-alpha-beta-delta | baseline | 0 | synthetic-crossref-local | synthetic signaling transport |
| q-empty | baseline | 0 | synthetic-local-index | synthetic epsilon zeta exact phrase |
| q-gamma | baseline | 0 | synthetic-europepmc-local | EXT_ID:90000003 |
| q-epsilon-doi | supplemental | 1 | synthetic-local-import | doi:"10.99999/synth.epsilon.2021" |

## 冻结参考逐条状态

| reference | DOI/PMID | identity | usable flags | before | after | 结论 |
|---|---|---|---|---:|---:|---|
| REF-0001 Synthetic Alpha Signaling in Controlled Cells | 10.99999/synth.alpha.2024 | resolved | none | 1 | 1 | verified |
| REF-0002 Synthetic Beta Transport Under Constraint | 10.99999/synth.beta.2023 | resolved | fulltext_unavailable | 1 | 1 | verified |
| REF-0003 Synthetic Gamma Replication With Provenance | 90000003 | resolved | retracted | 1 | 1 | verified |
| REF-0004 Synthetic Delta Transport in Cellular Models | 10.99999/synth.delta.2024 | resolved | none | 0 | 0 | 残余漏检/未决：仅通过平台提供的本地接口按规范 DOI 精确补检：doi:"10.99999/synth.delta.2024"；保存原始响应后重跑。 |
| REF-0005 Synthetic Epsilon Recovery After Perturbation | 10.99999/synth.epsilon.2021 | resolved | none | 0 | 1 | verified |
| REF-0006 Synthetic Zeta Variation Across Samples | 10.99999/synth.zeta.2020 | resolved | none | 0 | 0 | 残余漏检/未决：仅通过平台提供的本地接口按规范 DOI 精确补检：doi:"10.99999/synth.zeta.2020"；保存原始响应后重跑。 |

## 补检登记

- `REF-0005`：`q-epsilon-doi` / `doi_exact`；delta=1；证据：Normalized doi exact match: 10.99999/synth.epsilon.2021

## 身份与可用性

identity_decisions.json 记录 1 条决策；重复合并保留全部 provenance。撤稿和全文不可用仅作 usability 标志，除非案例显式排除，否则不离开分母。

逐条残余与定向本地补检建议见 `repair_register.json.residual`；不得据此声称已联网检索。

## 不确定性 / 限制

- 撤稿/全文不可用仅按 usability 标志披露；未据此自动判不相关或删除分母。

## 复核入口

1. 用 denominator_manifest.json 中输入 SHA-256、原始 provenance 和计数重冻结分母。
2. 在 hit_matrix.csv 按 reference_id/query_id 复核 match_rule；近似候选必须不是 strict。
3. 检查 strict after = strict before + delta_verified_hits，并逐条核对 repair_register。
4. 重跑脚本并比较七个输出；除路径随调用目录变化外，计数与判定应一致。
