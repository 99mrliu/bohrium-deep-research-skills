# Submission: slide-source-provenance

## 好任务

Academic slide generation often starts with fluent prose and adds citations afterward. That makes a citation look plausible even when the quoted page does not contain the claim, a number is borrowed from a different result, or a figure label points to the wrong evidence. The real problem addressed here is **upstream source authenticity**: deciding exactly which source spans authorize each slide assertion before that assertion is allowed into an editable deck.

This is intentionally distinct from a sequential checkpoint/gate pipeline and from downstream rendering engineering. The reusable object is a claim–evidence graph compiled from actual PDF/material pages and text/CSV sources. Template inheritance, aspect-preserving figure placement, and export diagnostics support delivery but are not presented as the central innovation.

## 好作品

The Skill exposes two straightforward commands for the official DeepSeek Harness:

```bash
python3 "$SKILL_DIR/scripts/provenance.py" prepare --input /input --work /app/work --output /app/output
# Agent reads actual page indexes and writes /app/work/deck_spec.json.
python3 "$SKILL_DIR/scripts/provenance.py" finish --work /app/work --output /app/output
```

`prepare` hashes and indexes actual input files and immediately writes a valid early partial `result.json`. The Agent's spec binds every factual title/assertion to input-relative source path, 1-based page, and exact quote. `finish` validates page-local spans, every numeric token against its own assertion's quote set, figure/table references, and inserted-figure/source agreement. It then writes the graph, human ledger, editable actual-template PPTX, notes/source locators, PDF/PNG previews, layout/render reports, and final contract-complete JSON.

Dependencies are limited to Python 3, python-pptx, PyMuPDF, and Pillow. LibreOffice and pdftoppm are discovered dynamically; nothing auto-installs. Unsupported claims must be excluded or marked `[UNVERIFIED]` with a reason, and either condition is auditable. Invalid evidence fails closed; disclosed unverified content prevents success. Missing Office export yields an explicitly non-authoritative content-preview PDF and at most partial status.

`references/` contains the machine-readable spec schema, evidence semantics, and inheritance/export rules. `examples/` contains run scripts for a deterministic synthetic generator and an expected-failure test. Both generate inputs and artifacts only at a caller-specified path outside the bundle.

## 好效果

No official-case quality score, baseline improvement, or benchmark result is claimed; those require organizer-run comparisons. The included reproducible tests instead establish narrow technical behavior without fabricated science:

1. The local fully synthetic three-slide run completed with `status: success`: 8 claims validated, actual master/layout part relationships retained, a cited PDF figure placed without distortion, and LibreOffice export produced 3 PDF pages plus 3 pdftoppm PNGs with page parity. Rendered slides 1 and 2 were visually inspected; source locators and figure content were visible.
2. The negative control changed `42` to `43` in claim text while retaining the `42` quote. Observed behavior was exit 2, `NUMERIC_NOT_IN_OWN_QUOTE`, failed result JSON, and no PPTX; all six test assertions passed.
3. A separate forced no-LibreOffice check produced a readable 3-page content-preview PDF and 3 PNGs, explicitly non-authoritative and with no PPTX visual-parity claim.

These are synthetic software checks, not scientific findings or official benchmark scores. Runtime `result.json` and `render_status.json` remain the authoritative records for each run.

Public URL: https://github.com/99mrliu/bohrium-deep-research-skills/tree/main/ppt-710fbc72/slide-source-provenance
