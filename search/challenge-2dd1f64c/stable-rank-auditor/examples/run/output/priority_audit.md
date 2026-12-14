# Synthetic/actual run priority audit

Case `synthetic-rank-demo-01`; effective k = 1. Scores rank relevance for this question, not study quality.

| Rank | Record | Label | Relevance | Score | Family/version | Tie | Rationale |
|---:|---|---|---|---:|---|---|---|
| 1 | R1 | keep | direct | 90.000 | work-smartwatch-ppg/canonical | - | Direct prospective evaluation in the requested sensor, condition and age group; method dimension is conservative because this synthetic abstract does not describe recruitment in detail. |
| 2 | R6 | keep | direct | 88.333 | singleton/singleton | - | Direct eligible evidence with a detailed diagnostic design; question score is lower only because the abstract uses the abbreviation PPG rather than the full sensor phrase in its opening sentence. |
| 3 | R3 | keep | indirect | 71.667 | singleton/singleton | - | Useful sensor-processing method, but explicitly not direct evidence for atrial fibrillation detection. |
| 4 | R4 | pending | unclear | 45.000 | singleton/singleton | - | Cannot infer PPG, atrial fibrillation ascertainment or prospective design from a generic wearable-sensor title. |
| 5 | R5 | exclude | none | 20.000 | singleton/singleton | - | Rhythm-monitoring keyword overlap does not make an implantable ECG study a wearable PPG evaluation. |
| 6 | R2 | exclude | direct | 90.000 | work-smartwatch-ppg/duplicate_version | - | Same synthetic work as R1; remains visible but is not a second piece of independent evidence or a separate top-k slot. |

## Sensitivity scenarios

This is a deterministic rating-sensitivity diagnostic, not an empirical performance comparison.

- `omit_question`: top-k = ['R6']; added = ['R6']; dropped = ['R1'].
- `omit_population`: top-k = ['R1']; added = []; dropped = [].
- `omit_method`: top-k = ['R1']; added = []; dropped = [].
- `omit_outcome`: top-k = ['R1']; added = []; dropped = [].
- `omit_reporting`: top-k = ['R1']; added = []; dropped = [].

## Review queue

- **R4**: unclear relevance or insufficient bibliographic information
- **R1**: top-k membership or order changes under a one-dimension omission
- **R6**: top-k membership or order changes under a one-dimension omission; within 5 points of the explicit top-k cutoff
