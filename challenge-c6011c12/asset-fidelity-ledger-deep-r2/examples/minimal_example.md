# Runnable synthetic example

This example is synthetic and contains no scientific data or experimental claim. It exercises the same contract scaffold, asset/content ledger, audit and finalization code used in production.

## Run

```sh
sh examples/run_example.sh /tmp/asset-fidelity-ledger-demo
```

Choose a new output path outside skill/. Re-running with the same path intentionally refuses to overwrite it. Every bundled script runs with the Python standard library; CairoSVG and Pillow are optional for higher-fidelity PNG previews. The example uses the generic `sans-serif` alias and verifies fontconfig resolution. The example creates real PNG and editable SVG files solely so the ledger and style audit can be exercised locally. Production raster style transfer uses `generate_image` as specified in SKILL.md.

## Expected artifacts

The script executes init → symbol-based SVG rendering → PNG preview → style/content audit → finalization and writes:

- figures/overview.png and figures/overview.svg
- figures/detail.png and figures/detail.svg
- figures/replication_added.png and figures/replication_added.svg
- component_library.svg, asset_registry.json, style_tokens.json and style.css
- layout_preflight.json with canvas, node and legend bounds
- asset_mapping.json and style_config.json
- verification_report.json
- result.json with case_id synthetic-asset-ledger-001 and all four output contract fields

Open all three PNGs. Compare three nodes and exact labels with the source figures. The regenerated figures retain landscape orientation and left-to-right order while using the same reactor, sensor and cell symbols, font stack, palette, stroke scale and legend order. The visual_inspection booleans in the bundled ledger are explicitly fixture declarations: in a real case, write these only after the same inspection.

## Reuse exercise

The bundled `replication_added` panel demonstrates reuse. To exercise incremental compilation, render the first two panels to an approved directory, then render the full `series_spec.json` with `--approved-dir`. The first two SVGs must remain byte-identical and the incremental report must list only the added panel as newly compiled. Extend `asset_ledger.json` with expected counts before generation and observed counts only after inspecting the returned image. No new reactor-v2 asset should be created.

## Negative check

Copy an output to a temporary portrait crop, change a required observed asset count, alter one font family or palette value, swap a title for an allowed label size, alter geometry inside a shared symbol, reverse the legend, or embed a PNG in the SVG. The audit should fail respectively on orientation, count, typography, role typography, component identity, legend order or object editability. The regression suites in `tests/test_deep_regressions.py` and `tests/test_r2_regressions.py` automate these controls. The latter also proves that clipped/overlapping layouts are rejected and that the standard-library backend actually draws paths and rounded corners. Do not repair a real mismatch by changing the frozen expected values.

## Image-model production trial

The included no-binary fixture makes the submission portable. A production trial can additionally use `generate_image` with frozen object references and the accepted representative panel, then inspect the returned images. Such runtime images must remain outside skill/ when packaging.
