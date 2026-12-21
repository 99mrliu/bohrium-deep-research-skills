# Synthetic minimal example (offline; not an image-model test)

This deliberately small figure starts with `Control`, `LPS`, and an English-only title. The approved bilingual ledger expands them to `未处理对照` / `Untreated control`, `脂多糖刺激组` / `Lipopolysaccharide-stimulated group`, and `巨噬细胞活化 / Macrophage activation`. The unchanged `n = 3` label and all graphic/arrow DOM nodes must survive.

From the competition directory run:

```bash
PYTHONDONTWRITEBYTECODE=1 python skill/scripts/run_synthetic_example.py
```

Pillow is needed only for PNG drawing. Ledger validation and result generation use the Python standard library. No network, renderer, OCR, credentials, or image model is used.

The script actually executes the SVG edit, PNG drawing, validator CLI, and result-builder CLI. It writes outside the text-only submission bundle:

- `outputs/example/corrected.svg`: editable text/tspans; only the target labels group differs;
- `outputs/example/corrected.png`: deterministic 840 × 400 raster drawing;
- `outputs/example/label_observed.json`: text extracted from the corrected SVG DOM;
- `outputs/example/label_audit.json`: exact comparison, box checks, and non-target canonical XML hashes;
- `outputs/example/edit_manifest.json`: explicit `image_model_invoked: false` and `ocr_invoked: false`;
- `outputs/example/result.json`: generated from the example's closed `output_contract`.

The English treatment label wraps after its **existing** hyphen. This checks reflow without dropping `stimulated` or `group`; it is not permission to hyphenate arbitrary words.

Limitations: SVG DOM agreement is not independent OCR. Direct Pillow drawing does not test SVG rendering, generative editing, font fallback on a real figure, or visual preservation of model output. Programmatic size/non-target checks do not replace visual inspection.
