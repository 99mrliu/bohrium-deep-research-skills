# Runnable synthetic example

This example is synthetic and contains no scientific data or experimental claim. It exercises the same contract scaffold, asset/content ledger, audit and finalization code used in production.

## Run

```sh
sh examples/run_example.sh /tmp/asset-fidelity-ledger-demo
```

Choose a new output path outside skill/. Re-running with the same path intentionally refuses to overwrite it. Core Python 3 scripts use only the standard library. The fixture renderer additionally needs Matplotlib; it creates real PNG and editable SVG files solely so the ledger can be audited locally. Production figure style transfer is performed with generate_image as specified in SKILL.md.

## Expected artifacts

The script executes init → synthetic fixture rendering → audit → finalization and writes:

- figures/overview.png and figures/overview.svg
- figures/detail.png and figures/detail.svg
- asset_mapping.json and style_config.json
- verification_report.json
- result.json with case_id synthetic-asset-ledger-001 and all four output contract fields

Open both PNGs. Compare three nodes and exact labels with source/overview.svg and source/detail.svg. The regenerated figures should retain landscape orientation and left-to-right order while using the same reactor, sensor and cell shapes. The visual_inspection booleans in the bundled ledger are explicitly fixture declarations: in a real case, write these only after the same inspection.

## Reuse exercise

Add a stage to asset_mapping.json that reuses reactor and sensor, then produce the new figure with the same frozen style reference and assets. Extend asset_ledger.json with expected counts before generation and observed counts only after inspecting the returned image. No new reactor-v2 asset should be created.

## Negative check

Copy an output to a temporary portrait crop, or change a required observed asset count without changing the figure. The audit should fail respectively on orientation or count. This verifies mechanical consistency, not computer-vision recognition. Do not repair a real mismatch by changing the frozen expected values.

## Image-model production trial

The included no-binary fixture makes the submission portable. The local production trial additionally uses generate_image with frozen object references to produce two real series figures, then reads and inspects the returned images. Such runtime images must remain outside skill/ when packaging.
