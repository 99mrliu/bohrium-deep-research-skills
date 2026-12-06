# 输入规范与证据填写手册

本文件定义 `case.json` 和 `/app/work/search_spec.json` 的可执行子集。未知 case 字段可原样携带；决策只使用下述明确字段，不猜测其他别名。字符串 decimal 是推荐写法，可避免 JSON 二进制浮点噪声。

## 1. case.json

| 字段 | 必需 | 规则 |
|---|---|---|
| `case_id` | 是 | 非空字符串，与 spec 相同，进入所有产物 |
| `research_goal` | 是 | 非空字符串；不会从标签自动补科学关系 |
| `resource_contract.currency` | 是 | 候选和 per-point model 必须同币种 |
| `budget_cap` | 是 | 有限 Decimal >=0，累计路径不能超过 |
| `deadline_days` | 是 | 有限 Decimal >=0 |
| `resource_contract.equipment/reagents/resources` | 依案例 | Agent 读实际内容；代码不凭名字自动推断安全阈值或预约状态 |
| `parameter_domains` | 是 | 数组，或 `{name: domainObject}` 映射；名称唯一 |
| `candidate_plans` | 是 | 恰好 3 个；按 `plan_id,candidate_id,id,version` 顺序解析唯一 ID，并保留 version |
| `output_contract.required_fields` | 是 | 字符串/对象数组或对象 map；`case_id` 即使漏列也会补上 |

### 1.1 参数域

range：

```json
{"name":"temperature_c","unit":"degree_C","min":"20.0","max":"80.0","step":"5.0"}
```

只能取 `20+5k <= 80`。若 `max=78`，枚举到 75，不把 78 自动吸附进网格。代码严格使用 floor；输出 `max_is_on_grid=false`，候选若在 78 会 off-grid 报错而非就近修改。

enum：

```json
{"name":"substrate","values":["A","B"]}
```

标量 enum 按 canonical JSON 排序以取得确定性；不是科学排序。range 候选参数输出统一规范化 decimal 字符串，enum 保持 JSON scalar。

### 1.2 三候选与成本

```json
{
  "plan_id":"P1",
  "version":"v1",
  "parameters":{"temperature_c":"30.0","substrate":"A"},
  "cost_items":[
    {"item":"reagent portion","unit":"portion","unit_price":"12.50","quantity":"2","subtotal":"25.00","source_refs":[]}
  ],
  "total_cost":"25.00",
  "est_days":"1"
}
```

候选 ID 固定按 `plan_id → candidate_id → id → version` 取第一个非 null 值，统一转为非空字符串；解析后的 ID 不得重复。仅有 `version` 时它同时成为 `plan_id` 和保留的 `version`；其他 ID 缺独立 `version` 时以该 ID 作为明确的 identity version。`candidate_responses` 必须使用解析后的 ID，而不是其他别名。

要求 `unit_price>=0`、`quantity>=0`、`subtotal>=0`、`unit_price*quantity==subtotal`、`sum(subtotals)==total_cost`、`est_days>=0`。这是 organizer 前瞻性资源的算术校验，不是 vendor quote、真实支出或 booking。

候选在 domain 外或 off-grid：非法输入，退出 2。候选在 domain 内但违反 spec 硬约束：合法案例中不可执行方案，记录 `hard_constraint_violations` 并排除 ranking；它不导致脚本假装方案变得可行。

### 1.3 动态输出

例如：

```json
{"output_contract":{"required_fields":["case_id","revised_plan","candidate_assessment","validation","status","uncertainty","sources","change_log","confirmation_items"]}}
```

也接受 `[{"name":"case_id"},{"field":"status"},{"key":"new_field"}]`，以及以字段名为键的 map（例如 `{"case_id":{},"new_field":{}}`）。对象数组别名按 `name → field → key` 解析；规范化后的重复字段仍拒绝。bootstrap early partial 与 run 共用这一规范化。

九个常见字段有专门 handler。新增字段也出现在 `result.json`，但其值为显式 partial marker，且 `validation.dynamic_contract_fields.<field>="unhandled_partial"`，总体 status 强制 partial。这是对接口未知语义的诚实降级，不是自动完成该字段。

## 2. search_spec.json 顶层

```text
schema_version = budgeted-search-spec/1.0
case_id
hypotheses / assumptions
variables / controls / response_metrics
objectives / scalarization / hard_constraints
candidate_responses / observations
search / stop_criteria / experimental_steps
risks / expert_confirmations / source_locators
```

### 2.1 来源和 claim 对位

bootstrap 默认递归发现 `/input`（包括直接位于该目录的 PDF/UTF-8 附件），按 resolved identity 去重 case/task，跳过 `work/`、`output/`、`outputs/`；显式 `--materials` 可覆盖发现根。`source_manifest.json` 为每个实际文件分配 `S001`、`S002` 等，公开 `path` 是 basename 或材料根相对路径；规范给出的显式便携 `path` 优先。运行时绝对路径仅用于哈希复核，不进入交付物。`source_locators` 使用相同 ID：

```json
{
  "source_id":"S003",
  "path":"/input/materials/manual.pdf",
  "sha256":"<bootstrap manifest 中的实际哈希>",
  "locator":"p.4, Table 2, Maximum setpoint row；source_text 第 3 个换页段",
  "supports":"设备允许的 temperature_c 上限是 75 degree_C",
  "quote":"<与主张对应的短原文>"
}
```

规则：

- 论文方法的温度不能直接替代 organizer 的设备额定上限；历史响应不能直接当成本案例未来响应。
- `variables`、`response_metrics`、`hard_constraints` 的 `source_refs` 引用清单中已有 ID。`measured` 强制至少一个 ref，其他前瞻性规划可空，但应把 organizer case/task 作为来源。
- 一个来源支持多项时逐项写 locator/supports；不要只给整篇论文标题。对已 bootstrap 的文件来源，若填写 `sha256` 必须与 manifest 完全一致，运行还会用实际文件重算哈希。
- PDF 无文本/OCR 未解决时，不可根据文件标签填数。哈希证明身份，不证明 claim 为真。

### 2.2 响应指标、目标与容差

```json
{
  "metric_id":"yield",
  "name":"isolated yield",
  "unit":"%",
  "direction":"maximize",
  "target":"85",
  "acceptable_tolerance":"2",
  "dominance_tolerance":"0.1",
  "measurement_method":"经确认的分离、称量和计算方法；写清 sample basis",
  "acceptance_rule":"预先声明 replicate、QC、无效/重测规则和报告的不确定度",
  "source_refs":["S003"]
}
```

`target` 与 `acceptable_tolerance` 用于目标停止：

- maximize：`value >= target - acceptable_tolerance`；
- minimize：`value <= target + acceptable_tolerance`。

`dominance_tolerance` 用于两个已给观测的 Pareto 比较，差值不大于它时按该目标无区别。二者语义不同，不能混写。`measurement_method` 不能写“模型预测”；若输出 acceptance 要专家确认，写入确认项。

### 2.3 权重

```json
objectives = [
  {"metric_id":"yield","weight":"0.55"},
  {"metric_id":"impurity","weight":"0.25"}
]
scalarization = {
  "cost_weight":"0.12",
  "time_weight":"0.08",
  "cost_tolerance":"0",
  "time_tolerance":"0"
}
```

每个 response metric 必须在 objectives 出现一次；response 权重必须 >0，成本/时间权重 >=0，总和 >0。程序记录 raw weights 并归一化到和为 1，不声称权重具有领域公认性。权重偏好、成本和响应的可接受牺牲应在规范/确认项中说明。

### 2.4 观测与 basis

候选基准：

```json
candidate_responses = {
  "P1": {
    "yield": {
      "value":"72.5",
      "basis":"measured",
      "source_refs":["S004"],
      "rationale":"历史记录 Table 3；不是本 run 新测量"
    }
  }
}
```

如果无实测值，整个候选可给：

```json
{"P1":{"yield":{"value":null,"basis":"unmeasured","source_refs":[]}}}
```

缺省 metric 也由程序补成 unmeasured。`measured` 缺 ref 或 value、`unmeasured` 却给 value 都会报错。

任意网格点和更多轮：

```json
{
  "observation_id":"hist-r2-p07",
  "round":2,
  "parameters":{"temperature_c":"40.0","substrate":"B"},
  "responses":{
    "yield":{"value":"78.0","basis":"measured","source_refs":["S004"],"rationale":"历史按轮整理"},
    "impurity":{"value":null,"basis":"unmeasured","source_refs":[]}
  }
}
```

该点缺一个响应时，若通过硬约束与资源 admission，成本仍进入累计，但不进入完整响应 Pareto/utility，留在 `unranked_missing_responses`；若未 admitted，则只保留自身成本和 would-be 算术，不消耗预算。

`prospective_assumption` 允许数值做“如果值为 X 则怎么权衡”的情景算术，必须 rationale，不能被停止规则当作 measured target/stability 证据，整体 partial。`synthetic_example` 还额外要求命令行 `--synthetic` 和 rationale，示例输出整体 partial。

任意网格点没有 plan_id 时使用：

```json
search.per_point_cost_model = {
  "currency":"CNY",
  "cost_items":[...],
  "total_cost":"60",
  "est_days":"1"
}
```

同一个模型用于新点和无候选 cost 的历史点。若不同历史点成本不同，应为其建立对应候选成本或在输入预处理中明确拆成版本；本轻量实现不暗藏价格函数。

### 2.5 搜索与停止

```json
search = {
  "max_enumerated_points":512,
  "batch_size":1,
  "max_rounds":3,
  "next_point_rule":"maximin",
  "replicate_policy":"...",
  "randomization_blocking":"...",
  "measurement_blinding":"...",
  "per_point_cost_model":{...}
}
stop_criteria = {
  "stable_rounds":2,
  "min_utility_gain":"0.01"
}
```

- cap 是整数 `[8,100000]`，默认可显式写 512；至少大于三个 seed，代码检查构造条件。推荐正式案例 512 或更小，避免 900 秒内做不必要的巨大 Pareto/距离扫描。
- batch 是 `[1,32]` 整数；max rounds >=1；stable rounds 是 `[0,20]` 整数，0 表示禁用稳定性停止。
- 代码仅支持 `maximin`，其他名字报错，不伪装实现 Bayesian optimization。
- 每次新执行返回真实参数、响应/value/unit/basis=measured、source ref、成本/时长、偏差和 QC；未测就是 null，不能把上一轮填的 prospective value 复制回来。

### 2.6 可执行计划章节

`experimental_steps` 要按顺序写明准备、对照、具体参数映射、设备/试剂、测量和 QC，以及偏差处理；`variables` 和 `controls` 与步骤一致。`risks` 推荐 `{risk,trigger,action}`；设备报错、量程冲突、QC 不合格时 pause/quarantine/转专家，不能继续自动提高设定值。

`expert_confirmations` 至少覆盖适用的：安全/伦理、设备量程和拥有者、实际可用性/预约、资源价格与数量、领域 SOP、replicate 和响应 acceptance。`complete` 只描述数字与文档齐全，不撤销这些确认门。
