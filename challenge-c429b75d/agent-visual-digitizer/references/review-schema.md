# agent_review.json v1

This file is authored by the runtime Agent after it visually opens the source image. It is not produced by raster recognition.

## Required top-level fields

| Field | Meaning |
|---|---|
| `schema_version` | Integer `1`. |
| `image_sha256` | SHA256 of the exact PNG/JPG input. `review_template.py` fills this. |
| `image_size` | `[width, height]` in pixels. |
| `reviewed_by` | Non-empty identity of the reviewing Agent; `TODO` is rejected. |
| `visual_notes` | At least 12 non-placeholder characters describing what was actually seen. |
| `plot_box` | `[left, top, right, bottom]` absolute pixels, origin at image top-left. |
| `axes` | `x.ticks` and `y.ticks`; each tick is `{ "value": number, "pixel": number }` or `[value, pixel]`. Include both axis endpoints. |
| `series` | One entry for every series declared in meta, using the exact meta name. |

The script verifies the actual PNG/JPEG dimensions and SHA256. A stale review is rejected rather than silently reused.

## Line series

Use one of two mutually exclusive representations:

```json
{
  "name": "signal",
  "pixel_points": [[80, 400], [340, 180], [600, 300]],
  "points": []
}
```

or, when direct data estimates are more reliable:

```json
{
  "name": "signal",
  "pixel_points": [],
  "points": [[0, 1.2], [5, 6.1], [10, 3.4]]
}
```

At least two finite points are required. Points must be ordered by increasing x and lie inside the meta axis ranges. Pixel points are mapped through the reviewed axis calibration; direct points are checked against the same ranges.

## Bar series

Pixel bars:

```json
{
  "name": "condition",
  "pixel_bars": [
    {"x_px": 160, "value_px": 344, "width_px": 48},
    {"x_px": 280, "value_px": 230, "width_px": 48}
  ],
  "bars": []
}
```

Direct bars:

```json
{
  "name": "condition",
  "pixel_bars": [],
  "bars": [
    {"x": 1.54, "y": 2.0, "width": 0.92},
    {"x": 3.85, "y": 5.0, "width": 0.92}
  ]
}
```

`width` is in x-data units. Alternatively provide `width_px`. The bar baseline comes from the meta series `baseline`, falling back to the y-axis minimum.

## Calibration rules

- Pixel x increases rightward; pixel y increases downward.
- At least two distinct value/pixel pairs are required per axis.
- Reviewed tick values must include the meta axis minimum and maximum.
- Linear axes are fitted in value space; log axes are fitted in `log10` space.
- Do not use truth files, filenames, or guessed smooth functions as evidence.

## Honest failure

Missing review, placeholder notes, image hash/size mismatch, inverted axes, incomplete endpoint coverage, undeclared series, malformed points, and out-of-range values all produce `result.json` with `status: "failed"` and exit code 3. The script removes stale CSV/SVG files so a failed run cannot masquerade as a successful one.
