# Calibration, gaps, and error semantics

## Calibration model

For an axis with tick anchors `(p_i, v_i)`, fit one affine mapping by least squares.

Linear axis:

```text
v(p) = a p + b
```

Log10 axis:

```text
log10(v(p)) = a p + b
v(p) = 10**(a p + b)
```

Every log10 tick value must be greater than zero. Duplicate anchor pixels, nonfinite values, fewer than two anchors, and a zero/nonfinite fitted slope are invalid. Only the displayed numeric values enter the fit; the engine does not OCR them.

To express calibration error in pixel units, invert the fitted mapping at every original tick:

```text
p_hat_i = (v_i - b) / a                    linear
p_hat_i = (log10(v_i) - b) / a             log10
residual_i = p_hat_i - p_i
```

The absolute maximum and RMS residuals are reported. Maximum residual above the axis's `residual_max_px` rejects the run with nonzero exit. Raw anchors and signed residuals are preserved. Passing residuals means internal affine consistency only; it does not prove that labels, units, series, or axes were read correctly.

With two anchors, residuals can be zero even when both ticks were misread. Use additional genuine ticks when available and visually inspect the overlay.

## Reading uncertainty

For a selected pixel `p`, find its adjacent anchor segment. Outside the anchor envelope, the nearest end segment supplies the local slope. Let `delta_p` be the configured or dynamic pixel tolerance.

For a linear segment spanning `(p1,v1)` to `(p2,v2)`:

```text
units_per_pixel = abs((v2 - v1) / (p2 - p1))
delta_v = units_per_pixel * delta_p
interval = [v(p) - delta_v, v(p) + delta_v]
```

For log10:

```text
decades_per_pixel = abs((log10(v2) - log10(v1)) / (p2 - p1))
delta_decades = decades_per_pixel * delta_p
interval = [v(p) * 10**(-delta_decades), v(p) * 10**(+delta_decades)]
uncertainty = max(upper - v, v - lower)
```

The reported log `y_uncertainty` is a conservative symmetric scalar around the mapped center; `y_lower` and `y_upper` preserve the asymmetric multiplicative interval. The output also records local tick spacing and applied pixel tolerance.

For observed rows, dynamic y tolerance is:

```text
max(configured_y_tolerance, selected_component_height / 2)
```

For interpolated rows it is the configured y tolerance plus half the gap width. X uncertainty uses the configured x tolerance.

These are **reading intervals**, not statistical confidence intervals, standard errors, instrument precision, or scientific reproducibility estimates. They omit systematic error from wrong labels, perspective, blur, chart distortion, misleading axes, and incorrect legend assignment. Never report more confidence than the pixels support.

## Gap semantics

- `observed`: a color-matched component was selected and mapped within the allowed calibration domain.
- `interpolated`: an explicitly enabled short internal gap was linearly interpolated in pixel space; not a direct observation.
- `missing`: no selected component, an unhandled internal gap, or a leading/trailing absence.
- `outside_calibration`: a selected center fell outside an axis anchor envelope while extrapolation was disabled.

Every eligible x column remains in points CSV/JSON, so absent pixels cannot silently disappear. Internal gaps have start/end pixel locators and a handling field in JSON/audit. Leading and trailing absences count as missing rows but are not interpolated.

## Status and failure

Invalid JSON/schema, missing image, invalid ROI/RGB/tolerance, nonpositive log ticks, degenerate calibration, excessive residual, or output I/O errors stop with nonzero exit. Completed processing returns zero even when the digitized status is `partial`; this occurs when any series has fewer than two observed columns. The finalizer downgrades final `success` to `partial` for such a result.

A zero exit is not a scientific correctness certificate. Always compare the overlay with original pixels and reconcile original tables. Same-color overlap, vertical replicates, error bars, heavy compression, nonlinear image warping, and uncertain units can make manual review necessary.
