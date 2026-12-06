# evidence_spec.json 编写规范

本文件是 agent 根据**当前真实输入**撰写的证据与修订规格，不是论文内容替代品。推荐字符串保存十进制数值，避免 JSON 二进制浮点显示差异；解析器也安全地接受普通 JSON 数值。

## 顶级结构

| 字段 | 类型/必填要点 |
|---|---|
| `case_id` | 必须与输入完全相同 |
| `planning_only` | 应为 `true` |
| `scientific_claims` | claim 数组；见下节 |
| `hypotheses` | 假设及可证伪内容；无数据支撑的关系标 unknown |
| `variables` | 独立、依赖、干扰变量及单位/角色 |
| `controls` | 空白、阴性/阳性或历史对照；材料未给细节时说待确认 |
| `parameter_choices` | 每个建议参数的 value、unit、允许域、step/allowed_values、理由 |
| `response_metrics` | 每项必须有 name、unit、method、acceptance；没有阈值时写 unknown，不编数字 |
| `steps` | 可执行或明确指出执行前缺什么的步骤，含顺序 |
| `resources` | 设备、试剂、用途、数量；prospective 价格与预约语义分开 |
| `time_breakdown` | `{activity,days}`；修订内也应附同一分解供机算 |
| `risks` / `exceptions` | 风险及触发—处置关系，包括不可行、冲突、缺证据和设备异常转人工 |
| `expert_confirmations` | 安全、伦理、设备、SOP、采购等确认项、owner、status |
| `uncertainties` | 缺失数据、解释限制、提取限制和科学不确定性 |
| `candidate_revisions` | 原 candidate_id/version、修订版本、逐项改变和原因 |
| `revised_plan` | 完整重算对象，见下节 |
| `search_strategy` | 固定候选筛选、有限修订方式、响应是否为 unknown；非序贯优化 |
| `stop_criteria` | 全部候选审计一次；硬错误或 unknown 阻断；何时停止而不强行选最优 |
| `output_fields` | 未知动态 required_fields 的同名键—显式值映射 |
| `cross_constraints` | 可选；把输入结构化约束原样保留或补充有依据的规则 |
| `change_log` | agent 的来源阅读、修订、验证与失败处理记录 |

## revised_plan

```json
{
  "candidate_id": "R-1",
  "base_candidate_id": "原候选 ID",
  "version": "r1",
  "parameters": {"参数名": "输入域中的精确值"},
  "cost_items": [
    {"item": "资源名", "unit_price": "1.20", "quantity": "3", "subtotal": "3.60"}
  ],
  "total_cost": "3.60",
  "est_days": "1.5",
  "time_breakdown": [{"activity": "准备", "days": "0.5"}, {"activity": "窗口", "days": "1.0"}],
  "rationale": "只陈述实际证据、可行性和成本取舍；无响应数据时不排序科学表现",
  "basis_claim_ids": ["已核验 supported claim 的 ID"]
}
```

`base_candidate_id` 必须唯一匹配输入候选按 `candidate_id`、`id`、`plan_id`、`version`、`candidate-N` 顺序解析的身份；重复身份会阻断授权。参数名必须恰好匹配 `parameter_domains`。费用资源名与 `resource_contract` 中 `item/name/id/reagent/resource/equipment` 之一相同才会自动核对 prospective 单价；未匹配费用只检查内部算术并标 unknown。

## claim 与定位

```json
{
  "id": "C-METHOD-1",
  "claim": "原文实际支持的、不过度外推的命题",
  "status": "supported",
  "evidence": [{
    "source_path": "相对 INPUT 的原始路径.pdf",
    "page": 2,
    "section": "Methods / Sample preparation",
    "line": 14,
    "quote": "pdftotext -layout 提取文本中连续、逐字的引文"
  }]
}
```

- `status` 只能是 `supported`、`hypothesis` 或 `unknown`。
- supported 必须有至少一条非空 evidence，且所有所列 evidence 均通过，才算 verified。
- `source_path` 必须来自 `source_inventory.json`；禁止借助绝对路径读取未盘点文件。
- `page` 为正整数；PDF 按换页符分页。`line` 可选，页内行号从 1 开始；无 page 则在全文中定位。
- 精确引文支持跨空格差异吗：**不支持**。必须逐字子串，不能损坏 PDF 的布局引文。可以选择短而明确的连续片段。
- `section` 作为人读定位保留；机器判断以 quote/page/line 为主。
- 一条 claim 有多条证据时，任一失败都会使该 claim 不能作为修订依据。
- 不支持或未读取的材料标 unknown。SHA256 只是完整性校验，不证明论文质量或命题真实。

## 跨参数约束：无 eval JSON 语法

读取顺序为 `case.json` 根、`resource_contract`、`constraints.cross_constraints` 和 evidence_spec；完全相同的规则去重。支持的比较符为 `== != < <= > >=`。右侧可以写成 `{"parameter":"另一个参数"}`。

### 原子、组合与禁止规则

```json
{"id":"exclusive-1", "type":"forbid",
 "when":{"all":[
   {"parameter":"mode","op":"==","value":"fast"},
   {"parameter":"temperature","op":">","value":"30"}
 ]},
 "message":"fast 与高温冲突"}
```

支持 `all`、`any`、`not`；缺参数、非法类型或未知操作均为检查失败，不把 unknown 当满足。

### 蕴含规则

```json
{"id":"hot-mode", "type":"implication",
 "if":{"parameter":"temperature","op":">=","value":"35"},
 "then":{"parameter":"mode","op":"==","value":"standard"},
 "message":"高温必须 standard"}
```

前提不成立时规则通过，不表示后件被科学验证。也可使用 `when/requires`。

### 必需与线性规则

```json
{"id":"range-guard", "type":"require",
 "condition":{"parameter":"mode","op":"==","value":"standard"}}
```

`require` 只接受上述原子/组合语法；不要使用 `in`，enum 成员资格由 domain 自己检查。

```json
{"id":"linear-load", "type":"linear",
 "terms":{"flow_a":"1", "flow_b":"1"},
 "op":"<=", "value":"10", "message":"总流量超限"}
```

`terms` 也可为 `[{"parameter":"flow_a","coefficient":"1"}, ...]`。所有计算用 `Decimal`；不满足即列出计算值与边界。

## 时间、预约与科学未知

- `deadline_days` 与 `est_days` 是唯一自动比较的总期限口径。
- `booking` 不是通用标准字段：若输入明确预约含义，agent 应在步骤、时间分解、风险及确认项中说明；禁止把相似字段擅自转换为确定 lead time。
- 没有数据时不给代理预测、效应方向、置信区间或收敛结论。搜索停止只意味着固定候选审计结束。
- 任何未来 prospective 成本都不是真实采购或预约证明；最终 `result.json` 会保留这一警示。
