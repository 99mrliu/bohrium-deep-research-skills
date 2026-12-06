# Evidence admission matrix

> SMALL SYNTHETIC EXAMPLE — not an organizer result

Only verified normalized-whitespace material quotes, verified case JSON pointers, or explicitly labeled assumptions are admitted. Case/task inputs are not external scientific evidence.

| ID | Type | Claim | Source / pointer | Admission | Locator |
|---|---|---|---|---|---|
| Q_TEMP | material_quote | 合成方法说明明确给出 30 degC 的反应温度规划设置。 | synthetic_methods_note.md | verified | {"line_end": 5, "line_start": 5, "normalized_end": 256, "normalized_start": 146, "page_end_if_formfeed_delimited": 1, "page_start_if_formfeed_delimited": 1, "raw_end": 258, "raw_start": 148, "raw_verbatim_excerpt": "Synthetic planning sentence S1: For this synthetic exercise only, the reaction temperature setting is 30 degC."} |
| Q_TIME | material_quote | 合成方法说明明确给出 20 min 的反应持续时间规划设置。 | synthetic_methods_note.md | verified | {"line_end": 7, "line_start": 7, "normalized_end": 355, "normalized_start": 257, "page_end_if_formfeed_delimited": 1, "page_start_if_formfeed_delimited": 1, "raw_end": 358, "raw_start": 260, "raw_verbatim_excerpt": "Synthetic planning sentence S2: For this synthetic exercise only, the reaction duration is 20 min."} |
| Q_RESPONSE | material_quote | 响应单位为 instrument-defined，且材料明确未提供实测响应。 | synthetic_methods_note.md | verified | {"line_end": 9, "line_start": 9, "normalized_end": 485, "normalized_start": 356, "page_end_if_formfeed_delimited": 1, "page_start_if_formfeed_delimited": 1, "raw_end": 489, "raw_start": 360, "raw_verbatim_excerpt": "Synthetic planning sentence S3: The synthetic response is recorded in instrument-defined units; no measured response is supplied."} |
| Q_BLANK | material_quote | 合成设计包括 reagent-only blank 以检查背景信号。 | synthetic_methods_note.md | verified | {"line_end": 11, "line_start": 11, "normalized_end": 603, "normalized_start": 486, "page_end_if_formfeed_delimited": 1, "page_start_if_formfeed_delimited": 1, "raw_end": 608, "raw_start": 491, "raw_verbatim_excerpt": "Synthetic planning sentence S4: A reagent-only blank is included to check background signal in this synthetic design."} |
| Q_MATRIX | material_quote | 合成样品基质标签为 synthetic_blank_matrix。 | synthetic_methods_note.md | verified | {"line_end": 13, "line_start": 13, "normalized_end": 696, "normalized_start": 604, "page_end_if_formfeed_delimited": 1, "page_start_if_formfeed_delimited": 1, "raw_end": 702, "raw_start": 610, "raw_verbatim_excerpt": "Synthetic planning sentence S5: The synthetic sample matrix label is synthetic_blank_matrix."} |
| C_GOAL | case_json_pointer | 研究目标来自合成 case；这是任务合同定位而不是外部科学证明。 | /research_goal | verified expected value | /research_goal |
| C_TEMP_DOMAIN | case_json_pointer | 温度的规范有限域为 20–40 degC、步长 5。 | /parameter_domains/reaction_temperature | verified expected value | /parameter_domains/reaction_temperature |
| C_TIME_DOMAIN | case_json_pointer | 时间的规范有限域为 10–30 min、步长 10。 | /parameter_domains/reaction_time | verified expected value | /parameter_domains/reaction_time |
| C_MATRIX_DOMAIN | case_json_pointer | 基质枚举仅含 synthetic_blank_matrix。 | /parameter_domains/sample_matrix | verified expected value | /parameter_domains/sample_matrix |
| C_BUDGET | case_json_pointer | 合成规划预算上限为 80 SYN_CNY。 | /resource_contract/budget_cap | verified expected value | /resource_contract/budget_cap |
| C_DEADLINE | case_json_pointer | 合成规划期限为 1 day。 | /resource_contract/deadline_days | verified expected value | /resource_contract/deadline_days |
| C_CONTRACT_DISCLAIMER | case_json_pointer | 资源合同只是前瞻性规划信息，不是真实报价、预约、库存确认或安全批准。 | /resource_contract/disclaimer | verified expected value | /resource_contract/disclaimer |
| C_EQ_THERMOSTAT | case_json_pointer | 恒温器的合成型号和校准未知状态来自资源合同。 | /resource_contract/equipment/0 | verified expected value | /resource_contract/equipment/0 |
| C_EQ_READER | case_json_pointer | 读数器的合成型号和校准材料缺口来自资源合同。 | /resource_contract/equipment/1 | verified expected value | /resource_contract/equipment/1 |
| C_REAGENT | case_json_pointer | 试剂是合成规划批次，真实组成、危害和可用性未给出。 | /resource_contract/reagents/0 | verified expected value | /resource_contract/reagents/0 |
| C_BLANK | case_json_pointer | 空白基质的合成规格和未测量状态来自资源合同。 | /resource_contract/reagents/1 | verified expected value | /resource_contract/reagents/1 |
| C_C1_ITEMS | case_json_pointer | C1 的原始成本条目包含 1.9×1 被申报为 1.8 的算术错误，修订计划采用精确乘积而不改单价或数量。 | /candidate_plans/0/cost_items | verified expected value | /candidate_plans/0/cost_items |
| C_C1_TOTAL | case_json_pointer | C1 原始申报总成本为 15 SYN_CNY，精确重算应保留审计差异。 | /candidate_plans/0/total_cost | verified expected value | /candidate_plans/0/total_cost |
| C_C2_TEMP | case_json_pointer | C2 原始温度为 32.5 degC，在 30 与 35 之间等距。 | /candidate_plans/1/parameters/reaction_temperature | verified expected value | /candidate_plans/1/parameters/reaction_temperature |
| C_C3_PARAMETERS | case_json_pointer | C3 原始温度 45 degC 与时间 35 min 均超出规范范围。 | /candidate_plans/2/parameters | verified expected value | /candidate_plans/2/parameters |
| C_C3_ITEMS | case_json_pointer | C3 原始成本条目的精确乘积之和为 90 SYN_CNY。 | /candidate_plans/2/cost_items | verified expected value | /candidate_plans/2/cost_items |
| C_C3_TOTAL | case_json_pointer | C3 原始总成本申报为 80 SYN_CNY，但不得以此掩盖 90 的精确重算超预算。 | /candidate_plans/2/total_cost | verified expected value | /candidate_plans/2/total_cost |
| C_C3_DAYS | case_json_pointer | C3 原始 est_days 为 2 day，超过 1 day 合同期限。 | /candidate_plans/2/est_days | verified expected value | /candidate_plans/2/est_days |
| A_HYPOTHESIS | explicit_assumption | 非零背景校正响应被设定为合成示例的可证伪假设与判据；没有材料证明其现实科学有效性或效应方向。 | explicit assumption | assumption; confirm via CI_METHOD | not externally verified |
| A_RESPONSE_DIFFERENCE | explicit_assumption | 样品响应减去空白响应是此合成计划的背景校正操作定义，不是经验证的通用分析方法。 | explicit assumption | assumption; confirm via CI_METHOD | not externally verified |
| A_PROCEDURE | explicit_assumption | 设定核对、记录字段、控制执行顺序和偏离停止规则是为合成执行计划新增的程序性假设。 | explicit assumption | assumption; confirm via CI_METHOD | not externally verified |
| A_STEP_ALLOCATION | explicit_assumption | 0.02、0.01、0.02 day 的步骤时长及 10、4.5、1.9 SYN_CNY 成本分配仅为合成规划口径，串行求和不是排期或报价。 | explicit assumption | assumption; confirm via CI_RESOURCE | not externally verified |
| A_CONFOUNDER | explicit_assumption | 背景被视为需要空白控制的潜在混杂，而不是已测得的影响大小。 | explicit assumption | assumption; confirm via CI_METHOD | not externally verified |
| A_CALIBRATION | explicit_assumption | 设备实际校准、量程、响应可比性和替代性均未知，执行前必须确认。 | explicit assumption | assumption; confirm via CI_RESOURCE | not externally verified |
| A_LOT | explicit_assumption | 固定试剂批次和更换后重做空白的规则是合成控制假设，现实批间效应未知。 | explicit assumption | assumption; confirm via CI_RESOURCE | not externally verified |
| A_RISK | explicit_assumption | 异常触发、停止与修订路径是保守的规划假设，并未通过故障数据验证。 | explicit assumption | assumption; confirm via CI_SAFETY | not externally verified |
| A_RESOURCE_CONFIRMATION | explicit_assumption | 真实库存、价格、预约、日历时间、安全与伦理批准均未获得。 | explicit assumption | assumption; confirm via CI_RESOURCE | not externally verified |

## Claim bindings

| Plan JSON pointer | Evidence ID | Support | Admitted |
|---|---|---|---|
| `/research_goal` | C_GOAL | case_json_pointer | True |
| `/research_goal` | Q_TEMP | material_quote | True |
| `/research_goal` | Q_TIME | material_quote | True |
| `/research_goal` | Q_MATRIX | material_quote | True |
| `/research_goal` | A_HYPOTHESIS | explicit_assumption | True |
| `/scientific_plan/hypotheses/0` | Q_TEMP | material_quote | True |
| `/scientific_plan/hypotheses/0` | Q_TIME | material_quote | True |
| `/scientific_plan/hypotheses/0` | Q_RESPONSE | material_quote | True |
| `/scientific_plan/hypotheses/0` | Q_BLANK | material_quote | True |
| `/scientific_plan/hypotheses/0` | Q_MATRIX | material_quote | True |
| `/scientific_plan/hypotheses/0` | A_HYPOTHESIS | explicit_assumption | True |
| `/scientific_plan/controls/0` | Q_BLANK | material_quote | True |
| `/scientific_plan/controls/0` | Q_RESPONSE | material_quote | True |
| `/scientific_plan/controls/0` | A_PROCEDURE | explicit_assumption | True |
| `/scientific_plan/controls/1` | Q_TEMP | material_quote | True |
| `/scientific_plan/controls/1` | Q_TIME | material_quote | True |
| `/scientific_plan/controls/1` | Q_MATRIX | material_quote | True |
| `/scientific_plan/controls/1` | A_PROCEDURE | explicit_assumption | True |
| `/scientific_plan/confounders/0` | Q_BLANK | material_quote | True |
| `/scientific_plan/confounders/0` | A_CONFOUNDER | explicit_assumption | True |
| `/scientific_plan/confounders/1` | C_EQ_THERMOSTAT | case_json_pointer | True |
| `/scientific_plan/confounders/1` | C_EQ_READER | case_json_pointer | True |
| `/scientific_plan/confounders/1` | A_CALIBRATION | explicit_assumption | True |
| `/scientific_plan/confounders/2` | C_REAGENT | case_json_pointer | True |
| `/scientific_plan/confounders/2` | A_LOT | explicit_assumption | True |
| `/scientific_plan/steps/0` | Q_BLANK | material_quote | True |
| `/scientific_plan/steps/0` | Q_MATRIX | material_quote | True |
| `/scientific_plan/steps/0` | C_C1_ITEMS | case_json_pointer | True |
| `/scientific_plan/steps/0` | A_STEP_ALLOCATION | explicit_assumption | True |
| `/scientific_plan/steps/1` | Q_TEMP | material_quote | True |
| `/scientific_plan/steps/1` | Q_TIME | material_quote | True |
| `/scientific_plan/steps/1` | C_TEMP_DOMAIN | case_json_pointer | True |
| `/scientific_plan/steps/1` | C_TIME_DOMAIN | case_json_pointer | True |
| `/scientific_plan/steps/1` | C_C1_ITEMS | case_json_pointer | True |
| `/scientific_plan/steps/1` | A_STEP_ALLOCATION | explicit_assumption | True |
| `/scientific_plan/steps/2` | Q_RESPONSE | material_quote | True |
| `/scientific_plan/steps/2` | Q_BLANK | material_quote | True |
| `/scientific_plan/steps/2` | C_C1_ITEMS | case_json_pointer | True |
| `/scientific_plan/steps/2` | A_STEP_ALLOCATION | explicit_assumption | True |
| `/scientific_plan/equipment_materials/0` | C_EQ_THERMOSTAT | case_json_pointer | True |
| `/scientific_plan/equipment_materials/0` | C_TEMP_DOMAIN | case_json_pointer | True |
| `/scientific_plan/equipment_materials/0` | A_CALIBRATION | explicit_assumption | True |
| `/scientific_plan/equipment_materials/1` | C_EQ_READER | case_json_pointer | True |
| `/scientific_plan/equipment_materials/1` | Q_RESPONSE | material_quote | True |
| `/scientific_plan/equipment_materials/1` | A_CALIBRATION | explicit_assumption | True |
| `/scientific_plan/equipment_materials/2` | C_REAGENT | case_json_pointer | True |
| `/scientific_plan/equipment_materials/2` | A_LOT | explicit_assumption | True |
| `/scientific_plan/equipment_materials/3` | C_BLANK | case_json_pointer | True |
| `/scientific_plan/equipment_materials/3` | Q_MATRIX | material_quote | True |
| `/scientific_plan/equipment_materials/3` | Q_BLANK | material_quote | True |
| `/scientific_plan/equipment_materials/3` | A_PROCEDURE | explicit_assumption | True |
| `/scientific_plan/acceptance_criteria/0` | Q_RESPONSE | material_quote | True |
| `/scientific_plan/acceptance_criteria/0` | Q_BLANK | material_quote | True |
| `/scientific_plan/acceptance_criteria/0` | A_HYPOTHESIS | explicit_assumption | True |
| `/scientific_plan/acceptance_criteria/1` | C_TEMP_DOMAIN | case_json_pointer | True |
| `/scientific_plan/acceptance_criteria/1` | C_TIME_DOMAIN | case_json_pointer | True |
| `/scientific_plan/acceptance_criteria/1` | C_MATRIX_DOMAIN | case_json_pointer | True |
| `/scientific_plan/acceptance_criteria/1` | A_PROCEDURE | explicit_assumption | True |
| `/scientific_plan/acceptance_criteria/2` | Q_RESPONSE | material_quote | True |
| `/scientific_plan/acceptance_criteria/2` | Q_BLANK | material_quote | True |
| `/scientific_plan/acceptance_criteria/2` | A_PROCEDURE | explicit_assumption | True |
| `/scientific_plan/risks/0` | Q_BLANK | material_quote | True |
| `/scientific_plan/risks/0` | Q_RESPONSE | material_quote | True |
| `/scientific_plan/risks/0` | A_RISK | explicit_assumption | True |
| `/scientific_plan/risks/1` | C_TEMP_DOMAIN | case_json_pointer | True |
| `/scientific_plan/risks/1` | C_TIME_DOMAIN | case_json_pointer | True |
| `/scientific_plan/risks/1` | C_MATRIX_DOMAIN | case_json_pointer | True |
| `/scientific_plan/risks/1` | A_RISK | explicit_assumption | True |
| `/scientific_plan/risks/2` | C_CONTRACT_DISCLAIMER | case_json_pointer | True |
| `/scientific_plan/risks/2` | C_BUDGET | case_json_pointer | True |
| `/scientific_plan/risks/2` | C_DEADLINE | case_json_pointer | True |
| `/scientific_plan/risks/2` | A_RESOURCE_CONFIRMATION | explicit_assumption | True |
| `/scientific_plan/variables/independent/0` | Q_TEMP | material_quote | True |
| `/scientific_plan/variables/independent/0` | C_TEMP_DOMAIN | case_json_pointer | True |
| `/scientific_plan/variables/independent/0` | C_EQ_THERMOSTAT | case_json_pointer | True |
| `/scientific_plan/variables/independent/0` | A_PROCEDURE | explicit_assumption | True |
| `/scientific_plan/variables/independent/1` | Q_TIME | material_quote | True |
| `/scientific_plan/variables/independent/1` | C_TIME_DOMAIN | case_json_pointer | True |
| `/scientific_plan/variables/independent/1` | A_PROCEDURE | explicit_assumption | True |
| `/scientific_plan/variables/dependent/0` | Q_RESPONSE | material_quote | True |
| `/scientific_plan/variables/dependent/0` | Q_BLANK | material_quote | True |
| `/scientific_plan/variables/dependent/0` | C_EQ_READER | case_json_pointer | True |
| `/scientific_plan/variables/dependent/0` | A_RESPONSE_DIFFERENCE | explicit_assumption | True |
| `/scientific_plan/variables/controlled/0` | Q_MATRIX | material_quote | True |
| `/scientific_plan/variables/controlled/0` | C_MATRIX_DOMAIN | case_json_pointer | True |
| `/scientific_plan/variables/controlled/0` | A_PROCEDURE | explicit_assumption | True |
| `/scientific_plan/variables/controlled/1` | C_REAGENT | case_json_pointer | True |
| `/scientific_plan/variables/controlled/1` | A_LOT | explicit_assumption | True |
| `/candidate_revision_decisions/0` | C_C1_ITEMS | case_json_pointer | True |
| `/candidate_revision_decisions/0` | C_C1_TOTAL | case_json_pointer | True |
| `/candidate_revision_decisions/0` | C_BUDGET | case_json_pointer | True |
| `/candidate_revision_decisions/0` | C_DEADLINE | case_json_pointer | True |
| `/candidate_revision_decisions/1` | C_C2_TEMP | case_json_pointer | True |
| `/candidate_revision_decisions/1` | C_TEMP_DOMAIN | case_json_pointer | True |
| `/candidate_revision_decisions/2` | C_C3_PARAMETERS | case_json_pointer | True |
| `/candidate_revision_decisions/2` | C_C3_ITEMS | case_json_pointer | True |
| `/candidate_revision_decisions/2` | C_C3_TOTAL | case_json_pointer | True |
| `/candidate_revision_decisions/2` | C_C3_DAYS | case_json_pointer | True |
| `/candidate_revision_decisions/2` | C_BUDGET | case_json_pointer | True |
| `/candidate_revision_decisions/2` | C_DEADLINE | case_json_pointer | True |
