# Minimal synthetic example

This is a **synthetic self-contained example**, not an organizer case, formal answer, clinical study or benchmark result. No PDF/PPTX binary is stored in the submission bundle.

From the skill root, choose a new runtime directory:

```bash
bash examples/run_minimal.sh /tmp/source-grounded-slides-example
```

The runner performs four commands: generate a real 3-page synthetic paper PDF and PPTX template; `prepare`; copy the completed synthetic `minimal/claim_ledger.json` to the work directory; `finish`. The resulting deck has 5 slides: structural title, research question/qualified answer, method, results/inference, limitations/conclusion.

The 9 atomic claims include exact numeric estimates, 12-week/single-center scope, `may`/`preliminary` qualifiers, Figure 1 and two limitations. Slide 4 binds C05 to `synthetic_paper.pdf` p.2 with `visuals[0].rect_pt=[60,505,365,650]` (PDF page points, top-left origin). This Agent-inspected rectangle contains both bars, both value labels and the original Figure 1 caption. Finish renders that continuous source region at 240 DPI under `work/visuals`, inserts it as an uncropped, proportionally fitted picture shape in a left-text/right-visual layout, and records its hashes and actual insertion box.

These coordinates are specific to this synthetic PDF. The compiler never selects crops automatically: for another source, the Agent must render and inspect the real PDF page and supply the rectangle. Only faithful source regions are supported; bitmap digitization and chart redrawing are out of scope. Inspect `output/result.json`, `claim_ledger.json`, `evidence_map.json`, `audit_report.json`, editable PPTX notes and every rendered PNG.

For an executable negative test and naive excerpt comparison, run:

```bash
python3 scripts/self_test.py --root /tmp/source-grounded-slides-selftest
```

The test asserts the actual slide-4 picture shape and zero secondary crop, the visual evidence mapping and matching embedded-PNG hash, and 5 PDF pages = 5 PNG pages (the source paper itself has 3 PDF pages). It also removes required qualifiers from C07 and changes C04 from `-4.2` to `-5.0` in separate fresh work/output directories. Both original negative tests must return 3 with no generated deck. It builds a deliberately plain 5-slide excerpt PPTX without the compiler and reports only observable implementation differences (evidence maps, notes, editable text shapes, source visuals), not presentation quality or an official baseline.
