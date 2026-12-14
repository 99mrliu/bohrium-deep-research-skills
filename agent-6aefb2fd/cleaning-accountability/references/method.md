# Cleaning accountability method

## 1. Decision before execution

Read the actual task and data dictionary first. Establish the meaning of each column, key, unit, allowed domain and declared missing token. Convert only those explicit decisions into ordered JSON rules. File names, common dataset names and visual impressions are not cleaning authority.

Safe defaults deliberately do not impute, delete, clip or normalize. They only flag exact/full-row duplicates and default missingness. Explicit `rules: []` means no rules at all and differs from omitting `rules`.

Each mutating/deleting rule carries `source` and `justification`. This is an accountability requirement, not proof that the cited scientific decision is correct; a reviewer still needs to inspect the task/dictionary.

## 2. Ordered row state machine

Each source record receives `r00000001`-style identity and retains four kinds of state: original typed row, current typed row, active/final fate, and ordered trace. `source_row` is one-based and excludes the header. The original values are never edited.

Rules execute in array order. A common, explicit order is:

1. `normalize` and `type` decisions;
2. `duplicates`;
3. `missing`;
4. `outliers`.

This prevents whitespace-only differences from defeating a declared key and prevents dropped duplicate/missing rows from influencing later outlier thresholds. It is not imposed as universal scientific truth: if the task specifies another order, encode that order and record why. Once a row is dropped, all later rules receive `skipped_inactive` for it. Non-destructive rules keep it active.

For rule `j`, `rows_in` is active rows immediately before it and `rows_out` immediately after it. `affected` is the number of distinct active rows matching that rule; `dropped` is the subset dropped by it; `cells_changed` counts actual old/new differences. The identities are:

- `rows_out = rows_in - dropped`;
- the next rule's `rows_in` equals the preceding rule's `rows_out` (or input row count for the first);
- `input_rows = kept_rows + dropped_rows`;
- number of `row_fate.csv` records equals `input_rows`;
- number of nonempty `output_row` positions equals `kept_rows` and equals cleaned data rows.

For flag/mutation rules, `affected` can exceed zero while `dropped=0`; for a drop rule, affected rows are exactly that rule's dropped rows. Multiple changed cells in one row still count as one affected row.

## 3. Duplicate semantics

Duplicate comparison uses canonical typed JSON over configured keys, so SQLite `NULL`, number `1` and string `"1"` are distinct. CSV values begin as strings. `keys:["*"]` means every original column in header order.

- `keep:first` (default): later members of each duplicate group match;
- `keep:last`: earlier members match;
- `keep:none`: every member of a non-singleton group matches;
- `action:flag`: record group size/survivor without changing fate;
- `action:drop`: only matched victims are dropped.

Missing tokens are not harmonized unless an earlier explicit normalization/missing rule does so. This avoids treating `NA`, `N/A` or an empty value as interchangeable without a dictionary decision.

## 4. Missingness and imputation

Default missing means SQLite `NULL` or the exact empty string. Global `missing_tokens` adds exact string tokens; `trim_for_matching:true` explicitly trims only for matching and does not itself rewrite the cell. Rule-level tokens override global tokens. Missing flags never mutate.

`drop` removes active rows with any selected missing column. `set_null` changes each missing cell to typed JSON null. `impute` requires one of:

- `constant`: explicit `value` or per-column `values`;
- `mean` / `median`: fitted on non-missing, valid numeric values among rows active at the start of that rule;
- `mode`: largest exact typed-value frequency, with canonical JSON lexical order as deterministic tie-break.

Fitted values and fit counts are stored in rule details. Invalid numerics are excluded from numeric fits and counted. A fit with no eligible values fails. No strategy is selected automatically, and no missingness is described as random without separate evidence.

## 5. Outlier semantics

Missing cells are left to missing rules. Other non-numeric values follow `on_non_numeric` (`flag` default, or explicit `drop`/`set_null`). Numeric fitting uses rows active at rule entry. Outlier boundaries are strict: values below lower or above upper match; values exactly on a boundary do not.

- `bounds`: dictionary-supplied finite `min` and/or `max`; no distribution fit.
- `iqr`: linear quantile positions `(n-1)p`; `lower=Q1-k*IQR`, `upper=Q3+k*IQR`, default `k=1.5` only after this rule is explicitly selected.
- `zscore`: arithmetic mean and standard deviation with explicit `ddof` 0 (default) or 1; bounds are mean ± threshold*SD, default threshold 3 only after explicit rule selection. Zero SD produces no outliers.

An unfitted threshold (no values, or insufficient sample for requested ddof) flags no numeric outliers and adds an uncertainty item. `flag`, `drop`, `clip`, and `set_null` have their literal meanings. Non-numeric drop applies only to rows with non-numeric matches; it does not accidentally drop other numeric outliers when the main action is not drop.

## 6. Reversible cells and recovery

Every actual mutation appends a monotonically increasing sequence number, row identity, rule, column, reason, typed old/new JSON and value hashes. `audit/row_states.jsonl` stores every row's typed state at output or drop time, including rows absent from `cleaned.csv`.

Recovery performs these actual operations:

1. verify current core artifact hashes;
2. start from each final/drop-time state;
3. visit that row's changes in reverse sequence order;
4. require the current cell to equal the logged typed `new_value`;
5. replace it with typed `old_value`;
6. compare the reconstructed complete row to `original_row_sha256` in row fate.

The run also performs this replay in memory against source rows before reporting success. CSV recovery can be byte-identical when the original dialect/newline conventions match, but the guaranteed interface is logical row equality. For SQLite, typed values and row hashes are recovered, then exported as CSV; database schema/bytes are outside this guarantee. In a CSV view, typed NULL and empty string both display empty, while their JSON audit values remain distinct.

## 7. Hashing, statistics and plot

SHA-256 covers original case/task/config/input bytes and generated core files. Row/cell hashes cover canonical typed JSON, not ambiguous display strings. `resolved_config_sha256` fingerprints the effective ordered configuration. No timestamps or random IDs enter outputs, making identical environment/invocation inputs deterministic.

`statistics.json`, `report.md`, and `cleaning_impact.svg` are emitted from the same in-memory statistics. The SVG encodes only row counts remaining after rules; it is not a substitute for task-specific scientific plots. Missing/numeric summaries describe the cleaned rows and do not establish statistical validity or scientific truth.

## 8. Limits

This is a single-table cleaning engine, not a source-truth adjudicator, schema matcher, causal analyzer, or big-data framework. It cannot validate whether a user's citation really supports a rule. Full traces and states roughly duplicate data volume. Source database concurrency, binary values, non-finite numbers, and unknown task-specific output fields require explicit handling or honest partial/failure status.
