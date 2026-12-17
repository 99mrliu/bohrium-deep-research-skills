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

## Refinement in this revision

The implementation was reviewed and locally repaired without changing the official prepare/finish contract:

- locator-only evidence now remains partial instead of slipping through as verified; visible numeric tokens must also occur in an exactly verified quote on the same slide;
- repeated exports remove stale Poppler/delivered PNGs, diagnostics and diffs, reset dynamic contract fields, and distinguish current-run PPTX creation from stale files;
- declared-but-missing templates no longer fall back silently, ambiguous duplicate layout names require `layout_index`, duplicate slide/element ids are detected, and font-file load failures downgrade measurement status explicitly;
- `scripts/selfcheck.py` provides one reproducible positive/negative/rerun/control entry with machine-readable metrics and real logs.

### Actual local SYNTHETIC verification (2026-12-17)

Command: `python3 scripts/selfcheck.py --output /tmp/ppt-improve/selfcheck --dpi 96`. The selfcheck exited **0**, `overall_passed: true`, with four cases and a total measured duration of **13.698 s**. All case generators and prepare commands exited 0.

| Case | finish exit | result | PPTX/PDF/PNG pages | Actual detected condition |
|---|---:|---|---|---|
| positive | 0 | success | 3/3/3 | 0 overflow, 0 partial-evidence slides |
| overflow | 2 | partial | 3/3/3 | 1 deliberate overflow element |
| missing-evidence | 2 | partial | 3/3/3 | 1 slide without evidence |
| numeric-mismatch | 2 | partial | 3/3/3 | 1 unsupported numeric claim (`3` vs verified `two`) |

The positive output was then rerun in the same directory with two slides. Finish exited 0; PPTX/PDF/PNG counts were **2/2/2**, exactly two delivered PNGs and two diagnostics remained, and no `slide-03` artifact path survived.

The labeled blank-template control and Skill both produced 3-page PPTX/PDF/PNG with page parity. Required custom slide-layout relationship retention was **0/3 (0.0)** for the blank control and **3/3 (1.0)** for the Skill. Control overflow is `null` because no solver ran; Skill overflow was 0. This is a narrow synthetic inheritance/export comparison, not an official baseline or visual-quality score.

The required standalone runners were also executed: `run_example.py --output /tmp/ppt-improve/example` exited 0 with success, 3/3/3 pages and zero layout/render errors; `run_failure_test.py --output /tmp/ppt-improve/failure` exited 0 as a test, while its finish command exited 2 with partial status, one body overflow of **4.1303 in**, one layout error and twelve render-audit errors. Both contact sheets were inspected.

Measured environment: macOS arm64, Python 3.14.7, python-pptx 1.0.2, PyMuPDF 1.28.2, Pillow 12.1.0, LibreOffice 26.2.5.2 and Poppler pdftoppm 26.08.0. No dependency was installed. Full environment probes and real logs are regenerated by the selfcheck; verification artifacts remain outside the bundle.

These are reproducible engineering results only. No official score improvement is claimed. Numeric checks remain token-level rather than semantic, and number-word-only discrepancies remain a documented limitation.
