# SMALL SYNTHETIC EXAMPLE: evidence-bound finite-grid colorimetric planning

> SMALL SYNTHETIC EXAMPLE — not an organizer result
> Planning artifact only. Compile status is not scientific validity, laboratory safety approval, a vendor quote, or a reservation.

**Plan ID:** `SYNTHETIC-PROVENANCE-PLAN-01`  
**Case ID:** `synthetic-provenance-grid-001`  
**Exact serial plan:** 16.4 SYN_CNY; 0.05 day (no queue/calendar guarantee)

## Research goal

合成示例目标：在 30 degC、20 min 和 synthetic_blank_matrix 的规划设置下，检验样品与试剂空白的仪器定义响应差是否非零；这里没有任何实测响应。
Evidence: C_GOAL, Q_TEMP, Q_TIME, Q_MATRIX, A_HYPOTHESIS

## Selected parameters

```json
{
  "reaction_temperature": "30",
  "reaction_time": "20",
  "sample_matrix": "synthetic_blank_matrix"
}
```

## Falsifiable hypotheses

### H1
合成可证伪假设：若未来经确认的执行严格采用 30 degC、20 min 和 synthetic_blank_matrix，则 background_corrected_response = sample_response - blank_response 不等于 0 instrument_defined。该假设不是实测结论。
**Falsification:** 若一次满足全部预先登记记录要求的未来执行得到 background_corrected_response = 0 instrument_defined，则 H1 被该执行证伪；不得修改记录来保留假设。
Evidence: Q_TEMP, Q_TIME, Q_RESPONSE, Q_BLANK, Q_MATRIX, A_HYPOTHESIS

## Operational variables

| Role | Name | Operational definition | Measurement | Unit | Evidence |
|---|---|---|---|---|---|
| independent | reaction_temperature | 反应步骤的恒温器设定值；候选审计只允许 case 的 20 + 5n degC 有限网格。 | 执行前记录 synthetic-thermostat-T1 设定值与运行日志中的实际设定复核；本例没有执行日志。 | degC | Q_TEMP, C_TEMP_DOMAIN, C_EQ_THERMOSTAT, A_PROCEDURE |
| independent | reaction_time | 从反应步骤开始记录到响应读取准备开始的规划持续时间；只允许 case 的 10 + 10n min 网格。 | 用同一个待确认计时记录表登记开始和结束时间；本例只登记 20 min 规划值。 | min | Q_TIME, C_TIME_DOMAIN, A_PROCEDURE |
| dependent | background_corrected_response | 同一执行记录中的 sample_response 减去 reagent-only blank_response。 | synthetic-reader-R1 分别读取样品和空白并保留原始 instrument-defined 读数，再执行减法；本例不提供读数。 | instrument_defined | Q_RESPONSE, Q_BLANK, C_EQ_READER, A_RESPONSE_DIFFERENCE |
| controlled | sample_matrix | 所有规划反应均使用枚举标签 synthetic_blank_matrix，不引入其他基质。 | 在容器标识和记录表中复核基质标签；标签一致性不是实际身份认证。 | category | Q_MATRIX, C_MATRIX_DOMAIN, A_PROCEDURE |
| controlled | reagent_lot | 同一比较内固定一个合成规划试剂批次，跨批次不得直接合并响应。 | 记录实际批号、有效期和准备记录；这些信息当前未知。 | lot_identifier | C_REAGENT, A_LOT |

## Controls and excluded confounders

### CTRL_REAGENT_BLANK (reagent_only_negative_control)
分离试剂和基质产生的背景响应，避免把背景直接解释为样品响应。
Procedure: 与样品读取使用相同合成读数设置，先记录 reagent-only blank_response，再计算背景校正响应。
Confounders excluded: reagent_background, matrix_background
Evidence: Q_BLANK, Q_RESPONSE, A_PROCEDURE

### CTRL_FIXED_SETTINGS (fixed_setting_control)
固定 30 degC、20 min 和基质标签，防止执行漂移与候选网格差异混淆。
Procedure: 在反应前逐项核对设定和标签，任何偏离都停止判读并创建修订记录。
Confounders excluded: unrecorded_temperature_drift, unrecorded_duration_drift, matrix_substitution
Evidence: Q_TEMP, Q_TIME, Q_MATRIX, A_PROCEDURE

### Confounder register

| Name | Potential effect | Excluded by | Evidence |
|---|---|---|---|
| reagent_and_matrix_background | 背景可能同时进入样品与空白读数，未扣除时会造成错误解释。 | CTRL_REAGENT_BLANK | Q_BLANK, A_CONFOUNDER |
| unconfirmed_equipment_calibration | 设定值和响应读数可能因未确认校准而不可比。 | CTRL_FIXED_SETTINGS | C_EQ_THERMOSTAT, C_EQ_READER, A_CALIBRATION |
| reagent_lot_variation | 批次替换可能改变响应，因此本计划不允许无记录地混合批次。 | CTRL_FIXED_SETTINGS | C_REAGENT, A_LOT |

## Executable planning steps

| ID | Action | Resources | Parameters | Days | Exact cost | Evidence |
|---|---|---|---|---:|---:|---|
| S1_PREPARE_AND_BLANK | 标记 synthetic_blank_matrix，准备合成试剂与 reagent-only blank，记录批次并读取空白背景；无实测值时只建立空白记录模板。 | MAT_SYN_REAGENT, MAT_SYN_BLANK, EQ_SYN_READER | {"sample_matrix": "synthetic_blank_matrix"} | 0.02 | 10 | Q_BLANK, Q_MATRIX, C_C1_ITEMS, A_STEP_ALLOCATION |
| S2_CONTROLLED_REACTION | 将恒温器规划设为 30 degC，反应规划持续 20 min；开始前核对两个设定，偏离则不进入响应判读。 | EQ_SYN_THERMOSTAT, MAT_SYN_REAGENT, MAT_SYN_BLANK | {"reaction_temperature": "30", "reaction_time": "20", "sample_matrix": "synthetic_blank_matrix"} | 0.01 | 4.5 | Q_TEMP, Q_TIME, C_TEMP_DOMAIN, C_TIME_DOMAIN, C_C1_ITEMS, A_STEP_ALLOCATION |
| S3_READ_AND_EVALUATE | 记录样品响应和对应空白响应，计算 background_corrected_response，并只按预先登记的验收判据判读；本示例不生成响应数值。 | EQ_SYN_READER, MAT_SYN_BLANK | {"reaction_temperature": "30", "reaction_time": "20"} | 0.02 | 1.9 | Q_RESPONSE, Q_BLANK, C_C1_ITEMS, A_STEP_ALLOCATION |

## Equipment, materials and replaceability

### EQ_SYN_THERMOSTAT — 合成恒温器
model synthetic-thermostat-T1；case 仅声明 20–40 degC 合成设定域，实际量程和校准未确认。
Replaceability: {"alternatives": [], "constraints": "在确认实际设定准确度、校准和等效有限域前不可替代；当前没有批准替代型号。", "replaceable": false}
Evidence: C_EQ_THERMOSTAT, C_TEMP_DOMAIN, A_CALIBRATION

### EQ_SYN_READER — 合成响应读数器
model synthetic-reader-R1；仅提供 instrument-defined 响应，未提供校准证书或真实量程。
Replaceability: {"alternatives": [], "constraints": "替代设备必须重新定义单位、空白比较和验收尺度并经方法负责人确认。", "replaceable": false}
Evidence: C_EQ_READER, Q_RESPONSE, A_CALIBRATION

### MAT_SYN_REAGENT — 合成显色试剂
synthetic planning lot；没有真实组成、危害、库存或有效期声明。
Replaceability: {"alternatives": [], "constraints": "批次或试剂替换需重做空白比较并记录变更；真实安全性必须另审。", "replaceable": false}
Evidence: C_REAGENT, A_LOT

### MAT_SYN_BLANK — 合成空白基质
synthetic reagent-only blank matrix，枚举标签 synthetic_blank_matrix；没有实测空白值。
Replaceability: {"alternatives": [], "constraints": "替代基质会改变受控变量，必须作为新计划版本重新验证。", "replaceable": false}
Evidence: C_BLANK, Q_MATRIX, Q_BLANK, A_PROCEDURE

## Acceptance criteria

- **AC_RESPONSE_DIFFERENCE** `background_corrected_response != 0 instrument_defined`; measurement/review: 由同次 sample_response - blank_response 得到；等于 0 时 H1 不通过。本阈值是显式合成假设，不是文献性能限值。. Evidence: Q_RESPONSE, Q_BLANK, A_HYPOTHESIS
- **AC_PARAMETER_CONFORMANCE** `all_recorded_settings_match_selected_parameters == true boolean`; measurement/review: 复核温度、时间和基质记录；任一偏离即为 false，并停止科学判读。. Evidence: C_TEMP_DOMAIN, C_TIME_DOMAIN, C_MATRIX_DOMAIN, A_PROCEDURE
- **AC_RECORD_COMPLETENESS** `required_run_log_fields_present == true boolean`; measurement/review: 检查三步 records 中列出的所有字段存在；缺字段不能声称假设得到检验。. Evidence: Q_RESPONSE, Q_BLANK, A_PROCEDURE

## Risks: observable trigger → stop → revision

### R_BACKGROUND: 空白背景记录异常或缺失，导致背景校正不可解释。
- Observable trigger: blank_response 缺失、非数值，或样品与空白没有同次对应记录。
- Stop: 立即停止 background_corrected_response 判读，不生成替代测量值。
- Revision: 在方法负责人确认后重新执行空白与配对读取，并保留原失败记录。
- Evidence: Q_BLANK, Q_RESPONSE, A_RISK

### R_SETTING_DEVIATION: 实际温度、时间或基质标签偏离有限域和选定值。
- Observable trigger: 运行记录不等于 30 degC、20 min、synthetic_blank_matrix，或任一记录缺失。
- Stop: 停止假设判读；不得把读数归入选定参数组。
- Revision: 记录偏差，确认设备后建立新计划版本；最近网格投影只用于候选修正建议，不证明科学等效。
- Evidence: C_TEMP_DOMAIN, C_TIME_DOMAIN, C_MATRIX_DOMAIN, A_RISK

### R_RESOURCE_OR_SAFETY: 真实资源、价格、日程、校准或安全条件与合成规划合同不一致。
- Observable trigger: 资源负责人或安全负责人未确认，或实际成本超过 80 SYN_CNY、串行时间超过 1 day。
- Stop: 不得执行、采购、预约或声称获批；保持计划未批准状态。
- Revision: 由负责人提供真实约束后显式改订资源与步骤；不得修改单价或隐藏天数来消除超界。
- Evidence: C_CONTRACT_DISCLAIMER, C_BUDGET, C_DEADLINE, A_RESOURCE_CONFIRMATION

## Candidate revision decisions

- **C1_ARITHMETIC_ERROR — exact_arithmetic_correction**: 保留域内参数与原单价/数量，仅把 measurement subtotal 从 1.8 改为精确 1.9，并把 total_cost 从 15 改为 16.4 SYN_CNY；这不是科学优化。 Evidence: C_C1_ITEMS, C_C1_TOTAL, C_BUDGET, C_DEADLINE
- **C2_OFF_GRID_TIE — nearest_valid_grid_repair**: 32.5 degC 离 30 和 35 均为 2.5 degC，按确定性较小值平局规则建议 30 degC；算术保持 16.4，且不声称 30 在科学上优于 35。 Evidence: C_C2_TEMP, C_TEMP_DOMAIN
- **C3_OVER_CONSTRAINTS — reject**: 精确成本 90 SYN_CNY 超预算 10，est_days=2 超期限 1 day，且 45 degC/35 min 越域。虽然机械建议可投影为 40 degC/30 min 并把申报总价改为 90，但超预算和超期限仍保留，因此拒绝候选，绝不改价或隐藏违规。 Evidence: C_C3_PARAMETERS, C_C3_ITEMS, C_C3_TOTAL, C_C3_DAYS, C_BUDGET, C_DEADLINE

## Uncertainty and confirmation

- synthetic_fixture: 所有方法、单位、资源、成本和时长均为 SMALL SYNTHETIC EXAMPLE；没有真实测量、效应、性能分数或基准比较。
- scientific_validity: 非零响应假设、背景校正公式与验收判据需要方法负责人确认；编译通过不证明科学有效性。
- time_and_cost: 16.4 SYN_CNY 与 0.05 day 是精确规划算术，不是真实报价、预约或含排队的日历承诺。
- repair_scope: 最近网格只是距离最小的有限域投影，平局选较小值；不表示科学优越性，也不解决预算或期限冲突。
- **CI_METHOD (synthetic_method_owner)**: 确认假设、背景校正公式、变量操作定义、控制、SOP 和验收判据。 — 材料未提供真实方法性能或完整 SOP。
- **CI_RESOURCE (synthetic_resource_owner)**: 确认真实设备、校准、批次、库存、价格、日程、逐步成本与时长。 — 合成合同不是报价、预约或资源批准。
- **CI_SAFETY (synthetic_safety_owner)**: 确认任何现实执行前的危害、防护、废物、伦理和异常停止边界。 — 本 Skill 不替代安全或伦理审查。

## Change log

- **author_grounded_plan**: 建立五个可定位材料引文、18 个 case 指针及九项显式假设；未把 case/task 当作外部科学证据。
- **revise_candidates**: C1 仅精确算术修正；C2 采用等距平局较小网格值；C3 保留越域/90 成本/2 day 违规并拒绝。
- **bind_revised_plan**: 选择 30 degC、20 min、synthetic_blank_matrix，三步串行精确合计 16.4 SYN_CNY 与 0.05 day。
