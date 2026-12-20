# evidence_spec.json 编写规范

本文件由 agent 按**当前真实输入**撰写，不是论文内容或科学结论的替代品。建议十进制值使用 JSON string；解析器也接受普通 JSON number。`references/SCHEMA.json` 是 authoring aid，真正验证由 Python stdlib 审计器完成，包括 JSON Schema 无法表达的 exact quote、Decimal 算术、候选 alias 和证据状态。

## 1. 顶级结构

| 字段 | 类型/必填要点 |
|---|---|
| `case_id` | 与输入完全相同 |
| `planning_only` | `true` |
| `synthetic` | 仅合成 fixture 为 `true`；真实案例不得借此使用 synthetic response |
| `scientific_claims` | supported/hypothesis/unknown claim 数组 |
| `hypotheses` / `variables` / `controls` | 非空；假设含 `statement/falsification`，变量含 `role/names`，对照含 `control_type/purpose/procedure/readout` |
| `parameter_choices` | 参数值、单位、允许域与理由 |
| `response_metrics` | 非空；每项始终需 `name/unit/method/acceptance/record/qc`，排序扩展见 §3 |
| `candidate_responses` | **可选**；resolved candidate ID 或唯一 version alias → metric values |
| `response_ranking` | **可选**；`requested`、tolerances 和显式 weights |
| `steps` / `resources` / `time_breakdown` | 实际实验步骤（非审计）、设备/试剂规格与可用性、时间分解 |
| `risks` / `exceptions` | 实验与审计风险的可观测触发、处置和残余未知 |
| `expert_confirmations` | `category/item/owner/status`；覆盖 safety/ethics/equipment_availability/expert |
| `candidate_revisions` | base、版本、改变及原因 |
| `final_decision` | 首次 audit 时可省略；`verify --final` 必填，登记唯一主推荐及审计复核 |
| `revised_plan` | agent-authored 完整重算对象 |
| `search_strategy` | 有界 maximin、成本模型和可选 observations；无响应预测 |
| `stop_criteria` / `uncertainties` | 停止与解释限制 |
| `output_fields` | 动态 required_fields 的同名显式值 |
| `cross_constraints` | 可选补充规则，与 case 去重 |
| `change_log` | agent 阅读、修改和失败处理记录 |

原 `SECTIONS` 均保持必填。没有响应观察时，可省略 `candidate_responses` 与 `response_ranking`；response trade-off 为 `not_requested/unranked`，不会强迫 agent 编数据。只要存在非空 responses、`requested=true` 或 weights，就进入 response contract 审计。

### 1.1 实际实验方案字段

- 每个 step：`step_kind="experimental_operation"`、`order/action/purpose/resources/duration/record`。写实际操作、所用资源、耗时和记录位置；候选审计、Pareto 和搜索只放 planning/search_strategy。
- 每个 control：`control_type/purpose/procedure/readout`，写清对照如何执行及观测量。
- 每个 resource：`name/specification/availability_status`；规格或预约未知时显式 unknown/pending，不得留空或改写成已确认。
- 每个 risk：`risk/trigger/mitigation/residual_uncertainty`；每个 exception：`trigger/action`。关键实验异常必须有可观测触发和停止/转人工路径。
- 至少四个 confirmation category：safety、ethics、equipment_availability、expert。显式 unknown 不阻断结构审计，但也不构成科学/安全批准。

## 2. revised_plan、最终决策与 cost item

```json
{
  "candidate_id":"R-1",
  "base_candidate_id":"原 resolved candidate/version ID",
  "version":"r1",
  "parameters":{"temperature":"20.0"},
  "cost_items":[
    {"item":"Buffer","resource_id":"R-BUF","unit_price":"1.20","quantity":"3",
     "subtotal":"3.60","quantity_unit":"mL","unit_price_unit":"CNY/mL"},
    {"item":"Mixer","equipment_id":"EQ-1","unit_price":"60","quantity":"2",
     "subtotal":"120","quantity_unit":"hour","unit_price_unit":"CNY/hour"}
  ],
  "total_cost":"123.60","est_days":"1.5",
  "time_breakdown":[{"activity":"准备","days":"0.5"},{"activity":"窗口","days":"1.0"}],
  "rationale":"只陈述证据与算术取舍",
  "basis_claim_ids":["C-01"]
}
```

base 必须唯一匹配输入候选按 `candidate_id/id/plan_id/version/candidate-N` 解析的身份。修订自身 `candidate_id` 是其 response 的首选 key，也可用唯一 `version`。computed best 或 next search 不会替换这些 agent 字段。

`evidence_spec.revised_plan` 是 raw agent 文档。verify 的独立 `revised_plan.json` 与主结果 `result.json.revised_plan.agent_authored_revision` 保留这份文档；主结果外层 `revised_plan` 才是加入 `scientific_protocol/planning`、scoped best、response summary、next/stop/accounting 的 self-contained executable composite。两者不可混称，computed best 不表示覆盖了 agent 参数选择。

首次 verify 后，agent 阅读 validation/response_tradeoff/search_trace，再使 revised_plan 成为唯一主推荐并填写 final_decision。`decision_status="final_after_first_audit"`；selected ID 与 revised_plan candidate_id 相同；compared IDs 无遗漏、无重复地覆盖全部原候选与修订；evidence_reviewed 至少列三份审计文件。若偏离 best supplied，填 `best_supplied_deviation_rationale`。最后运行 `verify --final`，主计划才标为 `primary_experimental_plan`。

资源标识匹配 `equipment_id/resource_id/item/name/id/reagent/resource/equipment`。标准价格字段：`prospective_unit_price/unit_price/prospective_price/price`；小时价格字段：`price_per_hour/prospective_price_per_hour/prospective_hourly_price`。

- 对**唯一直接匹配**的旧式 unit-less cost item，hourly `quantity_unit` 可从实际 `price_per_hour/prospective_price_per_hour/prospective_hourly_price` 字段继承 hour 计费语境；缺省 `unit_price_unit` 可继承资源声明的 `price_unit/unit_price_unit`。资源没有 price-unit 字符串时仅继承 hourly basis，不生成虚构货币单位；
- 标准 unit price 缺省 `quantity_unit`/`unit_price_unit` 可分别继承唯一资源的 `billing_unit/quantity_unit/unit` 与 `price_unit/unit_price_unit`。通过后检查标 `unit_check=inherited`、`unit_inheritance.confirmation_required=true`，并生成人工确认项；不是静默默认；
- 显式单位从不被继承覆盖：hourly equipment 的数量单位必须为 hour/h/hr/hours，run/reagent/其他单位拒绝；已有 `price_unit` 必须与候选 `unit_price_unit` 完全一致（比较忽略大小写/空格）。标准 unit price 也不能混入 hourly 语境；
- 多个资源命中或标识歧义直接失败，未匹配项目只做内部算术且合同价格保持 unknown；这两种情况均不得继承。booking 是 prospective 确认信息，不是 lead time 或已预约证明。

## 3. response_metrics 扩展

不排序时最小结构：

```json
{"name":"yield","unit":"%","method":"待确认 SOP；没有测量",
 "acceptance":"threshold unknown","record":"run_log.yield","qc":"空白/基线 QC 待确认"}
```

排序时完整结构：

```json
{
  "metric_id":"yield",              // 可选；否则以 name 为 ID，二者解析后必须唯一
  "name":"yield",
  "unit":"%",
  "method":"实际来源支持的方法/测量定义，而非 result 数值来源",
  "acceptance":"target 80%，acceptable tolerance 1%",
  "record":"run_log.measurements.yield",
  "qc":"空白、基线与重复测量的判读规则",
  "direction":"maximize",          // maximize 或 minimize；必须显式，不推断
  "target":"80",                  // 有限 Decimal；必须显式，不推断
  "acceptable_tolerance":"1",      // >=0
  "dominance_tolerance":"0.5"      // >=0；原始响应单位
}
```

`target_acceptance` 的 machine report：maximize 当 `value >= target-acceptable_tolerance`，minimize 当 `value <= target+acceptable_tolerance` 为 within。direction/target/tolerance 缺失会阻断所请求的排序，而不是用领域常识补值。

## 4. candidate_responses 与 basis

结构是**两层 object**：候选 ID → metric ID → value object。每个 value object 五键必填：

```json
"candidate_responses": {
  "S-A": {
    "yield": {
      "value":"78", "unit":"%", "basis":"source_reported",
      "rationale":"报告中的历史值；不是 future response prediction",
      "basis_claim_ids":["C-RESPONSE-A"]
    }
  },
  "R-1": {
    "yield": {
      "value":null, "unit":"%", "basis":"unmeasured",
      "rationale":"修订后响应尚未测量",
      "basis_claim_ids":[]
    }
  }
}
```

候选 key 可为 resolved `candidate_id`，也可为无歧义的 `id/plan_id/version` alias；同一 resolved candidate 多个 entry、未知/歧义 key 均拒绝。响应 key 必须来自 response_metrics，且单位与该 metric 完全一致。缺失 metric 保持 null/unranked，绝不插补。

四种 basis：

| basis | value | 附加硬要求 | 排序解释 |
|---|---|---|---|
| `source_reported` | 有限 Decimal | `basis_claim_ids` 非空且全部指向 verified supported claims；unit 匹配 | 来源历史/报告值；合成 case 中仅 fixture，不是实测 |
| `prospective_assumption` | 有限 Decimal | 非空 `rationale` | agent 明示未来情景假设，不是 organizer 模型值被冒充实测 |
| `unmeasured` | 必须 `null` | unit 仍需匹配 | 不完整，不排名；不会生成 0/均值 |
| `synthetic_example` | 有限 Decimal | `case.synthetic=true` 且 `spec.synthetic=true` | overt synthetic scenario；真实案例拒绝 |

prospective 的 `basis_claim_ids` 可给支持假设边界的 claims，但不能把 prospective 未来值改写成测量。source-reported 强约束并不证明科学真实性，只证明数值解释所依定位通过。

## 5. response_ranking、Pareto 与效用

```json
"response_ranking": {
  "requested":true,
  "cost_dominance_tolerance":"0",
  "time_dominance_tolerance":"0",
  "weights": {
    "yield":"2", "impurity":"1", "cost_weight":"1", "time_weight":"1"
  }
}
```

weights 可整个省略；一旦提供，必须覆盖每个 metric ID 加 `cost_weight/time_weight`，所有值有限非负且总和 >0。cost/days dominance tolerance 默认显式输出 0，也可声明非负数。

排序总体仅为 `feasible AND response-complete` 的 input candidates + agent revision：

- maximize 目标内部取负，转成 minimization；cost/time 原生 minimize；
- A dominates B：对每个目标 `A_adjusted <= B_adjusted+tolerance`，且至少一个 `A_adjusted < B_adjusted-tolerance`；
- 第 1 层为当前集合没有 dominator 的元素，移除后迭代得到后续层；`response_tradeoff.json` 输出 objective order、所有 dominators/dominates/layers，以及不可行/不完整候选的排除原因。

可选效用是**eligible supplied 集合内**的 exact min–max normalization。对每项：

- maximize：`(value-min)/(max-min)`；
- minimize：`(max-value)/(max-min)`；
- span=0：明确 policy 为 component=1。

raw weights 除以权重总和得 normalized weights；utility 为 weighted components 之和；regret 为 `max_supplied_utility-utility`。除法由 Decimal 转 `Fraction` 精确执行，以 `2/5` 这种字符串保存，避免非有限小数静默舍入。`best_supplied_evaluation` 选最大 utility，再按 candidate ID canonical tie-break；无 weights 只能首 Pareto 层 canonical tie-break，不构造效用。

该结果只说明 supplied evidence/scenario + cost/time 的算术，不是未来响应推断、统计置信、科学或全局最优。

## 6. claim 与精确定位

```json
{
  "id":"C-METHOD-1", "claim":"原文实际支持的命题", "status":"supported",
  "evidence":[{
    "source_path":"relative/source.pdf", "page":2,
    "section":"Methods / Sample preparation", "line":14,
    "quote":"pdftotext -layout 提取文本的连续逐字片段"
  }]
}
```

- supported 必须有 evidence 且全部定位通过；hypothesis/unknown 不能代替 verified support。
- `source_path` 必须来自 bootstrap inventory；SHA256 为来源完整性信息。
- page 从 1 开始，PDF 按换页符分页；line 为相应 scoped text 行号。quote 不支持跨空格归一化，必须逐字子串，可选短而明确的连续片段。
- 多证据任一失败，该 claim 不得支持修订或 source-reported response。

## 7. cross_constraints：无 eval JSON 语法

读取 case 根、resource_contract、constraints.cross_constraints 和 evidence_spec，完全相同规则去重。操作符 `== != < <= > >=`；右侧可为 `{"parameter":"other"}`。

```json
{"id":"exclusive-1","type":"forbid",
 "when":{"all":[{"parameter":"mode","op":"==","value":"fast"},
                  {"parameter":"temperature","op":">","value":"30"}]},
 "message":"fast 与高温冲突"}
```

支持 `all/any/not`。蕴含：

```json
{"id":"hot-mode","type":"implication",
 "if":{"parameter":"temperature","op":">=","value":"35"},
 "then":{"parameter":"mode","op":"==","value":"standard"}}
```

`require` 使用 `when/condition/if`，不支持 `in`。线性：

```json
{"id":"linear-load","type":"linear",
 "terms":{"flow_a":"1","flow_b":"1"},"op":"<=","value":"10"}
```

terms 也可为 `{parameter,coefficient}` 数组。缺参数、非法类型或未知操作是检查失败，不把 unknown 当满足。next 搜索同样逐点执行这些规则。

## 8. search_strategy 与 exact next 成本

```json
"search_strategy": {
  "method":"fixed_candidate_response_pareto_plus_bounded_maximin",
  "response_prediction":"not_performed",
  "max_enumeration":128,
  "proposal_count":1,
  "observations":[],
  "per_point_cost_model":{
    "model_id":"exact-static-per-point-v1",
    "cost_items":[ /* 与 revised_plan.cost_items 同 schema、含兼容单位 */ ],
    "total_cost":"123.60",
    "est_days":"1",
    "time_breakdown":[{"activity":"one proposed point","days":"1"}]
  }
}
```

- `max_enumeration` 1..512，默认 512；`proposal_count` 1..16，默认 1。anchor 为所有 supplied candidates、revision 和合法 observations。
- 参数名排序决定 Cartesian 外层/内层顺序，enum 保持声明顺序；range 不提前物化，防止 cap 小却创建巨大 product pool。
- numeric normalized coordinate=`(value-min)/(max-min)`（span=0 为 0）；enum=`position/max(1,N-1)`。点的 anchor distance 为 normalized L1 均值，score 为所有 anchors 的最小值。选 score 最大，canonical JSON 决胜；输出 exact rational distance。
- capped 时 `complete_enumeration=false`，并保存 `examined/total_domain_points/canonical_subset_sha256/subset_scope`。只可说在该 bounded subset 搜索，不可全局最优。
- next points 只给参数、distance 和已验证 cost/time，没有响应值/预测字段。缺模型时 `stop.code=missing_per_point_cost_model` 且不发布 batch。
- 模型逐项成本用 Decimal 审核，且 `revised_plan + valid observations + selected batch` 成本/天数均不超过合同上限。alternatives 不计 spent；`spent_cost=null` 因为本流程没有真实执行账。
- 提供模型但没有满足累计约束的完整 batch，stop=`infeasible_next_point_budget` 并 partial；模型 schema 无效为 `invalid_per_point_cost_model`。

可选 observation：

```json
{
  "observation_id":"round-agent-1",
  "round_type":"planned_round_observation",
  "record_status":"agent_supplied",
  "parameters":{"temperature":"20.0"},
  "cost_items":[...],"total_cost":"123.60","est_days":"1"
}
```

字段缺失、round_type/record_status 不符或 audit 失败的 observation 不加入 anchor/path。合法 observation 是 agent supplied planned round，不证明 Skill 物理执行或调用服务硬件。response observations 不走隐式模型，如需纳入候选取舍必须显式写 candidate response 及 basis。

## 9. 动态字段与科学未知

`output_contract.required_fields` 支持字符串、含 `name/field/key` 对象或 map；未识别字段必须在 `output_fields` 给同名显式值，否则保留 `{status:"partial",value:null,...}` 并 partial。

没有数据时不给代理预测、效应方向、置信区间或收敛结论。停止意味着固定审计和有界子集搜索结束。任何 prospective 成本、预约或 next point 都不是实际采购、设备确认、测量或科学验证。
