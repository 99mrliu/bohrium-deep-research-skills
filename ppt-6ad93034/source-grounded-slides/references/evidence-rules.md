# Deterministic evidence rules and their limits

## Normalization and locality

For page text, quote, preservation terms and numeric tokens, the validator applies Unicode NFKC followed by folding all whitespace runs to one ASCII space. A quote must then be a continuous substring of the **same declared source_path and 1-based page**. This deliberately permits PDF line-wrap differences but not ellipsis-joined fragments, reordered clauses or cross-page/cross-paragraph stitching.

All non-excluded claims require evidence. Excluded claims cannot be used on pages. Displayed unverified claims require a reason, receive visible `[UNVERIFIED]` marking in slide text and notes, and force `status=partial` even if all hard checks pass.

## Nine machine checks

1. **schema** — root case ID, unique IDs, required fields/enums, slide arrays, unique page numbers and exact requested slide count.
2. **quotes** — each evidence/counterevidence locator resolves to an extracted page and its normalized continuous quote hits that page.
3. **numbers** — every numeric token in the claim's statement/scope/conditions/required-term arrays appears verbatim in that claim's own normalized quote set.
4. **figure_table_refs** — Figure/Fig./Table references in claim text are declared; declared references appear in the same claim's quote set; slide-level references belong to its claims. Optional visuals are checked here too: unique IDs, a resolved on-slide claim, a figure ref declared by that claim, an exact match to its evidence source/page, a finite positive rectangle and containment in the real PDF page.
5. **slide_claim_ids** — every title/body/note claim ID exists.
6. **slide_evidence** — every non-structural page has displayable claims with page evidence; structural pages carry no scientific claim IDs.
7. **closure** — displayed claims include research question, method, result and limitation; limitation links resolve to limitation claims.
8. **qualifiers_scope** — every explicitly declared required qualifier and required scope term survives in the final statement (NFKC/whitespace/case-folded containment).
9. **disposition** — valid dispositions, reasons for unverified, no excluded claim displayed. Displayed unverified claims are reported as informational partial, not silently accepted as verified.

Any hard failure makes `valid=false`; `finish` returns 3 before deck construction and emits exact JSON locations. `check` performs the same gate without constructing a deck. Runtime/dependency/contract errors return 2. Successful finish returns 0 even if rendering limitations make the honest final status partial.

## Numeric matching is intentionally conservative

Tokens include signed integers/decimals, optional exponents and `%`. Matching is literal after NFKC/whitespace folding. The validator does not treat these as equivalent:

- `41.7%` versus `0.417`;
- rounded `12.4` versus source `12.37`;
- `−4.2` with a Unicode mathematical minus versus `-4.2` unless NFKC itself normalizes it;
- unit conversions, reordered confidence intervals or changed comparator direction.

Numbers in `scope`, `conditions` and required terms are checked too. A number on another page or in another claim does not rescue a missing token. Agents should transcribe the source token exactly and preserve its unit and comparison wording in `statement`.

## Figure and table references

`Figure 1`, `Fig. 1` and `Table 2` are recognized with their alphanumeric numeric labels. A statement reference must be declared in `figure_refs`/`table_refs`; a declared reference must occur in that claim's own quote set. Optional `slide.visuals` reuse this gate rather than adding a tenth check name. Their `claim_id` must resolve on the same slide, `figure_ref` must be declared by that claim, and `source_path/page` must match that claim's own evidence. `rect_pt` must be a legal top-left-origin PDF page-point rectangle inside the actual page. These are binding/locator checks, not proof that the Agent-selected pixels are semantically the best or complete figure region.

The builder only rasterizes the declared continuous source-PDF region at 240 DPI and places the resulting picture proportionally without further cropping. It does not automatically find a figure, choose a crop, read numbers from pixels or redraw data. Agent/human page inspection remains mandatory for crop completeness and fidelity. Build, audit and evidence-map records expose the requested crop, PDF/PNG hashes and actual PPTX insertion box for independent review.

## What these checks do not prove

Passing checks does **not** establish:

- scientific truth, reproducibility, statistical correctness or causal validity;
- completeness or accuracy of Agent-chosen strength labels;
- semantic equivalence of a paraphrase/translation;
- preservation of an important condition that the Agent failed to declare;
- that an observation/inference label is conceptually correct;
- that the best evidence was selected or that contrary evidence was exhaustive;
- visual quality, font fidelity, absence of all overflow or correct chart pixels.

The Agent must therefore read the surrounding source context, declare every interpretation-changing qualifier/scope term, distinguish observation from inference, link counterevidence/limitations, and inspect every real rendered PNG. `audit_report.json` repeats this boundary. A `success` status means hard deterministic checks and PDF/PNG page parity passed; it is not a scientific or aesthetic certification.

## Honest degradation

If Office is unavailable or fails, the compiler retains the editable PPTX, records the exact render error and emits no fake PDF/PNG. If `pdftoppm` is unavailable, PyMuPDF may rasterize the real PDF and the fallback is recorded. Blank PDF text layers are listed as uncertainties; no OCR text or scientific values are invented. Unknown output-contract fields remain type-correct empty values and are named in `uncertainty`.
