# Semantic SVG object contract

## Object model

Each declared series owns one group:

```xml
<g id="series-001" data-series="control" data-kind="bar">
  <rect id="series-001-bar-001" x="…" y="…" width="…" height="…"
        fill="#56B4E9" data-series="control" data-x="-0.18" data-y="28"/>
</g>
```

A line may contain multiple paths when the raster has long unsupported gaps. Each path carries `data-rows`, equal to the number of CSV vertices represented by that path. Markers are separate circles and do not add CSV rows. Sum(path `data-rows`) + count(data-bound bar rects) must equal CSV row count.

Axis names, ticks, category labels, and legend entries are `<text>`. Group and object IDs are unique. `<image>` is forbidden, including base64 or linked raster. A visual resemblance produced by embedding the source image is a contract failure.

## Editing operations

- **Change a series color:** update its token in `style.json` and the corresponding SVG stroke/fill. Preserve series names and object IDs.
- **Change a label:** edit the SVG text node; do not convert it to a path. Keep coordinate meaning unchanged.
- **Change a recovered value:** edit the CSV row, the path vertex or bar geometry, and bar `data-x`/`data-y` where applicable. Rerun `audit_svg.py`; the audit checks accounting and identity, not whether an editor preserved the original scientific value.
- **Change spacing or bar width:** update the relevant rect geometry without changing its data binding. Preserve baseline direction and plot frame.
- **Remove an unsupported segment:** remove both its SVG object and corresponding CSV rows, update manifest counts, and rerun the audit.

## Review boundaries

`svg_audit.json` establishes structural editability and row accounting. It does not prove numerical fidelity to the raster. Numerical comparison requires an independent truth set (available only for synthetic fixtures) or visual/numerical review against the source. A valid SVG with accurate row counts can still contain a wrong digitized value, so both gates are required.

The manifest records calibration and recovery diagnostics beside object IDs. `status=complete` requires reliable frame detection, objects for every declared series, a passed audit, and populated required result fields. Structural success with missing series is partial, not complete.
