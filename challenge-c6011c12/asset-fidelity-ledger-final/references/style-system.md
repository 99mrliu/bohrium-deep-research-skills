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
- `style_contract.typography_roles`: frozen family/size/weight for each semantic text role;
- `style_contract.asset_symbol_sha256`: canonical geometry digest for every symbol ID.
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

## Layout and rendering preflight

`series_renderer.py` rejects invalid geometry before writing any figure. Its
`layout_preflight.json` records canvas bounds, node bounds, legend bounds, measured
text advances and the resolved font-file hash. Title, subtitle, node labels,
caption and legend bands must not collide; adjacent node labels must keep a gap;
legend labels must fit their allocated items; nodes must remain inside the canvas
and must not overlap. When Pillow and fontconfig are available, widths use the
actual resolved TrueType face. The fallback is a conservative glyph envelope, not
a shaping engine. Always inspect the real rendered text afterwards, especially
with a fallback font.

The standard-library PNG backend now rasterizes common straight and cubic/quadratic
SVG paths, rounded rectangles and simple CSS classes. It fails explicitly on arcs,
transforms, gradients, filters, masks and clipping instead of silently dropping
those features. Use CairoSVG or a host renderer for the full SVG feature set; the
render report records which backend actually produced each PNG.

PNG rendering records fontconfig's actual family, font file, file SHA-256 and
glyph coverage for each text role. A concrete family such as `DejaVu Sans` must
resolve to that family; a generic alias such as `sans-serif` is explicitly marked
as an alias rather than misreported as a concrete match. With
`style_contract.require_font_match=true`, missing font evidence or missing glyphs
fail before PNG output is written. Pillow TrueType text is used when available;
otherwise the report says `bitmap-preview` and the agent must not describe that
preview as final typography.

Typography is checked by role as well as by allowed global sets. A title may not
quietly adopt the label size merely because that size exists elsewhere in the
series. Symbol hashes are computed from the complete `<symbol>` subtree and must
match both the first panel and the frozen ledger contract; matching IDs alone do
not prove component reuse.

## Incremental addition and replacement

Run the renderer with `--approved-dir /app/work/approved` and a new output directory.
An unchanged panel is copied only when its canonical panel specification, style hash,
asset-registry hash and recorded output hash all match, and the approved SVG still
contains the current series ID, symbol geometry and node order. The approved
directory is read-only and may not contain the output directory or vice versa. The
emitted `incremental_report.json` lists byte-identical reuse and newly compiled
panels.

If a style token changes, no old panel is reused under the new hash. Rebuild and
review the full series rather than mixing style generations.
