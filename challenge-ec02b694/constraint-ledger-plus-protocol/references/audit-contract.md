# 审计与交付接口

## 命令接口

```text
ledger.py bootstrap [--input DIR] [--work DIR] [--output DIR]
                    [--max-chars N] [--pdf-timeout SEC]
ledger.py verify    [--input DIR] [--work DIR] [--output DIR]
                    [--spec FILE] [--final]
ledger.py --version  # constraint-ledger-plus 2.2.0
```

默认 `/input`、`/app/work`、`/app/output`。正式安装根通常 `/skills/weekly-skill`。bootstrap 必须在 verify 前成功；input 只读。首次 verify 写 `decision_stage=candidate_audit`；agent 阅读三份审计产物并填写 final_decision 后，必须再运行 `verify --final`，通过才写 `final_protocol` 和 `primary_experimental_plan`。输出 UTF-8 JSON/Markdown/SVG。complete 退出 0，其余类别见 SKILL.md。

## 文件职责

| 相对 OUTPUT 路径 | 内容 |
|---|---|
| `result.json` | 动态合同结果，bootstrap 即创建；附 response/search/best supplied；verify 后 `revised_plan` 是自包含 executable composite |
| `sources.json` | 输入相对路径、SHA256、提取、truncation、限制和错误 |
| `evidence_spec.template.json` | agent 待填骨架，含 response/ranking/search 可选字段 |
| `evidence_ledger.json` | 每个 claim 声明状态、机器状态、精确 locator/hash |
| `revised_plan.json` | raw agent-authored 修订原值；与主结果 `revised_plan.agent_authored_revision` 相同；computed winner 不覆盖其 candidate/version/parameters/cost |
| `plan.md` | 唯一主推荐（最终模式）+ 所有规划章节 + 实际实验步骤表 + response/Pareto/next/stop 表 |
| `validation.json` | 动态字段、证据、domain/cost/deadline/cross、七类 protocol quality、response、final decision、next 检查与 blockers |
| `response_tradeoff.json` | 全候选 response evaluations；Pareto/tolerances/dominators/layers；weights/ranges/utility/regret |
| `search_trace.json` | 生产过程、同上的 response 摘要、所有几何/成本评估、anchors、枚举/hash、next 和 stop |
| `feasibility.svg` | 确定性文本图：可行性、response layer/utility、bounded next/stop |

主结果 `revised_plan` 的顶层先保留 raw 参数、版本、成本和时间，再加入：`agent_authored_revision`；`scientific_protocol`（hypotheses/variables/controls/response metrics 的 method-unit-acceptance-record-qc/ordered experimental steps/resources/time breakdown/risks/exceptions/final expert confirmations/uncertainties/quality）；`planning`；带 supplied-only scope 的 `best_supplied_evaluation`；含 status、Pareto layers、basis 和禁止缺响应插补声明的 `response_tradeoff_summary`；不含响应值的 `next_experiments`；`search_stop`；以及 `comparison_accounting`。这只扩充主结果，不改独立 raw 文件，也不表示 computed best 替代 agent 参数。

七类质量门的逐条字段见 `SCHEMA.json` 与 SKILL.md。空字段阻断；显式 unknown/pending 可以保留，但不代表已满足科学或安全条件。最终模式还要求 `final_decision.selected_candidate_id == revised_plan.candidate_id`，`compared_candidate_ids` 精确覆盖全部候选与修订，`evidence_reviewed` 至少含 validation/response_tradeoff/search_trace；偏离 best supplied 时另填理由。最终主计划只以 `revised_plan` 为主推荐，best/next 是支撑信息。

成本单位仅在唯一资源直接匹配时允许继承：hourly 缺省数量单位来自确切 hourly price 字段，标准/价格单位来自资源显式单位字段。检查以 `unit_check=inherited` 和继承来源落盘，并生成 required confirmation。显式 run/reagent/hour 冲突、resource/candidate price-unit 不一致、多个匹配或无匹配均不得借继承通过。

WORK 另存 source_inventory、materials、可编辑 spec 与审计副本。early partial 也写 response trade-off 与 search trace 的 pending/awaiting 占位。示例只交付 OUTPUT，不交付临时 WORK 缓存。

## complete 必要条件

1. case_id、参数域和研究目标/currency/task 合法；
2. agent revised plan 通过全部 domain/cost/unit/budget/deadline/cross 检查，base alias 唯一；
3. 至少一条 supported claim 精确定位通过，修订及 source-reported response 的 claim 引用全部 verified；
4. 所有原规划章节非空，七类 protocol quality 通过，response metric 六要素齐全；
5. 动态 required_fields 无占位；
6. 若启用 response contract，metric 方向/target/tolerances 合法且没有缺失、错单位或无效 basis；
7. 若提供 next 成本模型/observations，其 schema 和 Decimal 算术合法，且存在满足 revised+observations+batch 累计上限的完整 batch；
8. 最终交付使用 `--final`，final_decision 完整且与 revised_plan、全部候选和首次审计产物一致；首次 candidate_audit 不冒充最终推荐。

缺 response 且不请求排序、全显式 unmeasured，或缺 per-point 成本模型本身不阻断 complete；输出保持 unranked/unknown/no proposal。提供模型后累计预算/期限不可行则 partial。输入候选失败不会独自阻断合法修订的 complete，但失败理由必须落盘。

`scope=planning_and_arithmetic_only`、`scientific_validation=not_performed`。没有任何状态表示科学有效性、真实实验、供应商报价、设备预约或未来 response。

## response_tradeoff 接口

顶层关键字段：

- `status`：`not_requested`、`ranked`、`ranked_with_infeasible_exclusions`、`partially_ranked` 或 `unranked`；
- `metrics`：保留 metric ID、原 name/unit/method/acceptance 和 direction/target/tolerances；
- `explicit_tolerances`：每个 response + total_cost + est_days；
- `all_evaluations`：包括不可行、不完整、unknown，不只保留赢家；每项记录 response entry alias、basis counts、rejection reasons、layer、dominators/dominates、utility/regret；
- `pareto`：objective order、精确比较规则和 layers；
- `utility`：raw/normalized weights、raw ranges、exact components/scores/regrets、all-equal policy、scope；
- `best_supplied_evaluation`：仅 supplied eligible optimum under given weights；无值时 unavailable。

Source-reported 与 prospective assumption 通过每条 response 的 basis 和 candidate `basis_summary` 分别汇总，不在 ranking summary 合并成 measured evidence。

## search_trace 接口

- `evaluations` 和 `response_tradeoff` 固定候选/修订的全过程与取舍摘要；
- `anchors`：supplied/revision 加合法 agent-supplied observations；
- `enumeration`：canonical parameter order、cap、total/examined、complete_enumeration、canonical subset SHA256；
- `parameter_evaluations`：cap 内每个点的参数、cross checks、distance、preview cost/cumulative arithmetic 和 rejection reasons；
- `next_points`：仅合格 batch 的参数、distance、per-point exact cost/time；无响应预测；
- `comparison_accounting`：alternatives 不加 spent，`spent_cost=null`，selected 与 planned path 明确标 `if_authorized/cumulative`；
- `stop`：必有 `code/reason/basis`，包括 `next_point_selected`、`missing_per_point_cost_model`、`infeasible_next_point_budget`、`invalid_per_point_cost_model`；
- `physical_execution=not_performed`。

可复核性注意事项：

- Decimal 原值用于 domain、subtotal、total、成本/期限及累计比较；Fraction 只是这些 Decimal 的精确有理归一化表示，避免 utility/distance 的非有限十进制舍入。
- Capped search 只覆盖 canonical subset；subset hash 不是 scientific hash/model hash，只用于重现所查参数列表。
- quote 验证是逐字包含和位置，不是自然语言真实性评价；SHA256 不是许可或质量证明。
- plan/SVG 是文本人读产物；SVG 可浏览器打开，本包不输出二进制 PNG。
- `python3 scripts/run_example.py` 覆盖 examples/output 同名 SYNTHETIC 文件，不改 examples/input；正式运行不得使用示例 spec。
