# Template inheritance and export semantics

## Actual template use

`finish` opens the input `.pptx` or `.potx` directly with `python-pptx`; it never substitutes a fresh default presentation. Existing slides are removed as template examples while their slide masters, layouts, theme, and related parts remain in the package. Each requested slide is added through a selected actual layout. `layout_report.json` records the requested/selected layout, layout and master part names, inherited placeholders, slide part, and notes part. A requested-layout fallback is explicitly flagged.

Title/body placeholders are used where available. A textbox is an honest fallback when a layout lacks an appropriate placeholder; the slide still inherits the actual layout/master. Text is not rasterized. Body text uses a fixed readable baseline rather than automatic shrinking to fit unlimited content. Authors should split dense content into additional evidence-bound slides.

Figures from a cited PDF page are rendered by PyMuPDF, optionally cropped to a page-point `rect`. Alternatively, `asset_path` supplies actual image pixels while `source_path`/`page` retain the cited caption evidence. Image figures are converted through Pillow when needed. Placement calculates a contain rectangle from source pixel dimensions; both dimensions use one scale factor and cropping is zero. `layout_report.json` records source and placed aspect ratios.

## Notes and locators

Speaker notes are generated from the same validated assertions shown on the slide, concise source locators, and an optional explicitly non-factual delivery note. Every slide also has a short visible source footer. Full exact quotes remain in `evidence_ledger.md` instead of crowding the slide.

## Rendering is a diagnostic, not provenance

The exporter searches `PATH` and common executable locations for LibreOffice (`soffice`/`libreoffice`). When available and successful, PDF is an actual PPTX export. PNGs are generated with discovered `pdftoppm`; if unavailable or unsuccessful, PyMuPDF rasterizes the real PDF. Counts for PPTX slides, PDF pages, and PNGs are reported.

When LibreOffice is absent/fails, the fallback creates a real PDF and PNGs from validated spec content. Every fallback PDF page says it is **not a PPTX render**. This permits content inspection but does not establish template/layout/font fidelity, and final result status is at most partial. A page-count match under fallback is only spec/PDF/PNG parity, never a false PPTX visual-parity claim.

No font substitution, visual correctness, image fidelity, or Office availability is inferred from a zero exit code alone. Consult `render_status.json` and inspect PNGs. No external tools are auto-installed.
