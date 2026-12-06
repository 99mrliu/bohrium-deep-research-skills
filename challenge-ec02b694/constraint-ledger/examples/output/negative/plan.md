# 实验参数规划与候选审计

> 本文件仅为规划与算术审计；不是科学验证、湿实验批准、供应商报价、设备预约或实测结果。

## 研究假设

[{"id": "H1", "statement": "响应方向和效应大小均 unknown；本例只检验候选的可执行包络与成本，不检验科学效应。", "basis_claim_ids": ["C-SCOPE", "H-RESPONSE"]}]

## 变量与对照

[{"role": "independent", "names": ["temperature", "mix_minutes", "mode"], "basis": "case.json parameter_domains"}, {"role": "dependent", "name": "blank_corrected_absorbance", "status": "planned_not_measured"}]

[{"id": "blank", "description": "每次计划测量设置合成空白对照；具体组成未经材料支持，须专家确认。", "status": "requires_confirmation"}]

## 参数建议与可行域

[{"name": "temperature", "value": "20.0", "unit": "degC", "allowed_range": ["20.0", "40.0"], "step": "5.0", "reason": "采用输入网格端点；不代表响应最优。"}, {"name": "mix_minutes", "value": "10", "unit": "min", "allowed_range": ["10", "30"], "step": "10", "reason": "采用输入网格端点；不代表响应最优。"}, {"name": "mode", "value": "gentle", "unit": "category", "allowed_values": ["gentle", "standard"], "reason": "在 <35 degC 的合成蕴含约束下合法；效应 unknown。"}]

{"plan_id": "revised_plan", "candidate_id": "S-R", "version": "synthetic-r1", "status": "rejected", "feasible": false, "parameters": {"temperature": "20.0", "mix_minutes": "10", "mode": "gentle"}, "total_cost": "171", "est_days": "1", "currency": "CNY", "errors": ["revised_plan.cost.total: total_cost 校验失败", "revised_plan.budget: 超预算或成本无效"], "checks": [{"id": "revised_plan.domain.temperature", "status": "pass", "detail": "精确落在 Decimal 网格", "value": "20.0", "grid_index": "0", "unit": "degC"}, {"id": "revised_plan.domain.mix_minutes", "status": "pass", "detail": "精确落在 Decimal 网格", "value": "10", "grid_index": "0", "unit": "min"}, {"id": "revised_plan.domain.mode", "status": "pass", "detail": "enum 精确匹配", "value": "gentle"}, {"id": "revised_plan.cost.item[0].subtotal", "status": "pass", "detail": "unit_price*quantity 精确相等", "expected": "50", "actual": "50", "currency": "CNY"}, {"id": "revised_plan.cost.item[0].prospective_price", "status": "pass", "detail": "单价与输入 prospective price 一致", "expected": "10", "actual": "10"}, {"id": "revised_plan.cost.item[1].subtotal", "status": "pass", "detail": "unit_price*quantity 精确相等", "expected": "120", "actual": "120", "currency": "CNY"}, {"id": "revised_plan.cost.item[1].prospective_price", "status": "pass", "detail": "单价与输入 prospective price 一致", "expected": "60", "actual": "60"}, {"id": "revised_plan.cost.total", "status": "fail", "detail": "total_cost 校验失败", "expected": "170", "actual": "171", "currency": "CNY"}, {"id": "revised_plan.budget", "status": "fail", "detail": "超预算或成本无效", "budget_cap": "900", "remaining": "729", "currency": "CNY"}, {"id": "revised_plan.deadline", "status": "pass", "detail": "期限内", "est_days": "1", "deadline_days": "3", "remaining_days": "2"}, {"id": "revised_plan.time_breakdown", "status": "pass", "detail": "days 精确求和", "expected": "1.0", "actual": "1"}, {"id": "revised_plan.constraint.hot-needs-standard", "status": "pass", "detail": "约束满足或蕴含前提不成立"}]}

## 响应指标与判读

[{"name": "blank_corrected_absorbance", "unit": "a.u.", "method": "按照待专家确认的分光测量 SOP 做空白校正；此例没有实际仪器方法或测量值。", "acceptance": "numeric threshold unknown；须在测量前由专家登记阈值，当前不判科学成功。"}]

## 步骤与资源

[{"order": 1, "action": "核对 case.json 中每个候选参数、成本与时间；记录拒绝理由。"}, {"order": 2, "action": "如进入真实规划，先确认 SOP、对照组成、设备可用性和安全要求；本合成运行不执行湿实验。"}, {"order": 3, "action": "确认后才按 revised_plan 形成待批准计划；任何实测响应保持未测量。"}]

[{"name": "SyntheticBuffer", "unit_price": "10", "quantity": "5", "cost_basis": "输入 prospective price；非真实报价"}, {"name": "SyntheticMixer", "unit_price": "60", "quantity": "2", "cost_basis": "输入 prospective price；非真实预约"}]

## 精确成本与时间

[{"item": "SyntheticBuffer", "unit_price": "10", "quantity": "5", "subtotal": "50"}, {"item": "SyntheticMixer", "unit_price": "60", "quantity": "2", "subtotal": "120"}]

[{"activity": "合成准备时间", "days": "0.5"}, {"activity": "合成测量窗口", "days": "0.5"}]

## 风险与异常

[{"risk": "没有响应数据，参数与响应关系不可推断。", "severity": "unknown", "mitigation": "保留 unknown，不排名响应。"}, {"risk": "合成 SOP 与空白组成未定义。", "severity": "planning_blocker_for_wet_lab", "mitigation": "湿实验前转专家确认。"}]

[{"trigger": "任一预算、期限、域或 cross-constraint 检查失败", "action": "拒绝该候选，不通过四舍五入修复。"}, {"trigger": "来源 quote 不能定位", "action": "保留 partial 并标记证据失败。"}, {"trigger": "进入真实湿实验", "action": "本 Skill 停止；要求安全、伦理与设备批准。"}]

## 搜索与停止

{"method": "fixed_candidate_audit_plus_one_bounded_revision", "selection": "先逐一拒绝域、算术、预算、期限和互斥冲突；从 S-A 生成一次有记录的边界内修订，不扩展为序贯优化。", "response_prediction": "unknown"}

["三个输入候选与修订各审计一次，检查项均已落盘。", "修订的所有机器检查通过即完成规划产物；不做无实测支持的响应寻优。", "出现未定位证据、动态字段未填或修订不可行即 partial 并停止。"]

## 不确定性与专家确认

["所有材料、数字和资源均为 synthetic；没有实测响应、科学优越性、报价或预约结论。", "修订只保证输入机器约束通过，科学响应仍为 unknown。"]

[{"item": "真实测量 SOP 与空白对照组成", "owner": "实验专家", "status": "required"}, {"item": "设备、安全、伦理与实际可用性", "owner": "实验室负责人", "status": "required"}, {"item": "真实供应商价格与预约", "owner": "采购与设备管理员", "status": "required"}]
