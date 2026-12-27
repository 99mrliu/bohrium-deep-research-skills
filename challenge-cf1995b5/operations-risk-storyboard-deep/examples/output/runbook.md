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

## Parameter decisions and rationale

| Parameter | Selected | Unit | Basis | Rationale | Alternatives | Tradeoff | Failure mode | Evidence |
|---|---|---|---|---|---|---|---|---|
| temperature_C | 20 | degree_C | source_backed | CAND-B states 20 degree_C, which lies on the canonical 15 + n*5 grid; the synthetic material supplies no evidence that another allowed value performs better. | ["15 degree_C", "25 degree_C"] | 15 and 25 remain domain-valid but have no supplied synthetic performance evidence; changing temperature would require a new validated procedure. | An off-grid or out-of-range value invalidates the plan; a domain-valid change can still invalidate method comparability. | ["EV-CASE-DOMAINS", "EV-CASE-CAND-B"] |
| matrix | buffer_B | category | source_backed | CAND-B selects buffer_B from the canonical enum and its line items include synthetic buffer; this is a traceable planning choice, not proof of assay superiority. | ["buffer_A"] | buffer_A is allowed and used by CAND-A, but switching matrix may change background, compatibility and cost; no head-to-head synthetic evidence is supplied. | An unlisted matrix is invalid; a listed substitute can still introduce unmeasured matrix effects. | ["EV-CASE-DOMAINS", "EV-CASE-CAND-B"] |
| replicates | 3 | count | source_backed | CAND-B uses 3 replicates, within the canonical 2..6 range, providing one more replicate than CAND-A while remaining inside the authored synthetic budget and schedule. | ["2 replicates", "4 replicates", "6 replicates"] | More replicates may improve precision but increase consumable use and reader occupancy; the example does not claim a power calculation. | Too few replicates can make the comparison uninterpretable; too many can exceed inventory, budget or reader capacity. | ["EV-CASE-DOMAINS", "EV-CASE-CAND-B"] |

## Evidence ledger

| Evidence | Source | Locator | Exact quote | Claims | Limitations |
|---|---|---|---|---|---|
| EV-CASE-GOAL | examples/case.json | {"json_pointer": "/research_goal"} | Synthetic demonstration of planning a two-condition measurement with controls and resource disruptions; no real experiment is represented. | ["H1", "V-TREAT", "V-BATCH", "CTRL-BLANK"] | Invented planning scenario; not a scientific protocol or result. |
| EV-CASE-DOMAINS | examples/case.json | {"json_pointer": "/parameter_domains"} | "temperature_C" | ["PD:temperature_C", "PD:matrix", "PD:replicates"] | Defines allowed values only; does not establish an optimal scientific setting. |
| EV-CASE-CAND-B | examples/case.json | {"json_pointer": "/candidate_plans/1"} | "CAND-B" | ["PD:temperature_C", "PD:matrix", "PD:replicates", "PREP-CONTROL", "PREP-TREATED"] | Candidate values are audited inputs, not automatic scientific authorization. |
| EV-CASE-RESOURCES | examples/case.json | {"json_pointer": "/resource_contract"} | "EQ-READ" | ["READ-CONTROL", "READ-TREATED", "RISK-DOWNTIME"] | Prospective planning contract; not a real reservation, quote or stock count. |
| EV-NOTES-DEFINITIONS | examples/materials/synthetic_notes.txt | {"line_end": 3, "line_start": 3} | The signal_index is an invented unitless planning observable, not a measured biological, chemical or physical endpoint. | ["H1", "V-SIGNAL", "ACC-SIGNAL"] | Definition-only synthetic note; no measured endpoint exists. |
| EV-NOTES-SYNTH | examples/materials/synthetic_notes.txt | {"line_end": 3, "line_start": 3} | Durations and costs are authored synthetic values. | ["RISK-READER", "PREP-CONTROL", "PREP-TREATED", "CONDITION-CONTROL", "CONDITION-TREATED", "READ-CONTROL", "READ-TREATED", "QC-PREP", "ANALYZE", "REPORT"] | Durations and costs demonstrate software behavior only. |
| EV-NOTES-SCHED | examples/materials/synthetic_notes.txt | {"line_end": 3, "line_start": 3} | EQ-READ first becomes available at relative minute 120. | ["READ-CONTROL", "READ-TREATED", "RISK-DOWNTIME"] | Relative-minute calendar constructed for the example. |
| EV-TASK-REQ | examples/task.md | {"line_end": 3, "line_start": 3} | Show equipment/operator exclusivity, relative-time availability and booking windows, a dependency handoff, exact incremental cost, and a prospective EQ-READ downtime scenario. | ["V-OPERATOR", "CTRL-BALANCED", "ACC-QC", "PREP-CONTROL", "PREP-TREATED", "CONDITION-CONTROL", "CONDITION-TREATED", "READ-CONTROL", "READ-TREATED", "QC-PREP", "ANALYZE", "REPORT"] | Task requirement, not experimental evidence. |

## Consumable inventory

| Resource | Available | Unit | Reorder point | Lead time | Confirmation | Evidence |
|---|---|---|---|---|---|---|
| MAT-SYNTHETIC-KIT | 2 | synthetic_kit | 1 | 0 | synthetic | ["EV-CASE-RESOURCES"] |

## Resources and provenance

| ID | Kind | Name/model | Origin | Availability (relative min) | Booking slots |
|---|---|---|---|---|---|
| EQ-PREP | equipment | {"model": "SYNTHETIC-NO-REAL-MODEL", "name": "Synthetic preparation station"} | {"label": "synthetic_contract_planning_only", "origin": "resource_contract", "source_ref": "$.resource_contract.equipment[0]"} | [[0, 720]] | [[0, 180], [240, 720]] |
| EQ-READ | equipment | {"model": "SYNTHETIC-NO-REAL-MODEL", "name": "Synthetic reader"} | {"label": "synthetic_contract_planning_only", "origin": "resource_contract", "source_ref": "$.resource_contract.equipment[1]"} | [[120, 720]] | [[120, 240], [300, 720]] |
| OP-A | operator | {"model": null, "name": "Synthetic operator role A"} | {"label": "synthetic_contract_planning_only", "origin": "resource_contract", "source_ref": "$.resource_contract.resources[0]"} | [[0, 720]] | [] |
| OP-B | operator | {"model": null, "name": "Synthetic operator role B"} | {"label": "synthetic_contract_planning_only", "origin": "resource_contract", "source_ref": "$.resource_contract.resources[1]"} | [[0, 720]] | [] |
| MAT-SYNTHETIC-KIT | reagent | {"model": null, "name": "Synthetic planning kit"} | {"label": "synthetic_contract_planning_only", "origin": "resource_contract", "source_ref": "$.resource_contract.reagents[0]"} | [] | [] |

## DAG tasks: parameters, records, cost and handoffs

### PREP-CONTROL: Prepare synthetic control
- Dependencies: []; duration: **60 min**; mode: working
- Equipment/operator: EQ-PREP / OP-A
- Incremental cost: **20.00**; parameters: {"matrix": "buffer_A", "replicates": 3, "source": "synthetic CAND-B domain", "temperature_C": "20"}
- Owner role: preparation operator; duration basis: 60 minutes is an authored synthetic value, not derived from est_days.; evidence: ["EV-NOTES-SYNTH", "EV-TASK-REQ", "EV-CASE-CAND-B"]
- Preconditions: ["Synthetic kit and preparation station are available.", "Control identity and CAND-B parameter record are present."]
- Ordered procedure: ["Verify control label and kit unit.", "Record temperature_C=20, matrix=buffer_A and replicates=3.", "Capture preparation and blank-control identifiers."]
- Safety controls: ["No unlabeled synthetic control is released.", "Stop on identity or kit-unit mismatch."]; postconditions: ["Control preparation record and blank identifier exist.", "Handoff record is accepted by CONDITION-CONTROL and QC-PREP."]
- Consumables: [{"quantity": "1", "resource_id": "MAT-SYNTHETIC-KIT", "unit": "synthetic_kit"}]
- Records: ["synthetic_prep_log_control", "synthetic_blank_control_id"]
- Handoff after task: 0 min; metadata: {"acceptance": "synthetic record id present", "artifact": "control_preparation_record", "recipient": "CONDITION-CONTROL and QC-PREP"}

### PREP-TREATED: Prepare synthetic treated condition
- Dependencies: []; duration: **60 min**; mode: working
- Equipment/operator: EQ-PREP / OP-A
- Incremental cost: **25.00**; parameters: {"matrix": "buffer_B", "replicates": 3, "source": "synthetic CAND-B domain", "temperature_C": "20"}
- Owner role: preparation operator; duration basis: 60 minutes is an authored synthetic value, not derived from est_days.; evidence: ["EV-NOTES-SYNTH", "EV-TASK-REQ", "EV-CASE-CAND-B"]
- Preconditions: ["Synthetic kit and preparation station are available.", "Treated identity and CAND-B parameter record are present."]
- Ordered procedure: ["Verify treated label and kit unit.", "Record temperature_C=20, matrix=buffer_B and replicates=3.", "Capture treated preparation identifier."]
- Safety controls: ["No unlabeled synthetic treated sample is released.", "Stop on identity or kit-unit mismatch."]; postconditions: ["Treated preparation record exists.", "Handoff record is accepted by CONDITION-TREATED."]
- Consumables: [{"quantity": "1", "resource_id": "MAT-SYNTHETIC-KIT", "unit": "synthetic_kit"}]
- Records: ["synthetic_prep_log_treated"]
- Handoff after task: 0 min; metadata: {"acceptance": "synthetic record id present", "artifact": "treated_preparation_record", "recipient": "CONDITION-TREATED"}

### CONDITION-CONTROL: Unattended synthetic control conditioning
- Dependencies: ["PREP-CONTROL"]; duration: **30 min**; mode: elapsed
- Equipment/operator: — / —
- Incremental cost: **3.00**; parameters: {"mode": "continuous_elapsed", "source": "synthetic authored assumption", "temperature_C": "20"}
- Owner role: unattended process owner; duration basis: 30 minutes is an authored synthetic elapsed duration.; evidence: ["EV-NOTES-SYNTH", "EV-TASK-REQ"]
- Preconditions: ["PREP-CONTROL record is accepted.", "Continuous elapsed mode is appropriate for the synthetic process."]
- Ordered procedure: ["Start the synthetic conditioning timer.", "Log start/end and any interruption.", "Close the conditioning record."]
- Safety controls: ["Do not convert an interrupted elapsed process into a working-window process.", "Escalate any unlogged interruption."]; postconditions: ["Closed conditioning log exists.", "READ-CONTROL can verify the record identifier."]
- Consumables: []
- Records: ["synthetic_conditioning_log_control"]
- Handoff after task: 0 min; metadata: {"acceptance": "synthetic elapsed log closed", "artifact": "conditioned_control_record", "recipient": "READ-CONTROL"}

### CONDITION-TREATED: Unattended synthetic treated conditioning
- Dependencies: ["PREP-TREATED"]; duration: **30 min**; mode: elapsed
- Equipment/operator: — / —
- Incremental cost: **3.00**; parameters: {"mode": "continuous_elapsed", "source": "synthetic authored assumption", "temperature_C": "20"}
- Owner role: unattended process owner; duration basis: 30 minutes is an authored synthetic elapsed duration.; evidence: ["EV-NOTES-SYNTH", "EV-TASK-REQ"]
- Preconditions: ["PREP-TREATED record is accepted.", "Continuous elapsed mode is appropriate for the synthetic process."]
- Ordered procedure: ["Start the synthetic conditioning timer.", "Log start/end and any interruption.", "Close the conditioning record."]
- Safety controls: ["Do not convert an interrupted elapsed process into a working-window process.", "Escalate any unlogged interruption."]; postconditions: ["Closed conditioning log exists.", "READ-TREATED can verify the record identifier."]
- Consumables: []
- Records: ["synthetic_conditioning_log_treated"]
- Handoff after task: 0 min; metadata: {"acceptance": "synthetic elapsed log closed", "artifact": "conditioned_treated_record", "recipient": "READ-TREATED"}

### READ-CONTROL: Read synthetic control
- Dependencies: ["CONDITION-CONTROL"]; duration: **90 min**; mode: working
- Equipment/operator: EQ-READ / OP-B
- Incremental cost: **45.00**; parameters: {"reader_setting": "SYNTHETIC-SETTING-1", "signal_variable": "V-SIGNAL", "source": "synthetic authored assumption"}
- Owner role: reader operator; duration basis: 90 minutes is an authored synthetic reader occupancy.; evidence: ["EV-NOTES-SYNTH", "EV-TASK-REQ", "EV-NOTES-SCHED", "EV-CASE-RESOURCES"]
- Preconditions: ["CONDITION-CONTROL log is closed.", "EQ-READ and OP-B are inside their relative calendars."]
- Ordered procedure: ["Verify control identity and reader setting.", "Acquire the synthetic control signal and reader QC flag.", "Export raw control output and QC record."]
- Safety controls: ["Stop if reader QC is absent or not PASS.", "Do not release an incomplete signal table."]; postconditions: ["Control signal and reader QC records exist.", "ANALYZE receives a complete control table."]
- Consumables: []
- Records: ["synthetic_signal_control", "synthetic_reader_qc_control"]
- Handoff after task: 0 min; metadata: {"acceptance": "synthetic QC field present", "artifact": "control_signal_table", "recipient": "ANALYZE"}

### READ-TREATED: Read synthetic treated condition
- Dependencies: ["CONDITION-TREATED"]; duration: **90 min**; mode: working
- Equipment/operator: EQ-READ / OP-B
- Incremental cost: **45.00**; parameters: {"reader_setting": "SYNTHETIC-SETTING-1", "signal_variable": "V-SIGNAL", "source": "synthetic authored assumption"}
- Owner role: reader operator; duration basis: 90 minutes is an authored synthetic reader occupancy.; evidence: ["EV-NOTES-SYNTH", "EV-TASK-REQ", "EV-NOTES-SCHED", "EV-CASE-RESOURCES"]
- Preconditions: ["CONDITION-TREATED log is closed.", "EQ-READ and OP-B are inside their relative calendars."]
- Ordered procedure: ["Verify treated identity and reader setting.", "Acquire the synthetic treated signal and reader QC flag.", "Export raw treated output and QC record."]
- Safety controls: ["Stop if reader QC is absent or not PASS.", "Do not release an incomplete signal table."]; postconditions: ["Treated signal and reader QC records exist.", "ANALYZE receives a complete treated table."]
- Consumables: []
- Records: ["synthetic_signal_treated", "synthetic_reader_qc_treated"]
- Handoff after task: 0 min; metadata: {"acceptance": "synthetic QC field present", "artifact": "treated_signal_table", "recipient": "ANALYZE"}

### QC-PREP: Synthetic preparation QC branch
- Dependencies: ["PREP-CONTROL"]; duration: **60 min**; mode: working
- Equipment/operator: EQ-PREP / OP-A
- Incremental cost: **12.00**; parameters: {"confounders": ["V-BATCH", "V-OPERATOR"], "qc_type": "synthetic blank and operator record check"}
- Owner role: preparation QC owner; duration basis: 60 minutes is an authored synthetic QC occupancy.; evidence: ["EV-NOTES-SYNTH", "EV-TASK-REQ"]
- Preconditions: ["PREP-CONTROL record exists.", "QC checklist and operator assignment are available."]
- Ordered procedure: ["Check blank-control and batch-drift records.", "Check operator assignment consistency.", "Emit PASS or REVIEW with reasons."]
- Safety controls: ["Do not mark PASS when a required record is missing.", "Escalate REVIEW before analysis release."]; postconditions: ["Preparation QC flag and batch-drift check exist.", "ANALYZE can trace the QC decision."]
- Consumables: []
- Records: ["synthetic_prep_qc_flag", "synthetic_batch_drift_check"]
- Handoff after task: 0 min; metadata: {"acceptance": "synthetic flag is PASS or REVIEW", "artifact": "prep_qc_decision_record", "recipient": "ANALYZE"}

### ANALYZE: Join synthetic outputs
- Dependencies: ["READ-CONTROL", "READ-TREATED", "QC-PREP"]; duration: **45 min**; mode: working
- Equipment/operator: — / OP-A
- Incremental cost: **18.00**; parameters: {"contrast": "treated_minus_control", "hypothesis": "H1", "missing_data_rule": "stop and mark incomplete"}
- Owner role: analysis owner; duration basis: 45 minutes is an authored synthetic analysis duration.; evidence: ["EV-NOTES-SYNTH", "EV-TASK-REQ"]
- Preconditions: ["Both reader tables and QC-PREP are complete.", "Contrast and missing-data rule are prespecified."]
- Ordered procedure: ["Join control and treated records.", "Compute the synthetic treated-minus-control contrast.", "Record missingness and QC review outcome."]
- Safety controls: ["Stop on missing or unreviewed QC data.", "Do not impute or fabricate synthetic values."]; postconditions: ["Analysis table and missingness log exist.", "Reviewed table is ready for the 15-minute report handoff."]
- Consumables: []
- Records: ["synthetic_analysis_table", "synthetic_missingness_log"]
- Handoff after task: 15 min; metadata: {"acceptance": "synthetic QC flag reviewed before report release", "artifact": "reviewed_synthetic_analysis_table", "recipient": "REPORT"}

### REPORT: Write synthetic run summary
- Dependencies: ["ANALYZE"]; duration: **30 min**; mode: working
- Equipment/operator: — / OP-B
- Incremental cost: **5.00**; parameters: {"output_record": "synthetic_run_summary", "source": "synthetic authored assumption"}
- Owner role: report owner; duration basis: 30 minutes is an authored synthetic reporting duration.; evidence: ["EV-NOTES-SYNTH", "EV-TASK-REQ"]
- Preconditions: ["ANALYZE handoff and QC review are accepted.", "All required task record identifiers are present."]
- Ordered procedure: ["Summarize schedule, records and limitations.", "List open confirmations and changes.", "Release the synthetic run summary."]
- Safety controls: ["Do not release a complete-looking report with missing records.", "Keep synthetic boundaries explicit."]; postconditions: ["Final synthetic run summary exists.", "All task record identifiers are traceable."]
- Consumables: []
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

## Uncertainty and confirmations

- Uncertainty: {"item": "All scientific-sounding values and signal_index behavior are invented for software demonstration only.", "status": "synthetic_boundary"}
- Uncertainty: {"item": "Task durations are authored synthetic assumptions, not estimates derived from candidate est_days.", "status": "synthetic_boundary"}
- Uncertainty: {"item": "Parameter choices are traceable to synthetic candidate/domain evidence but are not claimed optimal; real use requires scientific confirmation.", "status": "open"}
- Uncertainty: {"item": "Consumable stock is synthetic planning data and must be physically confirmed before execution.", "status": "open"}
- Confirmation: {"item": "A real execution would require resource-owner, scientific, safety and ethics review as applicable.", "reason": "This example is synthetic planning only.", "status": "open"}

## Change log

| Version/time | Change |
|---|---|
| synthetic-v1 | Authored nine-task DAG with shared EQ-PREP/EQ-READ and OP-A/OP-B, reader availability/booking gaps, a 15-minute analysis-to-report handoff, and reader downtime. |
| synthetic-v2-deep | Added executable task procedures, parameter rationale, exact evidence backlinks, consumable inventory, risk ownership and deterministic optimization probes. |

## Sources

| Path | Kind/status | SHA-256 |
|---|---|---|
| examples/case.json | case_json/read | d6dd6ac89ec3cba17e14f62a980fb4f4f320b4417b6bc51aaa215c87d4c437c9 |
| examples/task.md | task_markdown/read | fc9f4bcb7498fee71dc145f48bd68c54e3ab33ec465e57d8e04f8f8abc0560c9 |
| examples/materials/synthetic_notes.txt | txt/text_read | 77b9b907f4338b149d840f17e697de5b087199a5369e921ca0e02c157e9c0bfa |
