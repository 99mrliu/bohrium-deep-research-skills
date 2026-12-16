# Evidence-span contract

## Purpose and invariant

The compiler treats source authenticity as an upstream data structure, not a final citation polish. For each visible factual claim `C`, its evidence set `E(C)` is the complete authority for that claim. A quote is valid only on its cited page. A numeric token `n` is valid only when `n` occurs in at least one quote in `E(C)`; matching another assertion, another page, or a global corpus is irrelevant.

This deliberately focuses on **what entitles content to enter the deck**. Page parity and rendering are basic delivery diagnostics, not the innovation.

## Indexed units

| Input | Page unit | Quote behavior |
|---|---|---|
| PDF | Actual 1-based PDF page | PyMuPDF text for that exact page |
| TXT/MD/JSON/YAML | 1 | Decoded UTF-8 source text |
| CSV/TSV | 1 | Original UTF-8 table text, including delimiters and rows |
| PPTX/POTX | 1-based slide | Text and table-cell text extracted from that slide |
| PNG/JPEG/etc. | 1, no text index | May be inserted as `asset_path` through a figure assertion whose cited PDF/text evidence is separately valid |

All discovered regular files receive a SHA256 and byte count, including unsupported files. An unsupported file is inventoried but cannot silently become textual evidence. Paths are input-relative and may not be absolute or contain `..`. Symlinks are skipped. Source labels never override actual bytes.

For quote comparison only, the implementation applies Unicode NFKC and collapses whitespace. It does no stemming, fuzzy matching, paraphrase matching, OCR fiction, or cross-page joining. PDF extraction can split words or columns; choose a shorter contiguous span that truly occurs. Empty PDF pages and scan-only pages cannot support a quote without an independently supplied text source.

## Claim types

`content`, `numeric`, `figure`, and `table` all follow the same quote and number checks. The kind adds requirements rather than relaxing them:

- `numeric` is descriptive; **every** kind receives numeric-token validation.
- `figure` and `table` require evidence of the corresponding kind.
- Any claim text mentioning `Figure N`, `Fig. N`, `Table N`, `图 N`, or `表 N` requires an evidence object whose canonical `ref` is `Figure N` or `Table N` (case-insensitive comparison) and whose kind agrees.
- An inserted figure's `assertion_id` must resolve to a same-slide verified figure assertion, and its source/page must agree with that assertion's figure evidence. Optional `asset_path` selects an actual image for pixels without changing the cited evidence locator.

Structural titles are only labels. They cannot contain numeric tokens or figure/table references. A title with factual content must use normal `title_evidence`.

## Numbers are claim-local

The numeric recognizer handles signed integers/decimals, comma-grouped numbers, scientific notation, and percentages. Comparison removes comma grouping and whitespace before `%`; it does not treat a substring inside a different number as a match. For example, claim `43` is not rescued by quote `42`, and claim `2` is not rescued by quote `12`.

If a sentence combines facts from two spans, attach both spans to that same assertion. Alternatively split it into smaller assertions. Do not attach a broad paragraph merely to make a number appear: choose the smallest adequate exact quote set.

## Unverified and excluded content

- `exclude: true`: omitted from slide text and figures; the graph retains an excluded claim record for audit.
- `verification: unverified` plus `reason`: visible as `[UNVERIFIED] ...`, retained in notes and ledger, and final status can be at most `partial`. Claim-local number/reference checks apply to verified claims; unverified claims may have no evidence but cannot be inserted as figures. Factual titles use `title_verification` and `title_unverified_reason` equivalently.
- A verified assertion without evidence, an invalid quote/page, or a mismatched number/reference is a validation error. It blocks PPTX construction and yields `failed`.

No option turns these checks off. Editing generated JSON after validation does not constitute revalidation; rerun `finish`.

## Output interpretation

`claim_evidence_graph.json` contains claim and evidence nodes with `supports` edges plus all validation issues. `evidence_ledger.md` is the human-readable quote ledger. `result.json.evidence_map` is slide-oriented. These are derived from the same validation pass, so they cannot silently disagree about the accepted evidence set.
