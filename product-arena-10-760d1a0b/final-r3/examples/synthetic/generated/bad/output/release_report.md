# Graph release report

SYNTHETIC / 合成示例；不是正式案例、正式答案或科学结论。

- case_id: `SYNTHETIC-RELEASE-GATE-001`
- status: **partial**
- nodes / edges: 3 / 3
- coexisting unresolved conflicts: 1
- deferred items: 2
- change operations: 6

## Quality gates

| gate | result |
|---|---|
| contract_fields | PASS |
| nonempty_baseline_and_incoming | PASS |
| dual_source_separation | PASS |
| evidence_complete_exact | FAIL |
| dangling_edges | PASS |
| all_incoming_nodes_dispositioned | FAIL |
| stable_ids | PASS |
| at_least_3_actual_queries | PASS |
| conflicts_not_lost | PASS |
| regression_preserved | PASS |
| no_unresolved_deferrals | FAIL |
| no_runtime_errors | PASS |

## Executed query regression

| query | type | before nodes/edges | after nodes/edges | preserved |
|---|---|---:|---:|---|
| Q1_FIND_CALORX | find | 1/0 | 1/0 | True |
| Q2_NEIGHBORS_CALORX | neighbors | 3/2 | 3/3 | True |
| Q3_PATH_SAMPLE_PROPERTY | path | 3/2 | 3/3 | True |
| Q4_NEW_SAMPLE_EVIDENCE | evidence | 0/0 | 0/0 | True |

Q4_NEW_SAMPLE_EVIDENCE before zero/limit explanation: Requested node is absent (allowed for a new-node baseline query).

Q4_NEW_SAMPLE_EVIDENCE after zero/limit explanation: Requested node is absent.

## Release boundary

Different source-specific values, samples, and conditions remain separate assertions. Conflicts coexist and are not resolved by majority vote.
Deferred or rejected merges do not create nodes or dangling edges. Inspect quality_gates.json and change_log.json before publishing.
