---
name: source-auditor
description: Audit numeric table transcriptions against supplied PDF or UTF-8 text originals, preserve page/line/cell evidence and input hashes, and apply only explicitly approved source-validated corrections. Use for upstream source authenticity and provenance questions, not byte-encoding forensics or semantic cleaning QC.
---

# Source Auditor

## When to trigger

Use this skill when the user supplies an original article/report/source plus a transcribed CSV or TSV and asks to:

- verify whether numeric table cells occur in the original source;
- trace a published aggregate table back to source pages and lines;
- identify transcription values that are absent from the source without silently changing them;
- apply an explicit, approved correction workorder tied to exact source tokens and table row anchors;
- deliver a cell ledger, source crosswalk, recovered table, hashes, and honest run status.

**Nearby non-trigger:** do not use this skill merely to repair mojibake, detect UTF-8/UTF-16 bytes, normalize line endings, or repair delimiters. That is byte-level encoding forensics. Also do not use it as a substitute for semantic cleaning QC such as outlier rules, missingness classification, imputation, deduplication, unit harmonization, distributions, or population statistics. A numeric source match does not establish scientific correctness or semantic row alignment.

If no original source is supplied, ask for one or report that provenance cannot be audited. Do not use a pre-extracted answer layer as the source when the actual PDF is available.

## Runtime contract

The evaluator installs this bundle at `/skills/weekly-skill`.

- Read `/input/case.json` and `/input/task.md`; inspect the actual material names and data dictionary rather than assuming filenames or scientific labels.
- Read `case_id` and every top-level field in `output_contract` generically. `result.json` must retain those fields and the actual case ID.
- Put extracted source text and other intermediates only in `/app/work`.
- Put final editable deliverables only in `/app/output`.
- Run the standard-library driver at `/skills/weekly-skill/scripts/provenance_audit.py`.
- Save honest partial deliverables early; do not wait until the end to create `result.json`.

Resolve the actual table and original source path(s) from the case materials, then invoke:

```bash
python3 /skills/weekly-skill/scripts/provenance_audit.py \
  --case /input/case.json \
  --table /input/ACTUAL_TABLE.csv \
  --input-dir /input \
  --work /app/work \
  --output /app/output \
  --source /input/ACTUAL_ORIGINAL.pdf \
  --corrections /app/work/source_corrections.json
```

The case workorder and data dictionary are evidence inputs, not preformatted correction files. Read them first. If they authorize corrections, create `/app/work/source_corrections.json` in the schema below only after locating each proposed value and all row anchors in the actual source. If no correction is authorized or source-grounded, omit `--corrections`; never translate an unrelated workorder into an approved edit merely to complete the run.

`--case`, `--table`, `--input-dir`, `--work`, `--output`, and at least one `--source` are explicit required arguments. Repeat `--source` for additional originals. Sources may be PDF or strict UTF-8 text. `--corrections` is optional. Relative input paths are resolved from the caller when present, otherwise from `--input-dir`.

## Method and required evidence

1. SHA-256 snapshot the case, table, every source, optional workorder, and all other regular files under the input directory. Do not follow input symlinks.
2. Decode CSV/TSV as strict UTF-8 (an optional UTF-8 BOM is accepted). Never guess an encoding, insert replacement characters, pad short rows, or truncate long rows. Reject empty/duplicate headers and inconsistent field counts.
3. For PDF, execute `pdftotext -layout -enc UTF-8` and retain form-feed page splits. For text, retain form-feed page splits when present; otherwise the file is page 1. Keep the extraction in `/app/work`.
4. Parse numeric cells and source tokens directly into finite `Decimal` values. Compare with Decimal equality, never float. This reconciles representations such as `12.5`, `12.50`, and `1.25e1` without converting units or percent scales.
5. For each numeric cell, write all candidate source tokens with value, canonical value, source hash, page, line, column, and source line text; retain table row anchor, table line span, column name/index, and complete row context. Multiple candidates remain visible as ambiguity. Annotate every match with `row_anchor_matches` (the nonnumeric row-context values found on that source line), `column_context_match` (whether the column name occurs on that source page), and `evidence_strength`: `row_and_column`, `row_only`, or `value_only`. A `value_only` match never establishes row alignment, even when the column name occurs elsewhere on the page.
6. Leave nonnumeric markers and unmatched numeric values unchanged. Never impute missing values or infer population statistics.
7. Write all six outputs and make report counts agree with the JSON ledgers.

See `references/evidence-standard.md` for evidence limits and review rules.

## Optional correction workorder

Corrections are all-or-nothing: validate every item before applying any item. The JSON is a list or an object with a `corrections` list. Each item requires:

```json
{
  "approved": true,
  "row_anchor": "row:2",
  "source_row_anchors": ["SYN-002"],
  "column": "yield_mg",
  "old_value": "7.20",
  "new_value": "7.25",
  "source_id": "source_1",
  "source_page": 1,
  "source_line": 4,
  "source_token": "7.25",
  "source_sha256": "OPTIONAL_FULL_SHA256",
  "rationale": "Human approval reason tied to the cited original."
}
```

- `approved` must be the JSON boolean `true`, not a string or number.
- `old_value` must exactly equal the current raw table cell; `row_anchor` is the 1-based table data-row anchor (`row:1`, `row:2`, ...), and `column` is a header name or 1-based index.
- `source_row_anchors` is a required nonempty JSON list of nonempty strings. Each string must occur in the selected source evidence line; whitespace-normalized exact substring comparison is allowed, but fuzzy matching is not. These source-line identifiers complement, rather than replace, the table `row_anchor`.
- `source_page`, `source_token`, and a nonempty `rationale` are mandatory. `source_line` is an optional extra locator check.
- `source_id` is `source_1`, `source_2`, ... in CLI order. It may be omitted only when exactly one source is supplied.
- The exact token must occur on the cited page (and line, when supplied), and its Decimal value must equal `new_value`. After token, value, locator, and all `source_row_anchors` checks, exactly one candidate must remain. Zero candidates or multiple candidates reject the whole workorder.
- If `source_sha256` is supplied, it must match the snapshotted source. Unknown rows, columns, sources, nonnumeric targets, and duplicate targets are rejected.
- A rejected workorder exits nonzero, records `failed`, emits no correction records in `result.json`, the cell ledger, or the crosswalk, and leaves the recovery at its pre-correction values.

## Outputs

- `recovered_table.csv`: original CSV content with only validated approved edits; unresolved values unchanged.
- `source_crosswalk.json`: every numeric cell, original/final status, canonical Decimal value, and source page/token/line evidence. Every match separately reports `row_anchor_matches`, page-scoped `column_context_match`, and `evidence_strength`; `value_only` must not be read as row alignment.
- `cell_ledger.json`: every numeric and nonnumeric cell, original/final value, action, row/column context, and correction record, including validated `source_row_anchors`.
- `provenance_report.md`: concise human-readable counts, sources, changes, unresolved values, source-match evidence tiers, and limitations. Its corrections table distinguishes the table row anchor from the source row anchors.
- `input_manifest.json`: input roles, sizes, SHA-256 hashes, snapshot scope, and skipped symlinks.
- `result.json`: actual `case_id`, all contract fields, `success`/`partial`/`failed`, sources, uncertainty, changes, counts, errors, and output hashes.

`success` means the run completed with no unresolved unmatched numeric cells. `partial` means usable outputs exist but unresolved unmatched values or an empty data table remain. `failed` means input/extraction/correction validation prevented the requested complete run. These statuses describe this tool's run only, not scientific truth.

## Dependencies and failure behavior

- Python 3 standard library only for text sources and all audit logic.
- External `pdftotext` only when a `.pdf` source is supplied. No package installation is performed or requested.
- The minimal example is text-only and needs no PDF utility. Run `python3 /skills/weekly-skill/tests/test_provenance_audit.py` for standard-library regression tests.
- Invalid corrections return exit code 2. Invalid JSON/CSV/UTF-8, missing files, malformed rows, PDF extraction failures, and other input failures return nonzero. Argument parser errors also return nonzero.
- `result.json` is written during initialization and finalized on success, partial completion, or failure. If correction validation fails after the audit, unchanged recovery and evidence remain available, with no requested correction applied.
- No network, credentials, hidden answers, source-value invention, or automatic scientific arbitration is used.
