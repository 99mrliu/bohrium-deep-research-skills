# Synthetic-only example usage

This example is functional test material, **not official answers and not scientific observations**. It generates its own raster PNG at run time; the Skill bundle itself contains text only.

From the Skill directory, choose an artifact directory outside the bundle:

```bash
python3 scripts/run_example.py --output-dir /app/work/axis-digitizer-example
```

For a local checkout, any writable runtime artifact directory outside `skill/` is suitable. The runner performs these steps with explicit argument lists and captures every exit code and log:

1. `generate_example.py` creates a 760×420 dual-axis chart, three-axis calibration plan, original-style `case.json`, generation formulas, and an explicit missing-pixels record for a caption-mentioned synthetic supplement.
2. `finalize_result.py` creates and checks an early partial result with all contract fields present but null.
3. `digitize.py` extracts a red linear-y series and a blue log10-y2 series, writes CSV/JSON/audit/QA, and renders an overlay.
4. The runner checks values against the known generation formulas, verifies a deliberate two-column red gap is marked `interpolated`, and checks calibration residual limits.
5. `finalize_result.py` fills the synthetic contract and verifies original `case_id`, all output fields, and the unavailable-figure record.
6. Two negative plans verify nonzero rejection of a zero log10 tick and an inconsistent x calibration residual.
7. A finalizer negative test verifies that the original `case_id` cannot be overridden.

The main generated files are:

```text
synthetic_dual_axis.png       generated input chart
plan.json                     agent-style calibration plan
case.json                     synthetic case and output_contract
early-result.json             honest partial scaffold
result.json                   finalized synthetic result
digitized/points.csv          observed, missing, interpolated rows
digitized/digitized.json      machine-readable extraction and raw calibration
digitized/audit.json          machine-readable QA
digitized/qa.md               human QA summary
digitized/overlay.png         visual inspection overlay
logs/                         exact commands, output, and exit codes
run-record.json               synthetic-only pass/fail evidence
```

Inspect `digitized/overlay.png` alongside `synthetic_dual_axis.png`. Cyan marks x anchors, magenta/green marks y/y2 anchors, orange rectangles show ROIs, black dots show observed centers, and magenta crosses show interpolated centers.

## Individual commands

To run steps manually:

```bash
python3 scripts/generate_example.py --output-dir /app/work/axis-digitizer-example
python3 scripts/digitize.py \
  --plan /app/work/axis-digitizer-example/plan.json \
  --output-dir /app/work/axis-digitizer-example/digitized
```

The generator also writes `truth.json` with expected formulas and acceptance tolerances. These tolerances are only regression checks on this generated image, not benchmark accuracy or evidence about official cases.

No baseline-Agent comparison is included. A successful example demonstrates execution and validation behavior only; it does not establish real-paper accuracy, scientific correctness, or contest scoring.
