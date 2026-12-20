# Deck spec authoring contract

The Agent writes `/app/work/deck_spec.json` **after** `prepare.py`, using actual source text and audited layouts. UTF-8 JSON only.

## Top level

```json
{
  "spec_version": 1,
  "template_mode": "replace",
  "safe_in": [0.35, 0.3, 12.63, 6.8],
  "defaults": {
    "font_family": "Arial",
    "font_size_pt": 18,
    "font_floor_pt": 12,
    "line_spacing": 1.15,
    "autofit": false
  },
  "slides": []
}
```

- `template_mode: replace` removes existing template slides but retains masters/layouts/theme. `append` retains existing slides; new render page indexing then includes the existing pages, so use it deliberately.
- `safe_in` and all `box_in` values are `[x, y, width, height]` in inches. They are fixed; the solver does not arbitrarily move boxes.
- `autofit: false` keeps the requested size. `true` tries deterministic 0.5 pt decrements down to `font_floor_pt`; remaining overflow is an error and is never solved by going below the floor.
- Use a font family actually available in the runtime when possible. Font fallback is recorded, not silently treated as an exact match.

## Slide fields

- `id`: stable page key used in `evidence_map`.
- `layout`: exact layout name from `template_audit.json`; alternatively `layout_index` in flattened master/layout order.
- `title`: uses a real title/center-title placeholder if present, otherwise a fixed top safe-box text shape.
- `body`: newline-separated text. `bullets` is an array converted to `• ` prefixed editable lines.
- `title_style`, `body_style`: font/size/floor/spacing/color overrides.
- `notes`: real PowerPoint notes text.
- `evidence`: array of `{source, page, quote, section?}`. `source` is the input-relative path. Exact quotes are checked against whitespace-normalized extracted text. A locator without a quote must resolve to an existing source and page; its verification label distinguishes locator existence from exact textual support. Missing/invalid locators and absent evidence are partial.
- `shapes`: optional explicit editable text or image elements.

## Explicit shapes

```json
{
  "id": "figure-1",
  "kind": "image",
  "path": "materials/figure-1.png",
  "box_in": [0.7, 1.4, 6.1, 4.5]
}
```

```json
{
  "id": "takeaway",
  "kind": "text",
  "box_in": [7.1, 1.4, 5.4, 4.5],
  "text": "Short, source-supported takeaway",
  "font_size_pt": 20,
  "font_floor_pt": 14,
  "line_spacing": 1.15,
  "color": "#1E5B8C"
}
```

`box_norm` may replace `box_in` with fractions of slide width/height. `placeholder: <idx>` uses an actual placeholder on the newly created slide. Unsupported shapes and missing images are errors. Image boxes are containers: the placed image is centered and scaled by `min(container_width/source_width, container_height/source_height)` without distortion or crop.

## Geometry behavior

- Text is measured using Pillow `ImageFont` and discovered font files at 96 dpi, with deterministic word wrapping and character splitting for long/CJK tokens.
- Text-box margins are 0.06 inches. Line height is `font_size × line_spacing`.
- Unapproved content-box intersections are errors. Inherited decorative layout artwork is not counted as content collision.
- Every element is checked against the slide and safe box. PDF glyph boxes are checked again after export: matched spec text outside its fixed content box is an error; safe-box glyph outliers are inspection warnings because glyph bounds can differ from nominal Office boxes.
- No automatic continuation is implemented. To continue content, author another slide explicitly and verify its evidence and geometry.

## Result contract mapping

String, object, array, number, and boolean declarations in `output_contract.fields` are accepted. Common field names containing presentation/deck/PPTX, evidence/citation, render/audit/version, preview/PNG/contact, or PDF receive corresponding artifact values only in a type-compatible form. Arrays wrap a single path; object preview fields contain an `items` array; string render fields contain the run status. Reserved result keys keep their actual values. Unknown or unmeasured fields remain honest type-appropriate placeholders rather than invented content.
