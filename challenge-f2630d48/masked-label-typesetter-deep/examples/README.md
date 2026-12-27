# Explicitly synthetic end-to-end example

All shapes, old labels, corrected labels, and schematic marks are invented by
`make_example.py`; no external figure, real measurements, or scientific result is
used. The two old labels sit on known uniform white panels, so exact `solid`
background reconstruction is appropriate. **No image model was called for this
example.** Model-backed reconstruction is mandatory for nontrivial real-case
backgrounds; the regression suite separately verifies that a missing required
reconstruction produces partial rather than a fabricated correction.

From the isolated workspace root, run offline with Pillow:

```bash
export PYTHONDONTWRITEBYTECODE=1
python3 skill/scripts/make_example.py
python3 skill/scripts/self_test.py
```

The generator writes all runtime artifacts under `outputs/example/`:

- `source.png`: script-generated 1000×720 RGB source with deliberately misspelled
  old labels and protected invented schematics;
- `masks/label_1.png`, `masks/label_2.png`: reviewed binary authorization masks;
- `case.json`: synthetic case ID and dynamic output contract;
- `plan.json`: exact bilingual target strings, bounds, fonts, protected objects,
  and solid-background rules;
- `corrected.png`: final masked reconstruction plus deterministic Pillow text;
- `label_audit.json`: exact Unicode, language, size, bounds, clipping, collision,
  glyph, and contrast checks;
- `pixel_preservation.json`: exact source/final comparison outside the mask union;
- `result.json`: generated from `output_contract`;
- `run_metadata.json`: actual Pillow version, synthetic/model-call disclosure;
- `self_tests.json`: actual regression outcome after the second command; and
- `work/`: renderable plan, pretext background, and pre-delivery artifacts.

The regression suite also exercises explicit-font failures, obstacle-edge
placement, italic ink overhang, actual-ink collision auditing, extension-correct
JPEG export, and editable SVG export. Those tests create temporary artifacts and
do not add binary files to the submitted `skill/` tree.

Inspect `source.png` and `corrected.png` side by side at 100%. Only the two label
regions should differ. The concentration label retains the exact strings
`样本浓度（10⁻⁶ mol·L⁻¹）` and
`Sample concentration (10⁻⁶ mol·L⁻¹)`. The second label is exactly
`线粒体膜电位变化率` and `Mitochondrial membrane potential change rate`.
The English second label wraps between words; scientific tokens are never split.

`examples/synthetic_plan.json` and `examples/synthetic_case.json` are readable,
portable text versions of the input configuration. The PNGs and runtime JSON
outputs deliberately live outside `skill/`, keeping the submission bundle text
only.
