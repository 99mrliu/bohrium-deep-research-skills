# Execution checklist

Planning checklist only; it is not authorization to execute. Confirm safety, ethics, resource ownership and source-backed assumptions first.

## PREP-CONTROL: Prepare synthetic control
- Owner role: preparation operator; duration basis: 60 minutes is an authored synthetic value, not derived from est_days.
- Evidence: ["EV-NOTES-SYNTH", "EV-TASK-REQ", "EV-CASE-CAND-B"]

### Preconditions
- [ ] Synthetic kit and preparation station are available.
- [ ] Control identity and CAND-B parameter record are present.

### Ordered procedure
- [ ] Step 1: Verify control label and kit unit.
- [ ] Step 2: Record temperature_C=20, matrix=buffer_A and replicates=3.
- [ ] Step 3: Capture preparation and blank-control identifiers.

### Safety controls
- [ ] No unlabeled synthetic control is released.
- [ ] Stop on identity or kit-unit mismatch.

### Postconditions and records
- [ ] Control preparation record and blank identifier exist.
- [ ] Handoff record is accepted by CONDITION-CONTROL and QC-PREP.
- [ ] Record captured: synthetic_prep_log_control
- [ ] Record captured: synthetic_blank_control_id

Handoff: 0 min; {"acceptance": "synthetic record id present", "artifact": "control_preparation_record", "recipient": "CONDITION-CONTROL and QC-PREP"}

## PREP-TREATED: Prepare synthetic treated condition
- Owner role: preparation operator; duration basis: 60 minutes is an authored synthetic value, not derived from est_days.
- Evidence: ["EV-NOTES-SYNTH", "EV-TASK-REQ", "EV-CASE-CAND-B"]

### Preconditions
- [ ] Synthetic kit and preparation station are available.
- [ ] Treated identity and CAND-B parameter record are present.

### Ordered procedure
- [ ] Step 1: Verify treated label and kit unit.
- [ ] Step 2: Record temperature_C=20, matrix=buffer_B and replicates=3.
- [ ] Step 3: Capture treated preparation identifier.

### Safety controls
- [ ] No unlabeled synthetic treated sample is released.
- [ ] Stop on identity or kit-unit mismatch.

### Postconditions and records
- [ ] Treated preparation record exists.
- [ ] Handoff record is accepted by CONDITION-TREATED.
- [ ] Record captured: synthetic_prep_log_treated

Handoff: 0 min; {"acceptance": "synthetic record id present", "artifact": "treated_preparation_record", "recipient": "CONDITION-TREATED"}

## CONDITION-CONTROL: Unattended synthetic control conditioning
- Owner role: unattended process owner; duration basis: 30 minutes is an authored synthetic elapsed duration.
- Evidence: ["EV-NOTES-SYNTH", "EV-TASK-REQ"]

### Preconditions
- [ ] PREP-CONTROL record is accepted.
- [ ] Continuous elapsed mode is appropriate for the synthetic process.

### Ordered procedure
- [ ] Step 1: Start the synthetic conditioning timer.
- [ ] Step 2: Log start/end and any interruption.
- [ ] Step 3: Close the conditioning record.

### Safety controls
- [ ] Do not convert an interrupted elapsed process into a working-window process.
- [ ] Escalate any unlogged interruption.

### Postconditions and records
- [ ] Closed conditioning log exists.
- [ ] READ-CONTROL can verify the record identifier.
- [ ] Record captured: synthetic_conditioning_log_control

Handoff: 0 min; {"acceptance": "synthetic elapsed log closed", "artifact": "conditioned_control_record", "recipient": "READ-CONTROL"}

## CONDITION-TREATED: Unattended synthetic treated conditioning
- Owner role: unattended process owner; duration basis: 30 minutes is an authored synthetic elapsed duration.
- Evidence: ["EV-NOTES-SYNTH", "EV-TASK-REQ"]

### Preconditions
- [ ] PREP-TREATED record is accepted.
- [ ] Continuous elapsed mode is appropriate for the synthetic process.

### Ordered procedure
- [ ] Step 1: Start the synthetic conditioning timer.
- [ ] Step 2: Log start/end and any interruption.
- [ ] Step 3: Close the conditioning record.

### Safety controls
- [ ] Do not convert an interrupted elapsed process into a working-window process.
- [ ] Escalate any unlogged interruption.

### Postconditions and records
- [ ] Closed conditioning log exists.
- [ ] READ-TREATED can verify the record identifier.
- [ ] Record captured: synthetic_conditioning_log_treated

Handoff: 0 min; {"acceptance": "synthetic elapsed log closed", "artifact": "conditioned_treated_record", "recipient": "READ-TREATED"}

## READ-CONTROL: Read synthetic control
- Owner role: reader operator; duration basis: 90 minutes is an authored synthetic reader occupancy.
- Evidence: ["EV-NOTES-SYNTH", "EV-TASK-REQ", "EV-NOTES-SCHED", "EV-CASE-RESOURCES"]

### Preconditions
- [ ] CONDITION-CONTROL log is closed.
- [ ] EQ-READ and OP-B are inside their relative calendars.

### Ordered procedure
- [ ] Step 1: Verify control identity and reader setting.
- [ ] Step 2: Acquire the synthetic control signal and reader QC flag.
- [ ] Step 3: Export raw control output and QC record.

### Safety controls
- [ ] Stop if reader QC is absent or not PASS.
- [ ] Do not release an incomplete signal table.

### Postconditions and records
- [ ] Control signal and reader QC records exist.
- [ ] ANALYZE receives a complete control table.
- [ ] Record captured: synthetic_signal_control
- [ ] Record captured: synthetic_reader_qc_control

Handoff: 0 min; {"acceptance": "synthetic QC field present", "artifact": "control_signal_table", "recipient": "ANALYZE"}

## READ-TREATED: Read synthetic treated condition
- Owner role: reader operator; duration basis: 90 minutes is an authored synthetic reader occupancy.
- Evidence: ["EV-NOTES-SYNTH", "EV-TASK-REQ", "EV-NOTES-SCHED", "EV-CASE-RESOURCES"]

### Preconditions
- [ ] CONDITION-TREATED log is closed.
- [ ] EQ-READ and OP-B are inside their relative calendars.

### Ordered procedure
- [ ] Step 1: Verify treated identity and reader setting.
- [ ] Step 2: Acquire the synthetic treated signal and reader QC flag.
- [ ] Step 3: Export raw treated output and QC record.

### Safety controls
- [ ] Stop if reader QC is absent or not PASS.
- [ ] Do not release an incomplete signal table.

### Postconditions and records
- [ ] Treated signal and reader QC records exist.
- [ ] ANALYZE receives a complete treated table.
- [ ] Record captured: synthetic_signal_treated
- [ ] Record captured: synthetic_reader_qc_treated

Handoff: 0 min; {"acceptance": "synthetic QC field present", "artifact": "treated_signal_table", "recipient": "ANALYZE"}

## QC-PREP: Synthetic preparation QC branch
- Owner role: preparation QC owner; duration basis: 60 minutes is an authored synthetic QC occupancy.
- Evidence: ["EV-NOTES-SYNTH", "EV-TASK-REQ"]

### Preconditions
- [ ] PREP-CONTROL record exists.
- [ ] QC checklist and operator assignment are available.

### Ordered procedure
- [ ] Step 1: Check blank-control and batch-drift records.
- [ ] Step 2: Check operator assignment consistency.
- [ ] Step 3: Emit PASS or REVIEW with reasons.

### Safety controls
- [ ] Do not mark PASS when a required record is missing.
- [ ] Escalate REVIEW before analysis release.

### Postconditions and records
- [ ] Preparation QC flag and batch-drift check exist.
- [ ] ANALYZE can trace the QC decision.
- [ ] Record captured: synthetic_prep_qc_flag
- [ ] Record captured: synthetic_batch_drift_check

Handoff: 0 min; {"acceptance": "synthetic flag is PASS or REVIEW", "artifact": "prep_qc_decision_record", "recipient": "ANALYZE"}

## ANALYZE: Join synthetic outputs
- Owner role: analysis owner; duration basis: 45 minutes is an authored synthetic analysis duration.
- Evidence: ["EV-NOTES-SYNTH", "EV-TASK-REQ"]

### Preconditions
- [ ] Both reader tables and QC-PREP are complete.
- [ ] Contrast and missing-data rule are prespecified.

### Ordered procedure
- [ ] Step 1: Join control and treated records.
- [ ] Step 2: Compute the synthetic treated-minus-control contrast.
- [ ] Step 3: Record missingness and QC review outcome.

### Safety controls
- [ ] Stop on missing or unreviewed QC data.
- [ ] Do not impute or fabricate synthetic values.

### Postconditions and records
- [ ] Analysis table and missingness log exist.
- [ ] Reviewed table is ready for the 15-minute report handoff.
- [ ] Record captured: synthetic_analysis_table
- [ ] Record captured: synthetic_missingness_log

Handoff: 15 min; {"acceptance": "synthetic QC flag reviewed before report release", "artifact": "reviewed_synthetic_analysis_table", "recipient": "REPORT"}

## REPORT: Write synthetic run summary
- Owner role: report owner; duration basis: 30 minutes is an authored synthetic reporting duration.
- Evidence: ["EV-NOTES-SYNTH", "EV-TASK-REQ"]

### Preconditions
- [ ] ANALYZE handoff and QC review are accepted.
- [ ] All required task record identifiers are present.

### Ordered procedure
- [ ] Step 1: Summarize schedule, records and limitations.
- [ ] Step 2: List open confirmations and changes.
- [ ] Step 3: Release the synthetic run summary.

### Safety controls
- [ ] Do not release a complete-looking report with missing records.
- [ ] Keep synthetic boundaries explicit.

### Postconditions and records
- [ ] Final synthetic run summary exists.
- [ ] All task record identifiers are traceable.
- [ ] Record captured: synthetic_final_run_summary

Handoff: 0 min; {"acceptance": "all synthetic task record ids present", "artifact": "synthetic_summary", "recipient": "researcher"}
