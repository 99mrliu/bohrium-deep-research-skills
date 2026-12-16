# Evidence standard for source provenance

## Scope and claim boundary

This bundle addresses **upstream source authenticity/provenance for numeric table transcription**. It asks whether a table value is traceable to a token in a supplied original and whether an approved edit is supported by that original. It does not diagnose byte encodings, repair mojibake, judge biological plausibility, infer missing values, choose outliers, harmonize units, remove duplicates, or estimate population statistics.

A match is evidence of numeric presence, not proof of semantic correctness. The same number can occur in an unrelated sentence, another sample, or another table. Row and column context, original source inspection, and human approval remain necessary. An unmatched value is not automatically false: PDF extraction, notation, scanned glyphs, or source scope can prevent a match. It must remain unchanged unless a valid approved correction is supplied.

## Input authenticity

- Hash each explicit input with SHA-256 before processing and record byte size and role.
- Snapshot every other regular file under the input directory to make the evidence scope inspectable.
- Do not follow input symlinks. Record skipped symlinks as a warning.
- Use actual supplied originals, not filenames, domain labels, precomputed official answers, or memory of a publication.
- Preserve the extracted PDF/text stream under the work directory. PDF extraction uses layout mode and retains form-feed page boundaries.

## Numeric comparison

- Accept only complete finite numeric literals in table cells. Do not strip arbitrary units, convert percent scales, or interpret sentinels as numbers.
- Accept valid thousands separators in numeric literals; remove only those separators before Decimal construction.
- Parse directly with `decimal.Decimal`; never construct a float. Decimal equality handles trailing zero and exponent representation differences without binary rounding.
- Record both the raw token/cell and canonical Decimal representation. Preserve raw table strings in the recovered output except for approved new values.
- Keep every candidate source location. Multiple matches are ambiguity evidence, not license to choose a convenient page.
- Avoid identifier fragments such as the digits after the hyphen in a sample ID; a negative numeric literal remains valid when the sign belongs to the number.

## Minimum cell evidence

Each numeric crosswalk record must contain:

1. stable cell ID and 1-based data-row anchor;
2. physical table line span, column name/index, and complete row context;
3. original raw value and canonical Decimal value;
4. original match status, final status/value, and match count;
5. for every match: source ID/path/hash, raw token, canonical value, page, line, column, and full source line text, plus `row_anchor_matches`, `column_context_match`, and `evidence_strength`;
6. if corrected: approved old/new values, rationale, required source row anchors, and exactly one cited source evidence record satisfying every check.

`row_anchor_matches` lists only nonnumeric table row-context values that occur on the cited source line. `column_context_match` reports whether the column name occurs on the same extracted source page (nearby page evidence is therefore included); it is not independent proof of a header-to-cell mapping. `row_and_column` requires both row-line and column-page context, `row_only` requires row-line context without column-page context, and `value_only` means no nonnumeric row-context value occurs on that line. A `value_only` match must never be described as row-aligned, even if its column name occurs on the page.

The cell ledger additionally accounts for every nonnumeric cell so that missing markers and identifiers cannot disappear silently.

## Correction gate

Approval is necessary but not sufficient. Before any edit, require all of the following:

- literal JSON `approved: true`;
- exact old raw table value and resolvable table row anchor and column;
- a nonempty `source_row_anchors` list containing only nonempty strings, with every anchor present in the selected source evidence line after optional whitespace normalization;
- nonempty new value and human rationale;
- exact source token on the cited page, with optional line check;
- Decimal equality between cited token and new value;
- exactly one source candidate after all token, value, locator, and source-row-anchor filters; zero or multiple remaining candidates are hard failures;
- known source ID and, when supplied, matching source SHA-256;
- numeric target and no duplicate target elsewhere in the workorder.

Validate the whole workorder before applying any item. A wrong old value/hash, unapproved item, missing rationale, wrong page/token, wrong source row anchor, ambiguous candidate, or unresolved row is a hard failure with nonzero exit. The result is `failed`, correction collections remain empty, and the unchanged pre-correction recovery is retained. Never interpret an unapproved suggestion as permission to edit.

## Status and review checklist

- **success:** processing finished and no unresolved unmatched numeric cells remain; semantic mapping still requires human review.
- **partial:** usable audit outputs exist, but one or more unmatched numeric cells remain unchanged, or the table has no data rows.
- **failed:** input, extraction, or correction validation failed; the error and unchanged state are explicit.

Before delivery, verify that:

- `result.json` contains the actual `case_id` and every requested contract field;
- all six named outputs exist for a completed audit;
- report counts equal ledger/crosswalk counts;
- unmatched values and nonnumeric markers are unchanged;
- every changed cell has exactly one validated approval record and source locator, with all required source row anchors visible in that evidence line;
- no `value_only` match is presented as row-aligned;
- artifact hashes match the delivered files (except `result.json` itself, which is not self-hashed);
- no official answer, benchmark score, missing value imputation, or population-statistic claim has been introduced.
