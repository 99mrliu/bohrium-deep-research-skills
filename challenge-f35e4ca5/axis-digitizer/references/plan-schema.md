# Plan schema: `axis-digitizer-plan-v1`

The plan is authored by the agent after looking at the actual image. Paths in `image` are resolved relative to the plan file unless absolute. JSON must be UTF-8 and contain no NaN or Infinity.

## Pixel and ROI conventions

- Pixel coordinates are zero-based with origin at the original image's **top-left**.
- An anchor's `pixel` is its x coordinate for the x axis, or its y coordinate for y/y2.
- `roi` is `[x0, y0, x1, y1]`, with x0/y0 inclusive and x1/y1 exclusive.
- Calibration is least squares over all supplied tick anchors. Anchor objects are retained verbatim in output; optional `label` or source notes are allowed.
- Extraction outside the min/max anchor pixel envelope is disabled by default per axis. Enable `allow_extrapolation` only with an explicit warning.

## Complete skeleton

```json
{
  "schema_version": "axis-digitizer-plan-v1",
  "image": "original-chart.png",
  "axes": {
    "x": {
      "scale": "linear",
      "unit": "s",
      "residual_max_px": 1.0,
      "allow_extrapolation": false,
      "anchors": [
        {"pixel": 90, "value": 0, "label": "0"},
        {"pixel": 310, "value": 5, "label": "5"},
        {"pixel": 530, "value": 10, "label": "10"}
      ]
    },
    "y": {
      "scale": "linear",
      "unit": "mV",
      "residual_max_px": 1.0,
      "anchors": [
        {"pixel": 400, "value": 0, "label": "0"},
        {"pixel": 230, "value": 50, "label": "50"},
        {"pixel": 60, "value": 100, "label": "100"}
      ]
    },
    "y2": {
      "scale": "log10",
      "unit": "counts",
      "residual_max_px": 1.0,
      "anchors": [
        {"pixel": 400, "value": 1, "label": "1"},
        {"pixel": 230, "value": 10, "label": "10"},
        {"pixel": 60, "value": 100, "label": "100"}
      ]
    }
  },
  "series": [
    {
      "id": "trace_from_legend_A",
      "axis": "y",
      "rgb": [214, 39, 40],
      "color_tolerance": 30,
      "pixel_tolerance": {"x": 0.5, "y": 1.0},
      "roi": [90, 60, 531, 401],
      "extraction": {
        "selection": "nearest_previous",
        "vertical_link_gap": 0,
        "max_step_px": 20,
        "interpolate_gaps": false,
        "max_gap_columns": 0,
        "min_observed_fraction": 0.8
      }
    },
    {
      "id": "trace_from_legend_B",
      "axis": "y2",
      "rgb": [31, 119, 180],
      "color_tolerance": 30,
      "pixel_tolerance": {"x": 0.5, "y": 1.0},
      "roi": [90, 60, 531, 401],
      "extraction": {
        "selection": "largest",
        "interpolate_gaps": false,
        "max_gap_columns": 0
      }
    }
  ]
}
```

`y2` is optional. x and y are required. Only `x`, `y`, and `y2` keys are accepted; a second x axis is not implemented.

## Axis fields

| Field | Required/default | Meaning |
|---|---|---|
| `scale` | required | `linear` or `log10`. Log tick values must be strictly positive. |
| `unit` | default `""` | Displayed unit after resolving prefixes and scale annotations. Empty means unknown, not unitless. |
| `anchors` | required | At least two `{pixel, value}` objects. Pixels must be unique and finite. More anchors expose nonlinear/misread calibration through residuals. |
| `residual_max_px` | default `1.0` | Maximum accepted absolute inverse-fit residual. Must be nonnegative. |
| `allow_extrapolation` | default `false` | Whether values outside the anchor pixel envelope may be mapped. |

## Series fields

| Field | Required/default | Meaning |
|---|---|---|
| `id` | required | Unique, nonempty series identifier based on actual legend/visual evidence. |
| `axis` | default `y` | `y` or independent `y2`. This choice is never inferred from color. |
| `rgb` | required | Three integer channel values, each 0–255, sampled from the intended trace. |
| `color_tolerance` | default `30` | Euclidean RGB distance threshold; 0 selects exact RGB only. |
| `roi` | required | Tight half-open integer rectangle within image bounds. |
| `pixel_tolerance.x/y` | defaults `0.5`/`1.0` | Base pixel reading tolerances used with local tick spacing. Not RGB tolerance. |
| `extraction.selection` | default `nearest_previous` | `nearest_previous` tracks a component subject to `max_step_px`; `largest` always picks the largest y component. |
| `extraction.vertical_link_gap` | default `0` | Number of empty vertical pixels allowed within one component. |
| `extraction.max_step_px` | default `1000000` | Maximum jump for nearest-previous tracking; if exceeded, largest component is chosen and a reset is audited. |
| `extraction.interpolate_gaps` | default `false` | Enables linear interpolation in pixel space for internal missing runs only. |
| `extraction.max_gap_columns` | default `0` | Largest internal gap eligible for interpolation. Larger gaps remain missing. |
| `extraction.min_observed_fraction` | default `0` | QA warning threshold in [0,1], not a license to discard missing rows. |

## Extraction behavior

For each eligible x column, matching ROI pixels are split into vertical components. The selected component center becomes the candidate y pixel. Component vertical half-spread increases the base y pixel tolerance when larger. A center outside the y anchor envelope becomes `outside_calibration` unless extrapolation was explicitly enabled.

Every eligible column receives a CSV/JSON row. Missing internal runs are listed in `gaps`. If interpolation is enabled and the run is short enough, rows become `interpolated`; otherwise they stay `missing` or `outside_calibration`. Leading/trailing absent pixels are never extrapolated by gap interpolation. Interpolation is linear in **pixel** coordinates, including on log10 axes, and its y tolerance grows by half the gap width.

The engine extracts one center per column, not all markers or vertical replicates. Scatter series with multiple y values at the same x need manual separation or a different tool.

## Output locators

Each point retains `source_image`, `roi`, `x_pixel`, and a `source_locator` of the form:

```text
/path/to/image.png#pixel-column=310;roi=90,60,531,401
```

The digitized JSON also stores resolved plan/image paths and SHA-256 hashes. Raw tick anchors, fitted coefficients, predicted anchor pixels, and signed residuals remain available for independent review.
