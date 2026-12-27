# Render plan schema 1.0

`run_case.py` consumes a reviewed plan; it deliberately does not infer scientific
translations or target locations from an arbitrary figure. Paths in an input plan
are resolved relative to that plan. `label_layout.py` writes absolute asset paths
into `plan.rendered.json` so later stages can run in a different work directory.

## Complete template

```json
{
  "schema_version": "1.0",
  "case_id": "must-match-case-json",
  "source_image": "/input/source.png",
  "reconstructed_image": "/app/work/reconstructed.png",
  "reconstruction_provenance": {
    "called": true,
    "tool": "actual tool name",
    "output": "/app/work/reconstructed.png"
  },
  "language_mode": "bilingual",
  "font_paths": [
    "/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc",
    "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf"
  ],
  "font_indexes": [0, 0],
  "min_font_size": 14,
  "max_font_size": 30,
  "line_spacing": 1.15,
  "padding": 4,
  "label_gap": 2,
  "min_contrast": 4.5,
  "protected_objects": [
    {"id": "curve_and_arrow", "bbox": [80, 210, 740, 560]}
  ],
  "labels": [
    {
      "id": "concentration",
      "mask": "/app/work/masks/concentration.png",
      "bounds": [45, 35, 470, 175],
      "text": {
        "zh": "样本浓度（10⁻⁶ mol·L⁻¹）",
        "en": "Sample concentration (10⁻⁶ mol·L⁻¹)"
      },
      "language_order": ["zh", "en"],
      "align": "center",
      "valign": "center",
      "background": {"strategy": "model"},
      "plate": {"allow": false}
    }
  ]
}
```

## Global fields

| Field | Required | Meaning |
|---|---:|---|
| `schema_version` | yes | Literal `1.0`. |
| `case_id` | recommended | Must agree with `case.json` when both are present. |
| `source_image` | yes | RGB/RGBA raster. Comparison is against its decoded pixels. |
| `reconstructed_image` | for model backgrounds | Actual full-canvas image-edit result; no silent resize. |
| `language_mode` | no | `zh`, `en`, or `bilingual`; default `bilingual`. A label can override it. |
| `font_paths` | usually | Ordered fallback fonts. A non-empty list is authoritative and exclusive; every path must exist. Common Noto, PingFang, Arial, and DejaVu locations are searched only when no explicit list is supplied. |
| `font_indexes` | no | TTC indexes with exactly one nonnegative integer per resolved font path. Omit for ordinary fonts. |
| `min_font_size`, `max_font_size` | no | Inclusive integer pixel sizes; defaults 12 and 32. Labels can override. |
| `line_spacing` | no | 1.0–2.5, default 1.15. |
| `padding` | no | Nonnegative inset inside target bounds, default 4 px. |
| `label_gap` | no | Extra clearance used during label placement, default 2 px. |
| `min_contrast` | no | Minimum conservative contrast ratio, default 4.5. |
| `protected_objects` | no | Reviewed object bounding boxes. `allow_label_overlap` must be explicitly true to exempt one; avoid doing so for key graphics. |

Font fallback is per character/run and checked against the SFNT Unicode cmap.
The renderer does not normalize Unicode, silently replace unsupported glyphs, or
append undeclared fallback fonts to an explicit list.
Set `MASKED_LABEL_FONT`, `MASKED_LABEL_FONT_CJK`, and/or
`MASKED_LABEL_FONT_LATIN` if the runtime supplies fonts at unusual paths.

## Label fields

| Field | Required | Meaning |
|---|---:|---|
| `id` | yes | Unique nonempty string. |
| `mask` | one mask form | Full-canvas binary L/convertible image, 0/255 only. |
| `mask_rect` | one mask form | Alternative reviewed half-open `[x0,y0,x1,y1]`; generated as binary. |
| `bounds` | yes | Permissible half-open text/plate rectangle within canvas. |
| `text.zh`, `text.en` | by mode | Exact supplied strings. `zh` needs only Chinese, `en` only English, `bilingual` both. |
| `language_order` | no | Bilingual group order: `['zh','en']` (default) or `['en','zh']`. |
| `align` | no | `left`, `center`, or `right`; preferred candidate and per-line alignment. |
| `valign` | no | `top`, `center`, or `bottom`; preferred block position. |
| `color` | no | Exact `[R,G,B]`/`[R,G,B,A]`. If omitted, black/white is selected by contrast. |
| `background` | no | Default is deliberately `model`, preventing accidental painting over old ink. |
| `plate` | no | `{'allow': false}` by default. If allowed, an opaque plate must remain in bounds/mask and avoid all obstacles. Optional `color`, `padding`. |

Background rules:

```json
{"strategy": "model"}
{"strategy": "model", "reconstructed_image": "/app/work/label_specific.png"}
{"strategy": "solid", "color": [255, 255, 255]}
{"strategy": "original"}
```

Use `solid` only for a truly uniform known region. Use `original` only if no old
ink needs removal. Label-specific reconstruction overrides the global path.
Authorized masks may not overlap.

## Exact wrapping representation

Explicit `\n` separates paragraphs; bilingual groups are also separate paragraphs
with a small group gap. Whitespace-delimited non-CJK runs are indivisible, which
protects strings such as `H₂O`, `10⁻⁶`, `mol·L⁻¹`, `Na+/K+-ATPase`, and `P<0.05`.
CJK characters may wrap individually, subject to opening/closing punctuation
checks. If greedy wrapping would leave opening punctuation at a line end, the
punctuation moves to the following line; closing punctuation at a line start pulls
one preceding indivisible token onto its line, preserving any intervening whitespace
in that token's new line. A soft line record stores `break`: the exact whitespace
(possibly an empty string) replaced by the visual line break. Thus:

```text
reconstructed paragraph = line[0].text + line[0].break + line[1].text + ...
```

The audit repeats this reconstruction and compares the full string, SHA-256, and
codepoint list with the case plan. Merely checking similar visible words is not
accepted.

## Placement and failure behavior

Sizes descend from maximum to minimum. At each size the engine wraps by measured
font-run widths, computes ascent/descent line boxes, and tries the preferred
position, the historical grid, then obstacle-edge positions. Actual glyph alpha is
measured before placement so italic overhang is included. A candidate is accepted
only if its whole conservative text/plate box and actual ink:

- is inside target bounds and the authorized mask;
- intersects no protected or previously placed label rectangle or ink pixel;
- meets contrast against every pretext background pixel in the actual ink box, or
  against an explicitly allowed opaque plate; and
- uses no missing glyph and no size below the minimum.

Actual glyph alpha and collisions are audited again after rendering. If no candidate passes, the
pipeline returns partial with the recent fit errors. It never resolves failure by
splitting a scientific token, clipping, shrinking too far, or changing non-target
pixels.

Layout and audit both sample contrast over the same actual-ink bounding box (or
the opaque plate). Background pixels inside the larger advance box but outside
actual ink therefore cannot cause a contradictory audit failure.
