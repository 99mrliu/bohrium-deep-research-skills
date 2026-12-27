# Screening and priority audit

Case `synthetic-gate-demo-01`; requested k=2; effective k=2. Priority is a relevance-screening aid, not study quality.

| Rank | Record | Label | Relevance | Priority | Version | Tie | Basis |
|---:|---|---|---|---:|---|---|---|
| 1 | G1 | keep | direct | 100.000 | canonical | tie-01 | all_required_facets_match |
| 2 | G7 | keep | direct | 100.000 | singleton | tie-01 | all_required_facets_match |
| 3 | G3 | keep | indirect | 50.000 | singleton | - | scoped_indirect_relevance |
| 4 | G8 | pending | unclear | 87.500 | singleton | - | unresolved_conflict |
| 5 | G4 | pending | unclear | 75.000 | singleton | - | insufficient_bibliographic_evidence |
| 6 | G5 | exclude | none | 25.000 | singleton | - | required_mismatch |
| 7 | G2 | exclude | none | 0.000 | singleton | - | required_mismatch |
| 8 | G6 | exclude | direct | 100.000 | duplicate_version | - | duplicate_version |

## Evidence and uncertainty

Every match/mismatch quote carries field and character offsets in `result.json`. 
Pending means insufficient or conflicting evidence, not irrelevance. No full-text or outside-recall claim is made.

## Sensitivity scenarios

- `omit_population`: top-k=['G1', 'G7']; added=[]; dropped=[].
- `omit_intervention`: top-k=['G1', 'G7']; added=[]; dropped=[].
- `omit_method`: top-k=['G1', 'G7']; added=[]; dropped=[].
- `omit_outcome`: top-k=['G1', 'G7']; added=[]; dropped=[].

## Review queue

- **G8**: unresolved_conflict
- **G4**: insufficient_bibliographic_evidence
