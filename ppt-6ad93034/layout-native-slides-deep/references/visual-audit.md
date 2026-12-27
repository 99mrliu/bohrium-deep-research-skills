# Render, layout, template and visual-diff semantics

## Real render chain

`apply` renders the pre-transaction PPTX and serialized candidate independently in a hidden work staging directory. LibreOffice (`soffice`) creates staged `baseline.pdf` and `final.pdf` with separate temporary profiles and output directories. `pdftoppm` rasterizes every PDF page at 120 dpi to `baseline_png/page-NNN.png` and `final_png/page-NNN.png`. If `pdftoppm` is absent, real PyMuPDF rasterization is an explicitly reported fallback. If LibreOffice is absent/fails, no PDF or diff is fabricated; the deck may remain a partial deliverable. The staged render tree is published only after all critical gates pass, so a rejected candidate cannot overwrite a prior formal preview.

Renderer versions/commands and output hashes are in `render/renderer_log.json`. Each PNG record includes dimensions and SHA-256. Rendering cannot certify scientific correctness, visual beauty, animation, video, or PowerPoint-specific behavior. LibreOffice font substitution and layout behavior may differ from desktop PowerPoint.

## Exact page diff

For pages with identical PNG dimensions, the engine compares RGB pixels with **no perceptual threshold**:

- `changed_pixels`: number of pixels with any unequal RGB channel.
- `changed_pixel_ratio = changed_pixels / total_pixels`.
- `mse_rgb_0_to_255`: sum of squared channel errors divided by `pixel_count * 3`; it is not PSNR and is not normalized to 0..1.
- `page-NNN-diff.png`: changed pixels in red over a dimmed final-page grayscale.

A page absent on one side is `added` or `missing` with ratio 1. Dimension mismatch is explicit. In edit/adapt, every page not named by an operation must have exactly zero changed pixels. `untargeted_zero_change: false` is a prepublication failure, not a global-reflow explanation. A targeted notes-only page may be unchanged. A target ratio of zero on a supposedly visible text/geometry edit requires review. Create-mode newly added pages must be targeted.

## Layout audit

`layout_audit.json` reports, per slide and stable shape key:

1. **Out of bounds:** any negative origin or right/bottom edge beyond the slide.
2. **Overlap:** pairwise positive-area intersections. Full-slide/90%-area objects, shapes whose names contain `background`, and explicit transaction `audit.overlap_allowlist` pairs are exempt. Other overlaps are `review`, not automatic defects.
3. **Text capacity estimate:** minimum explicit run font size (18 pt fallback), usable box dimensions after text margins, average glyph width `0.52em`, line height `1.2em`, and explicit newlines. `estimated_lines > estimated_available_lines` is an overflow risk.

Capacity is only a geometric heuristic. It does not measure actual font glyph widths, CJK wrapping, autosize, paragraph spacing, font substitution or renderer line breaking. A pass cannot prove no clipping; a risk is not a measured clipping event. Always combine it with rendered expected-text checks and visual inspection.

## Render consistency audit

`render_audit.json` checks:

- PPTX slide count equals final PDF page count;
- final PNG count equals PDF page count;
- baseline/final dimensions match when the page sets are comparable;
- normalized expected text occurs on the intended PDF page for `add_text`/`update_text`/`fill_placeholder`, plus replacement fragments from `replace_text_in_shape`;
- no extracted PDF text span lies outside the page rectangle (1 pt tolerance);
- declared PPTX run fonts and actual PDF font names are recorded for substitution review;
- PPTX, PDF and every PNG are bound by SHA-256.

Notes are intentionally not expected in slide PDF text. Missing expected text, count/dimension mismatch or out-of-page text fails before publication. A PDF text match proves presence in the extracted text layer, not that text is visually unclipped or well styled. Empty create baselines may be rendered by LibreOffice as a default-sized blank page; baseline/final dimension comparison is skipped when the inspected baseline has zero slides.

## Template and editability audits

`template_audit.json` compares byte hashes for slide masters, slide layouts, themes and inherited presentation properties. Any changed or missing inherited part fails before publication. Slide content is intentionally excluded.

`editability_audit.json` counts native text shapes, placeholder text shapes, pictures, notes pages, tables, charts and full-slide picture shapes. It is a structural check, not a visual or scientific certification.

## Rollback rendering

Rollback restores a real snapshot, verifies its normalized fingerprint, and rerenders that restored PPTX to final PDF/PNG. It writes a fresh render audit and marks diff `unavailable` with an explicit reason; an old transaction diff is never presented as rollback evidence.

## Required human/agent inspection

Open the baseline/final PNG for each targeted page, at least one untouched control, and red diff images. Look for clipping, accidental object movement, unreadable type, poor crop, font substitution and unintended template changes. Record residual issues in uncertainty. Metrics are evidence of change radius and rendering behavior, not an official benchmark score.
