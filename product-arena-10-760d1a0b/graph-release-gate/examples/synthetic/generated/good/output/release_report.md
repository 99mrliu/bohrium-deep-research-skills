# Graph release report

SYNTHETIC / 合成示例；不是正式案例、正式答案或科学结论。

- case_id: `SYNTHETIC-RELEASE-GATE-001`
- status: **complete**
- nodes / edges: 4 / 4
- coexisting unresolved conflicts: 1
- deferred items: 0
- change operations: 6

## Quality gates

| gate | result |
|---|---|
| contract_fields | PASS |
| nonempty_baseline_and_incoming | PASS |
| dual_source_separation | PASS |
| evidence_complete_exact | PASS |
| cross_paper_decision_evidence | PASS |
| dangling_edges | PASS |
| all_incoming_nodes_dispositioned | PASS |
| stable_ids | PASS |
| at_least_3_actual_queries | PASS |
| at_least_3_evidenced_query_results | PASS |
| conflicts_not_lost | PASS |
| regression_preserved | PASS |
| no_unresolved_deferrals | PASS |
| no_runtime_errors | PASS |

## Node and edge evidence coverage

Exact evidence covers **8/8** released objects (100%) with **10** bindings.

| source | nodes | edges | evidence bindings | cited / available paragraphs | uncited paragraph IDs |
|---|---:|---:|---:|---:|---|
| SYN-PAPER-A | 3 | 2 | 5 | 3/3 | [] |
| SYN-PAPER-B | 3 | 2 | 5 | 3/3 | [] |

Cited paragraphs are an audit denominator, not a completeness target; uncited paragraphs may be irrelevant and require Agent review.

| kind | released ID | object / directed conditioned relation | exact evidence |
|---|---|---|---|
| node | B_METHOD_CALORX | CalorX | SYN-PAPER-A/A-P1: “CalorX (CX-9) is the shared protocol identifier”<br>SYN-PAPER-B/B-P1: “identifies protocol CX-9 as CalorX” |
| node | B_PROPERTY_DUCTILITY | ductility | SYN-PAPER-A/A-P2: “increased ductility in the synthetic baseline experiment”<br>SYN-PAPER-B/B-P2: “left ductility unchanged” |
| node | B_SAMPLE_ABX | ABX | SYN-PAPER-A/A-P3: “Physical sample ABX, specimen A-17” |
| node | N_4073DCB8D9AA5DAB | ABX | SYN-PAPER-B/B-P3: “different physical sample named ABX, specimen B-04” |
| edge | B_EDGE_EFFECT | B_METHOD_CALORX —reports_effect→ B_PROPERTY_DUCTILITY; conditions="CX-9 protocol at 300 K; synthetic baseline experiment"; assertion={"effect":"increased"} | SYN-PAPER-A/A-P2: “At 300 K, CalorX increased ductility” |
| edge | B_EDGE_SAMPLE_TREATMENT | B_SAMPLE_ABX —treated_with→ B_METHOD_CALORX; conditions="specimen A-17 at 300 K"; assertion={"treatment":"CalorX"} | SYN-PAPER-A/A-P3: “specimen A-17, received CalorX at 300 K” |
| edge | N_34A9CE1B5AD65DB4 | N_4073DCB8D9AA5DAB —treated_with→ B_METHOD_CALORX; conditions="specimen B-04 at 300 K"; assertion={"treatment":"CalorX"} | SYN-PAPER-B/B-P3: “specimen B-04, received CalorX at 300 K” |
| edge | N_9552EDB2877F0420 | B_METHOD_CALORX —reports_effect→ B_PROPERTY_DUCTILITY; conditions="CX-9 protocol at 300 K; synthetic secondary experiment"; assertion={"effect":"unchanged"} | SYN-PAPER-B/B-P2: “At 300 K, CalorX left ductility unchanged” |

## Cross-paper merge and keep_distinct decisions

| incoming object and source attributes | baseline comparison and source attributes | action / operation / outcome | released ID | rationale | exact decision evidence |
|---|---|---|---|---|---|
| I_METHOD_CALORX · CalorX · method; attrs=[{"attributes":{"protocol_id":"CX-9"},"paragraph_id":"B-P1","source_id":"SYN-PAPER-B"}] | B_METHOD_CALORX · CalorX; attrs=[{"attributes":{"protocol_id":"CX-9"},"paragraph_id":"A-P1","source_id":"SYN-PAPER-A"}] | merge / merge / applied | B_METHOD_CALORX | Both papers explicitly bind the distinctive protocol identifier CX-9 to CalorX; this is identifier evidence, not a label-only merge. | SYN-PAPER-A/A-P1: “CalorX (CX-9) is the shared protocol identifier”<br>SYN-PAPER-B/B-P1: “identifies protocol CX-9 as CalorX” |
| I_PROPERTY_DUCTILITY · ductility · property; attrs=[] | B_PROPERTY_DUCTILITY · ductility; attrs=[] | merge / merge / applied | B_PROPERTY_DUCTILITY | Both relation statements use the same generic measured property ductility; experimental assertions remain on separate conditioned edges. | SYN-PAPER-A/A-P2: “increased ductility”<br>SYN-PAPER-B/B-P2: “left ductility unchanged” |
| I_SAMPLE_ABX · ABX · material_sample; attrs=[{"attributes":{"conditions":"300 K","sample_id":"B-04"},"paragraph_id":"B-P3","source_id":"SYN-PAPER-B"}] | B_SAMPLE_ABX · ABX; attrs=[{"attributes":{"conditions":"300 K","sample_id":"A-17"},"paragraph_id":"A-P3","source_id":"SYN-PAPER-A"}] | keep_distinct / keep_distinct / applied | N_4073DCB8D9AA5DAB | The shared label ABX names different physical specimens: A-17 versus B-04, so the incoming sample must receive a new stable ID. | SYN-PAPER-A/A-P3: “Physical sample ABX, specimen A-17”<br>SYN-PAPER-B/B-P3: “different physical sample named ABX, specimen B-04” |

## Executed query regression

| query | before nodes/edges | after nodes/edges | after evidence | added nodes / edges | removed nodes / edges | preserved |
|---|---:|---:|---:|---|---|---|
| Q1_FIND_CALORX | 1/0 | 1/0 | 2 | [] / [] | [] / [] | True |
| Q2_NEIGHBORS_CALORX | 3/2 | 4/4 | 10 | ["N_4073DCB8D9AA5DAB"] / ["N_34A9CE1B5AD65DB4","N_9552EDB2877F0420"] | [] / [] | True |
| Q3_PATH_SAMPLE_PROPERTY | 3/2 | 3/3 | 8 | [] / ["N_9552EDB2877F0420"] | [] / [] | True |
| Q4_NEW_SAMPLE_EVIDENCE | 0/0 | 1/0 | 1 | ["N_4073DCB8D9AA5DAB"] / [] | [] / [] | True |

### Q1_FIND_CALORX — find

Find the baseline protocol and its accumulated aliases/evidence.
Parameters: `{"description":"Find the baseline protocol and its accumulated aliases/evidence.","id":"Q1_FIND_CALORX","match":{"label_contains":"CalorX","type":"method"},"regression":true,"type":"find"}`

- before node IDs: ["B_METHOD_CALORX"]
- before edge IDs: []
- after node IDs: ["B_METHOD_CALORX"]
- after edge IDs: []

| after evidence owner | source / paragraph | exact quote |
|---|---|---|
| node:B_METHOD_CALORX | SYN-PAPER-A/A-P1 | CalorX (CX-9) is the shared protocol identifier |
| node:B_METHOD_CALORX | SYN-PAPER-B/B-P1 | identifies protocol CX-9 as CalorX |

### Q2_NEIGHBORS_CALORX — neighbors

Regression: retain baseline method neighbors while adding secondary assertions.
Parameters: `{"depth":1,"description":"Regression: retain baseline method neighbors while adding secondary assertions.","direction":"both","id":"Q2_NEIGHBORS_CALORX","node_id":"B_METHOD_CALORX","regression":true,"type":"neighbors"}`

- before node IDs: ["B_METHOD_CALORX","B_PROPERTY_DUCTILITY","B_SAMPLE_ABX"]
- before edge IDs: ["B_EDGE_EFFECT","B_EDGE_SAMPLE_TREATMENT"]
- after node IDs: ["B_METHOD_CALORX","B_PROPERTY_DUCTILITY","B_SAMPLE_ABX","N_4073DCB8D9AA5DAB"]
- after edge IDs: ["B_EDGE_EFFECT","B_EDGE_SAMPLE_TREATMENT","N_34A9CE1B5AD65DB4","N_9552EDB2877F0420"]

| after evidence owner | source / paragraph | exact quote |
|---|---|---|
| node:B_METHOD_CALORX | SYN-PAPER-A/A-P1 | CalorX (CX-9) is the shared protocol identifier |
| node:B_METHOD_CALORX | SYN-PAPER-B/B-P1 | identifies protocol CX-9 as CalorX |
| node:B_PROPERTY_DUCTILITY | SYN-PAPER-A/A-P2 | increased ductility in the synthetic baseline experiment |
| node:B_PROPERTY_DUCTILITY | SYN-PAPER-B/B-P2 | left ductility unchanged |
| node:B_SAMPLE_ABX | SYN-PAPER-A/A-P3 | Physical sample ABX, specimen A-17 |
| node:N_4073DCB8D9AA5DAB | SYN-PAPER-B/B-P3 | different physical sample named ABX, specimen B-04 |
| edge:B_EDGE_EFFECT | SYN-PAPER-A/A-P2 | At 300 K, CalorX increased ductility |
| edge:B_EDGE_SAMPLE_TREATMENT | SYN-PAPER-A/A-P3 | specimen A-17, received CalorX at 300 K |
| edge:N_34A9CE1B5AD65DB4 | SYN-PAPER-B/B-P3 | specimen B-04, received CalorX at 300 K |
| edge:N_9552EDB2877F0420 | SYN-PAPER-B/B-P2 | At 300 K, CalorX left ductility unchanged |

### Q3_PATH_SAMPLE_PROPERTY — path

Regression: follow the baseline sample through treatment to the property.
Parameters: `{"description":"Regression: follow the baseline sample through treatment to the property.","direction":"out","end_id":"B_PROPERTY_DUCTILITY","id":"Q3_PATH_SAMPLE_PROPERTY","max_depth":4,"regression":true,"start_id":"B_SAMPLE_ABX","type":"path"}`

- before node IDs: ["B_METHOD_CALORX","B_PROPERTY_DUCTILITY","B_SAMPLE_ABX"]
- before edge IDs: ["B_EDGE_EFFECT","B_EDGE_SAMPLE_TREATMENT"]
- after node IDs: ["B_METHOD_CALORX","B_PROPERTY_DUCTILITY","B_SAMPLE_ABX"]
- after edge IDs: ["B_EDGE_EFFECT","B_EDGE_SAMPLE_TREATMENT","N_9552EDB2877F0420"]

| after evidence owner | source / paragraph | exact quote |
|---|---|---|
| node:B_METHOD_CALORX | SYN-PAPER-A/A-P1 | CalorX (CX-9) is the shared protocol identifier |
| node:B_METHOD_CALORX | SYN-PAPER-B/B-P1 | identifies protocol CX-9 as CalorX |
| node:B_PROPERTY_DUCTILITY | SYN-PAPER-A/A-P2 | increased ductility in the synthetic baseline experiment |
| node:B_PROPERTY_DUCTILITY | SYN-PAPER-B/B-P2 | left ductility unchanged |
| node:B_SAMPLE_ABX | SYN-PAPER-A/A-P3 | Physical sample ABX, specimen A-17 |
| edge:B_EDGE_EFFECT | SYN-PAPER-A/A-P2 | At 300 K, CalorX increased ductility |
| edge:B_EDGE_SAMPLE_TREATMENT | SYN-PAPER-A/A-P3 | specimen A-17, received CalorX at 300 K |
| edge:N_9552EDB2877F0420 | SYN-PAPER-B/B-P2 | At 300 K, CalorX left ductility unchanged |

### Q4_NEW_SAMPLE_EVIDENCE — evidence

New-node query: baseline zero is expected; release must return the kept-distinct specimen and exact quote.
Parameters: `{"description":"New-node query: baseline zero is expected; release must return the kept-distinct specimen and exact quote.","id":"Q4_NEW_SAMPLE_EVIDENCE","incoming_node_id":"I_SAMPLE_ABX","regression":true,"type":"evidence"}`

- before node IDs: []
- before edge IDs: []
- after node IDs: ["N_4073DCB8D9AA5DAB"]
- after edge IDs: []

| after evidence owner | source / paragraph | exact quote |
|---|---|---|
| node:N_4073DCB8D9AA5DAB | SYN-PAPER-B/B-P3 | different physical sample named ABX, specimen B-04 |

before zero/limit explanation: Requested node is absent (allowed for a new-node baseline query).

## Conflicts retained

| conflict | surviving edges | rationale | exact evidence |
|---|---|---|---|
| CONFLICT_4FDD5876CEB8483D | ["B_EDGE_EFFECT","N_9552EDB2877F0420"] | The two synthetic reports assert increased versus unchanged ductility; both conditioned source-specific claims must survive. | SYN-PAPER-A/A-P2: “At 300 K, CalorX increased ductility”<br>SYN-PAPER-B/B-P2: “At 300 K, CalorX left ductility unchanged” |

## Release boundary

Different source-specific values, samples, and conditions remain separate assertions. Conflicts coexist and are not resolved by majority vote.
Deferred or rejected decisions do not create nodes or dangling edges. Paragraph coverage exposes uncited paragraphs for review but does not label them irrelevant automatically.
