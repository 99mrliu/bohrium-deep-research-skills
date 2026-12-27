# Executable relative-time runbook

- Case: `SYNTH-OPS-001`
- **Planning artifact only:** no real reservation, safety/ethics approval, scientific validation, or measured performance.
- Time origin: relative minute 0. `est_days` is never substituted for task durations.

## Falsifiable hypotheses

- **H1** — In this invented planning system, treated samples would have a higher synthetic signal_index than controls under identical reading parameters.
  - Falsification: The synthetic treated-minus-control signal_index difference is <= 0 or its prespecified synthetic QC criteria fail; no real-world inference is made.

## Operational variables

| ID | Role | Operational definition | Measurement | Unit | Range/enum |
|---|---|---|---|---|---|
| V-TREAT | independent | Assign synthetic preparation records to control or treated condition. | Synthetic record label | categorical | ["control", "treated"] |
| V-SIGNAL | dependent | An invented numeric reader output used only to demonstrate acceptance fields. | Synthetic reader output record | synthetic_index_unit | {"max": 100, "min": 0} |
| V-BATCH | confounder | A synthetic shift between preparation batches that could mimic a condition effect. | Control-minus-reference synthetic index | synthetic_index_unit | {"max": 100, "min": -100} |
| V-OPERATOR | confounder | A synthetic difference associated with operator role assignments. | Run sheet resource assignment and synthetic QC flag | categorical | ["OP-A", "OP-B"] |

## Controls tied to confounders

| ID | Type | Purpose | Confounders |
|---|---|---|---|
| CTRL-BLANK | blank_control | Expose synthetic background and batch drift without making a real assay claim. | ["V-BATCH"] |
| CTRL-BALANCED | procedural_control | Use recorded operator assignments to expose synthetic operator effects. | ["V-OPERATOR"] |

## Resources and provenance

| ID | Kind | Name/model | Origin | Availability (relative min) | Booking slots |
|---|---|---|---|---|---|
| EQ-PREP | equipment | {"model": "SYNTHETIC-NO-REAL-MODEL", "name": "Synthetic preparation station"} | {"label": "synthetic_contract_planning_only", "origin": "resource_contract", "source_ref": "$.resource_contract.equipment[0]"} | [[0, 720]] | [[0, 180], [240, 720]] |
| EQ-READ | equipment | {"model": "SYNTHETIC-NO-REAL-MODEL", "name": "Synthetic reader"} | {"label": "synthetic_contract_planning_only", "origin": "resource_contract", "source_ref": "$.resource_contract.equipment[1]"} | [[120, 720]] | [[120, 240], [300, 720]] |
| OP-A | operator | {"model": null, "name": "Synthetic operator role A"} | {"label": "synthetic_contract_planning_only", "origin": "resource_contract", "source_ref": "$.resource_contract.resources[0]"} | [[0, 720]] | [] |
| OP-B | operator | {"model": null, "name": "Synthetic operator role B"} | {"label": "synthetic_contract_planning_only", "origin": "resource_contract", "source_ref": "$.resource_contract.resources[1]"} | [[0, 720]] | [] |

## DAG tasks: parameters, records, cost and handoffs

### PREP-CONTROL: Prepare synthetic control
- Dependencies: []; duration: **60 min**; mode: working
- Equipment/operator: EQ-PREP / OP-A
- Procedure: ["Verify synthetic control and reagent identifiers against the input record.", "Prepare the control at 20 C in buffer_A for three synthetic replicates.", "Label and record the preparation before handoff."]
- Incremental cost: **20.00**; parameters: {"matrix": "buffer_A", "replicates": 3, "source": "synthetic CAND-B domain", "temperature_C": "20"}
- Records: ["synthetic_prep_log_control", "synthetic_blank_control_id"]
- Handoff after task: 0 min; metadata: {"acceptance": "synthetic record id present", "artifact": "control_preparation_record", "recipient": "CONDITION-CONTROL and QC-PREP"}

### PREP-TREATED: Prepare synthetic treated condition
- Dependencies: []; duration: **60 min**; mode: working
- Equipment/operator: EQ-PREP / OP-A
- Procedure: ["Verify synthetic treated condition and reagent identifiers.", "Prepare the treated condition at 20 C in buffer_B for three synthetic replicates.", "Label and record the preparation before handoff."]
- Incremental cost: **25.00**; parameters: {"matrix": "buffer_B", "replicates": 3, "source": "synthetic CAND-B domain", "temperature_C": "20"}
- Records: ["synthetic_prep_log_treated"]
- Handoff after task: 0 min; metadata: {"acceptance": "synthetic record id present", "artifact": "treated_preparation_record", "recipient": "CONDITION-TREATED"}

### CONDITION-CONTROL: Unattended synthetic control conditioning
- Dependencies: ["PREP-CONTROL"]; duration: **30 min**; mode: elapsed
- Equipment/operator: — / —
- Procedure: ["Confirm the control preparation record is accepted.", "Start continuous 30-minute synthetic conditioning and log start/end times.", "Close the conditioning record only after the full interval."]
- Incremental cost: **3.00**; parameters: {"mode": "continuous_elapsed", "source": "synthetic authored assumption", "temperature_C": "20"}
- Records: ["synthetic_conditioning_log_control"]
- Handoff after task: 0 min; metadata: {"acceptance": "synthetic elapsed log closed", "artifact": "conditioned_control_record", "recipient": "READ-CONTROL"}

### CONDITION-TREATED: Unattended synthetic treated conditioning
- Dependencies: ["PREP-TREATED"]; duration: **30 min**; mode: elapsed
- Equipment/operator: — / —
- Procedure: ["Confirm the treated preparation record is accepted.", "Start continuous 30-minute synthetic conditioning and log start/end times.", "Close the conditioning record only after the full interval."]
- Incremental cost: **3.00**; parameters: {"mode": "continuous_elapsed", "source": "synthetic authored assumption", "temperature_C": "20"}
- Records: ["synthetic_conditioning_log_treated"]
- Handoff after task: 0 min; metadata: {"acceptance": "synthetic elapsed log closed", "artifact": "conditioned_treated_record", "recipient": "READ-TREATED"}

### READ-CONTROL: Read synthetic control
- Dependencies: ["CONDITION-CONTROL"]; duration: **90 min**; mode: working
- Equipment/operator: EQ-READ / OP-B
- Procedure: ["Confirm EQ-READ and OP-B booking plus accepted conditioning record.", "Load the synthetic control and run SYNTHETIC-SETTING-1 for 90 minutes.", "Export the signal and QC records; stop on failed or absent QC."]
- Incremental cost: **45.00**; parameters: {"reader_setting": "SYNTHETIC-SETTING-1", "signal_variable": "V-SIGNAL", "source": "synthetic authored assumption"}
- Records: ["synthetic_signal_control", "synthetic_reader_qc_control"]
- Handoff after task: 0 min; metadata: {"acceptance": "synthetic QC field present", "artifact": "control_signal_table", "recipient": "ANALYZE"}

### READ-TREATED: Read synthetic treated condition
- Dependencies: ["CONDITION-TREATED"]; duration: **90 min**; mode: working
- Equipment/operator: EQ-READ / OP-B
- Procedure: ["Confirm the next EQ-READ and OP-B booking plus accepted conditioning record.", "Load the synthetic treated condition and run SYNTHETIC-SETTING-1 for 90 minutes.", "Export the signal and QC records; stop on failed or absent QC."]
- Incremental cost: **45.00**; parameters: {"reader_setting": "SYNTHETIC-SETTING-1", "signal_variable": "V-SIGNAL", "source": "synthetic authored assumption"}
- Records: ["synthetic_signal_treated", "synthetic_reader_qc_treated"]
- Handoff after task: 0 min; metadata: {"acceptance": "synthetic QC field present", "artifact": "treated_signal_table", "recipient": "ANALYZE"}

### QC-PREP: Synthetic preparation QC branch
- Dependencies: ["PREP-CONTROL"]; duration: **60 min**; mode: working
- Equipment/operator: EQ-PREP / OP-A
- Procedure: ["Check the synthetic blank and operator assignment records.", "Compare batch and operator flags with their prespecified thresholds.", "Record PASS or REVIEW and hand the decision to ANALYZE."]
- Incremental cost: **12.00**; parameters: {"confounders": ["V-BATCH", "V-OPERATOR"], "qc_type": "synthetic blank and operator record check"}
- Records: ["synthetic_prep_qc_flag", "synthetic_batch_drift_check"]
- Handoff after task: 0 min; metadata: {"acceptance": "synthetic flag is PASS or REVIEW", "artifact": "prep_qc_decision_record", "recipient": "ANALYZE"}

### ANALYZE: Join synthetic outputs
- Dependencies: ["READ-CONTROL", "READ-TREATED", "QC-PREP"]; duration: **45 min**; mode: working
- Equipment/operator: — / OP-A
- Procedure: ["Verify both signal tables and the preparation QC decision are present.", "Compute the synthetic treated-minus-control contrast with missingness logged.", "Review QC before the 15-minute handoff; mark incomplete rather than impute missing data."]
- Incremental cost: **18.00**; parameters: {"contrast": "treated_minus_control", "hypothesis": "H1", "missing_data_rule": "stop and mark incomplete"}
- Records: ["synthetic_analysis_table", "synthetic_missingness_log"]
- Handoff after task: 15 min; metadata: {"acceptance": "synthetic QC flag reviewed before report release", "artifact": "reviewed_synthetic_analysis_table", "recipient": "REPORT"}

### REPORT: Write synthetic run summary
- Dependencies: ["ANALYZE"]; duration: **30 min**; mode: working
- Equipment/operator: — / OP-B
- Procedure: ["Confirm the reviewed analysis table passed the handoff acceptance check.", "Write the synthetic run summary from recorded outputs only.", "Check all task record identifiers and list unresolved confirmations before release."]
- Incremental cost: **5.00**; parameters: {"output_record": "synthetic_run_summary", "source": "synthetic authored assumption"}
- Records: ["synthetic_final_run_summary"]
- Handoff after task: 0 min; metadata: {"acceptance": "all synthetic task record ids present", "artifact": "synthetic_summary", "recipient": "researcher"}

## Acceptance criteria

| ID | Observable | Comparator | Threshold | Unit |
|---|---|---|---|---|
| ACC-QC | synthetic reader and preparation QC flags | == | PASS | categorical |
| ACC-SIGNAL | synthetic signal_index | between | [0, 100] | synthetic_index_unit |

## Observable risks, stops and contingencies

- **RISK-READER** — trigger: Synthetic reader QC flag is absent or not PASS at READ task closeout.; **stop:** Do not release the affected synthetic signal table to ANALYZE; mark its record incomplete.; contingency: Review the synthetic reader log and author a new reviewed runbook version; no automatic retry is simulated.
- **RISK-DOWNTIME** — trigger: Resource owner declares EQ-READ unavailable for a relative-minute interval.; **stop:** Do not treat baseline booking bars as valid during the declared interval.; contingency: Compile the reader_downtime what-if and obtain a new confirmed calendar before any real action.

## Baseline schedule

Makespan **480 min**; deadline **1440 min**; exact incremental cost **176.00**; budget **200.00**.

| Task | Start | End | Equipment | Operator | Dependencies | Handoff after | Exact cost |
|---|---|---|---|---|---|---|---|
| PREP-CONTROL | 0 | 60 | EQ-PREP | OP-A | [] | 0 | 20 |
| CONDITION-CONTROL | 60 | 90 | — | — | ["PREP-CONTROL"] | 0 | 3 |
| PREP-TREATED | 60 | 120 | EQ-PREP | OP-A | [] | 0 | 25 |
| CONDITION-TREATED | 120 | 150 | — | — | ["PREP-TREATED"] | 0 | 3 |
| QC-PREP | 120 | 180 | EQ-PREP | OP-A | ["PREP-CONTROL"] | 0 | 12 |
| READ-CONTROL | 120 | 210 | EQ-READ | OP-B | ["CONDITION-CONTROL"] | 0 | 45 |
| READ-TREATED | 300 | 390 | EQ-READ | OP-B | ["CONDITION-TREATED"] | 0 | 45 |
| ANALYZE | 390 | 435 | — | OP-A | ["READ-CONTROL", "READ-TREATED", "QC-PREP"] | 15 | 18 |
| REPORT | 450 | 480 | — | OP-B | ["ANALYZE"] | 0 | 5 |

Dependency-only critical path: `{"duration_minutes": "270", "limitation": "This is the DAG critical path, not a proof of resource-constrained criticality or optimality.", "method": "dependency_only_longest_path_including_predecessor_handoff_minutes", "task_ids": ["PREP-CONTROL", "CONDITION-CONTROL", "READ-CONTROL", "ANALYZE", "REPORT"]}`
Resource-aware chain approximation: `{"label": "schedule_chain_approximation_not_true_resource_critical_path", "method": "Backtrack from makespan through the latest-ending dependency or shared-resource predecessor; deterministic tie-breaks.", "task_ids": ["PREP-CONTROL", "CONDITION-CONTROL", "READ-CONTROL", "READ-TREATED", "ANALYZE", "REPORT"]}`

## What-if scenarios

### reader_downtime
SYNTHETIC WHAT-IF: EQ-READ unavailable during [180, 240) relative minutes; not measured performance.
Makespan 570 min; cost 176.00; status complete. This is not measured performance.

## Optimization review

These are bounded review prompts derived from the current plan, not automatically applied changes or an optimality claim.

- Candidate basis: **CAND-B**. A cited candidate must exist and pass the current audit; otherwise explain the gap in uncertainty.
- Baseline constraint check: status **complete**, makespan 480 / deadline 1440 min, exact cost 176.00 / budget 200.00.
- If more margin is needed, compare only source-grounded alternatives inside canonical parameter domains; preserve controls, acceptance criteria and resource provenance, then recompile.
- First bottleneck to review: ["PREP-CONTROL", "CONDITION-CONTROL", "READ-CONTROL", "READ-TREATED", "ANALYZE", "REPORT"]. This chain is a deterministic approximation, not proof of a globally optimal schedule.
- Scenario `reader_downtime` changes makespan by 90 min. Confirm its trigger and contingency with the resource owner before adopting a revised calendar.
- Risk `RISK-READER`: verify trigger **Synthetic reader QC flag is absent or not PASS at READ task closeout.**; if met, stop and apply the authored contingency: Review the synthetic reader log and author a new reviewed runbook version; no automatic retry is simulated..
- Risk `RISK-DOWNTIME`: verify trigger **Resource owner declares EQ-READ unavailable for a relative-minute interval.**; if met, stop and apply the authored contingency: Compile the reader_downtime what-if and obtain a new confirmed calendar before any real action..
- Required confirmation before execution: {"item": "A real execution would require resource-owner, scientific, safety and ethics review as applicable.", "reason": "This example is synthetic planning only.", "status": "open"}

## Uncertainty and confirmations

- Uncertainty: {"item": "All scientific-sounding values and signal_index behavior are invented for software demonstration only.", "status": "synthetic_boundary"}
- Uncertainty: {"item": "Task durations are authored synthetic assumptions, not estimates derived from candidate est_days.", "status": "synthetic_boundary"}
- Confirmation: {"item": "A real execution would require resource-owner, scientific, safety and ethics review as applicable.", "reason": "This example is synthetic planning only.", "status": "open"}

## Change log

| Version/time | Change |
|---|---|
| synthetic-v1 | Authored nine-task DAG with shared EQ-PREP/EQ-READ and OP-A/OP-B, reader availability/booking gaps, a 15-minute analysis-to-report handoff, and reader downtime. |

## Sources

| Path | Kind/status | SHA-256 |
|---|---|---|
| examples/case.json | case_json/read | e8417448af24d98c4f2453f753c041c5e6b92694aca2219053db10e87be6f48a |
| examples/task.md | task_markdown/read | fc9f4bcb7498fee71dc145f48bd68c54e3ab33ec465e57d8e04f8f8abc0560c9 |
| examples/materials/synthetic_notes.txt | txt/text_read | 77b9b907f4338b149d840f17e697de5b087199a5369e921ca0e02c157e9c0bfa |
