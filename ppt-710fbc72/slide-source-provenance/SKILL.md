---
name: slide-source-provenance
description: Compile an academic slide deck from exact upstream source spans into a claim-evidence graph, validate page-local quotes and per-claim numbers, then produce an editable template-inherited PPTX with evidence notes, source inventory, and honestly labelled PDF/PNG export checks. Use for paper/material-to-slide tasks requiring auditable scientific claims, figure/table provenance, and template adaptation.
---

# Slide Source Provenance

Build the deck **from evidence spans**, not from an unsourced outline and retrofitted citations. The central artifact is a bipartite claim–evidence graph: every factual assertion is bound to actual input bytes, a 1-based page, and an exact quote. Numeric tokens are checked only against that assertion's own quote set; a number elsewhere in the paper cannot rescue it.

## Invoke on an official case

Use the installed Skill directory as `SKILL_DIR` (normally `/skills/weekly-skill`; do not copy any author-machine path). Python imports and helper resources resolve relative to the script location.

```bash
python3 "$SKILL_DIR/scripts/provenance.py" prepare \
  --input /input --work /app/work --output /app/output
```

Run this **before drafting** so `source_inventory.json` and a valid early partial `result.json` exist. Then inspect `/input/case.json`, `/input/task.md`, `/app/output/source_inventory.json`, and the actual extracted page text under `/app/work/pages/`. Do not infer source content from filenames or domain labels.

Author `/app/work/deck_spec.json` using `references/deck_spec.schema.json` and `references/evidence_contract.md`. Start from `/app/work/deck_spec.template.json`. Read the PDF/material itself; `source_path` values are relative to `/input`. All scientific statements that will appear on a slide or in factual speaker notes belong in `assertions`. Use `title_kind: structural` only for non-factual headings such as “Methods”; factual titles need `title_evidence`, or `title_verification: unverified` plus `title_unverified_reason`.

```bash
python3 "$SKILL_DIR/scripts/provenance.py" finish \
  --work /app/work --output /app/output
```

`finish` first compiles and validates the evidence graph. Invalid evidence blocks PPTX construction and returns exit 2. Fix the spec or source locator; never weaken the check, substitute a global search, or invent a quote. A valid run returns 0 even when its honest result status is `partial` (for example, an explicitly unverified claim or unavailable Office renderer).

## Evidence rules that affect authorship

- A verified assertion needs at least one evidence object: `source_path`, `page`, exact `quote`, and optionally `kind`/`ref`.
- Quotes must be contiguous on the cited page. Only Unicode NFKC and whitespace collapsing are tolerated; paraphrase is claim text, never quote text.
- Every numeric token in claim text, including percentages and figure/table numbers, must occur in the same assertion's own quotes.
- Every textual `Figure N`/`Table N` reference needs same-claim evidence with matching `kind` and canonical `ref`.
- An inserted figure must name a same-slide `kind: figure` assertion and match that evidence's source and page. PDF crops use page-point rectangles. To use separate image pixels with a PDF caption, set optional `asset_path` to an inventoried image while retaining the cited PDF `source_path`/`page`; insertion preserves aspect ratio.
- Unsupported content must be `exclude: true` or `verification: unverified` with a reason. Excluded content is omitted. Unverified content is visibly prefixed `[UNVERIFIED]` and forces `status: partial`.
- `delivery_note` is only for non-factual speaking guidance. Do not smuggle scientific claims into it.

## Deliverables

`/app/output` receives:

- `presentation.pptx`: new slides made with `python-pptx` from the actual input `.pptx`/`.potx`; layouts, masters, theme parts, and placeholders remain inherited. Existing template-example slides are removed without replacing the master. Text remains editable; factual notes and concise per-slide source locators are generated from validated claims.
- `claim_evidence_graph.json`, `evidence_ledger.md`, and `source_inventory.json` (SHA256 for every discovered input file).
- `presentation.pdf` and `previews/*.png`, plus `render_status.json`, `layout_report.json`, and final `result.json`.
- Final `result.json` contains `case_id`, honest `success|partial|failed`, summary, artifact hashes, evidence map, sources, uncertainty, change log, and every original `output_contract.fields` entry. String and object field declarations are supported. Unknown dynamic fields stay null with an explicit uncertainty rather than receiving invented content.

PDF export dynamically discovers `soffice`/`libreoffice`; PNG export discovers `pdftoppm`, with PyMuPDF rasterization as fallback. If Office is unavailable or fails, a real **content-preview PDF**, explicitly marked “not a PPTX render,” is generated from the validated spec and the result remains partial. Page counts and render backend are reported without claiming visual parity.

## Conditions, dependencies, and failure handling

Requires `python3`, `python-pptx`, PyMuPDF (`fitz`), and Pillow. External Office and Poppler tools are optional and discovered at runtime. **Do not auto-install anything.** Use an actual supplied template; missing template, unreadable source, absent spec, invalid page/quote/number/reference, and build exceptions produce explicit failure records. Missing scientific support is different from software failure: mark it unverified or exclude it. Rendering limitations are recorded separately from source authenticity.

See `references/template_and_rendering.md` for inheritance and export semantics. The bundle contains no formal-case answers, credentials, binaries, or machine-specific data.

## Synthetic self-check

Both commands require a caller-owned output directory outside the bundle and generate their own synthetic PDF, CSV, actual PPTX template, and spec:

```bash
bash "$SKILL_DIR/examples/run_synthetic.sh" /tmp/provenance-example
bash "$SKILL_DIR/examples/run_failure_test.sh" /tmp/provenance-failure
```

The second command must prove that changing `42` to `43` while retaining the `42` quote fails with `NUMERIC_NOT_IN_OWN_QUOTE` and blocks the PPTX. All synthetic documents and metadata identify themselves as synthetic.
