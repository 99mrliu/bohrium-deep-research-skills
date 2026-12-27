# Calibration and uncertainty

## Frame and ticks

An explicit `plot_box`, `plot_bbox`, `axes_box` or `plot_area` is accepted as `[left, top, right, bottom]` in pixels or normalized 0–1 coordinates. Otherwise the detector scores long neutral runs by `run_length * (0.15 + darkness/255)` and selects separated top/bottom and left/right pairs. A fractional fallback has confidence 0.30 and cannot produce `complete`.

Tick centers are measured in a narrow band outside the bottom/left spine. If minor ticks produce extra candidates, ordered dynamic programming selects the subset nearest metadata-predicted positions. Predicted positions use axis limits, not the assumption that every tick is equally spaced:

```text
linear:  fraction = (tick - min) / (max - min)
log:     fraction = (log10(tick) - log10(min)) / (log10(max) - log10(min))
pixel    = endpoint0 + fraction * (endpoint1 - endpoint0)
```

The final map is least-squares fitted in the transformed coordinate:

```text
linear:  value       = slope * pixel + intercept
log:     log10(value) = slope * pixel + intercept
```

`calibration.json` records tick values, labels, measured pixels, pixel source, slope/intercept and RMS residual in pixels. A residual above roughly one pixel warrants visual review.

## Local uncertainty

For each recovered y pixel `p`, the local half-pixel envelope is:

```text
center = value_at(p)
minus  = |center - value_at(p - 0.5)|
plus   = |center - value_at(p + 0.5)|
```

This is a calibration/antialiasing envelope, not a statistical confidence interval. Detected error-bar stems additionally report visible lower/upper values after cap-center refinement. JPEG blocking, line width, marker width, occlusion and color ambiguity can dominate this nominal envelope.

All values remain estimates of visible marks. They must not be presented as recovered raw measurements.
