# Style, manifest, and asset-stage schemas

All files are UTF-8 JSON. Paths in manifests/maps are relative to the containing file. The scripts never fetch assets or install dependencies.

## `series-manifest/v1`

```json
{
  "schema_version": "series-manifest/v1",
  "series_id": "case-specific-series",
  "synthetic_fixture": false,
  "assets_map": "assets_map.json",
  "panels": [
    {"id": "overview", "source": "working/overview.svg", "output": "overview.svg"},
    {"id": "detail", "source": "working/detail.svg", "output": "detail.svg"}
  ]
}
```

`series_id`, panel IDs, and output names must be unique/stable. Output names must be safe relative `.svg` paths without `..`. For a replacement, retain the panel ID and output name but point `source` to the replacement working SVG. For an addition, use a new ID/output.

## `series-style/v1`

A style has `tokens`, `roles`, and optional `markers`. A string beginning with `$` references a token. Token aliases and cycles are resolved deterministically; unknown names/cycles fail.

```json
{
  "schema_version": "series-style/v1",
  "tokens": {
    "font.family": "Arial, Helvetica, sans-serif",
    "font.size.label": "13px",
    "color.ink": "#183042",
    "stroke.object": "1.4",
    "marker.size": "7"
  },
  "roles": {
    "label": {
      "font-family": "$font.family",
      "font-size": "$font.size.label",
      "fill": "$color.ink"
    },
    "node": {
      "fill": "#DCE5EC",
      "stroke": "$color.ink",
      "stroke-width": "$stroke.object"
    },
    "connector": {
      "fill": "none",
      "stroke": "$color.ink",
      "stroke-width": "1.8",
      "marker-end": "arrow"
    }
  },
  "markers": {
    "arrow": {
      "viewBox": "0 0 10 10",
      "refX": "9", "refY": "5",
      "width": "$marker.size", "height": "$marker.size",
      "orient": "auto",
      "path": "M 0 0 L 10 5 L 0 10 z",
      "fill": "$color.ink"
    }
  }
}
```

Supported role properties are fill/fill-opacity/fill-rule, stroke and common stroke width/opacity/cap/join/dash properties, font family/size/weight/style, opacity, color, marker-start/mid/end, and text-anchor. Marker property value `arrow` refers to `markers.arrow`; `none` remains none. Each marker becomes local ID `ssc-arrow`. Presentation attributes mirror generated CSS so editability does not depend on CSS-variable support.

`style_tokens.json` is the reusable frozen artifact. Its `style_sha256` hashes canonical resolved tokens, roles, and markers, not file formatting. `style.css` is generated from the same resolved payload. Manual edits to either are detected by `verify`.

To freeze tokens without compiling panels:

```bash
python3 scripts/style_compiler.py tokens --style style.json --output-dir frozen-style
```

## `asset-stage/v1`

```json
{
  "schema_version": "asset-stage/v1",
  "assets": {
    "sample_tube": {
      "path": "assets/sample_tube.svg",
      "stages": ["sample", "incubate"],
      "description": "specified source asset"
    }
  },
  "bindings": [
    {"panel": "overview", "stage": "sample", "asset": "sample_tube", "target": "tube-overview"}
  ]
}
```

The corresponding working panel contains one placeholder:

```svg
<use id="tube-overview" data-asset="sample_tube" data-role="asset"
     x="40" y="90" width="54" height="54" />
```

An asset root needs `viewBox`, or numeric `width` and `height`. Its visible children use roles from the same style, for example `icon-fill`, `icon-accent`, and `icon-line`. The asset is cloned into a local `symbol`; internal IDs/references are prefixed. Each binding records asset path, SHA-256, stage, panel, target, symbol ID, resolved count, and source reuse in `asset_registry.json`. Registered source assets are also copied to output-local `assets/<asset-id>.svg`; registry paths and hashes refer to these reusable copies, while `source_path` retains the original map-relative string. `verify` checks those copies and their hashes.

One binding represents one target occurrence. Use one binding per required occurrence, even when the same asset is reused. A binding whose stage is absent from the asset's `stages` fails. To enforce total counts, inventory `len(bindings)` by asset and stage before compilation and compare with the task; the compiler enforces every declared binding exactly once but cannot infer an omitted requirement.

## Reuse rules

Retain the source snapshot, manifest, style source, frozen tokens, asset map/assets, `audit.json`, and approved SVGs together. `audit.json` is the approval manifest: it contains per-panel source/output hashes and protected-content evidence. A future compile may use it through `--approved-dir` only when panel ID, source hash, output name, and frozen style hash agree. The approved directory is read-only and must differ from the new output directory.
