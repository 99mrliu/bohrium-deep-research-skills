---
name: reference-set-integrity
description: >-
  当任务给出 reference_set、known_references、seed/retained references、参考图、综述/指南清单或本地查询迭代，并要求核对检索覆盖率、去重、身份冲突、撤稿/全文不可用或逐条漏检时触发；特别适合防止用 query hits/candidates 反填分母，以及需要 run 级归因和定向补检闭环的审计。仅做主题扩检、没有已知相关参考证据的新颖性检索、一般文献问答、全文系统综述纳排、PDF 内容提取或纯文献计量可视化不要触发；只要求补检轮数优化、边际收益或停止规则也不是本 Skill 的用途。
---

# Reference Set Integrity v2.1

先治理“哪些作品本来就知道相关、它们是不是同一作品、证据来自哪里”，再计算覆盖率。核心产物是冻结分母、逐参考逐 run 证据、可复算的 before/after 和每条漏检的真实补检闭环，而不是一份看似完整的候选清单。v2.1 直接基于 v2 高分基线修复输入适配、响应状态、合同投影和补检证据一致性，不改变既定覆盖率口径。

## 1. v2 实质增强

- 共享强标识但标题/版本冲突的记录保留为一个 unresolved identity cluster，保存全部 provenance/title_variants；同标题不同 DOI 仍分开，preprint/VOR 不自动合并。
- Manifest 增加上分母与覆盖下界敏感性；查询候选的共享 ID 标题/版本冲突只能 candidate，并留下冲突决策。
- 每个查询以 source + phase + iteration + query_id 生成稳定 `run_uid`；定义与分离保存的响应合并，同名 query_id 跨 phase 不串账，真实重复运行必须用不同 iteration 区分。
- 每 run 保存响应状态/错误、空结果、strict/repeat/candidate-only IDs；residual 逐 run 归因，并区分 observed 与 inferred。
- 每条 baseline miss 都有 directed supplemental 闭环账；空响应和未验证候选可完成证据闭环，但不提高 strict coverage。
- 扫描携带祖先角色，query/response/hits/candidates/screening 下的参考样式字段不会反填分母。
- 原始 output_contract、逐字段 `contract_mapping_report` 和安全别名投影完整保留；未知必需字段仍 null + partial。
- PDF/私有结构通过有角色、原始定位、摘录和 SHA-256 的 canonical sidecar 适配；缺证据不能进入分母。

完整规则见 [references/identity_policy.md](references/identity_policy.md)。

### v2.1 关键修复

- Crossref `title` 数组保留首个非空标量标题；同 DOI 的标题冲突不再因标题被清空而成为 strict hit。
- `status=pending/planned/running` 等定义状态不产生响应；显式 HTTP 4xx/5xx 是失败响应，不是空结果。
- retained `reference_graph` 节点下的嵌套 `references` 等显式保留参考容器递归进入分母，并保留精确 JSON locator；查询和命中子树仍隔离。
- 合同字段 `strict_coverage` 映射到最终 strict coverage 数值，不再映射为整个 coverage 对象。
- 多次补检命中同一参考时，delta=1 主证据必须来自 `per_run.new_strict_reference_ids` 分配的首个 run，后续 run 仅为确认。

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

## 3. 真实 PDF / 私有材料适配

通用扫描器支持常见 JSON/JSONL/CSV 结构，但**扫描结果为 no refs/no queries 不是停止规则**。Agent 必须实际检查材料：

1. 对 PDF 使用平台实际提供的 PDF 工具读取相关页；对私有结构人工识别 reference/query 的真实语义。没有工具、工具失败或内容不可读时保留 partial，不能声称全文核阅。
2. 在 `/app/work` 创建工作副本和 canonical sidecar，例如 `/app/work/audit_input/materials/canonical_sidecar.json`；不要覆盖原始材料。
3. 每条参考明确 `record_role=known_reference`、`known_relevant=true`；每条查询明确 `record_role=query`。保留原始 `source_file`、页码或 JSON locator、支持判断的原文摘录、源文件实际 SHA-256。
4. `original_provenance` 与 `source_provenance` 均可；脚本同时保留 sidecar 自身 source/locator 和原始定位。缺显式角色或定位的记录不会进入分母。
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

输入中的每个 PDF 都需能由 sidecar 的源 SHA-256 对应；否则脚本保持 partial。Sidecar 是证据适配，不是绕过身份和覆盖规则的捷径。

## 4. 运行契约与首选工作流

平台运行目录固定为：

- 输入：`/input`，真实案例通常为 `/input/case.json` 与 `/input/task.md`；材料可嵌套。
- 中间文件：`/app/work`，包括 `source_manifest.json`、本地接口原始响应和 canonical sidecar。
- 最终产物：`/app/output`，必须包含下述七个文件。

在预算内**先实际检查材料并跑脚本，再人工核阅**：

```bash
python3 /skills/weekly-skill/scripts/freeze_reference_set.py \
  --input /input --work /app/work --output /app/output
code=$?
```

参数均为显式路径；省略时默认分别是 `/input`、`/app/work`、`/app/output`。只依赖 Python 3 标准库，无安装步骤、无网络调用。退出码：`0=complete`，`2=partial`，`3=无法写契约/输出目录等致命错误`。退出 2 不是可掩盖的运行成功，也不是进程崩溃；读取 uncertainty、mapping report 和 blocker 并完成可做的复核。

随后按此顺序人工核阅：

1. 打开 `denominator_manifest.json` 和 `reference_ledger.json`，确认每条参考都有已知相关上下文与来源定位，候选没有进入分母；检查上分母敏感性。
2. 打开 `identity_decisions.json`，逐条检查冲突、未决、版本和重复合并；未决簇的全部 provenance/title_variants 必须仍在。
3. 在 `hit_matrix.csv` 以 `reference_id + run_uid` 抽查 strict、candidate 和 no match；特别检查同名 query_id 没有跨 run 合并，近似标题没有变成 verified hit。
4. 在 `repair_register.json` 核对 `after-before=new_strict_reference_ids`、每条 delta 的 before=false/after=true、run_uid、match_rule 和响应定位；检查 per_run 中重复/空补检 delta=0。
5. 逐条检查 residual 的 `per_query_attribution`、directed `repair_run_uids`、outcome、closure_state/blocker；建议不能冒充实际补检。
6. **必须检查 `result.json.contract_mapping_report`**：逐字段核对 field/recognized/value_source/value_type 与原始 output_contract。对 unrecognized 或语义不正确的字段，Agent 必须回到真实输入按真实语义补齐，不得猜值；在 `change_log` 记录实际修改、证据 locator 和仍需人工处理的内容。无法可靠补齐则保留 null + partial。

### 定向残余补检

对每条 baseline miss 使用平台实际提供的本地接口：有 DOI/PMID 时做规范标识精确查询；无标识时做完整精确标题查询并核对第一作者和年。将真实原始响应按 canonical query 保存到工作副本，显式 `target_reference_ids` 最稳妥；也可让 query_text 含规范 DOI/PMID 或完整精确标题：

```bash
mkdir -p /app/work/audit_input
cp -R /input/. /app/work/audit_input/
# 把真实本地响应和 sidecar 写入 /app/work/audit_input/ 后：
python3 /skills/weekly-skill/scripts/freeze_reference_set.py \
  --input /app/work/audit_input --work /app/work --output /app/output
```

补充查询需有 `query_id`、`phase=supplemental`、原始 `query`、`source`、`searched_fields`、`time_window`、真实 `response_status/error` 和 `hits`，建议加 `target_reference_ids`。`pending/planned/running` 只是定义状态；HTTP 4xx/5xx、timeout 和 error 均不是成功空响应。没有本地接口或没有新响应时保留残余和 blocker，不得编造响应闭环。

## 5. 输入与 canonical schema

递归解析 `.json`、`.jsonl`、`.csv`，每个来源计算 SHA-256。JSON 证据定位使用 `$...` 路径，JSONL 增加行号，CSV 使用含表头的实际行号。支持 Crossref `message.items` 及其数组标题、Europe PMC `resultList.result`、publisher response、含嵌套 retained references 的 reference graph、queries/iterations 和 local import states；依据内容路径识别，不依据文件名。JSONL 仅是运行时输入兼容能力；随包不包含任何 `.jsonl` 资源。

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

脚本生成 `run_uid`，展示用 `query_id` 保持原值。每 run 的 `repeat_reference_ids` 表示此前 run 已验证，或本 run 内重复 strict 观察的参考 ID。

`output_contract` 支持 `required_fields/required/fields/properties/list/items` 的数组或字典形式，也支持直接字段字典和字段列表。安全别名包括 `miss_list/omissions`、`known_reference_set`、`search_history`、`search_results/candidate_papers`、`screening_results`、`supplemental_search`、`status_notes/limitations`、`summary/conclusion`、`run_status`、`evidence_records` 等。`strict_coverage` 是 after 阶段的数值覆盖率；完整 coverage 对象只投影到 `coverage/coverage_metrics`。Result 保留原始 `output_contract` 和逐字段 mapping report；不会采用合同示例值充当事实。未知命名字段保留 null、加入 uncertainty 并置 partial。

## 6. 七个最终产物

| 文件 | 内容 |
|---|---|
| `result.json` | case/status、coverage 与敏感性、逐条 residual/unresolved、queries/candidates、sources、uncertainty、change_log、原始合同与 mapping report |
| `coverage_report.md` | 严格 before/after、raw_naive 对照、逐 run/逐参考状态、逐残余原因与证据入口、闭环和限制 |
| `reference_ledger.json` | JSON 数组，每个元素一个冻结身份簇；title_variants、eligibility、usability、全部 sidecar/原始 provenance |
| `denominator_manifest.json` | 输入 SHA-256、v2 schema/规则/generator、raw/unique/eligible/unresolved、上分母、覆盖下界敏感性、ledger 哈希 |
| `identity_decisions.json` | 合并、同簇冲突、分开的冲突、未决、显式排除和查询—参考冲突证据 |
| `hit_matrix.csv` | 每条 eligible 参考 × 每个 run；含 run_uid/query_id、响应、verified_hit、match_rule、定位和证据 |
| `repair_register.json` | before/after/new strict ID 集、唯一 delta、per_run 账、逐遗漏 closure、逐残余归因与补检证据；delta=1 主证据指向实际分配增量的首个 run |

严格覆盖率：`resolved strict verified unique works / frozen eligible unique works`。Eligible unresolved 包含在分母但不进分子。`raw_naive` 是原始候选观察数（保留重复且纳入近似候选）/ 同一分母的对照，可能高于严格值或大于 1；必须同时报告 `strict_minus_raw_naive`。分母为 0 时覆盖率为 null。

## 7. Complete / partial 规则

满足基础数据与证据要求，且符合以下任一条件时可 complete：

- 没有 residual，无需补检；
- 有 residual，但每条都有实际 directed supplemental 响应，结局为 `targeted_empty` 或 `targeted_candidate_only`，且没有 blocker。Residual 仍是 residual，不能写成已检索到。

以下情况必须 partial：

- 空参考池、eligible 分母为 0、没有可识别查询；
- 任一 residual 没有 directed supplemental run、只有定义没有真实响应，或只有 error/timeout；
- eligible 身份未决、查询—参考身份冲突、重复来源纳排冲突；
- 输入解析错误、缺真实 case、未知必需合同字段或无法可靠投影；
- PDF 无工具、读取失败、缺 sidecar 或源 SHA-256 不对应；sidecar 角色/定位不完整；
- 其他会妨碍复算的响应错误或证据 blocker。

脚本在完整计算前先写早期 partial。运行异常会保留异常类型和说明，并尽力保存当前产物，不将未完成步骤写成完成。权限或本地接口失败时记录实际错误，不把空响应写成“来源未收录”。元数据不全时保留空值/null 和定位；不生成猜测 DOI、论文、作者、年份或撤稿状态。

## 8. 合成示例与自检

**以下均为“合成示例，非正式案例结果”。** 随包输入在 `examples/input/`，真实运行产物在 `examples/run/output/`，来源清单在 `examples/run/work/`。主例包含 7 条原始参考、1 个兼容重复、6 个 eligible unique works，以及 Delta/Zeta 各自的定向补检响应。

```bash
python3 /skills/weekly-skill/scripts/freeze_reference_set.py \
  --input /skills/weekly-skill/examples/input \
  --work /app/work/example-work --output /app/work/example-output
python3 /skills/weekly-skill/scripts/self_check.py
```

主例实测 strict before `3/6=0.5`，本地补检后 `4/6=0.6666666666666666`，delta=1，residual=2，最终 complete。Delta 是 directed candidate-only，Zeta 是 directed empty；二者不增加 delta，但都有真实闭环证据。详见 [examples/EXAMPLE.md](examples/EXAMPLE.md)。

扩展 self-check 实际启动主脚本，覆盖同簇冲突、同标题 DOI/版本冲突、兼容重复、run_uid 跨 phase、定义—响应合并、多个 supplemental 唯一 delta 及主证据一致性、定向闭环 complete/partial、祖先隔离、逐 run 归因、sidecar provenance、PDF partial、异常 PMID、合同未知字段、Crossref 数组标题、pending/404、嵌套 retained graph、数值 strict_coverage 和 SUBMISSION 契约等 28 项。临时文件位于 `examples/.self_check_tmp`，结束后删除。

## 9. 已知限制

- 通用扫描器不能保证识别所有专有结构；Agent 必须实际检查并适配，不能以 no refs/no queries 停止。
- 标题相似度只用于发现候选，不做自动身份裁决；精确三元组仍可能受错误元数据影响。
- 上分母只是冲突变体敏感性，不替代人工身份裁决。
- 没有联网验证、远程覆盖率、全文结论或系统综述正式纳排能力。
- 查询缺字段、时间窗或失败原因时只能标未知；time-window 和 identifier-field 原因是显式推断，不是数据库行为陈述。
- 合成 DOI/PMID 仅测试规范化和计算，不对应真实文献或真实服务状态。
