# Submission: slide-render-engineering

Public work URL: https://github.com/99mrliu/bohrium-deep-research-skills/tree/main/ppt-710fbc72/slide-render-engineering

## 好任务

Academic slide adaptation often fails after content authoring: a deck looks superficially templated but does not inherit the intended master/layout; text is forced into fixed regions by unreadable shrinking; images are stretched; missing fonts or export defects are discovered only after delivery. This work addresses that downstream engineering problem. It makes template style resolution, geometry decisions, and export deviations inspectable at page level while retaining source/page/quote mappings.

The scope is deliberately distinct from upstream source provenance and from a ten-stage checkpoint/gate pipeline. There are no checkpoint states or gate abstractions. The center is **template introspection + fixed-box deterministic solving + actual PDF/PNG render diff**.

## 好作品

Official use:

```bash
python3 /skills/weekly-skill/scripts/prepare.py --input /input --work /app/work --output /app/output
# Agent reads actual sources/template audit and writes /app/work/deck_spec.json.
python3 /skills/weekly-skill/scripts/finish.py --input /input --work /app/work --output /app/output
```

The implementation:

- opens the supplied PPTX and enumerates actual masters, layouts, placeholders, theme fonts/colors, and OPC slide-layout relationships;
- creates editable Office text/picture shapes on selected real layouts;
- measures text using discovered font files and Pillow, respects safe boxes/font floors/line spacing, detects content collisions and overflow, and aspect-fits images;
- exports a real PDF with dynamically discovered LibreOffice and per-page PNGs with `pdftoppm` (or a labeled PyMuPDF fallback);
- audits PPTX/PDF/PNG parity, expected PDF text coverage, rendered text/image geometry, safe-box outliers, font inventories/substitution candidates, blank/near-blank pages, and Poppler-versus-PyMuPDF raster differences;
- emits `template_audit.json`, `layout_report.json`, `render_audit.json`, per-page diagnostics/diffs, a contact sheet, command logs, and an early/final contract-preserving `result.json`.

Dependencies and failure recovery are documented in `SKILL.md` and `references/`. There is no auto-install, credential, network, or hidden-data dependency. The bundle itself is UTF-8 text only; generated binary artifacts stay in caller-owned runtime output.

## 好效果

The included **SYNTHETIC** smoke example exercises a custom template, an existing slide-layout relationship, editable text, a source figure, notes, evidence mappings, and mixed string/object output-contract declarations. The separate **SYNTHETIC** failure test injects deliberate overflow and passes only when the finish CLI returns nonzero and the layout report records the overflow.

These examples are reproducible engineering checks, not organizer-case results and not evidence of a benchmark score. No comparison against the official baseline or hidden whiteboard has been performed, so no quality-gain percentage or scientific claim is asserted. The evidence of method value is narrower and concrete: real inheritance records, explicit geometry decisions, actual export logs, and per-page measured defects replace unverifiable claims that a deck was “formatted” or “checked.”

Known boundaries: Pillow and LibreOffice line breaking can differ; scanned PDFs need visual/OCR handling outside this implementation; font mismatches are candidates rather than proven OS decisions; raster diffs do not compare with Microsoft PowerPoint; automatic continuation is intentionally not implemented. All are exposed in documentation and result limitations rather than hidden.
