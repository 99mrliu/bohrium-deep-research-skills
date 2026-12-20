# Entirely synthetic minimal case

These fixtures contain no real paper, benchmark answer, or performance claim. `input/figure.svg` is text, `input/table.csv` is the sole original table, and `input/caption.txt` mentions both supplied Figure 1 and pixel-absent Figure 2. The case exercises:

- panel, axis, legend, series, statistical-marking, table-cell, and caption inventory;
- explicit `not_visible`, `not_reported`, and `missing_material` dispositions;
- direct table/caption readings, an estimated unlabeled bar, an arithmetic inference, and a not-determinable caption-only figure;
- SHA-256 source provenance, cell locators, units/statistics, uncertainty backlinks, and output-contract coverage.

`valid-result.json` is the standalone valid result. The separate source/observation/claim ledgers are checked against it by the runner. `invalid-mutation.json` removes the required panel-B error-bar disposition and must be rejected with `E_REQUIRED_DISPOSITION_MISSING`; omission is not equivalent to `not_reported`.

Run from the bundle root:

```bash
python3 scripts/run_synthetic_example.py --output-dir ../outputs/final/example-run
```

The displayed relative output path assumes this bundle is `skill/` inside the challenge directory. From any other location, pass an explicit output directory.
