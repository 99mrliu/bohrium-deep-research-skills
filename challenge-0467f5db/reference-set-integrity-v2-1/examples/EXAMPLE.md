# 合成示例，非正式案例结果

> 本目录所有记录、DOI、PMID/PMCID、查询、响应和结果都是为测试而构造的合成数据；不对应正式测评案例，不证明任何真实数据库覆盖，也不代表全文已经核阅。本页数字来自下列命令的实际 v2.1 运行，不是手工目标值。

## 输入结构

- `input/case.json`：6 条显式已知相关种子参考、3 个 baseline 查询定义、混合形式 output_contract。
- `input/materials/reference_graph.json`：`seed-alpha` 的一个兼容重复记录；规范 DOI 相同、标题/作者/年兼容。
- `input/materials/query_responses.json`：合成 Crossref 风格 `message.items`、Europe PMC 风格 `resultList.result` 和一个空结果。
- `input/materials/local_supplemental.csv`：已有本地导入状态，精确 DOI 挽回 `seed-epsilon`。
- `input/materials/targeted_supplemental.json`：Delta 的定向 candidate-only 响应和 Zeta 的定向空响应，均显式给出 `target_reference_ids` 与 `response_status=200`。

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
# 实测退出码：0；check_count=28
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
| 最终状态 | complete |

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

v2 按 source + phase + iteration + query_id 区分 run。Case 中 3 个 baseline 定义与材料中的 3 个 baseline 响应合并，再加 1 个 CSV supplemental 和 2 个 directed supplemental，共 6 个 run。矩阵为 6 参考 × 6 run = 36 行；定义中的占位状态不会覆盖真实响应，同名 query_id 跨 phase 仍保持分离。

## 定向闭环证据

| reference | directed run | outcome | closure_state | delta |
|---|---|---|---|---:|
| REF-0004 Delta | `RUN-7c17bf1254179d1eb0132ebf` / `q-delta-directed` | targeted_candidate_only | closed_candidate_only | 0 |
| REF-0005 Epsilon | `RUN-7e88d5c137fe177ee65aa751` / `q-epsilon-doi` | repaired | closed | 1 |
| REF-0006 Zeta | `RUN-33b7b9b82bb50e291341f82f` / `q-zeta-directed` | targeted_empty | closed_empty | 0 |

Delta/Zeta 虽仍为 residual，但各自有实际定向响应且没有身份冲突、响应错误或合同 blocker，所以主例可以 complete。Complete 不表示 residual 已变成 strict hit，也不表示数据库未收录 Zeta。

## 产物核阅

- `run/output/reference_ledger.json`：6 个数组元素，每个元素有“合成示例，非正式案例结果”；Alpha 元素有两个参考来源定位。
- `run/output/denominator_manifest.json`：5 个输入文件的 SHA-256、v2.1 规则版本、计数、上分母敏感性与 ledger SHA-256。
- `run/output/identity_decisions.json`：1 条 `shared_identifier_cluster`，无身份冲突。
- `run/output/hit_matrix.csv`：含 `run_uid`；6 参考 × 6 run；Delta 对应规则为 `near_title_candidate_not_strict`，`verified_hit=false`。
- `run/output/repair_register.json`：只有 Epsilon 为 delta=1；per_run 记录 Delta candidate-only 和 Zeta empty 的 delta=0；`omission_closure` 覆盖全部 3 条 baseline misses。
- `run/output/result.json`：保留原始 output_contract，10 个合同字段均有 mapping report 且无未知字段；每条 residual 有 6 个 run 的 `per_query_attribution`。
- `run/output/coverage_report.md`：含逐残余 cause、evidence_mode、候选 locator 和 JSON 证据入口。
- `run/work/source_manifest.json`：输入哈希、解析状态和“未联网”说明。

## 自检范围（28 项）

`self_check.py` 实际启动主脚本并断言：

1. 同 DOI + 标题冲突为一个 unresolved cluster：raw=2、unique/eligible=1、strict=0，保留两个 title variants/provenance，上界分母为 2。
2. 同标题 + 不同 DOI/版本保持两个 unresolved works，不自动合并 preprint/VOR。
3. 兼容共享 ID 重复正常合并并 strict，且不抬高上分母。
4. 空参考集 partial、分母为 0、覆盖率 null。
5. 异常 PMID 不通过删除字母制造严格命中。
6. 扩展合同别名、原始合同与逐字段 mapping report；未知字段 null + partial。
7. 同 query_id 跨 baseline/supplemental 形成不同 run_uid，重复确认 delta=0。
8. 分离保存的查询定义与响应合成一个 run，真实状态、查询文本和 hits 均保留。
9. 多个 supplemental 命中同一参考，after-before 是唯一新增 ID 集，per_run delta 为 1、0，且 delta=1 主证据指向首个分配增量的 run。
10. 有漏检无补检 => partial/open。
11. 两条漏检只补一条 => partial。
12. 所有漏检有定向空响应（DOI 或完整精确标题）=> complete，空补检 delta=0。
13. 本来无漏检且无 supplemental => complete。
14. 定向 candidate-only => residual 仍未验证，但证据闭环可 complete。
15. 同一记录放 case.reference_set 与 query response 的 included/eligible_references，只计一次。
16. 合成 sidecar provenance：显式角色、SHA-256、页码和摘录保留；缺角色/定位的记录排除。
17. 年份在显式窗口外 => inferred `time_window_excluded`。
18. 精确目标 DOI 且 fields 仅 title => inferred `identifier_field_excluded`。
19. 实际 timeout => observed `source_error`，不写成空结果。
20. 查询候选同标题不同 DOI => candidate-only 和 observed identity conflict。
21. PDF 无实际提取 sidecar => partial，即使表格覆盖已完整。
22. Bundle 无任何 `.jsonl` 资源；JSONL 仅为运行时输入兼容。
23. Crossref 数组标题被保留；相同标题可 strict，同 DOI 冲突标题只能 candidate + partial。
24. Pending supplemental 定义不产生空响应，保持 `targeted_no_response/open`。
25. HTTP 404 是失败响应，保持 `targeted_source_error/open`，不写成空结果。
26. Retained reference graph 的嵌套 references 进入冻结分母，并保留精确 JSON locator。
27. 数值合同字段 `strict_coverage` 投影为 after strict coverage 数值，而非 coverage 对象。
28. Bundle 根目录存在 `SUBMISSION.md`，并包含“好任务、好作品、好效果”三部分。

自检临时目录在结束后删除，不会留下正式案例或隐藏测试答案。
