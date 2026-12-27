# Screening and priority audit

Case `synthetic-gate-demo-01`; requested k=2; effective k=0. Priority is a relevance-screening aid, not study quality.

| Rank | Record | Label | Relevance | Priority | Version | Tie | Basis |
|---:|---|---|---|---:|---|---|---|
| 1 | G1 | pending | unclear | 0.000 | singleton | tie-01 | not_assessed |
| 2 | G2 | pending | unclear | 0.000 | singleton | tie-01 | not_assessed |
| 3 | G3 | pending | unclear | 0.000 | singleton | tie-01 | not_assessed |
| 4 | G4 | pending | unclear | 0.000 | singleton | tie-01 | not_assessed |
| 5 | G5 | pending | unclear | 0.000 | singleton | tie-01 | not_assessed |
| 6 | G6 | pending | unclear | 0.000 | singleton | tie-01 | not_assessed |
| 7 | G7 | pending | unclear | 0.000 | singleton | tie-01 | not_assessed |
| 8 | G8 | pending | unclear | 0.000 | singleton | tie-01 | not_assessed |

## Evidence and uncertainty

Every match/mismatch quote carries field and character offsets in `result.json`. 
Pending means insufficient or conflicting evidence, not irrelevance. No full-text or outside-recall claim is made.

## Sensitivity scenarios

- `omit_population`: top-k=[]; added=[]; dropped=[].
- `omit_method`: top-k=[]; added=[]; dropped=[].
- `omit_outcome`: top-k=[]; added=[]; dropped=[].

## Review queue

- **G1**: not_assessed
- **G2**: not_assessed
- **G3**: not_assessed
- **G4**: not_assessed
- **G5**: not_assessed
- **G6**: not_assessed
- **G7**: not_assessed
- **G8**: not_assessed
