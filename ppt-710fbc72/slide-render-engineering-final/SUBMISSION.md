# Submission: slide-render-engineering

Public work URL: https://github.com/99mrliu/bohrium-deep-research-skills/tree/main/ppt-710fbc72/slide-render-engineering-final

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

## Refinement in this revision

The restored `d392bb8` implementation was retained, with changes limited to locally reproduced contract and reliability defects:

- mixed-type `output_contract.fields` now preserve declared JSON types and reserved result keys; unmeasured numeric values remain null;
- a declared-but-missing template fails rather than silently selecting another PPTX;
- invalid source/page locators produce partial results, while valid locators are distinguished from exact-quote verification;
- visible numeric tokens receive normalized, per-slide support records against exact verified quotes; this diagnostic does not by itself change whole-deck status;
- repeated exports remove stale PDF/PNG, diagnostics, diffs, artifact listings, and dynamic values before current-run generation.

`scripts/selfcheck.py` reproduces the original defects and verifies the fixes with synthetic inputs only. The pre-fix run exited 1: contract type checks, missing-template rejection, invalid-locator handling, numeric-claim recording, and the three-to-two-page rerun failed as expected. The post-fix run exited 0 with `overall_passed: true`, five end-to-end cases, and a measured duration of 21.917 seconds.

| Synthetic case | finish exit | result | PPTX/PDF/PNG pages | Verified condition |
|---|---:|---|---|---|
| positive | 0 | success | 3/3/3 | no overflow or evidence defect |
| overflow | 2 | partial | 3/3/3 | deliberate overflow detected |
| missing-evidence | 2 | partial | 3/3/3 | missing page evidence detected |
| invalid-locator | 2 | partial | 3/3/3 | nonexistent source/page rejected |
| numeric-mismatch | 0 | success | 3/3/3 | one unsupported numeric token recorded, not promoted to a semantic failure |

The same-directory rerun produced 2/2/2 pages, two delivered PNGs and two diagnostics, no `slide-03` path, and zero layout/render errors. In the labeled synthetic control, both blank control and Skill produced three-page PPTX/PDF/PNG with page parity; required custom-layout relationship retention was 0/3 for the blank control and 3/3 for the Skill. The control does not run the solver, so its overflow metric is null. This is a narrow engineering comparison, not an official baseline or visual-quality score.

Both standalone runners were then executed independently and their contact sheets inspected. The positive runner reached success with 3/3/3 pages and no layout/render errors; the failure runner exited 0 as a test while its finish command returned 2 with partial status and deliberate overflow. Measured environment: macOS arm64, Python 3.12.14, python-pptx 1.0.2, PyMuPDF 2.1, Pillow 12.3.0, LibreOffice 26.2.5.2, and Poppler 25.01.0. No official score improvement is claimed.
