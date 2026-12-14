# Completing task-specific analysis after accountable cleaning

The cleaning engine intentionally does not infer a scientific question. A cleaning-only `partial` is a checkpoint, not the desired outcome when the original task requests statistics, database queries, scientific figures, or a combined report.

## Analysis handoff

1. Read the original task and data dictionary again. List each requested estimand, endpoint, grouping variable, unit, and output_contract field. Use `/app/output/cleaned.csv` only when the audited cleaning rules are appropriate for that analysis; otherwise retain the original source and explain why.
2. Write executable analysis code under `/app/work`, then copy the exact final code to `/app/output/analysis_code.py`. Record Python/package versions and every input hash. Do not paste unexecuted code or numbers into the report.
3. Write machine-readable results to `/app/output/analysis_statistics.json`. Every table row must identify the endpoint, sample size, method, estimand/statistic, uncertainty interval or p-value when requested, and the source artifact/columns. Keep unavailable values null with a reason rather than inventing them.
4. Generate requested figures with Matplotlib Agg into `/app/output/figures/`. Register every figure in `/app/output/figure_manifest.json` with its path, source table hash, columns, row filter, aggregation, error-bar definition, and axis units. Inspect the rendered image.
5. Generate `/app/output/final_report.md` from the same JSON objects. Combine the cleaning provenance and row accounting with the scientific analysis. Do not manually retype key numbers.

## Method selection boundaries

- For an explicitly independent categorical grouping and numeric endpoints, report group sizes and descriptive distributions. Use the task-specified method. If selection is left open, inspect residual/group distribution and variance diagnostics, then choose classical ANOVA, Welch ANOVA, or Kruskal–Wallis as appropriate; report effect sizes and the assumptions that remain unverified. Pairwise tests require a declared correction family.
- For several endpoints, do not silently treat each endpoint's pairwise family as a correction across all endpoints. Preserve the task's family definition; if it is unspecified, state the chosen family and provide unadjusted and adjusted values. Never select an endpoint because it has the smallest p-value without reporting the selection and multiplicity.
- For a continuous target, distinguish association from prediction and causation. Use requested correlation/regression models, inspect residual and collinearity diagnostics when relevant, and retain coefficients, intervals, sample size, and model formula. Standardization and train/test splitting must be explicit.
- For paired, repeated-measures, clustered, or time-series data, do not use an independent-samples test merely because a grouping column exists. Use an appropriate model if available and authorized; otherwise return partial with the design limitation.
- For SQLite questions, open the actual database read-only, inspect schema and declared keys, preserve the exact SQL and query row count, and export query results. Query failure is an exception, not an empty scientific result.

These are method-selection rules, not authority to add unrequested analyses. Experimental-unit independence, causal identification, and domain acceptability cannot be established by the cleaning ledger.

## Contract completion

Create `/app/work/result_fields.json` containing only actual values for fields declared in the original contract. A typical mapping is:

```json
{
  "statistics": "analysis_statistics.json",
  "figures": ["figures/requested_figure.png"],
  "report": "final_report.md",
  "quality_evidence": ["audit/audit.json", "analysis_code.py", "figure_manifest.json"],
  "exceptions": {"cleaning": "see audit/row_fate.csv", "analysis": []}
}
```

Use the actual field names; unknown keys are rejected. Paths are relative to `/app/output`. Then rerun the deterministic cleaning stage with the identical configuration and `--result-fields /app/work/result_fields.json`. Preserve needed evidence before using `--overwrite`. Any requested output that remains unavailable must stay null and force `status=partial`; list it in the report and `unpopulated_contract_fields`.

Both flat contracts (`{"report": ...}`) and nested contracts (`{"fields": [{"name": "report"}, ...]}`) are supported. The nested contract is retained verbatim under `result.output_contract`, while every named field is mirrored at the result top level. Always verify the exact `case_id` and original field coverage after the final run.
