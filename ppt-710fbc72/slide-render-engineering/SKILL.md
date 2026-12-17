---
name: slide-render-engineering
description: Resolve real PPTX template masters/layouts/placeholders/theme, author editable slides in fixed measured boxes, and audit LibreOffice PDF/PNG rendering with per-page geometry, text, font, blank-page, and raster-diff diagnostics. Use for academic template adaptation when overflow, aspect-fit images, inherited layout relationships, and reproducible post-render evidence matter.
---

# Slide Render Engineering

This Skill is a **downstream rendering-engineering** tool: template style resolution + deterministic geometry constraints + post-render audit. It is not a source-provenance pipeline and does not implement a ten-stage checkpoint/gate state machine. Evidence references remain required, but the novel work is real template introspection, fixed-box solving, and measured rendering behavior.

## Non-negotiables

- Read `/input/case.json`, `/input/task.md`, and the actual supplied files. Never infer scientific facts from filenames or domain labels.
- Use the supplied `.pptx` as the `Presentation` base. Do not substitute a blank/default deck or rasterize editable text.
- Run `prepare.py`, then **write `/app/work/deck_spec.json` yourself** using actual source content and actual audited layout names. The empty skeleton is not a finished deck.
- Keep all intermediate work in `/app/work` and all final artifacts in `/app/output`. Do not write into the installed Skill.
- Preserve fixed safe boxes and font floors. Overflow is a reported defect, never permission to use illegibly small type. Images are aspect-fit, centered, and uncropped.
- Export with discovered LibreOffice and `pdftoppm`; do not auto-install. Missing tools and unmeasured checks must remain explicit limitations.
- `result.json` is written early as a valid partial result and updated honestly. Retain every original `output_contract.fields` entry.

## Official invocation

```bash
python3 /skills/weekly-skill/scripts/prepare.py \
  --input /input --work /app/work --output /app/output
```

Read these files:

- `/app/output/template_audit.json`: masters, layouts, placeholders, theme fonts/colors, and each existing slide's actual OPC slide-layout relationship.
- `/app/work/source_text.json`: page-separated PyMuPDF text with source hashes; image-only pages require visual inspection.
- `/app/work/deck_spec.json`: authoring skeleton and available layouts.

Author the complete deck spec. Use `references/deck-spec.md` for the schema. Build a coherent research question → method → results → limitations narrative, attach notes, and give page-level source/page/quote references where available. Use the real template layouts and explicit text/image boxes only where automatic placeholders are insufficient. Do not copy long source paragraphs into slides.

Then run:

```bash
python3 /skills/weekly-skill/scripts/finish.py \
  --input /input --work /app/work --output /app/output
```

`finish.py` returns 0 only when the deck, PDF, PNGs, and audits complete without detected layout/render errors and every slide has verified evidence references. It returns nonzero for overflow, invalid layout choices, page parity errors, missing expected text, out-of-slide geometry, blank pages, unavailable rendering, missing/unverified evidence, or a visible numeric token absent from all exactly verified quotes on that slide. It still writes partial artifacts and diagnostics whenever possible.

Evidence locators without an exact quote are explicitly partial, not silently accepted. Numeric verification is a conservative token-consistency check (including decimals, scientific notation, and `%`/`percent`), not semantic fact checking; number words such as `two` and `three` are outside its numeric-token scope.

## Outputs

- `presentation.pptx`: real editable Office text/picture shapes based on the supplied template.
- `presentation.pdf`, `slides/slide-NN.png`, `contact_sheet.png`.
- `template_audit.json`: source template and saved-deck master/layout/theme/relationship evidence.
- `layout_report.json`: every fixed box, measured font, selected size, wrap estimate, overflow, collision, and aspect-fit placement.
- `render_audit.json`, `diagnostics/slide-NN.json`, `diffs/slide-NN-diff.png`: PDF/PPTX/PNG parity, normalized expected-text coverage, PDF text/image boxes, safe-box outliers, font inventory/substitution candidates, blank/near-blank detection, and two-rasterizer differences.
- `render_commands.json`: discovered-tool commands and actual return codes.
- `result.json`: `case_id`, `status`, `summary`, `artifacts`, `evidence_map`, `sources`, `uncertainty`, `change_log`, and all dynamic contract fields.

Each `evidence_map` slide entry includes `evidence_status`, `references[].quote_verification`, and `numeric_claims[]` with normalized values and `supported_by_verified_quote`. A number can therefore be inspected against the exact quotes that purportedly support it.

Inspect the contact sheet and page diagnostics. Do not describe warnings as measured successes. PDF raster diffs compare Poppler and PyMuPDF rendering of the same exported PDF; they are **not** a Microsoft PowerPoint pixel gold standard. Pillow wrap metrics are estimates; post-render PDF checks are separate measurements.

## Dependencies and recovery

Python 3, `python-pptx`, PyMuPDF (`pymupdf`), and Pillow must already be available. LibreOffice (`soffice`/`libreoffice`) and `pdftoppm` are discovered dynamically. No dependency is auto-installed.

If preparation fails, inspect the early `result.json`; missing material, missing template, and rendering-tool failure are different limitations. If finish reports overflow, shorten or restructure the Agent-authored copy, choose a larger real placeholder, or add a deliberate additional slide in `deck_spec.json`; do not lower the floor merely to force a pass. If an image is absent, report it rather than replacing it with an unrelated asset. If evidence cannot be verified, leave it explicitly unverified.

## Authoring and rerun invariants

- Slide ids and per-slide element ids must be unique. Duplicate slide ids fail before deck creation because they would overwrite evidence mappings; duplicate element ids are reported as layout errors.
- A duplicate layout name across masters is ambiguous: use the flattened `layout_index` rather than silently selecting the first master.
- A declared template path that does not exist is an error. The pipeline does not silently substitute another discovered PPTX.
- A finish rerun resets prior dynamic contract values and artifact listings. Poppler working PNGs, exported slide PNGs, diagnostics, and diff files are removed by their known patterns before regeneration, so a shorter rerun cannot retain stale higher-numbered pages.
- Font-file load failure changes the measurement record to `pillow_default_metrics` and emits a warning; it is not reported as an exact font match.

## Synthetic local verification

All example content is synthetic and is not a formal case result. Both scripts require a caller-owned output outside the bundle:

```bash
python3 examples/run_example.py --output /tmp/slide-render-example
python3 examples/run_failure_test.py --output /tmp/slide-render-overflow
python3 scripts/selfcheck.py --output /tmp/slide-render-selfcheck
```

The second command succeeds as a test only when `finish.py` itself returns nonzero and `layout_report.json` records deliberate overflow.

`selfcheck.py` runs a successful case, deliberate overflow, missing evidence, and a numeric-claim/verified-quote mismatch. It also reruns the positive output with fewer slides to test stale-page cleanup and constructs a labeled default-blank-template control. It writes `verification_summary.json`, per-step logs, and `baseline_comparison.json` under the caller-owned output. The summary records every prepare/finish exit code, artifact existence and size, page/overflow/evidence metrics, durations, package versions, and renderer probes. The control is synthetic and is not an organizer baseline; unavailable control measurements are `null`, never zero.
