# Authoritative label ledger and observation format

## Build the ledger before editing

Transcribe the case's supplied targets verbatim. Include every visible label, even unchanged labels and `n = …` notes, so deletion cannot pass silently. Do not populate targets with OCR guesses or translations.

```json
{
  "case_id": "case-from-intake",
  "output_language": "bilingual",
  "labels": [
    {
      "id": "dose_zh",
      "pair_id": "dose",
      "target": "低剂量处理组",
      "language": "zh",
      "targeted": true,
      "allow_line_breaks": true,
      "source_region": [42, 88, 160, 44]
    },
    {
      "id": "dose_en",
      "pair_id": "dose",
      "target": "Low-dose treatment group",
      "language": "en",
      "targeted": true,
      "allow_line_breaks": true,
      "source_region": [42, 132, 190, 50]
    },
    {
      "id": "replicate_note",
      "target": "n = 3",
      "language": "und",
      "targeted": false,
      "allow_line_breaks": false
    }
  ]
}
```

- `id`: unique stable identifier; never reuse an ID for different text.
- `target`: exact authoritative string. Do not trim, normalize, or correct it.
- `language`: `zh`, `en`, `und` for numeric/symbol-only text, or `mixed` for one intentionally combined bilingual label.
- `pair_id`: associates the approved Chinese and English counterparts. Required for targeted bilingual labels. A `mixed` entry must be the only member of its pair and contain Chinese and Latin text.
- `targeted`: `false` protects an unchanged label; default is `true`.
- `allow_line_breaks`: permits layout-only reflow. It does not permit punctuation or whitespace changes. English can wrap at an existing space or after an existing hyphen/dash/slash, not in the middle of a word.
- `source_region`: optional `[x, y, width, height]` planning information, not a substitute for visual localization.

For English-only output, the validator rejects CJK in targeted text unless `allow_cjk` is explicitly set for an authoritative mixed-script term. Chinese text may legitimately contain Latin gene names, abbreviations, and units; the script therefore does not ban Latin in Chinese output.

## Record observations from the delivered artifact

```json
{
  "case_id": "case-from-intake",
  "output_language": "bilingual",
  "image_size": [1200, 800],
  "labels": [
    {
      "id": "dose_en",
      "text": "Low-dose treatment group",
      "rendered_lines": ["Low-dose treatment", "group"],
      "bbox": [42, 132, 190, 50],
      "method": "ocr+visual",
      "uncertainty": "none"
    }
  ]
}
```

Use `text` for the exact logical reading-order string, `rendered_lines` for actual visual lines, or both. With both, both comparisons must pass. `rendered_lines` must not be manufactured by copying the ledger: extract them from OCR, visual inspection, or the delivered vector DOM and state the method. Bounding boxes are optional, but when supplied the validator checks positive size, canvas bounds, and label-to-label overlap.

Run:

```bash
python scripts/validate_labels.py --ledger label_ledger.json \
  --observed label_observed.json --report label_audit.json
```

Exit codes: `0` encoded checks passed; `1` validation failed; `2` input could not be parsed. The report contains per-label expected/observed values and errors. Passing does not certify font appearance, OCR completeness, non-target pixels, or scientific correctness beyond the supplied authority.

## High-risk exact comparisons

Treat all of these as mismatches unless the target itself has that form:

- `IL-6` versus `IL6`; `IL–6` versus `IL-6`;
- `α-SMA` versus `a-SMA` or `alpha-SMA`;
- `10 µg/mL` versus `10 μg/ml` or `10 ug/mL`;
- `5 × 10⁻⁶` versus `5 x 10^-6`;
- `C-terminal` versus `C terminal` or `terminal`;
- `Wild-type` versus `Wildtype`;
- decomposed `e` + combining acute versus precomposed `é`;
- a removed ASCII word space or a newly inserted hyphen at a line break.

When OCR cannot distinguish two forms, mark uncertainty and use zoomed visual evidence; do not auto-normalize to force a pass.
