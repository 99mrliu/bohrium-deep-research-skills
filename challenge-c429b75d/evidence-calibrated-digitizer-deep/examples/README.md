# Synthetic validation example

Run:

```bash
sh examples/run_example.sh /tmp/c429b75d-deep-example
```

The script generates seven original charts with Pillow/NumPy, writes private truth separately, executes the real `/input`-style adapter for each case, and verifies numerical error, error-bar endpoints, negative bars, same-color path separation, SVG structure and result status.

Covered cases:

1. `linear_lines`: crossing solid/dashed lines and five error bars.
2. `log_lines`: log-y axis with solid and dotted series.
3. `normalized_lines`: 0–1 y axis and no explicit plot box.
4. `negative_bars`: two negative and two positive bars around zero.
5. `jpeg_lines`: JPEG compression, antialiasing and circle markers.
6. `nonuniform_log_ticks`: log ticks at 1,2,5,10,20,50,100,200,500,1000.
7. `same_color_lines`: two same-color series separated by line style.

No image or truth file is stored in the submitted Skill tree. Generated files are synthetic and are not official benchmark data.
