# 实验参数规划、响应取舍与有界下一步审计

> 本文件仅为规划与算术审计；不是科学验证、湿实验批准、供应商报价、设备预约、响应预测或实测结果。
> **SYNTHETIC / 合成示例：所有响应数值仅是来源支持的 fixture，不是物理测量。**

## 研究假设

[{"id": "H1", "statement": "只检验 supplied-scenario 响应值、成本与时间的机器取舍；不检验科学效应或 next point 响应。", "basis_claim_ids": ["C-SCOPE", "C-RESPONSES", "H-RESPONSE"]}]

## 变量与对照

[{"role": "independent", "names": ["temperature", "mix_minutes", "mode"], "basis": "case.json parameter_domains"}, {"role": "dependent_fixture", "names": ["assay_yield", "impurity"], "status": "source_reported_synthetic_not_measured"}]

[{"id": "blank", "description": "真实执行前须登记空白/对照；本合成运行不执行测量。", "status": "requires_confirmation"}]

## 参数建议与可行域

[{"name": "temperature", "value": "20.0", "unit": "degC", "allowed_range": ["20.0", "40.0"], "step": "5.0", "reason": "agent 修订采用网格端点；效用选择仅限 supplied values。"}, {"name": "mix_minutes", "value": "10", "unit": "min", "allowed_range": ["10", "30"], "step": "10", "reason": "agent 修订采用网格端点；next point 不做响应预测。"}, {"name": "mode", "value": "gentle", "unit": "category", "allowed_values": ["gentle", "standard"], "reason": "在 <35 degC 的合成蕴含约束下合法。"}]

{"plan_id": "revised_plan", "candidate_id": "S-R", "version": "synthetic-r1", "status": "rejected", "feasible": false, "parameters": {"temperature": "20.0", "mix_minutes": "10", "mode": "gentle"}, "total_cost": "171", "est_days": "1", "currency": "CNY", "errors": ["revised_plan.cost.total: total_cost/资源单价/单位校验失败", "revised_plan.budget: 超预算或成本无效"], "checks": [{"id": "revised_plan.domain.temperature", "status": "pass", "detail": "精确落在 Decimal 网格", "value": "20.0", "grid_index": "0", "unit": "degC"}, {"id": "revised_plan.domain.mix_minutes", "status": "pass", "detail": "精确落在 Decimal 网格", "value": "10", "grid_index": "0", "unit": "min"}, {"id": "revised_plan.domain.mode", "status": "pass", "detail": "enum 精确匹配", "value": "gentle"}, {"id": "revised_plan.cost.item[0].subtotal", "status": "pass", "detail": "unit_price*quantity 精确相等", "expected": "50", "actual": "50", "currency": "CNY", "quantity_unit": "mL"}, {"id": "revised_plan.cost.item[0].prospective_price", "status": "pass", "detail": "单价与输入 prospective price 一致且单位兼容", "expected": "10", "actual": "10", "unit_check": "compatible", "resource_category": "reagents", "resource_identifiers": ["SyntheticBuffer", "R-BUFFER"], "equipment_id": null, "resource_id": "R-BUFFER", "price_field": "prospective_unit_price", "price_basis": "per_unit", "resource_quantity_unit": "mL", "resource_price_unit": "CNY/mL", "candidate_quantity_unit": "mL", "candidate_price_unit": "CNY/mL"}, {"id": "revised_plan.cost.item[1].subtotal", "status": "pass", "detail": "unit_price*quantity 精确相等", "expected": "120", "actual": "120", "currency": "CNY", "quantity_unit": "hour"}, {"id": "revised_plan.cost.item[1].prospective_price", "status": "pass", "detail": "单价与输入 prospective price 一致且单位兼容", "expected": "60", "actual": "60", "unit_check": "compatible", "resource_category": "equipment", "resource_identifiers": ["SyntheticMixer", "EQ-MIXER"], "equipment_id": "EQ-MIXER", "resource_id": null, "price_field": "price_per_hour", "price_basis": "per_hour", "resource_quantity_unit": "hour", "resource_price_unit": "CNY/hour", "candidate_quantity_unit": "hour", "candidate_price_unit": "CNY/hour"}, {"id": "revised_plan.cost.total", "status": "fail", "detail": "total_cost/资源单价/单位校验失败", "expected": "170", "actual": "171", "currency": "CNY"}, {"id": "revised_plan.budget", "status": "fail", "detail": "超预算或成本无效", "budget_cap": "900", "remaining": "729", "currency": "CNY"}, {"id": "revised_plan.deadline", "status": "pass", "detail": "期限内", "est_days": "1", "deadline_days": "3", "remaining_days": "2"}, {"id": "revised_plan.time_breakdown", "status": "pass", "detail": "days 精确求和", "expected": "1.0", "actual": "1"}, {"id": "revised_plan.constraint.hot-needs-standard", "status": "pass", "detail": "约束满足或蕴含前提不成立"}]}

## 响应指标、证据与 Pareto/成本/时间取舍

[{"metric_id": "assay_yield", "name": "assay_yield", "unit": "%", "method": "仅读取合成 source ledger；真实方法须另行确认，本运行不测得。", "acceptance": "target 80 %，acceptable_tolerance 1 %；仅为合成场景判定。", "direction": "maximize", "target": "80", "acceptable_tolerance": "1", "dominance_tolerance": "0.5"}, {"metric_id": "impurity", "name": "impurity", "unit": "%", "method": "仅读取合成 source ledger；真实方法须另行确认，本运行不测得。", "acceptance": "target 5 %，acceptable_tolerance 0.5 %；仅为合成场景判定。", "direction": "minimize", "target": "5", "acceptable_tolerance": "0.5", "dominance_tolerance": "0.1"}]

排序范围：deterministic audit of supplied evidence/scenario values plus exact cost/time; not prediction, measurement, or global/scientific optimization

| candidate | feasible | response/ranking | Pareto layer | utility | exact regret | cost | days |
|---|---|---|---:|---:|---:|---:|---:|
| S-A | True | eligible; {"source_reported": 2} | 1 | 1 | 0 | 170 | 1 |
| S-B | False | excluded_infeasible; {"source_reported": 2} | None | None | None | 310 | 1 |
| S-C | False | excluded_infeasible; {"source_reported": 2} | None | None | None | 950 | 4 |
| S-R | False | excluded_infeasible; {"source_reported": 2} | None | None | None | 171 | 1 |

Pareto layers（仅 response-complete 且 feasible）：[["S-A"]]

Dominators：{"S-A": []}

显式 tolerances：{"assay_yield": "0.5", "impurity": "0.1", "total_cost": "0", "est_days": "0"}

best_supplied_evaluation：{"status": "computed", "candidate_id": "S-A", "selection_basis": "maximum supplied-weight min-max utility within first Pareto layer; canonical candidate_id tie break", "utility_selection_pool": "first_pareto_layer_only", "utility": "1", "regret_to_best_supplied_utility": "0", "pareto_layer": 1, "scope": "best supplied evaluation within the efficient set; excludes infeasible/incomplete responses; no global/scientific optimum claim"}

source_reported 与 prospective_assumption 分开保留；合成 source_reported 不是历史实测。

## 有界 next-experiment 提议与停止

枚举：{"method": "deterministic_domain_cover_lattice", "order": "lower/upper corners then coprime-diagonal lattice with canonical deduplicated fallback", "parameter_order": ["mix_minutes", "mode", "temperature"], "axis_strides": [1, 3, 3], "max_enumeration": 12, "total_domain_points": 30, "examined": 12, "unique_examined": 12, "complete_enumeration": false, "canonical_subset_sha256": "962c0ba5f6f51ea64410fedd98d4b4dd7ec3d16d7d0db21bef6a1bbad3c63348", "examined_subset_sha256": "962c0ba5f6f51ea64410fedd98d4b4dd7ec3d16d7d0db21bef6a1bbad3c63348", "lattice_fallback_to_canonical": false, "axis_coverage": {"mix_minutes": {"covered_values": ["10", "20", "30"], "covered_count": 3, "total_values": 3, "covered_fraction": "1"}, "mode": {"covered_values": ["gentle", "standard"], "covered_count": 2, "total_values": 2, "covered_fraction": "1"}, "temperature": {"covered_values": ["20.0", "25.0", "30.0", "35.0", "40.0"], "covered_count": 5, "total_values": 5, "covered_fraction": "1"}}, "subset_scope": "coverage-aware examined subset; not a lexicographic prefix or global enumeration"}

Anchor：[{"candidate_id": "S-A", "parameters": {"temperature": "25.0", "mix_minutes": "20", "mode": "standard"}, "role": "supplied_candidate"}, {"candidate_id": "S-C", "parameters": {"temperature": "40.0", "mix_minutes": "30", "mode": "standard"}, "role": "supplied_candidate"}, {"candidate_id": "S-R", "parameters": {"temperature": "20.0", "mix_minutes": "10", "mode": "gentle"}, "role": "revised_plan"}]

Anchor audit：[{"candidate_id": "S-A", "status": "accepted_domain_valid", "role": "supplied_candidate"}, {"candidate_id": "S-B", "status": "excluded_out_of_domain", "role": "supplied_candidate", "reason": "out_of_domain_or_off_grid:S-B.domain.temperature,S-B.domain.mix_minutes"}, {"candidate_id": "S-C", "status": "accepted_domain_valid", "role": "supplied_candidate"}, {"candidate_id": "S-R", "status": "accepted_domain_valid", "role": "revised_plan"}]

Next points（不含响应预测）：[{"proposal_id": "NEXT-1", "parameters": {"mix_minutes": "30", "mode": "gentle", "temperature": "25.0"}, "selection_method": "maximum min L1 distance over domain-valid anchors; unordered enum mismatch / ordered position / normalized numeric distance; canonical parameters tie break", "min_anchor_distance": "5/12", "closest_anchor_ids": ["S-R"], "per_point_cost": "170", "per_point_est_days": "1", "currency": "CNY", "response_prediction_status": "not_performed_no_response_fields", "execution_status": "proposed_only_requires_authorization"}]

累计计划路径：{"baseline_revised_plan_cost": "171", "agent_supplied_planned_observation_cost": "0", "baseline_revised_plan_days": "1", "agent_supplied_planned_observation_days": "0", "alternatives_added_to_spent_cost": false, "spent_cost": null, "spent_cost_status": "unknown_planning_only_no_execution_ledger", "selected_batch_cost_if_authorized": "170", "selected_batch_days_if_authorized": "1", "cumulative_planned_path_cost": "341", "cumulative_planned_path_days": "2", "budget_cap": "900", "deadline_days": "3", "note": "Each rejected/alternative preview is comparison arithmetic only; no physical execution, purchase or booking occurred."}

**STOP revised_plan_infeasible**：无法形成有效域或 agent revised_plan 不可行

停止依据：domain/revised_plan checks

## 步骤与资源

[{"order": 1, "action": "审计所有候选的域、成本、期限、cross constraint 与来源定位。"}, {"order": 2, "action": "仅对 feasible 且 response-complete 的候选计算 Pareto/效用，保留 S-B/S-C 拒绝理由。"}, {"order": 3, "action": "对有限域做有记录的有界 maximin；next point 不含响应预测，真实执行前确认 SOP、安全与 booking。"}]

[{"name": "SyntheticBuffer", "resource_id": "R-BUFFER", "unit_price": "10", "quantity": "5", "quantity_unit": "mL", "cost_basis": "SYNTHETIC prospective unit price；非报价"}, {"name": "SyntheticMixer", "equipment_id": "EQ-MIXER", "price_per_hour": "60", "quantity": "2", "quantity_unit": "hour", "cost_basis": "SYNTHETIC hourly prospective price；未预约"}]

资源单位/价格与 booking 保留：[{"category": "reagents", "identifiers": ["SyntheticBuffer", "R-BUFFER"], "equipment_id": null, "resource_id": "R-BUFFER", "price": {"amount": "10", "price_field": "prospective_unit_price", "price_basis": "per_unit"}, "quantity_unit": "mL", "price_unit": "CNY/mL", "booking": null, "booking_confirmation_retained": false, "interpretation": "prospective contract only; not a supplier quote or confirmed booking"}, {"category": "equipment", "identifiers": ["SyntheticMixer", "EQ-MIXER"], "equipment_id": "EQ-MIXER", "resource_id": null, "price": {"amount": "60", "price_field": "price_per_hour", "price_basis": "per_hour"}, "quantity_unit": "hour", "price_unit": "CNY/hour", "booking": {"status": "required", "confirmed": false}, "booking_confirmation_retained": true, "interpretation": "prospective contract only; not a supplier quote or confirmed booking"}]

## 精确成本与时间

[{"item": "SyntheticBuffer", "resource_id": "R-BUFFER", "unit_price": "10", "quantity": "5", "subtotal": "50", "quantity_unit": "mL", "unit_price_unit": "CNY/mL"}, {"item": "SyntheticMixer", "equipment_id": "EQ-MIXER", "unit_price": "60", "quantity": "2", "subtotal": "120", "quantity_unit": "hour", "unit_price_unit": "CNY/hour"}]

[{"activity": "合成准备时间", "days": "0.5"}, {"activity": "合成测量窗口", "days": "0.5"}]

## 风险与异常

[{"risk": "source fixture 被误读为实测或 next 响应预测。", "mitigation": "所有 ranking 标记 supplied-only，next point 无响应字段。"}, {"risk": "hourly 设备价被误当试剂单价。", "mitigation": "逐项核对 equipment_id、CNY/hour 与 quantity_unit=hour。"}]

[{"trigger": "任一预算、期限、域、单位或 cross-constraint 失败", "action": "拒绝对应候选/point，不通过舍入或单位混用修复。"}, {"trigger": "response 缺测、单位不符或 claim 未核验", "action": "unranked/partial；禁止插补。"}, {"trigger": "进入真实湿实验", "action": "本 Skill 停止；要求安全、伦理、设备与 booking 批准。"}]

## 搜索策略与停止条件

{"method": "fixed_candidate_response_pareto_plus_bounded_maximin", "selection": "response 阶段只对可行且完整 supplied values 排序；next 阶段按枚举顺序 capped Cartesian subset，再以 normalized L1 maximin 和 canonical 参数顺序决胜。", "response_prediction": "not_performed", "max_enumeration": 12, "proposal_count": 1, "observations": [], "per_point_cost_model": {"model_id": "SYNTHETIC-EXACT-PER-POINT", "cost_items": [{"item": "SyntheticBuffer", "resource_id": "R-BUFFER", "unit_price": "10", "quantity": "5", "subtotal": "50", "quantity_unit": "mL", "unit_price_unit": "CNY/mL"}, {"item": "SyntheticMixer", "equipment_id": "EQ-MIXER", "unit_price": "60", "quantity": "2", "subtotal": "120", "quantity_unit": "hour", "unit_price_unit": "CNY/hour"}], "total_cost": "170", "est_days": "1", "time_breakdown": [{"activity": "next-point 合成窗口", "days": "1"}]}}

["三个输入候选与 agent 修订各审计一次，不完整响应不插补。", "Pareto/效用只使用 supplied feasible complete values，然后停止，不声明科学最优。", "搜索最多检查 12/30 个域点；无完整成本模型或累计预算期限失败则不发布 next batch。", "记录 stop code/reason/basis 后停止；不执行服务硬件。"]

## 不确定性与专家确认

["所有材料、响应、数字和资源均为 SYNTHETIC；source_reported fixture 不是历史物理实测。", "效用仅覆盖 supplied response/cost/time；maximin 只覆盖已检查子集，不是全局优化。", "next point 响应、科学成功和真实 booking 均 unknown。", "候选/Pareto/utility 是 supplied values 的确定性算术，不是科学证明、响应预测或全局最优。", "source_reported 历史/来源值与 prospective_assumption 分别保留；合成 source_reported 不是物理实测。", "next point 不含响应预测；缺 exact per-point 成本模型时不发布可执行批次。"]

[{"item": "真实测量 SOP、响应 target 与对照组成", "owner": "实验专家", "status": "required"}, {"item": "设备、安全、伦理与实际可用性", "owner": "实验室负责人", "status": "required"}, {"item": "真实供应商价格及 SyntheticMixer booking", "owner": "采购与设备管理员", "status": "required"}]
