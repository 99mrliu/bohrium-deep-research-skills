---
name: constraint-ledger-plus
description: 面向受限实验参数优化的来源证据账本、固定候选精确可行性/成本审计、证据绑定响应 Pareto/效用取舍、可复现有限域 next-experiment 提议，以及可执行实验方案七类质量门槛和审计后唯一主推荐。适用于已有 PDF/文本、parameter_domains、resource_contract、candidate_plans，需要交付含实际操作、对照、QC、异常和确认项的优化实验方案时；只做机器可核规划，不用于真实序贯硬件执行或无数据响应预测。
---

# Constraint Ledger Plus：证据、响应取舍与有界搜索审计

## 1. 目标与边界

将实际 `case.json`、`task.md`、原始 PDF/文本和组织方合同转化为**可复核的规划、算术审计与实验操作方案**。保留三项基本能力，并增加四项相互分离的分析与决策：

1. **来源可追溯**：claim 对应原始相对路径、SHA256、页/节/行和逐字引文；无支持者保持 `unknown`。
2. **候选包络可重算**：`Decimal` 检查 range/enum、逐项成本、总成本、时间、预算、期限与 cross constraint。
3. **候选身份稳定**：`candidate_id/id/plan_id/version/candidate-N` 统一解析；修订及响应 alias 不混淆，agent-authored `revised_plan` 不被搜索结果覆盖。
4. **证据绑定响应取舍（新增）**：只有 feasible 且 response-complete 的候选进入 Pareto/可选权重 min–max utility/regret；成本和时间共同作为 minimize 目标。
5. **可复现有限域下一步**：在真实 range/enum 域中做 capped maximin normalized-L1 搜索；不预测 next point 响应；只有 exact per-point 成本模型及累计预算/期限通过才发布 batch。
6. **实验方案七类质量门槛（新增）**：假设/变量、对照、实际操作、响应/QC、资源/时间、风险/异常、四类确认逐项审查；`steps` 不得用审计或搜索叙述代替实验操作。
7. **审计后最终决策（新增）**：首次 verify 只形成 `candidate_audit`；agent 阅读 validation/response/search 后填写 `final_decision`、重写唯一主推荐，再以 `verify --final` 发布 `primary_experimental_plan`。

`status="complete"` **仅表示机器可核规划/审计产物完整**，不表示科学验证、科学/全局最优、湿实验安全/伦理批准、真实报价、设备预约、服务硬件执行或未来实测响应。`source_reported` 历史/来源值与 `prospective_assumption` 必须分写；合成来源值不是物理实测。

### 触发

- 比较有界候选，需要逐条定位来源、拒绝越界/错账/超预算/约束冲突。
- 有部分或完整 supplied response 值，需要区分证据依据并审计 response–cost–time trade-off。
- 需要一个**离线、有限、透明**的下一批参数提议及明确 stop code。
- 需要把最优/修订参数落成含假设、对照、逐步操作、响应测量、QC、异常和确认项的实际实验方案。

### 非触发与停止边界

- 纯图像复现、通用写作、状态图、故障注入。
- 缺少 response 时不得推断方向/target、构造 surrogate 或声称响应胜负。
- 要求真实贝叶斯优化、湿实验、服务硬件执行、绕过审批或把 prospective price 说成实际报价时停止；仅保留规划和确认项。

## 2. 依赖、路径与可移植性

- Python **3.9+**，仅标准库；无网络、第三方 Python 包或 `eval`。
- PDF 仅调用系统 `pdftotext -layout`。无 PDF 不需要该程序；缺工具是 `source_inability`，PDF 命令失败/超时是 `source_extraction_failure`。
- 设 `SKILL_DIR` 为安装根目录（平台通常 `/skills/weekly-skill`）。脚本只以 `__file__`/显式 CLI 路径定位资源，正式案例不得读取 `examples/`。
- 默认只读 `/input`，写 `/app/work`、`/app/output`；不得修改 `/input`。显式 CLI 可覆盖默认路径。
- 所有输出为确定性 UTF-8 JSON/Markdown/SVG；不需要 PNG。值跨进程一致；文件哈希只证明材料版本，不证明质量或语义为真。

## 3. 900 秒正式工作流

### 0–120 s：立即 bootstrap 并保存 honest partial

```sh
python3 "$SKILL_DIR/scripts/ledger.py" bootstrap \
  --input /input --work /app/work --output /app/output
```

即使之后缺 spec，也已有 `result.json`、`sources.json`、`response_tradeoff.json`、`search_trace.json` 和模板。递归盘点 UTF-8 文本/PDF，记录 SHA256、字节数、提取路径、截断阈值及错误；单 PDF 默认 45 s、每来源默认保留前 2,000,000 字节。`--max-chars`、`--pdf-timeout` 可明确调整，不得隐藏截断。

agent 随后实际阅读 case、task、sources 和 `/app/work/materials/` 提取文本。不可凭文件名补造论文结论；图片没有可定位文本时保留 inability/unknown，不编 OCR。

### 120–420 s：精读与 claim-level ledger

```sh
cp /app/work/evidence_spec.template.json /app/work/evidence_spec.json
# agent 按真实材料编辑此 JSON；不可把示例当正式答案。
```

supported claim 例：

```json
{"id":"C-01","claim":"只写材料支持的命题","status":"supported",
 "evidence":[{"source_path":"paper/main.pdf","page":3,"section":"Methods","line":12,
              "quote":"提取文本中的连续逐字片段"}]}
```

页从 1 开始；PDF line 为页内行，无 page 则为全文行。机器只验证 quote 存在及定位，不证明论文命题为真。至少一个 supported claim 通过才可 complete；`revised_plan` 与 source-reported response 只能引用 verified claim。假设为 `hypothesis`，缺证据为 `unknown`。

### 420–600 s：编写完整 spec、实验方案、响应合同和搜索策略

原有必填章节保持不变：`hypotheses`、`variables`、`controls`、`parameter_choices`、`response_metrics`、`steps`、`resources`、`time_breakdown`、`risks`、`exceptions`、`expert_confirmations`、`candidate_revisions`、`revised_plan`、`search_strategy`、`stop_criteria`、`uncertainties`。每条 metric 始终保留 `name/unit/method/acceptance/record/qc`。

**实验方案质量门槛（核心，不是可选装饰）**：

| 类别 | 每条必须具备的字段 | 内容要求 |
|---|---|---|
| 假设/变量 | hypotheses: `statement/falsification`；variables: `role/names` | 假设可证伪；因变量连接到 response 记录 |
| 对照 | `control_type/purpose/procedure/readout` | 写具体空白、基线、阴性/阳性或适用性理由；不接受只写“待登记” |
| 实际操作 | `step_kind=experimental_operation/order/action/purpose/resources/duration/record` | 写试剂准备、对照、处理、测量等真实步骤；审计/Pareto/搜索移到 planning |
| 响应/QC | `name/unit/method/acceptance/record/qc` | method 是实际测量方案；记录观测量、QC 与判读位置；无来源阈值标待确认 |
| 资源/时间 | resources: `name/specification/availability_status`；time: `activity/days` | 规格或 unknown 显式化；价格/booking 不得写成已确认 |
| 风险/异常 | risks: `risk/trigger/mitigation/residual_uncertainty`；exceptions: `trigger/action` | 至少覆盖关键实验异常的可观测触发、有限处置和停止/转人工，不只写算术错误 |
| 确认 | `category/item/owner/status` | category 覆盖 `safety/ethics/equipment_availability/expert`；未明示确认一律 required/pending |

空字段、`steps` 缺实际操作类型、缺四类确认均会阻断 complete。字段中允许显式 `unknown/待确认`，但这只说明结构完整，不表示科学有效或可开工。模板中的 `protocol_quality_requirements` 重复列出这些字段，正式编写时优先保证实验本体，不再扩展搜索算法。

**没有响应数据时**：省略 `candidate_responses`，`response_ranking.requested=false` 或整个省略，并把未知写入 `uncertainties`。这样可完成规划，response trade-off 为 `not_requested/unranked`。也可显式给每项 `basis="unmeasured", value=null`，此值不进入排序。

**请求排序时**：提供 `candidate_responses`，每个 metric 显式 `direction`、`target`、`acceptable_tolerance`、`dominance_tolerance`。缺 direction/target 不会推断。response 值、unit、basis、rationale及 claim IDs 均逐项审计；不完整响应会 unranked 并使结果 partial。详见 `references/evidence-spec.md`。

`search_strategy.max_enumeration` 为 1..512（默认 512），`proposal_count` 为 1..16（默认 1）。只有希望发布可核算 batch 时填 `per_point_cost_model`；缺模型不是伪造 costs 的理由，输出 `stop.code=missing_per_point_cost_model`。

### 600–700 s：首次 verify，形成候选审计而非最终推荐

```sh
python3 "$SKILL_DIR/scripts/ledger.py" verify \
  --input /input --work /app/work --output /app/output \
  --spec /app/work/evidence_spec.json
```

输出：

- `result.json`：动态 `required_fields` 完整保留，增加 `response_tradeoff`、`search_trace`、`best_supplied_evaluation`。其 `revised_plan` 是**自包含可执行 composite**：顶层保留 agent 的参数、版本、逐项成本/总成本和时间，并嵌入 `agent_authored_revision`、`scientific_protocol`（hypotheses、variables、controls、含 method/unit/acceptance/record/qc 的 response_metrics、ordered experimental steps、resources、time_breakdown、risks、exceptions、expert_confirmations、uncertainties、quality）、`planning`、有作用域的 `best_supplied_evaluation`、`response_tradeoff_summary`、`next_experiments`、`search_stop` 与 `comparison_accounting`；next point 不含响应值/预测，成本若发布则为 exact Decimal；
- `revised_plan.json`：**仅含 agent-authored 原始修订文档**（仅合成示例可附 synthetic 标记），与主结果 `revised_plan.agent_authored_revision` 相同。主结果其余 computed/summary 字段不属于这个 raw 文件；computed best/next search 绝不回写或替代 candidate identity、version、parameters、cost 或 rationale；
- `candidate_assessment`/`validation.json`：全部候选、修订及 blocker；
- `evidence_ledger.json`/`sources.json`：claim 定位与哈希；
- `response_tradeoff.json`：所有 response evaluation、拒绝理由、显式 tolerances、dominators、Pareto layers、raw/normalized weights、ranges、utility/regret 与 best supplied；
- `search_trace.json`：生产过程、同一 response/Pareto/utility 摘要、全部已检查 next 几何点、成本/累计拒绝理由、anchor、枚举子集哈希与 stop；
- `plan.md`/`feasibility.svg`：人读 response/Pareto/next/stop 摘要；不是科学效果图。

首次输出 `decision_stage=candidate_audit`，即使其他检查通过，也不把它当最终方案交付。逐项修复质量与算术 blocker 后进入最终决策。

### 700–830 s：agent 复核审计并发布唯一主推荐

实际阅读首次生成的 `/app/work/validation.json`、`response_tradeoff.json`、`search_trace.json`，比较全部原候选和修订候选。然后同时更新：

1. `revised_plan`：使其成为唯一主推荐，参数、版本、成本和 rationale 与最终选择一致；不得让原始修订、computed best 和 next point 分别充当主结论。
2. `final_decision`：写入以下对象。若主推荐不同于 best supplied，另填 `best_supplied_deviation_rationale`，说明科学或执行理由。

```json
{"decision_status":"final_after_first_audit",
 "selected_candidate_id":"与 revised_plan.candidate_id 完全一致",
 "compared_candidate_ids":["无遗漏、无重复地列出全部原候选与修订候选"],
 "evidence_reviewed":["validation.json","response_tradeoff.json","search_trace.json"],
 "rationale":"首次审计后的响应/成本/时间/科学/执行取舍；注明 supplied-only 与未测限制"}
```

运行第二次验证：

```sh
python3 "$SKILL_DIR/scripts/ledger.py" verify \
  --input /input --work /app/work --output /app/output \
  --spec /app/work/evidence_spec.json --final
```

`--final` 强制核对最终对象、主推荐身份、全部比较对象和三份审计阅读记录。通过后才写 `decision_stage=final_protocol`、`revised_plan.recommendation_status=primary_experimental_plan`，并把 `final_decision` 嵌入主计划；raw `revised_plan.json` 仍保留原始作者文档。缺最终对象或选择不一致会 partial/exit 4，不得用手写文本掩盖。

### 830–900 s：最终自查

只修订具体失败检查，保留原输入候选与变更记录。检查动态字段、response basis、累计路径、stop code 和科学限制。脚本运行不占模型请求。建议 64 次模型请求预算分配为 4/20/16/12/6，共 58，预留 6。

## 4. 精确审计口径

### 参数、成本与身份

- `range` 要求有限 `min<=max`、`step>0` 且 `(max-min)%step==0`；候选必须精确落网格。`enum` 按 JSON 类型/值比较，`true` 不等于 `1`。
- 逐项要求 `subtotal=unit_price*quantity`，总额等于 subtotal 精确之和，再检查 budget/deadline；time breakdown 若有必须精确求和。任一 domain/cost/budget/deadline/cross 失败即拒绝该候选，但继续其他候选。
- 数字最多 512 位有效数字、指数绝对值最多 512；超限拒绝。成本等用扩展精度 `Decimal`，归一化距离、权重和效用使用由 Decimal 构造的精确有理数，输出整数或 `numerator/denominator`，不做 float 近似或静默四舍五入。
- 候选身份顺序为 `candidate_id/id/plan_id/version/candidate-N`，重复 resolved ID 为 blocker。base 必须唯一匹配。响应可用 resolved candidate_id 或唯一 version alias；修订有 `candidate_id` 时同时接受此 ID。

### Response、Pareto 与 regret utility

- 只处理 **feasible + response-complete**。infeasible 即使响应数值漂亮也 `excluded_infeasible`，缺响应候选不插补。
- maximize 在比较时转为方向调整最小化。A dominating B 要求所有 response/cost/time 在各自 tolerance 内不劣，且至少一个目标超出 tolerance 严格更好。输出全部 dominators、dominates 与迭代非支配层。
- 可选权重必须含每个 metric 及 `cost_weight/time_weight`，均非负且总和 >0。在 eligible supplied 集合内做 min–max normalization；全等范围 utility 明确为 1。效用是 normalized weights 与 component 的加权和；regret 为 `max_supplied_utility - candidate_utility`。raw weights、normalized weights、raw min/max/span 与 exact utility/regret 全保留。
- `best_supplied_evaluation` 只指 supplied eligible 集合在所给权重下的最佳值，按 candidate_id canonical 决胜；不是科学或全局最优。未给权重时只能做首 Pareto 层 canonical tie-break，不虚构 utility。
- source-reported 数值必须 unit 完全匹配且 claim IDs 全部 verified；prospective 必须 rationale；unmeasured/null 不排名；`synthetic_example` 仅 case/spec 均 overtly synthetic 时允许。

### 有界 next、累计成本与 observations

- 搜索按排序后的参数名做 canonical Cartesian 顺序，range 用 Decimal 网格，enum 保持声明顺序。`max_enumeration<=512`；不会为大 range 生成完整 product pool。记录 `total_domain_points/examined/complete_enumeration/canonical_subset_sha256`，capped 时明确只是首段子集。
- anchor 来自 supplied candidates、agent revision 和合格的 `search_strategy.observations`。点间距离为所有参数的 normalized L1 均值：numeric 用 `(value-min)/(max-min)`，enum 用声明位置/(N-1)；最大化到所有 anchors 的最小距离，canonical 参数 JSON 决胜。subject to domain+cross，且不做响应预测。
- `per_point_cost_model` 必须含逐项 `cost_items/unit_price/quantity/subtotal/total_cost/est_days`。除单点审计外，必须满足 `revised_plan + observations + selected batch <= budget_cap/deadline_days`。未通过则 `next_points=[]` 和明确 stop；提供模型却无可行 batch 时结果 partial。
- alternatives 只是 comparison arithmetic，绝不计入 `spent_cost`。规划没有真实执行账本，故 `spent_cost=null`；只有 selected path 才给 `*_if_authorized`/cumulative planned path。
- 可选 observation 必须显式 `round_type="planned_round_observation"`、`record_status="agent_supplied"`、参数、完整 cost/time；合格才加入 anchors 和 planned path。本 Skill 仍未执行硬件。
- 缺模型可不发布 next 并保持其他规划 complete；模型无效、观测无效或明确成本路径不可行则 blocking。

### 资源单价与 booking

资源匹配扩展至 `equipment_id/resource_id/item/name/id/reagent/resource/equipment`。支持 `prospective_unit_price/unit_price/prospective_price/price` 与 `price_per_hour/prospective_price_per_hour/prospective_hourly_price`。

资源必须**唯一直接匹配**才允许 legacy unit inheritance。旧 organizer cost item 只有 `item/unit_price/quantity/subtotal` 时：hourly 资源缺省的候选 `quantity_unit` 从实际选中的 `price_per_hour/prospective_price_per_hour/prospective_hourly_price` 字段继承 hour 计费语境；缺省 `unit_price_unit` 从资源已声明的 `price_unit/unit_price_unit` 继承。资源未声明 price-unit 字符串时，只继承 hourly basis，不编货币/单位字符串。标准 `prospective_unit_price/unit_price/prospective_price/price` 同理，可分别从唯一资源的 `billing_unit/quantity_unit/unit` 与 `price_unit/unit_price_unit` 继承缺省候选单位。

继承不是静默假定：通过检查的 `unit_check="inherited"`，`unit_inheritance` 记录来源和 `confirmation_required=true`，并在 `confirmation_items` 及主计划 `scientific_protocol.expert_confirmations` 生成 `status=required`、`confirmed_by_this_skill=false` 的确认项。候选一旦显式提供单位就必须兼容：hourly 的 run/reagent/非 hour 数量单位、标准 unit price 的 hourly 语境、双方 price unit 不一致均拒绝，继承不得覆盖显式冲突。多个资源/歧义标识仍直接失败，未匹配项合同单价仍为 unknown；这些情况都不继承。`validation.resource_contract_audit` 与 `confirmation_items` 还显式保留设备 booking 信息，不把它变成已预约。

## 5. 失败语义

| 情况 | 退出码 | 结果 |
|---|---:|---|
| 规划/审计完整（可以无响应排序、无成本 next） | 0 | `complete`；首次为 `candidate_audit`，第二次 `--final` 才是 `final_protocol`，仍非科学验证 |
| 缺 case/task/evidence_spec | 2 | 早期 `partial`，`missing_material` |
| JSON 畸形、顶级类型错、缺 inventory | 3 | `partial/blocked`，`malformed_input/execution_failure` |
| 修订不可行、实验质量字段/四类确认缺失、最终决策缺失或不一致、证据/response/动态字段/明确 next 成本路径失败 | 4 | `partial`，逐项 blockers |
| PDF 工具缺失 | 4 | `partial`，`source_inability` |
| PDF 命令失败/超时或文本不可读 | 4 | `partial`，`source_extraction_failure` |
| 示例断言失败/中断 | 1 / 70 | 执行失败，不改写 complete |

输入原候选失败不必阻断合法 agent 修订的 complete；修订失败、source-reported response 无 verified 支持或指定 response 不完整会阻断。

## 6. SYNTHETIC 示例与聚焦负测

在 Skill 根目录：

```sh
sh examples/invoke.sh
# 等价：python3 scripts/run_example.py
```

runner 真实执行 bootstrap/verify 并断言：七类实验质量门通过、四步实际操作及 QC/记录完整；完整 Pareto front `[S-A,S-R]`、exact utilities `3/5` 与 `4/5`、best S-R 不覆盖修订；首次无 final_decision 只到 candidate_audit，缺最终对象或 selected ID 与 revised plan 不一致均失败，`--final` 才发布 primary plan；主结果 revised plan 的全部 protocol/planning、next、stop、accounting 和 supplied-best 章节完整，且嵌入 raw revision 与独立 `revised_plan.json` 完全一致；12/30 capped subset/hash、next exact 170、累计 340/2 days；无响应变体 complete 但 unranked/unknown 且 `missing_per_point_cost_model`；version-only candidate 和修订 version response alias；重复 ID；旧 total=171 与 quote 失败；response unit/basis claim 失败；不完整 response unranked；next 770 与 revised 170 累计 940>900；缺省时 hourly/standard 单位均从唯一资源继承并产生确认项，而显式 hourly `run` 单位仍拒绝；早期 partial 动态字段；隔离 rerun 九类 verify artifacts 逐字节一致。

实际输出在 `examples/output/`、`no-response/`、`negative/`、`early-partial/`，`run_report.json` 记录真实退出码。全部材料、响应值、资源和输出为 **SYNTHETIC**，不是科学数据或正式案例答案。

## 7. 完成前自查

- [ ] case_id、原始动态字段及 `_ledger` 完整；unknown 未改写为事实。
- [ ] 七类 protocol quality 全通过；steps 全为实际操作，对照/QC/记录/异常触发/四类确认无空字段。
- [ ] 已先运行首次 verify 并实际复核三份审计产物；最终 `--final` 的 selected candidate、revised plan 和 compared candidates 一致，主推荐唯一。
- [ ] 所有候选/修订有 domain/subtotal/total/budget/deadline/cross 检查，资源单位和 booking 未混淆；任何单位继承都有唯一匹配来源、inherited context 与待确认项，显式冲突仍拒绝。
- [ ] 主 `result.json.revised_plan` 的 protocol/planning、supplied-only 取舍、无响应 next、search stop 与 comparison accounting 完整；独立 `revised_plan.json` 及嵌入 `agent_authored_revision` 保持原始身份和参数。
- [ ] source-reported response 单位匹配且引用 verified claims；prospective 有 rationale；unmeasured 为 null； synthetic 只存在合成 fixture。
- [ ] 缺响应不插补；feasible+complete 才进 Pareto；dominators/layers/tolerances、raw/normalized weights、ranges、utility/regret 可重算。
- [ ] best 仅称 supplied，不称科学/全局最优；agent revised candidate 未被自动替代。
- [ ] next enumeration cap/hash/全部 evaluations/rejections 与 stop code/reason/basis 已落盘；next points 无响应预测。
- [ ] exact per-point cost、time 及 revised+observations+batch 累计预算/期限通过才发布；alternatives 未计 spent。
- [ ] plan/SVG 含 response/Pareto/next/stop；所有计划章节和专家确认保留。
- [ ] `scientific_validation=not_performed`，无 blocker 才 complete；Skill 不宣称实际实验或服务执行。
- [ ] 正式运行不读取 examples；包无外部依赖、符号链接、二进制或个人绝对路径。
