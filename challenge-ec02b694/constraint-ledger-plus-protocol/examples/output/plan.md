# 实验参数规划、响应取舍与有界下一步审计

> 本文件仅为规划与算术审计；不是科学验证、湿实验批准、供应商报价、设备预约、响应预测或实测结果。
> **SYNTHETIC / 合成示例：所有响应数值仅是来源支持的 fixture，不是物理测量。**

## 唯一主推荐（首次审计后复核）

Selected candidate：**S-R**

首次审计后确定唯一主推荐 S-R：supplied utility=4/5，高于 S-A 的 3/5；两者成本均为 170 CNY、est_days=1。S-B 越域且成本算术错误，S-C 超预算和期限。选择仅基于合成 supplied values；实际执行仍须通过空白、基线和 QC。

比较对象：["S-A", "S-B", "S-C", "S-R"]；已复核：["validation.json", "response_tradeoff.json", "search_trace.json"]

## 研究假设

[{"id": "H1", "statement": "SYNTHETIC 规划假设：S-R 的 20.0 degC、10 min、gentle 组合可达到来源 fixture 所列 yield=82%、impurity=6%；这不是未来实测预测。", "falsification": "若经批准的真实 SOP 复测 yield<81% 或 impurity>5.5%，则该组合不满足本合成场景的验收口径，应拒绝并重新规划。", "basis_claim_ids": ["C-SCOPE", "C-RESPONSES", "C-PROTOCOL", "H-RESPONSE"]}]

## 变量与对照

[{"role": "independent", "names": ["temperature", "mix_minutes", "mode"], "basis": "case.json parameter_domains"}, {"role": "dependent_fixture", "names": ["assay_yield", "impurity"], "status": "source_reported_synthetic_not_measured"}]

[{"id": "blank", "control_type": "reagent_blank", "purpose": "区分缓冲液背景与样品响应。", "procedure": "以等体积 SyntheticBuffer 替代样品，按相同混合与读数流程执行一次空白。", "readout": "run_log.controls.blank_response；真实可接受范围待方法负责人确认。"}, {"id": "baseline-S-A", "control_type": "baseline_parameter_control", "purpose": "以输入 S-A 的 25.0 degC、20 min、standard 作为参数对照。", "procedure": "在相同缓冲液、混合和读数条件下执行 S-A 基线，再与 S-R 比较。", "readout": "run_log.controls.baseline_S_A.assay_yield 与 impurity；本合成运行仅登记计划，未实测。"}]

## 参数建议与可行域

[{"name": "temperature", "value": "20.0", "unit": "degC", "allowed_range": ["20.0", "40.0"], "step": "5.0", "reason": "agent 修订采用网格端点；效用选择仅限 supplied values。"}, {"name": "mix_minutes", "value": "10", "unit": "min", "allowed_range": ["10", "30"], "step": "10", "reason": "agent 修订采用网格端点；next point 不做响应预测。"}, {"name": "mode", "value": "gentle", "unit": "category", "allowed_values": ["gentle", "standard"], "reason": "在 <35 degC 的合成蕴含约束下合法。"}]

{"candidate_id": "S-R", "version": "synthetic-r1", "feasible": true, "parameters": {"temperature": "20.0", "mix_minutes": "10", "mode": "gentle"}, "total_cost": "170", "est_days": "1", "errors": []}

## 响应指标、证据与 Pareto/成本/时间取舍

[{"metric_id": "assay_yield", "name": "assay_yield", "unit": "%", "method": "按合成显色 assay SOP 读取样品与对照的 yield；真实仪器、校准和方法须由专家确认，本运行不测得。", "record": "run_log.measurements.assay_yield_percent", "qc": "空白与 S-A 基线先完成；空白异常时不得报告样品 yield。", "acceptance": "target 80 %，acceptable_tolerance 1 %；仅为合成场景判定。", "direction": "maximize", "target": "80", "acceptable_tolerance": "1", "dominance_tolerance": "0.5"}, {"metric_id": "impurity", "name": "impurity", "unit": "%", "method": "按合成杂质分析 SOP 测量 impurity；真实仪器、校准和方法须由专家确认，本运行不测得。", "record": "run_log.measurements.impurity_percent", "qc": "同批保留空白与基线读数；QC 缺失或超界时重复一次测量，仍异常则停止。", "acceptance": "target 5 %，acceptable_tolerance 0.5 %；仅为合成场景判定。", "direction": "minimize", "target": "5", "acceptable_tolerance": "0.5", "dominance_tolerance": "0.1"}]

排序范围：deterministic audit of supplied evidence/scenario values plus exact cost/time; not prediction, measurement, or global/scientific optimization

| candidate | feasible | response/ranking | Pareto layer | utility | exact regret | cost | days |
|---|---|---|---:|---:|---:|---:|---:|
| S-A | True | eligible; {"source_reported": 2} | 1 | 3/5 | 1/5 | 170 | 1 |
| S-B | False | excluded_infeasible; {"source_reported": 2} | None | None | None | 310 | 1 |
| S-C | False | excluded_infeasible; {"source_reported": 2} | None | None | None | 950 | 4 |
| S-R | True | eligible; {"source_reported": 2} | 1 | 4/5 | 0 | 170 | 1 |

Pareto layers（仅 response-complete 且 feasible）：[["S-A", "S-R"]]

Dominators：{"S-A": [], "S-R": []}

显式 tolerances：{"assay_yield": "0.5", "impurity": "0.1", "total_cost": "0", "est_days": "0"}

best_supplied_evaluation：{"status": "computed", "candidate_id": "S-R", "selection_basis": "maximum supplied-weight min-max utility; canonical candidate_id tie break", "utility": "4/5", "regret_to_best_supplied_utility": "0", "pareto_layer": 1, "scope": "best supplied evaluation only; excludes infeasible/incomplete responses; no global/scientific optimum claim"}

source_reported 与 prospective_assumption 分开保留；合成 source_reported 不是历史实测。

## 有界 next-experiment 提议与停止

枚举：{"method": "canonical Cartesian product over actual finite parameter domains", "parameter_order": ["mix_minutes", "mode", "temperature"], "max_enumeration": 12, "total_domain_points": 30, "examined": 12, "complete_enumeration": false, "canonical_subset_sha256": "28495a570b2d1d64353e1743dadf1f9372de1d5bc293b62b77d2975d45adcccf", "subset_scope": "first examined points in canonical parameter order with enum declared order"}

Anchor：[{"candidate_id": "S-A", "parameters": {"temperature": "25.0", "mix_minutes": "20", "mode": "standard"}, "role": "supplied_candidate"}, {"candidate_id": "S-B", "parameters": {"temperature": "42.5", "mix_minutes": "35", "mode": "standard"}, "role": "supplied_candidate"}, {"candidate_id": "S-C", "parameters": {"temperature": "40.0", "mix_minutes": "30", "mode": "standard"}, "role": "supplied_candidate"}, {"candidate_id": "S-R", "parameters": {"temperature": "20.0", "mix_minutes": "10", "mode": "gentle"}, "role": "revised_plan"}]

Next points（不含响应预测）：[{"proposal_id": "NEXT-1", "parameters": {"mix_minutes": "10", "mode": "standard", "temperature": "35.0"}, "selection_method": "maximum min normalized L1 distance; exact rational ordering of Decimal domains; canonical parameters tie break", "min_anchor_distance": "1/3", "closest_anchor_ids": ["S-A"], "per_point_cost": "170", "per_point_est_days": "1", "currency": "CNY", "response_prediction_status": "not_performed_no_response_fields", "execution_status": "proposed_only_requires_authorization"}]

累计计划路径：{"baseline_revised_plan_cost": "170", "agent_supplied_planned_observation_cost": "0", "baseline_revised_plan_days": "1", "agent_supplied_planned_observation_days": "0", "alternatives_added_to_spent_cost": false, "spent_cost": null, "spent_cost_status": "unknown_planning_only_no_execution_ledger", "selected_batch_cost_if_authorized": "170", "selected_batch_days_if_authorized": "1", "cumulative_planned_path_cost": "340", "cumulative_planned_path_days": "2", "budget_cap": "900", "deadline_days": "3", "note": "Each rejected/alternative preview is comparison arithmetic only; no physical execution, purchase or booking occurred."}

**STOP next_point_selected**：在显式枚举子集与累计预算/期限内选出几何提议；停止而非预测响应

停止依据：bounded maximin + Decimal resource/cumulative arithmetic

## 步骤与资源

[{"step_kind": "experimental_operation", "order": 1, "action": "量取 5 mL SyntheticBuffer，记录批号，并分装空白、S-A 基线和 S-R 样品。", "purpose": "统一样品与对照的缓冲液来源和体积。", "resources": ["R-BUFFER"], "duration": {"days": "0.2"}, "record": "run_log.preparation.buffer_lot_volume_and_aliquots"}, {"step_kind": "experimental_operation", "order": 2, "action": "先执行试剂空白，再按 S-A 的 25.0 degC、20 min、standard 运行基线对照并读数。", "purpose": "识别背景异常并提供同条件参数基线。", "resources": ["R-BUFFER", "EQ-MIXER"], "duration": {"days": "0.2"}, "record": "run_log.controls.blank_and_baseline_S_A"}, {"step_kind": "experimental_operation", "order": 3, "action": "在空白与基线可读后，按 S-R 的 20.0 degC、10 min、gentle 混合样品。", "purpose": "执行唯一主推荐参数组合并记录实际设定。", "resources": ["R-BUFFER", "EQ-MIXER"], "duration": {"days": "0.4"}, "record": "run_log.S_R.actual_temperature_mix_minutes_mode"}, {"step_kind": "experimental_operation", "order": 4, "action": "按合成 assay SOP 测量 S-R 的 assay_yield 与 impurity，并执行空白、基线和重复测量 QC。", "purpose": "获得可判读响应；QC 不通过时禁止据此确认方案。", "resources": ["R-BUFFER"], "duration": {"days": "0.2"}, "record": "run_log.measurements.S_R responses_and_qc"}]

[{"name": "SyntheticBuffer", "resource_id": "R-BUFFER", "specification": "合成水溶缓冲液；5 mL；真实纯度/批次要求 unknown，须确认", "availability_status": "prospective_contract_only；库存未确认", "unit_price": "10", "quantity": "5", "quantity_unit": "mL", "cost_basis": "SYNTHETIC prospective unit price；非报价"}, {"name": "SyntheticMixer", "equipment_id": "EQ-MIXER", "specification": "支持 20.0 degC、10 min、gentle 的合成混合设备；实际量程/校准 unknown", "availability_status": "booking_confirmation.confirmed=false；未预约", "price_per_hour": "60", "quantity": "2", "quantity_unit": "hour", "cost_basis": "SYNTHETIC hourly prospective price；未预约"}]

资源单位/价格与 booking 保留：[{"category": "reagents", "identifiers": ["SyntheticBuffer", "R-BUFFER"], "equipment_id": null, "resource_id": "R-BUFFER", "price": {"amount": "10", "price_field": "prospective_unit_price", "price_basis": "per_unit"}, "quantity_unit": "mL", "price_unit": "CNY/mL", "booking": null, "booking_confirmation_retained": false, "interpretation": "prospective contract only; not a supplier quote or confirmed booking"}, {"category": "equipment", "identifiers": ["SyntheticMixer", "EQ-MIXER"], "equipment_id": "EQ-MIXER", "resource_id": null, "price": {"amount": "60", "price_field": "price_per_hour", "price_basis": "per_hour"}, "quantity_unit": "hour", "price_unit": "CNY/hour", "booking": {"status": "required", "confirmed": false}, "booking_confirmation_retained": true, "interpretation": "prospective contract only; not a supplier quote or confirmed booking"}]

## 精确成本与时间

[{"item": "SyntheticBuffer", "resource_id": "R-BUFFER", "unit_price": "10", "quantity": "5", "subtotal": "50", "quantity_unit": "mL", "unit_price_unit": "CNY/mL"}, {"item": "SyntheticMixer", "equipment_id": "EQ-MIXER", "unit_price": "60", "quantity": "2", "subtotal": "120", "quantity_unit": "hour", "unit_price_unit": "CNY/hour"}]

[{"activity": "缓冲液准备与分装", "days": "0.2"}, {"activity": "空白和 S-A 基线对照", "days": "0.2"}, {"activity": "S-R 参数混合", "days": "0.4"}, {"activity": "响应测量与 QC", "days": "0.2"}]

## 风险与异常

[{"risk": "空白背景异常导致样品响应不可判读。", "trigger": "run_log.controls.blank_response 超出经批准的空白范围；当前阈值 unknown。", "mitigation": "重新制备空白并复测一次；仍异常则停止样品测量并转方法负责人。", "residual_uncertainty": "真实空白限值和恢复概率未提供。"}, {"risk": "混合设备实际参数偏离 S-R 设定。", "trigger": "run_log.S_R.actual_temperature_mix_minutes_mode 与 20.0 degC、10 min、gentle 不一致。", "mitigation": "暂停读数，校准设备后重新执行；不得用 nominal 设定替代实际记录。", "residual_uncertainty": "设备校准状态和允许偏差未确认。"}, {"risk": "source fixture 被误读为实测或 next 响应预测。", "trigger": "报告出现未经 run_log 支持的实测/未来响应表述。", "mitigation": "所有 ranking 标记 supplied-only，next point 无响应字段；未经测量保留 unknown。", "residual_uncertainty": "真实响应和重复性未测。"}]

[{"trigger": "空白复测仍异常或基线 QC 缺失", "action": "停止 S-R 样品测量，保留原始记录并转方法负责人；不得插补响应。"}, {"trigger": "设备报错、实际参数偏离或 booking 未确认", "action": "不启动或立即暂停混合；由设备负责人确认校准/窗口后重新规划。"}, {"trigger": "任一预算、期限、域、单位或 cross-constraint 失败", "action": "拒绝对应候选/point，不通过舍入或单位混用修复。"}, {"trigger": "response 缺测、单位不符或 claim 未核验", "action": "unranked/partial；禁止插补。"}, {"trigger": "进入真实湿实验", "action": "本 Skill 停止；要求安全、伦理、设备与 booking 批准。"}]

## 搜索策略与停止条件

{"method": "fixed_candidate_response_pareto_plus_bounded_maximin", "selection": "response 阶段只对可行且完整 supplied values 排序；next 阶段按枚举顺序 capped Cartesian subset，再以 normalized L1 maximin 和 canonical 参数顺序决胜。", "response_prediction": "not_performed", "max_enumeration": 12, "proposal_count": 1, "observations": [], "per_point_cost_model": {"model_id": "SYNTHETIC-EXACT-PER-POINT", "cost_items": [{"item": "SyntheticBuffer", "resource_id": "R-BUFFER", "unit_price": "10", "quantity": "5", "subtotal": "50", "quantity_unit": "mL", "unit_price_unit": "CNY/mL"}, {"item": "SyntheticMixer", "equipment_id": "EQ-MIXER", "unit_price": "60", "quantity": "2", "subtotal": "120", "quantity_unit": "hour", "unit_price_unit": "CNY/hour"}], "total_cost": "170", "est_days": "1", "time_breakdown": [{"activity": "next-point 合成窗口", "days": "1"}]}}

["三个输入候选与 agent 修订各审计一次，不完整响应不插补。", "Pareto/效用只使用 supplied feasible complete values，然后停止，不声明科学最优。", "搜索最多检查 12/30 个域点；无完整成本模型或累计预算期限失败则不发布 next batch。", "记录 stop code/reason/basis 后停止；不执行服务硬件。"]

## 不确定性与专家确认

["所有材料、响应、数字和资源均为 SYNTHETIC；source_reported fixture 不是历史物理实测。", "效用仅覆盖 supplied response/cost/time；maximin 只覆盖已检查子集，不是全局优化。", "next point 响应、科学成功和真实 booking 均 unknown。", "候选/Pareto/utility 是 supplied values 的确定性算术，不是科学证明、响应预测或全局最优。", "source_reported 历史/来源值与 prospective_assumption 分别保留；合成 source_reported 不是物理实测。", "next point 不含响应预测；缺 exact per-point 成本模型时不发布可执行批次。"]

[{"category": "safety", "item": "真实缓冲液/样品危害、防护、废液和停止条件", "owner": "安全负责人", "status": "required"}, {"category": "ethics", "item": "真实样本来源及伦理适用性；合成示例不构成伦理审查", "owner": "伦理负责人", "status": "required"}, {"category": "equipment_availability", "item": "SyntheticMixer 校准、实际量程、库存价格和 booking", "owner": "设备与采购负责人", "status": "required"}, {"category": "expert", "item": "真实测量 SOP、响应 target、QC 限值与对照组成", "owner": "实验方法专家", "status": "required"}]


### 实际实验操作顺序

| order | operation | purpose | resources | duration | record |
|---:|---|---|---|---|---|
| 1 | 量取 5 mL SyntheticBuffer，记录批号，并分装空白、S-A 基线和 S-R 样品。 | 统一样品与对照的缓冲液来源和体积。 | ["R-BUFFER"] | {"days": "0.2"} | run_log.preparation.buffer_lot_volume_and_aliquots |
| 2 | 先执行试剂空白，再按 S-A 的 25.0 degC、20 min、standard 运行基线对照并读数。 | 识别背景异常并提供同条件参数基线。 | ["R-BUFFER", "EQ-MIXER"] | {"days": "0.2"} | run_log.controls.blank_and_baseline_S_A |
| 3 | 在空白与基线可读后，按 S-R 的 20.0 degC、10 min、gentle 混合样品。 | 执行唯一主推荐参数组合并记录实际设定。 | ["R-BUFFER", "EQ-MIXER"] | {"days": "0.4"} | run_log.S_R.actual_temperature_mix_minutes_mode |
| 4 | 按合成 assay SOP 测量 S-R 的 assay_yield 与 impurity，并执行空白、基线和重复测量 QC。 | 获得可判读响应；QC 不通过时禁止据此确认方案。 | ["R-BUFFER"] | {"days": "0.2"} | run_log.measurements.S_R responses_and_qc |