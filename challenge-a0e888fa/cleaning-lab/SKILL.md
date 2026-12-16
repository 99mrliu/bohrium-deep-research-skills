---
name: cleaning-lab
description: Generic explicit-schema CSV cleaning and independent reconciliation with exact Decimal conversion, declared missingness, duplicate archiving/conflict quarantine, and auditable per-field QC.
---

# Cleaning Lab

Clean a UTF-8 CSV according to explicit JSON rules, then independently verify every artifact. The schema is data-defined: arbitrary CSV headers and arbitrary `rules.columns` names are supported in insertion order. There is no `sample_id`/`value` role and no built-in unit, range, or missing-token vocabulary. This is downstream process QC, not PDF provenance, encoding repair, or a judge of external scientific truth.

## Runtime contract

The installed bundle is `/skills/weekly-skill`. Inputs are under `/input`, scratch is `/app/work`, and deliverables are `/app/output`. Python 3's standard library is sufficient; no network, credentials, package installation, or nonstandard dependency is needed.

```bash
python3 /skills/weekly-skill/scripts/ledger_clean.py \
  --case /input/case.json --table /input/ACTUAL_TABLE.csv --rules /app/work/cleaning_rules.json \
  --work /app/work --output /app/output
python3 /skills/weekly-skill/scripts/ledger_verify.py \
  --case /input/case.json --table /input/ACTUAL_TABLE.csv --rules /app/work/cleaning_rules.json \
  --output /app/output --result /app/output/result.json
```

The official materials are not assumed to contain a ready-made `rules.json`. Before running, read the actual data dictionary, field semantics, unit/QC rules, and cleaning workorder; transcribe their explicit instructions into `/app/work/cleaning_rules.json` using `references/rule-schema.md`. Every column, missing token, conversion, bound, duplicate key, and payload column must have a case-material basis. If a required semantic rule is absent or ambiguous, leave the affected operation unapplied and report a partial/failed run rather than guessing. Do not infer rules from the synthetic example or copy its values.

`--case` is optional only for local synthetic use. Without it, `case_id` is `synthetic-local`, no input hash is pinned, and the output contract is empty; omit `--case` for verification too. The original table, rules, and case are read-only inputs. The cleaner snapshots the original table bytes under `--work` and refuses input/output path collisions for artifact names.

## Processing contract

1. Write an early `result.json` with `status: running`. Once the case is read, the early result contains its generic `case_id`, every requested output-contract field, source/hash sections, and unmapped-field information.
2. Validate the complete rules and exact CSV header order. Snapshot and SHA-256 hash the input before processing; enforce optional `case.input_sha256`.
3. For each decimal column independently, recognize only exact trimmed tokens in that column's `missing_tokens` object. A missing cell becomes empty, retains its arbitrary declared reason in `<column>__status`, and is not converted or range-tested. An undeclared zero, including `0`, `0.0`, or an exact converted zero, is observed.
4. Parse observed decimals with `Decimal`; reject nonfinite or invalid values. Apply each optional conversion exactly, without a rounding call or binary float. If `unit_column` is absent, multiply every observed cell. If present, exact `from_unit` is converted, exact `to_unit` is accepted unchanged, and any other observed unit fails. The cleaned unit changes to `to_unit` on conversion. Missing cells leave units unchanged.
5. Evaluate optional inclusive physical/QC bounds after conversion. Add flags without deleting rows. String cells stay verbatim. Datetime cells must be ISO 8601 after surrounding-whitespace trimming for validation, but their original text stays verbatim.
6. Build duplicate keys from configured columns using exactly trim → NFKC → casefold, and serialize the normalized components as a compact JSON array in `normalized_key`. Display values are not rewritten. Payload equality uses the original raw strings in `payload_columns`.
7. In an all-exact multirow key group, keep the earliest source row in `cleaned.csv`, exclude every later exact duplicate from `cleaned.csv`, and write it to `duplicate_archive.csv`. In a conflicting key group, retain **all** members in `cleaned.csv` and copy **all** to `quarantine.csv`; do not majority-vote or protect an agreeing subset.
8. Emit original columns plus `row_id`, `normalized_key`, `duplicate_status`, and, for every decimal column in rules order, `<column>__status`, `<column>__conversion`, and `<column>__qc`. Emit one cell-ledger event for every original input cell, including events for multiple measurement columns and any changed unit columns.
9. Read back the three emitted CSVs and recompute JSON/Markdown reports from them. Canonical per-field counts use `cleaned + archive` exactly once; quarantine is a non-additive subset. Record sources, uncertainty, changes, and artifact hashes in the manifest/result.
10. Run the separate verifier. It does not import the cleaner and does not trust ledgers, reports, or manifest assertions. It independently reconstructs schema, transformed cells, row membership, conservation, metrics, both reports, and hashes. Any mismatch exits nonzero. With `--result`, mismatch forces `status: failed`; otherwise a prior `success` or `partial` is retained and `verification_status: passed` is added.

See `references/rule-schema.md` for exact rule/result forms and `references/qc-invariants.md` for reconciliation invariants.

## Output artifacts and status

- `cleaned.csv`: downstream-usable primary rows; archived exact duplicates are **absent**, conflict rows and QC-flagged rows are present.
- `duplicate_archive.csv`: only redundant exact duplicates, in source order.
- `quarantine.csv`: exact copies of all conflict-group members; this is a subset of cleaned, never an additional row-count term.
- `cell_ledger.jsonl` and `row_ledger.json`: complete per-original-cell and per-input-row evidence, including archived rows.
- `quality_report.json` and `quality_report.md`: matching emitted-artifact recomputations with per-decimal-field missing reasons, observed zeros, conversion states, range/QC flags, and global duplicate counts.
- `run_manifest.json`: source/snapshot metadata, changes, uncertainty, and SHA-256 for the seven data/report artifacts.
- `result.json`: early/final operational state, generic contract fields, sources, uncertainty, changes, review items, and artifact hashes including the manifest. The manifest intentionally cannot self-hash `result.json` or `verification.json`.
- `verification.json`: independent check-by-check evidence. The verifier adds its separate path/hash to `result.json`.

Final cleaner status is `success` only when there are no conflict rows, QC-flagged cells, or unmapped output-contract fields. It is `partial` when usable outputs have one or more of those review items. Processing errors produce `failed` and a nonzero cleaner exit. Verification mismatch also produces `failed`; verification never upgrades `partial` to `success`.

## Output-contract mapping

The optional case `output_contract` accepts a direct field/default map, a field list, `fields` as a map/list, or `properties` as a map/list. Entries can be strings or objects using `field` (or `name`) and an optional `default`. Defaults identify desired fields but never override artifact mapping or invent an unknown artifact.

Known field names are `cleaned_csv`, `cell_ledger`, `row_ledger`, `duplicate_archive`, `quarantine`, `quality_report_json`, `quality_report_md`, `run_manifest`, `result`, and `verification`. Each requested known name appears at top level in `result.json` with its artifact filename. Unknown names appear with JSON `null` and are listed in `unmapped_output_contract_fields`; they make the run `partial`. The original contract object is retained under `output_contract`.

## Limits and failure behavior

Invalid rules, unknown specification options, malformed rows, header mismatches, invalid decimals/datetimes, unsupported observed units, hash mismatches, or source/generated-column name collisions fail honestly. Missingness is never inferred from blanks, `NA`, negative sentinels, or zero unless the exact token is declared for that decimal column. Raw-payload equality deliberately means conversion-equivalent but differently represented payloads can conflict. QC flags and conflicts are review signals, not automatic deletion.

The checked-in `examples/` data are entirely synthetic. Their expected artifacts demonstrate software behavior, not official answers, benchmark predictions, or external measurement validity.
