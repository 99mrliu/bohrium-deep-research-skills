# Frozen style system and editable SVG contract

## One source of truth

`style_config.json` is the only editable source for cross-panel presentation. The
renderer copies it to the output, emits `style_tokens.json` and `style.css`, and
stores a canonical `style_sha256` in every SVG, the asset registry and the series
manifest. A future addition must reuse this hash and the registered symbols.

The recommended `series-style-config/v2` profile contains:

- `canvas`: width, height and background;
- `typography`: one family plus title, subtitle, label, legend and caption size/weight;
- `colors`: ink, muted, background and one color per canonical asset;
- `geometry`: stroke width, corner radius and arrow marker;
- `layout`: title/subtitle/node/label/caption coordinates, node size and grid;
- `legend`: stable order, labels, swatch geometry and item spacing;
- `prohibited`: explicit failure conditions such as per-panel fonts or raster-in-SVG.

The agent may adapt values to the case, but may not create a second profile for one
series. If the reference requires a second font for mathematics, register it as a
named role in advance and use it consistently; do not silently fall back per panel.

## Symbol and legend reuse

Each canonical asset is parsed once, hashed and embedded as
`<symbol id="asset-{asset_id}">`. Panels reference it with
`<use href="#asset-{asset_id}" data-asset="{asset_id}">`. The registry records source
path, SHA-256, symbol ID, viewBox and every panel placement. The component library
is a human-readable contact sheet of the same symbols.

Legend items are generated from `legend.order`, not from the order in which objects
happen to appear in a panel. `data-legend-item` makes the order machine-checkable.
The same legend is repeated across the series even when a particular panel does not
use every asset; this stabilizes reader interpretation.

## Mechanical style audit

`style_engine.py` computes effective inherited presentation from SVG attributes and
inline styles, resolves simple CSS custom properties for font families, and records:

- font families, sizes and weights;
- normalized palette and stroke widths;
- canvas dimensions and viewBox;
- legend order;
`<use>` references, duplicate IDs and external references;
- vector, image and foreignObject counts.

`series_guard.py audit` compares these signatures across every figure and against
`style_contract` / `legend_order` in the ledger. It fails on font or palette drift,
unexpected stroke scales, legend reordering, dangling symbols, duplicate IDs, and
embedded raster images when object-editable SVG is required.

These are presentation checks, not computer vision. They cannot decide whether a
scientific edge is activating or inhibitory, whether a label is scientifically
correct, or whether two similarly coloured objects have different meanings. Those
remain source-to-output agent inspections.

## Incremental addition and replacement

Run the renderer with `--approved-dir /app/work/approved` and a new output directory.
An unchanged panel is copied only when its canonical panel specification, style hash
and recorded output hash all match. The approved directory is read-only. The emitted
`incremental_report.json` lists byte-identical reuse and newly compiled panels.

If a style token changes, no old panel is reused under the new hash. Rebuild and
review the full series rather than mixing style generations.
