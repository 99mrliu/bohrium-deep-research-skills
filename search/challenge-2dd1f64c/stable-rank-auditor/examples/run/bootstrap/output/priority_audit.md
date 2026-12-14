# Synthetic/actual run priority audit

Case `synthetic-rank-demo-01`; effective k = 0. Scores rank relevance for this question, not study quality.

| Rank | Record | Label | Relevance | Score | Family/version | Tie | Rationale |
|---:|---|---|---|---:|---|---|---|
| 1 | R1 | pending | unclear | 0.000 | singleton/singleton | tie-01 | not rated |
| 2 | R2 | pending | unclear | 0.000 | singleton/singleton | tie-01 | not rated |
| 3 | R3 | pending | unclear | 0.000 | singleton/singleton | tie-01 | not rated |
| 4 | R4 | pending | unclear | 0.000 | singleton/singleton | tie-01 | not rated |
| 5 | R5 | pending | unclear | 0.000 | singleton/singleton | tie-01 | not rated |
| 6 | R6 | pending | unclear | 0.000 | singleton/singleton | tie-01 | not rated |

## Sensitivity scenarios

This is a deterministic rating-sensitivity diagnostic, not an empirical performance comparison.

- `omit_question`: top-k = []; added = []; dropped = [].
- `omit_population`: top-k = []; added = []; dropped = [].
- `omit_method`: top-k = []; added = []; dropped = [].
- `omit_outcome`: top-k = []; added = []; dropped = [].
- `omit_reporting`: top-k = []; added = []; dropped = [].

## Review queue

- **R1**: unclear relevance or insufficient bibliographic information; not rated; source quote absent or invalid
- **R2**: unclear relevance or insufficient bibliographic information; not rated; source quote absent or invalid
- **R3**: unclear relevance or insufficient bibliographic information; not rated; source quote absent or invalid
- **R4**: unclear relevance or insufficient bibliographic information; not rated; source quote absent or invalid
- **R5**: unclear relevance or insufficient bibliographic information; not rated; source quote absent or invalid
- **R6**: unclear relevance or insufficient bibliographic information; not rated; source quote absent or invalid
