# 合成示例，非正式案例结果

> 本目录所有记录、DOI、PMID/PMCID、查询、响应和结果都是为测试而构造的合成数据；不对应正式测评案例，不证明任何真实数据库覆盖，也不代表全文已经核阅。

## 输入结构

- `input/case.json`：6 条显式已知相关种子参考、3 个 baseline 查询定义、混合形式 output_contract。
- `input/materials/reference_graph.json`：`seed-alpha` 的一个真实重复记录；规范 DOI 相同、标题/作者/年兼容。
- `input/materials/query_responses.json`：合成 Crossref 风格 `message.items`、Europe PMC 风格 `resultList.result` 和一个空结果。
- `input/materials/local_supplemental.csv`：已有本地导入状态，精确 DOI 挽回 `seed-epsilon`。

六条唯一参考各有明确的测试作用：

| 参考 | 测试点 | 预期 |
|---|---|---|
| Alpha | 参考图中另有一个真实重复；baseline 响应也重复出现 | 分母只计 1；全部参考 provenance 保留 |
| Beta | `fulltext_available=false` | 不自动排除；DOI 严格命中 |
| Gamma | `retracted=true` | 不自动排除；PMID 严格命中 |
| Delta | 候选标题为近似的单数形式，DOI 也不同 | 只记 candidate，不计 strict；补检后仍残余 |
| Epsilon | baseline 未覆盖，本地 supplemental CSV 有规范 DOI 匹配 | delta=1，after 变为 verified |
| Zeta | 所有已有本地响应均无匹配 | 补检后仍残余，并给出 DOI 精确本地查询建议 |

## 实际运行命令与退出码

在 bundle 根目录运行：

```bash
python3 scripts/freeze_reference_set.py \
  --input examples/input --work examples/run/work --output examples/run/output
# 实测退出码：0

python3 scripts/self_check.py
# 实测退出码：0
```

## 实测数值

来源：`run/output/result.json`、`denominator_manifest.json`、`repair_register.json`。

| 项目 | 实测值 |
|---|---:|
| 原始参考记录 raw | 7 |
| 冻结唯一 works | 6 |
| eligible / countable | 6 / 6 |
| eligible unresolved | 0 |
| strict before | 3 / 6 = 0.5 |
| strict after | 4 / 6 = 0.6666666666666666 |
| raw_naive before（仅对照） | 5 / 6 = 0.8333333333333334 |
| raw_naive after（仅对照） | 6 / 6 = 1.0 |
| strict_minus_raw_naive（before / after） | -0.3333333333333333 / -0.3333333333333333 |
| verified delta | 1 |
| after residual | 2 |
| 查询数 / hit_matrix 数据行 | 4 / 24 |
| 最终状态 | complete |

复算关系：

```text
before verified IDs = {REF-0001, REF-0002, REF-0003}
after  verified IDs = {REF-0001, REF-0002, REF-0003, REF-0005}
delta = {REF-0005}
residual = {REF-0004 Delta（近似候选未验证）, REF-0006 Zeta（无本地匹配）}
after numerator = before numerator + delta = 3 + 1 = 4
```

`raw_naive before=5` 来自 Alpha 的两条重复原始候选观察、Beta 一条、Gamma 一条、Delta 一条近似候选；它不是五个唯一严格命中。`raw_naive after=6` 又加入 Epsilon 的一条补检观察，仍不代表全覆盖。

## 产物核阅

- `run/output/reference_ledger.json`：6 个数组元素，每个元素有“合成示例，非正式案例结果”；Alpha 元素有两个参考来源定位。
- `run/output/denominator_manifest.json`：4 个输入文件的 SHA-256、规则版本、计数与 ledger SHA-256。
- `run/output/identity_decisions.json`：1 条 `duplicate_merge`，无身份冲突。
- `run/output/hit_matrix.csv`：6 参考 × 4 查询；Delta 对应规则为 `near_title_candidate_not_strict`，`verified_hit=false`。
- `run/output/repair_register.json`：只有 Epsilon 为 `delta=1`；Delta/Zeta 均在 residual。
- `run/output/result.json`：合同要求的 `coverage_after`、`denominator`、`repair_register`、`hit_matrix` 等均已映射；无未知合同字段。
- `run/output/coverage_report.md`：人类可读的同口径报告。
- `run/work/source_manifest.json`：输入哈希、解析状态和“未联网”说明。

## 自检范围

`self_check.py` 实际启动主脚本并断言：

1. 同 DOI + 标题冲突形成两个 unresolved work，严格命中为 0，不静默合并。
2. 同标题 + 不同 DOI/版本保持分开，不自动合并 preprint/VOR。
3. 空参考集退出 2、状态 partial、分母为 0、覆盖率为 null。
4. `required_fields` + `fields` + `properties` + `list` 的合同字段全部出现；未知 `mystery_field=null` 且状态 partial。

自检临时目录在结束后删除，不会留下正式案例或隐藏测试答案。
