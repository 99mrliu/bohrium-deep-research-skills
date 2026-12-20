# Rendering and audit semantics

## Real template resolution

`template_audit.py` uses `python-pptx` plus the OPC relationship API. For every existing slide it compares `slide.slide_layout` with the relationship returned by `slide.part.part_related_by(RT.SLIDE_LAYOUT)`. It records part names, layout names, placeholders and geometry. Masters are enumerated with their layouts and shapes. Theme fonts/colors are read through the master's actual theme relationship and DrawingML XML. `finish.py` repeats this audit on the saved presentation and nests it under `generated_deck_audit`.

This proves package-level inheritance and editable-shape construction; it does not by itself certify visual quality or scientific correctness.

## Export

LibreOffice is found on `PATH` as `soffice` or `libreoffice`, with platform-standard application locations as fallback. An isolated user profile under the caller's work directory avoids shared-profile mutation. The real conversion command and return code are logged. PDF is copied to `presentation.pdf` only if LibreOffice produced a nonempty file.

`pdftoppm` is discovered on `PATH` and renders the exported PDF into per-slide PNGs. If it is unavailable, PyMuPDF can produce explicitly labeled fallback PNGs; the independent raster diff is then unavailable. No renderer is auto-installed and no PDF/PNG success is inferred from PPTX existence.

## Measured checks

1. **Parity:** PPTX slide count = PDF page count = PNG page count.
2. **Text coverage:** normalized expected spec strings must occur in normalized extracted PDF text. Coverage is a string check, not a semantic score.
3. **Geometry:** every PDF text span and image rectangle is converted to slide-inch coordinates and checked against the slide. Spec text is matched to fixed content boxes where possible; fixed-box text outliers and safe-box content-image outliers are errors. Safe-box glyph outliers are inspection warnings because glyph bounds can differ from nominal Office boxes. Unmatched full-bleed template artwork is labeled separately from spec content.
4. **Fonts:** requested PPTX families and PDF span fonts are inventoried. Absence of a requested family name produces a substitution candidate, not an unsupported claim about the exact operating-system substitution decision.
5. **Blank detection:** extracted text, images, grayscale variation, and nonwhite-pixel ratio identify blank pages and near-blank candidates.
6. **Per-page raster difference:** Poppler PNG and a same-size PyMuPDF raster of the same PDF are compared. Diagnostics include mean absolute channel difference and changed-pixel ratio. Autocontrast diff images are inspection aids.
7. **Contact sheet:** actual exported PNG thumbnails, not separately redrawn approximations.
8. **Numeric evidence audit:** visible numeric tokens are normalized and compared with numeric tokens in exactly verified quotes on the same slide. The per-slide `numeric_claims[]` result is an inspection aid; unmatched tokens can include figure numbers or legitimate derived values, so this check alone does not change the whole-deck status.

## Boundaries

- There is no Microsoft PowerPoint gold render in the harness. A small two-rasterizer diff cannot prove parity with PowerPoint.
- Pillow's pre-render line breaking can differ from LibreOffice. This is why expected-text and geometry audits run after export.
- PyMuPDF extraction does not OCR scanned source pages. A source quote can remain unverified even when a human can see it in a scanned figure.
- Automated checks do not assign scientific, aesthetic, benchmark, or rubric scores.
- `status: success` means the implemented engineering checks ran without detected errors; warnings and limitations remain in the JSON. It does not mean all visual or scientific judgments are settled.
