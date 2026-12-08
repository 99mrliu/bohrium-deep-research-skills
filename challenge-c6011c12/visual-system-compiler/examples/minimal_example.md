# Runnable synthetic example

This example is synthetic. It demonstrates shared-symbol compilation and delivery gates, not a scientific result and not an image-model score.

## Run

```sh
sh examples/run_example.sh /tmp/visual-system-compiler-demo
```

Choose a new output path outside skill/. Re-running with the same path intentionally refuses to overwrite it. Core scripts require Python 3 standard library; PNG export uses the first available of CairoSVG, rsvg-convert, Inkscape, ImageMagick, or PyMuPDF and fails honestly if none works. The exporter also rejects PNG/SVG aspect-ratio mismatches.

## Expected artifacts

The script genuinely executes board → compile → verify → PNG export → result finalization. It writes:

- figures/overview.svg, figures/overview.png
- figures/detail.svg, figures/detail.png
- component_library.svg and style_board.svg/png
- style_tokens.json, asset_stage_map.json, visual_system.resolved.json
- style_verification.json and export_report.json
- result.json with the synthetic case id and all four contract fields

Open both PNGs. You should see three shared component styles per figure, the same palette and font hierarchy, left-to-right arrows, and the titles “Synthetic system overview” and “Synthetic system detail”. The node labels and edge labels come from visual_system.json, not scientific evidence.

## Reuse exercise

Copy visual_system.json to a working directory, add one stage that reuses reactor-main and sensor-main, and compile the whole series. The new nodes must use the same component ids; do not clone a component for the new stage. Verify that style_verification.json still reports pass.

## Negative check

Change one final SVG's font-family or replace a node <use> with a private shape. Re-run verify; it should fail. Restore by compiling from the specification rather than editing the verification report.

## Image-model branch

For a custom missing asset, run board and export style_board.png first, call generate_image with that style board and the case's scientific object reference, then add the accepted asset as kind:image in components. This bundled no-binary fixture uses vector symbols so the submission remains text-only. The local production trial separately exercises actual image-model asset generation and image inspection.
