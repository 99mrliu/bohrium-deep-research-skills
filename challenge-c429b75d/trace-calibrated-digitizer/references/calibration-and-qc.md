# Calibration and recovery QC

## Coordinate evidence

A frame is described by `[left, top, right, bottom]` in source pixels. Explicit metadata has priority. Otherwise long neutral runs identify spines; tick marks are measured outside the frame so interior categorical positions are not confused with frame endpoints.

For linear axes, least squares fits

$$
v = a p + b.
$$

For logarithmic y axes, the fit is

$$
\log_{10} v = a p + b, \qquad v > 0.
$$

If explicit limits extend beyond the ticks and tick pixels cannot be measured, tick pixels are positioned by their transformed fractions within those limits. Percent labels become fractions (`50%` → `0.5`); numeric metadata remains unchanged. The reported RMS tick residual is expressed in pixels and is separate from curve-reading uncertainty.

## Color support and ownership

For target color $t$, observed color $c$, and white background $w$, estimate antialias coverage $\alpha$ by projecting $c-w$ onto $t-w$. Reconstruction residual and nearest-target ownership reject unrelated colors. For chromatic targets, nearly neutral pixels are excluded so gray gridlines cannot merge separated bars or create false curve candidates. The same rule is not applied to black/gray series.

## Path evidence

Each column supplies weighted vertical runs with center, spread, strength, and area. Dynamic programming balances color evidence against vertical displacement and gap length. It favors paths spanning the plot rather than short legend keys. Ramer–Douglas–Peucker simplification uses a 0.72-pixel tolerance after tracing; no scientific smoothing or spline interpolation is applied.

`recovery_qc.json` distinguishes:

- `supported_columns`: columns used by the selected path;
- `column_fraction`: support relative to all interior columns, naturally lower for dotted lines;
- `span_fraction`: horizontal span, which should remain high even for dashed lines;
- `median_vertical_spread_pixels`: local mark thickness, not a confidence interval for the original measurement;
- `non_baseline_candidates_rejected`: legend/floating color candidates excluded from standard bars.

A low dotted-line `column_fraction` alone is not failure. A short span, absent series, unreliable frame, or failed required output field is consequential.

## Review protocol

Check the source and rendered SVG at comparable aspect ratio. Inspect axis direction, log tick exponents, crossings, local extrema, line styles, series names/colors, bar centers/widths, legend contamination, and clipping. Do not replace numerical checks with visual similarity. If metadata and pixels conflict, preserve the conflict in QC and request a corrected plot box/tick mapping instead of silently forcing agreement.
