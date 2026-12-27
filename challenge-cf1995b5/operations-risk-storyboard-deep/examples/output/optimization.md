# Optimization review

Deterministic planning suggestions only. Probes are hypothetical, are not applied to the baseline, and do not establish scientific validity, safety, or global optimality.

## Constraint headroom

| Metric | Value |
|---|---|
| Deadline slack (relative minutes) | 960 |
| Budget headroom (exact) | 24 |

## Bottlenecks

| Resource | Busy minutes | Utilization | Tasks |
|---|---|---|---|
| OP-A | 225 | 0.46875 | ["ANALYZE", "PREP-CONTROL", "PREP-TREATED", "QC-PREP"] |
| OP-B | 210 | 0.4375 | ["READ-CONTROL", "READ-TREATED", "REPORT"] |
| EQ-PREP | 180 | 0.375 | ["PREP-CONTROL", "PREP-TREATED", "QC-PREP"] |
| EQ-READ | 180 | 0.375 | ["READ-CONTROL", "READ-TREATED"] |

## Hypothetical probes

- **duration_minus_10pct__READ-TREATED** — Propose a source-verified 10% duration reduction for READ-TREATED; do not apply it without a validated procedure change.
  - Probe makespan 471 min; saved 9 min; cost delta 0.
  - Risk: A shorter duration can compromise completeness, safety controls or measurement quality; the probe changes time only and does not prove scientific validity.
  - Verification: Re-author the affected task/resource/parameter with source-backed justification, rerun bootstrap and compile, and obtain the named owner’s confirmation before execution.
- **duration_minus_10pct__ANALYZE** — Propose a source-verified 10% duration reduction for ANALYZE; do not apply it without a validated procedure change.
  - Probe makespan 475.5 min; saved 4.5 min; cost delta 0.
  - Risk: A shorter duration can compromise completeness, safety controls or measurement quality; the probe changes time only and does not prove scientific validity.
  - Verification: Re-author the affected task/resource/parameter with source-backed justification, rerun bootstrap and compile, and obtain the named owner’s confirmation before execution.
- **duration_minus_10pct__REPORT** — Propose a source-verified 10% duration reduction for REPORT; do not apply it without a validated procedure change.
  - Probe makespan 477 min; saved 3 min; cost delta 0.
  - Risk: A shorter duration can compromise completeness, safety controls or measurement quality; the probe changes time only and does not prove scientific validity.
  - Verification: Re-author the affected task/resource/parameter with source-backed justification, rerun bootstrap and compile, and obtain the named owner’s confirmation before execution.

## Ranked recommendations

0. Confirm replenishment before projected stock crosses the reorder point.
   - Benefit: Prevents a consumable shortage from invalidating the run.
   - Evidence: ["EV-CASE-RESOURCES"]; verification: Record confirmed stock, unit, lot and replenishment path, then rerun compile.
1. Propose a source-verified 10% duration reduction for READ-TREATED; do not apply it without a validated procedure change.
   - Benefit: Deterministic probe saves 9 relative planning minutes.
   - Evidence: ["EV-NOTES-SYNTH", "EV-TASK-REQ", "EV-NOTES-SCHED", "EV-CASE-RESOURCES"]; verification: Re-author the affected task/resource/parameter with source-backed justification, rerun bootstrap and compile, and obtain the named owner’s confirmation before execution.
2. Propose a source-verified 10% duration reduction for ANALYZE; do not apply it without a validated procedure change.
   - Benefit: Deterministic probe saves 4.5 relative planning minutes.
   - Evidence: ["EV-NOTES-SYNTH", "EV-TASK-REQ"]; verification: Re-author the affected task/resource/parameter with source-backed justification, rerun bootstrap and compile, and obtain the named owner’s confirmation before execution.
3. Propose a source-verified 10% duration reduction for REPORT; do not apply it without a validated procedure change.
   - Benefit: Deterministic probe saves 3 relative planning minutes.
   - Evidence: ["EV-NOTES-SYNTH", "EV-TASK-REQ"]; verification: Re-author the affected task/resource/parameter with source-backed justification, rerun bootstrap and compile, and obtain the named owner’s confirmation before execution.

## Parameter tradeoffs

| Parameter | Selected | Basis | Alternatives | Tradeoff | Failure mode |
|---|---|---|---|---|---|
| temperature_C | 20 | source_backed | ["15 degree_C", "25 degree_C"] | 15 and 25 remain domain-valid but have no supplied synthetic performance evidence; changing temperature would require a new validated procedure. | An off-grid or out-of-range value invalidates the plan; a domain-valid change can still invalidate method comparability. |
| matrix | buffer_B | source_backed | ["buffer_A"] | buffer_A is allowed and used by CAND-A, but switching matrix may change background, compatibility and cost; no head-to-head synthetic evidence is supplied. | An unlisted matrix is invalid; a listed substitute can still introduce unmeasured matrix effects. |
| replicates | 3 | source_backed | ["2 replicates", "4 replicates", "6 replicates"] | More replicates may improve precision but increase consumable use and reader occupancy; the example does not claim a power calculation. | Too few replicates can make the comparison uninterpretable; too many can exceed inventory, budget or reader capacity. |

## Risk actions

- **RISK-READER** — owner reader operator; trigger Synthetic reader QC flag is absent or not PASS at READ task closeout.; stop Do not release the affected synthetic signal table to ANALYZE; mark its record incomplete.; contingency Review the synthetic reader log and author a new reviewed runbook version; no automatic retry is simulated.; escalation Stop affected analysis and request method-owner review; author a new runbook version..
- **RISK-DOWNTIME** — owner resource scheduler; trigger Resource owner declares EQ-READ unavailable for a relative-minute interval.; stop Do not treat baseline booking bars as valid during the declared interval.; contingency Compile the reader_downtime what-if and obtain a new confirmed calendar before any real action.; escalation Recompile the downtime scenario and obtain resource-owner confirmation; do not treat baseline bars as valid..
