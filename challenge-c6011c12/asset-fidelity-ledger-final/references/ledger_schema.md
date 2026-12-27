# Asset/content ledger schema

`asset_ledger.json` is an object. All visible scientific claims and supplied asset identities come from the case; the ledger never introduces content.

## Top level

- `case_id`: copied verbatim from `case.json`.
- `svg_required`: boolean derived from the task/output contract.
- `assets`: list of immutable source assets.
- `figures`: one record per required output, including added and replaced figures.
- `style_contract`: optional frozen font family, allowed palette/stroke scales, semantic `typography_roles` and `asset_symbol_sha256` used by the mechanical SVG audit.
- `legend_order`: stable asset order repeated in every figure.
- `require_object_editable_svg`: when true, `<image>` and `foreignObject` cannot substitute for editable objects.

## Assets

```json
{
  "asset_id": "reactor-a",
  "source": "assets/reactor.png",
  "role": "canonical reactor-A depiction",
  "sha256": "64 lowercase hex characters after hashing the source"
}
```

`source` is relative to `/input` unless absolute. Hash the actual asset rather than a screenshot of a whole figure. If only an embedded asset is supplied, give the source figure and a precise crop/region locator in `role`; do not imply that a separate file exists.

The source asset hash proves file identity. The separate `asset_symbol_sha256`
contract proves that each output still embeds the same canonical geometry. Compute
the latter from the complete `<symbol id="asset-...">` subtree after the first
approved render, freeze it, and require every panel to match. Do not update it to
match a drifted panel.

## Figures

```json
{
  "figure_id": "overview",
  "source_figure": "figures/old-overview.png",
  "output_png": "overview.png",
  "output_svg": "overview.svg",
  "orientation": {"expected": "landscape", "observed": "landscape"},
  "node_count": {"expected": 4, "observed": 4},
  "required_assets": {"reactor-a": 1, "sensor-a": 2},
  "observed_asset_counts": {"reactor-a": 1, "sensor-a": 2},
  "text_checks": [
    {"text": "Reactor A", "preserved": true},
    {"text": "2 mM", "preserved": true}
  ],
  "layout_preserved": true,
  "visual_inspection": {
    "inspected": true,
    "passed": true,
    "notes": "Compared source and output at full size; four nodes, A→B direction and labels unchanged."
  },
  "preserved_regions": [
    {"source_region": "top-left kinetic inset", "requirement": "curves, axes and numeric ticks unchanged"}
  ]
}
```

`expected` and `required_assets` are frozen **before generation**. `observed` values are written **after image inspection**. An output with no supplied text may use an empty `text_checks` only after explicitly recording that the source contains no text; the bundled audit intentionally requires a non-empty inventory, so for that case record `{"text":"[source has no text]","preserved":true}` and explain this sentinel in the visual notes rather than inventing visible text.

For additions, `source_figure` points to the provided layout sketch or a source series figure used for orientation/layout comparison; describe the distinction in notes. For replacements, expected counts include unchanged and replacement objects as required by the case, not estimates made from the generated result.

Set booleans to `false` when uncertain. A truthful failed audit is preferable to a false pass. `series_guard.py` mechanically validates values and files; its `manual_assertions_not_independently_verified` field names exactly the observations that remain agent-reported.
