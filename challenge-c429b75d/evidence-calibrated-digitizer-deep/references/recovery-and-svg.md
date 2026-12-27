# Recovery and editable SVG contract

## Color ownership

For target color `c`, project each pixel `p` onto the white-to-target ray:

```text
alpha = clip(dot(p - 255, c - 255) / |c - 255|^2, 0, 1.25)
residual = |p - 255 - alpha * (c - 255)|
support = alpha * exp(-0.5 * (residual / 30)^2)
```

Pixels with low alpha, high residual or nearer ownership by another declared color are rejected. Equal-distance ownership is allowed for duplicate colors. Chromatic targets reject neutral grid pixels. Long neutral rows/columns are suppressed only for neutral/black targets, avoiding accidental deletion of tall colored bars.

## Error bars and paths

Error-bar candidates are straight vertical runs at least 12 pixels long with horizontal support at both ends. Endpoint rows are refined to the strongest cap row. Stems are removed before curve tracing and attached to the nearest path within 12 pixels; this prevents vertical stems from becoming false curve jumps.

Curve tracing uses weighted column candidates and dynamic programming. Transition cost includes gap length, absolute slope and squared slope. Duplicate-color groups seed paths from distinct left-edge candidates, then trace residual support if needed. Paths are sorted by continuity and matched to solid/dashed/dotted declarations.

Long unsupported gaps remain separate SVG path segments. Ramer–Douglas–Peucker simplification uses a 0.45-pixel tolerance; CSV retains the unsimplified supported columns.

## Bars

Colored columns are grouped and row bands must reach the declared baseline within 4.5 pixels. The value edge is the band edge farther from the baseline, which handles both positive and negative bars. Measured pixel width is retained in SVG. Legend swatches and non-baseline fragments are rejected.

## SVG invariants

- Labels, ticks and legend entries are live `<text>`.
- Every declared series has its own `<g data-series="...">`.
- Curves are `<path>`, bars are `<rect>`, error bars are `<line>` stems/caps.
- IDs are stable and unique; bars carry `data-x`/`data-y`; error stems carry lower/upper data attributes.
- The source raster is never embedded.
- `svg_manifest.json` records CSV rows, simplified SVG point rows and object IDs.

`audit_output.py` independently reparses CSV/XML/JSON and checks the exact CSV header, finite numeric values, series grouping, vector presence, unique IDs, live text, no raster, uncertainty presence and valid result status.
