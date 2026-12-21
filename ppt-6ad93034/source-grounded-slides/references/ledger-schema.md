# Atomic claim ledger schema

The runtime ledger is `/app/work/claim_ledger.json` (UTF-8 JSON). The complete runnable synthetic instance is `examples/minimal/claim_ledger.json`; this document defines the contract rather than supplying organizer-case content.

## Root

- `case_id`: exact `case_id` (or `id`) from `/input/case.json`.
- `claims`: non-empty array of atomic claim objects, authored before slide order.
- `slides`: non-empty array of page plans. Its length must equal the case's exact slide count when one is declared.

## Claim object

Required for every displayed scientific statement:

| Field | Requirement |
|---|---|
| `claim_id` | Unique ASCII identifier beginning with a letter; stable across revisions |
| `statement` | Exact final display sentence. The builder reuses it in title/body/notes; do not add factual text elsewhere |
| `role` | `research_question`, `method`, `result`, `limitation`, `context`, `conclusion`, or `implication` |
| `claim_type` | `observation`, `inference`, `method`, `result`, `limitation`, or `context` |
| `strength` | `established`, `preliminary`, `inference`, `context`, or `limitation`; chosen by Agent, not inferred by validator |
| `subject` | Entity/relationship the claim is about |
| `scope` | Population, task, dataset, setting or other interpretation boundary |
| `conditions` | Time, comparator, intervention, assumptions or measurement conditions |
| `required_qualifiers` | Array of strings that must survive literally in `statement`, e.g. `may`, `preliminary`, `does not establish` |
| `required_scope_terms` | Array of strings that must survive literally in `statement`, e.g. `single-center`, `12 weeks`, `in this pilot` |
| `figure_refs`, `table_refs` | Arrays such as `["Figure 2"]`, `["Table 1"]`; declare every reference used in statement/scope/conditions |
| `evidence` | Non-empty array of `{source_path, page, quote}` for every non-excluded claim |
| `counter_evidence` | Optional array in the same evidence shape; used for genuine counterevidence, not decorative citations |
| `limitation_links` | Optional array of existing claim IDs whose role is `limitation` |
| `disposition` | `verified` (default), `unverified`, or `exclude` |
| `unverified_reason` | Required non-empty reason for `unverified`; visibly rendered and forces partial |

`exclude` means do not display. An excluded claim cannot appear on a slide and is not evidence for another claim. `unverified` is an explicit epistemic flag, not permission to supply a bad quote or omit evidence. Every non-excluded claim still needs at least one valid source locator and continuous quote.

### Evidence object

- `source_path`: exact `source_path` from `/app/work/source_manifest.json`, normally relative to `/input`.
- `page`: 1-based integer page in that source. For plain text, form-feed delimiters define pages; otherwise page 1.
- `quote`: continuous verbatim text from that page. NFKC and whitespace normalization tolerate line wrapping/full-width forms, not paraphrase, punctuation substitution or number conversion.

Use multiple evidence objects only when each is genuinely needed. Numeric/reference checks use the union of **that claim's own** quote set, never another claim's evidence and never the whole paper.

### Small fragment (not a complete deck)

```json
{
  "claim_id": "C04",
  "statement": "At 12 weeks, the pilot estimate was preliminary.",
  "role": "result",
  "claim_type": "result",
  "strength": "preliminary",
  "subject": "pilot estimate",
  "scope": "this pilot",
  "conditions": "12 weeks",
  "required_qualifiers": ["preliminary"],
  "required_scope_terms": ["12 weeks"],
  "figure_refs": [],
  "table_refs": [],
  "evidence": [{"source_path": "paper.pdf", "page": 2, "quote": "At 12 weeks, the pilot estimate was preliminary."}],
  "counter_evidence": [],
  "limitation_links": [],
  "disposition": "verified"
}
```

The fragment illustrates syntax only. A real ledger still needs page order and displayed research-question/method/result/limitation closure.

## Slide object

- `number`: unique positive integer, normally consecutive from 1.
- `structural`: `true` only for a non-scientific title/divider page. Structural pages cannot reference claims.
- `role`: short page role label, e.g. `method` or `results_and_inference`.
- `title`: structural page title only; non-scientific.
- `subtitle`: optional structural subtitle; non-scientific.
- `title_claim_id`: required for non-structural pages; its statement becomes the title.
- `claim_ids`: body claims, excluding or including the title ID (builder de-duplicates title from body).
- `notes_claim_ids`: additional claims whose exact statements/evidence belong in speaker notes.
- `figure_refs`, `table_refs`: references displayed on this page; each must be declared by at least one resolved claim on that page.
- `visuals`: optional array of faithful source-PDF regions; omit or use `[]` to retain the original no-visual layout.
- `transition`: non-factual navigation sentence only. Any scientific/factual note must instead be a claim ID.

Every referenced claim must exist and not be excluded. Every non-structural page needs at least one displayable evidence-backed claim. The builder automatically puts all title/body/note claims, strengths, exact evidence and limitation links in speaker notes; it also creates page-level source footers.

### Visual object

A visual is a narrow source-quotation mechanism, not a general drawing or chart-generation pipeline. Every item requires:

| Field | Requirement |
|---|---|
| `visual_id` | Deck-unique ASCII identifier beginning with a letter |
| `claim_id` | A claim resolved by this slide's `title_claim_id`, `claim_ids` or `notes_claim_ids` |
| `source_path`, `page` | Exact match to at least one of that claim's own evidence locators; source must be a real PDF |
| `figure_ref` | A Figure/Fig. reference declared by that same claim |
| `rect_pt` | Four finite numbers `[x0,y0,x1,y1]`; non-negative, positive area, wholly inside the declared PDF page |

Coordinates are PDF page points with a **top-left origin**, exactly as in PyMuPDF `page.rect` / `page.get_pixmap(clip=...)`. They are not pixels, inches, ReportLab bottom-left coordinates or normalized fractions. The builder renders only this one continuous rectangle with PyMuPDF at 240 DPI to `/app/work/visuals/<visual_id>.png`, then inserts the PNG as a proportionally fitted and centered PPTX picture shape without an additional crop. It adds a concise `Figure N • source • page` caption and records source/PDF and PNG hashes plus the actual insertion box in build, audit and evidence-map records.

**The minimal implementation never chooses or expands a crop automatically.** The Agent must inspect the real rendered PDF page and select a rectangle that faithfully contains the intended region, including necessary axes, labels and original caption. Do not infer values from bitmap geometry, alter source pixels, redraw a chart, or use a crop to support a different claim. Multiple visuals on one slide share the right-hand column; visual pages use a left-text/right-visual layout, while pages without visuals retain the original layout.

Example binding (the coordinates apply only to the supplied synthetic PDF, not to other papers):

```json
{
  "visual_id": "V01",
  "claim_id": "C05",
  "source_path": "synthetic_paper.pdf",
  "page": 2,
  "figure_ref": "Figure 1",
  "rect_pt": [60, 505, 365, 650]
}
```

## Revision procedure

When compressing, translating or changing audience, revise the claim ledger first and retain claim IDs where meaning is unchanged. Re-run `check` or `finish`; do not patch PPTX text independently. Record substantive scientific/editorial changes in the ledger revision and use the generated SHA-256 version history to identify the actual deck. If a post-build manual Office edit introduces or changes factual text, return that text to the ledger and rebuild before calling the result verified.
