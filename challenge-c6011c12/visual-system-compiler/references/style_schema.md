# Visual-system specification

The compiler consumes one UTF-8 JSON file. All coordinates are in each figure's own viewBox. No automatic layout is performed.

## Tokens and components

```json
{
  "case_id": "case-id-from-input",
  "version": "1.0.0",
  "canvas": {"width": 1200, "height": 675},
  "tokens": {
    "font_family": "Arial, Helvetica, sans-serif",
    "font_sizes": {"title": 28, "label": 18, "small": 14},
    "colors": {
      "ink": "#17324D",
      "background": "#F7FAFC",
      "primary": "#168C96",
      "secondary": "#D9822B",
      "accent": "#67A05B"
    },
    "stroke_width": 2.5,
    "corner_radius": 14
  },
  "components": {
    "reactor-main": {"kind": "reactor", "color": "primary", "outline": "ink"},
    "sensor-main": {"kind": "sensor", "color": "secondary", "outline": "ink"},
    "custom-pump": {"kind": "image", "href": "assets/pump.png"}
  }
}
```

Color values are #RRGGBB. `color` and `outline` first resolve a token name; a direct #RRGGBB value is also accepted but must belong to the frozen palette to pass verification. `image` assets are PNG/JPEG relative to `--asset-root`; the compiler embeds their bytes in every SVG and records SHA-256 in `visual_system.resolved.json`.

Built-in vector kinds are `reactor`, `sensor`, `cell`, and `molecule`. They are deliberately limited geometric components, not universal scientific icons. Use a supplied or intentionally generated image component when these primitives would misrepresent the object.

## Figures

```json
{
  "id": "overview",
  "title": "Synthetic overview",
  "width": 1200,
  "height": 675,
  "nodes": [
    {"id": "sample", "component": "molecule-main", "x": 190, "y": 300, "scale": 1.0, "label": "Sample"},
    {"id": "reactor", "component": "reactor-main", "x": 560, "y": 300, "scale": 1.0, "label": "Reactor"}
  ],
  "edges": [
    {"id": "transfer", "from": "sample", "to": "reactor", "kind": "arrow", "label": "transfer"}
  ]
}
```

Node and edge ids must be unique within their respective figure. `kind` is `arrow`, `inhibit`, or `link`; `dashed:true` preserves a dashed relation only when the source specifies it. Coordinates mark component centers. Labels remain SVG text and are never converted to paths. `scale` changes component and label offset, not the global font tokens.

Optional per-figure `width` and `height` override the base canvas. This allows portrait and landscape figures in one series while retaining a common visual system. Compile-time x/y values should be transcribed or scaled consistently from the supplied source; the compiler does not infer source positions.

## Outputs and invariants

- Every figure embeds the same canonical `defs` string, including all components and markers.
- Every node has one `<use href="#component-...">`, so changing a component definition updates the entire series on recompilation.
- `asset_stage_map.json` binds each stage node to a stable component id and raster hash when applicable.
- Verification checks shared defs, font token, allowed palette, labels, canvas, node/edge counts and component mapping. It does not establish that a transcribed scene is scientifically true; the agent must perform that comparison against the source.

`board` compiles only tokens and currently available components so that a style plate can be created before missing model assets exist. `compile` requires every referenced component and figure asset to exist. This is intentional fail-fast behavior.
