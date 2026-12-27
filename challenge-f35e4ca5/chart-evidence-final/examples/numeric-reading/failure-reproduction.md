# Synthetic failure reproduction (written before implementation)

These are reproducible weaknesses of the restored 64.00 baseline, not claims about hidden official cases.

1. **Linear/log-axis arithmetic was manual.** The baseline asked the Agent to retain ticks and a calculation, but supplied no executable calibration. With tick pixels `(250, 0)` and `(50, 20)`, a bar top at pixel `125` is `(250-125)/(250-50)*20 = 12.5 mg/L`. Treating this as a log axis or reversing pixel direction silently changes the answer.
2. **No executable original-table recheck.** The baseline required table-cell locators but did not provide a command that rereads CSV/TSV bytes and returns the exact header, row, raw cell, parsed value, unit, and SHA-256. A copied `12.0` cannot be distinguished from a stale transcription by the baseline gate.
3. **Caption/panel checks were manual.** The baseline required exact caption quotes and panel bindings, but supplied no deterministic check that a proposed quote exists verbatim and that it mentions the intended figure/panel/series.
4. **No explicit figure-versus-table reconciliation artifact.** The baseline can record a figure estimate and a table mean separately, but does not produce a reproducible comparison that preserves the direct table value, the estimate and its uncertainty, and the difference without silently overwriting either source.

Regression tests in `scripts/test_reading.py` are intentionally written first. Before implementation they fail because `reading_tools.py` does not exist. After implementation they must pass, including negative controls for reversed-axis mistakes, nonpositive log ticks, wrong units/statistics, nonexistent rows/columns, non-verbatim caption quotes, and cross-panel series binding. The existing 27 validator tests must remain green.
