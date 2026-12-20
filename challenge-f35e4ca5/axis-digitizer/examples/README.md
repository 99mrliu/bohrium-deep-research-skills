# Minimal synthetic example

The complete example is generated at run time; no image or prepared official answer is bundled.

Run from the Skill directory:

```bash
python3 scripts/run_example.py --output-dir /app/work/axis-digitizer-example
```

Expected textual outcomes:

- generator exit `0` with `"synthetic": true`;
- early partial scaffold exit `0`, retaining `points`, `axis_summary`, and `missing_figures` as null fields;
- digitizer exit `0` with status `success`, three calibrated axes, two series, and an explicit interpolated two-column gap;
- finalizer exit `0`, preserving `SYNTHETIC-AXIS-DIGITIZER-001` and filling every synthetic contract field;
- invalid zero log tick exit nonzero with a log-domain error;
- inconsistent x anchors exit nonzero with a calibration-residual error;
- an attempted `case_id` override exits nonzero, preserving original-case identity;
- `run-record.json` status `passed`, `synthetic_only: true`, `official_cases_run: false`, and `baseline_agent_comparison: false`.

See `references/example-usage.md` for artifacts and interpretation. Formula-error thresholds in generated `truth.json` are regression checks only, not claimed real-chart accuracy or benchmark performance.
