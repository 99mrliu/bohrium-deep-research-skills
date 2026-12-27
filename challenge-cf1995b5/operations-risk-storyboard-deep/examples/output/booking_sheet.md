# Booking sheet — relative planning minutes only

**Not a reservation.** Times are minute offsets from a chosen planning origin. Confirm actual calendars and safety/resource ownership separately.

## Resource calendars

| Resource | Kind | Origin | Availability | Bookable slots |
|---|---|---|---|---|
| EQ-PREP | equipment | resource_contract | [[0, 720]] | [[0, 180], [240, 720]] |
| EQ-READ | equipment | resource_contract | [[120, 720]] | [[120, 240], [300, 720]] |
| OP-A | operator | resource_contract | [[0, 720]] | [] |
| OP-B | operator | resource_contract | [[0, 720]] | [] |
| MAT-SYNTHETIC-KIT | reagent | resource_contract | [] | [] |

## baseline

Status: complete; makespan: 480 min.

### EQ-PREP

| Start | End | Task | Equipment | Operator | Handoff after |
|---|---|---|---|---|---|
| 0 | 60 | PREP-CONTROL | EQ-PREP | OP-A | 0 |
| 60 | 120 | PREP-TREATED | EQ-PREP | OP-A | 0 |
| 120 | 180 | QC-PREP | EQ-PREP | OP-A | 0 |

### EQ-READ

| Start | End | Task | Equipment | Operator | Handoff after |
|---|---|---|---|---|---|
| 120 | 210 | READ-CONTROL | EQ-READ | OP-B | 0 |
| 300 | 390 | READ-TREATED | EQ-READ | OP-B | 0 |

### OP-A

| Start | End | Task | Equipment | Operator | Handoff after |
|---|---|---|---|---|---|
| 0 | 60 | PREP-CONTROL | EQ-PREP | OP-A | 0 |
| 60 | 120 | PREP-TREATED | EQ-PREP | OP-A | 0 |
| 120 | 180 | QC-PREP | EQ-PREP | OP-A | 0 |
| 390 | 435 | ANALYZE | — | OP-A | 15 |

### OP-B

| Start | End | Task | Equipment | Operator | Handoff after |
|---|---|---|---|---|---|
| 120 | 210 | READ-CONTROL | EQ-READ | OP-B | 0 |
| 300 | 390 | READ-TREATED | EQ-READ | OP-B | 0 |
| 450 | 480 | REPORT | — | OP-B | 0 |

### Dependency handoffs

| Predecessor | Successor | Predecessor end | Handoff | Earliest release | Successor start | Metadata |
|---|---|---|---|---|---|---|
| PREP-CONTROL | CONDITION-CONTROL | 60 | 0 | 60 | 60 | {"acceptance": "synthetic record id present", "artifact": "control_preparation_record", "recipient": "CONDITION-CONTROL and QC-PREP"} |
| PREP-CONTROL | QC-PREP | 60 | 0 | 60 | 120 | {"acceptance": "synthetic record id present", "artifact": "control_preparation_record", "recipient": "CONDITION-CONTROL and QC-PREP"} |
| CONDITION-CONTROL | READ-CONTROL | 90 | 0 | 90 | 120 | {"acceptance": "synthetic elapsed log closed", "artifact": "conditioned_control_record", "recipient": "READ-CONTROL"} |
| PREP-TREATED | CONDITION-TREATED | 120 | 0 | 120 | 120 | {"acceptance": "synthetic record id present", "artifact": "treated_preparation_record", "recipient": "CONDITION-TREATED"} |
| CONDITION-TREATED | READ-TREATED | 150 | 0 | 150 | 300 | {"acceptance": "synthetic elapsed log closed", "artifact": "conditioned_treated_record", "recipient": "READ-TREATED"} |
| QC-PREP | ANALYZE | 180 | 0 | 180 | 390 | {"acceptance": "synthetic flag is PASS or REVIEW", "artifact": "prep_qc_decision_record", "recipient": "ANALYZE"} |
| READ-CONTROL | ANALYZE | 210 | 0 | 210 | 390 | {"acceptance": "synthetic QC field present", "artifact": "control_signal_table", "recipient": "ANALYZE"} |
| READ-TREATED | ANALYZE | 390 | 0 | 390 | 390 | {"acceptance": "synthetic QC field present", "artifact": "treated_signal_table", "recipient": "ANALYZE"} |
| ANALYZE | REPORT | 435 | 15 | 450 | 450 | {"acceptance": "synthetic QC flag reviewed before report release", "artifact": "reviewed_synthetic_analysis_table", "recipient": "REPORT"} |


## reader_downtime

Status: complete; makespan: 570 min.

### EQ-PREP

| Start | End | Task | Equipment | Operator | Handoff after |
|---|---|---|---|---|---|
| 0 | 60 | PREP-CONTROL | EQ-PREP | OP-A | 0 |
| 60 | 120 | PREP-TREATED | EQ-PREP | OP-A | 0 |
| 120 | 180 | QC-PREP | EQ-PREP | OP-A | 0 |

### EQ-READ

| Start | End | Task | Equipment | Operator | Handoff after |
|---|---|---|---|---|---|
| 300 | 390 | READ-CONTROL | EQ-READ | OP-B | 0 |
| 390 | 480 | READ-TREATED | EQ-READ | OP-B | 0 |

### OP-A

| Start | End | Task | Equipment | Operator | Handoff after |
|---|---|---|---|---|---|
| 0 | 60 | PREP-CONTROL | EQ-PREP | OP-A | 0 |
| 60 | 120 | PREP-TREATED | EQ-PREP | OP-A | 0 |
| 120 | 180 | QC-PREP | EQ-PREP | OP-A | 0 |
| 480 | 525 | ANALYZE | — | OP-A | 15 |

### OP-B

| Start | End | Task | Equipment | Operator | Handoff after |
|---|---|---|---|---|---|
| 300 | 390 | READ-CONTROL | EQ-READ | OP-B | 0 |
| 390 | 480 | READ-TREATED | EQ-READ | OP-B | 0 |
| 540 | 570 | REPORT | — | OP-B | 0 |

### Dependency handoffs

| Predecessor | Successor | Predecessor end | Handoff | Earliest release | Successor start | Metadata |
|---|---|---|---|---|---|---|
| PREP-CONTROL | CONDITION-CONTROL | 60 | 0 | 60 | 60 | {"acceptance": "synthetic record id present", "artifact": "control_preparation_record", "recipient": "CONDITION-CONTROL and QC-PREP"} |
| PREP-CONTROL | QC-PREP | 60 | 0 | 60 | 120 | {"acceptance": "synthetic record id present", "artifact": "control_preparation_record", "recipient": "CONDITION-CONTROL and QC-PREP"} |
| CONDITION-CONTROL | READ-CONTROL | 90 | 0 | 90 | 300 | {"acceptance": "synthetic elapsed log closed", "artifact": "conditioned_control_record", "recipient": "READ-CONTROL"} |
| PREP-TREATED | CONDITION-TREATED | 120 | 0 | 120 | 120 | {"acceptance": "synthetic record id present", "artifact": "treated_preparation_record", "recipient": "CONDITION-TREATED"} |
| CONDITION-TREATED | READ-TREATED | 150 | 0 | 150 | 390 | {"acceptance": "synthetic elapsed log closed", "artifact": "conditioned_treated_record", "recipient": "READ-TREATED"} |
| QC-PREP | ANALYZE | 180 | 0 | 180 | 480 | {"acceptance": "synthetic flag is PASS or REVIEW", "artifact": "prep_qc_decision_record", "recipient": "ANALYZE"} |
| READ-CONTROL | ANALYZE | 390 | 0 | 390 | 480 | {"acceptance": "synthetic QC field present", "artifact": "control_signal_table", "recipient": "ANALYZE"} |
| READ-TREATED | ANALYZE | 480 | 0 | 480 | 480 | {"acceptance": "synthetic QC field present", "artifact": "treated_signal_table", "recipient": "ANALYZE"} |
| ANALYZE | REPORT | 525 | 15 | 540 | 540 | {"acceptance": "synthetic QC flag reviewed before report release", "artifact": "reviewed_synthetic_analysis_table", "recipient": "REPORT"} |
