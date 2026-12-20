# Runtime, failures, and maintenance

## Paths and environment

The reusable bundle uses paths relative to its own location. Official defaults are `/input`, `/app/work`, and `/app/output`; every CLI accepts overrides for local synthetic runs. There are no credentials, API keys, network lookups, auto-install steps, or writes to global Skill directories.

Required preinstalled Python packages: `python-pptx`, `pymupdf`, and `Pillow`. External rendering tools: LibreOffice and Poppler `pdftoppm`. `fc-list` and system font files are used when available; otherwise a recorded Pillow fallback supplies approximate metrics.

## Early and final result

`prepare.py` writes `result.json` before template or source parsing. It preserves `case_id` and normalizes all original `output_contract.fields`, whether declared as strings, lists of objects, or an object map. Placeholder values are type-appropriate and explicitly say that output is not yet produced.

Final status values:

- `success`: PPTX, PDF, PNGs and audits exist and no implemented layout/render error fired.
- `partial`: some real artifacts exist, but rendering is unavailable or defects were detected.
- `failed`: the operation could not produce the editable presentation or inputs were invalid.

All statuses retain `summary`, `artifacts`, `evidence_map`, `sources`, `uncertainty`, and `change_log`. Nonzero finish status is intentional for detected defects; it does not suppress partial artifacts.

## Diagnosis

- **Missing declared template:** correct the path or supply the file. A declared-but-absent template fails instead of silently selecting another PPTX.
- **Unknown layout / missing placeholder:** choose an exact audited layout or add an explicit fixed box. Do not rename a nonexistent relationship.
- **Overflow:** shorten/restructure the Agent-authored text or add a deliberately authored slide. Do not reduce `font_floor_pt` just to make the error disappear.
- **Overlap / outside safe box:** adjust `deck_spec.json` boxes while retaining slide dimensions and image aspect ratio.
- **Missing font:** install/provide fonts externally in the runtime or choose an available family; inspect substitution candidates and rendered geometry.
- **LibreOffice failure:** read `render_commands.json`; PDF is not claimed. Retry after correcting the external renderer environment.
- **Missing expected PDF text / page parity:** inspect the affected PNG, per-page diagnostic, and source spec. Do not waive the mismatch without recording it.
- **Unverified quote:** inspect the original page, correct source/page/quote, or leave the limitation. Image-only source text requires visual reading.

## Maintenance invariants

A finish rerun clears prior dynamic contract values and managed render artifacts, then requires current-run PDF/PNG output. This prevents stale extra pages, diagnostics, diffs, or artifact paths after a shorter rerun. It does not imply byte-identical Office/PDF files across runs because those formats and renderers can embed timestamps or environment-specific metadata.

Keep the bundle text-only and below platform file/size limits. Do not add formal-case answers, generated binaries, credentials, caches, or local output. Update the synthetic generator when the spec schema changes. Run both standalone examples and `scripts/selfcheck.py` after modifying the solver, builder, exporter, contract mapping, evidence checks, or audits.
