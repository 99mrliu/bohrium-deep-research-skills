# Runtime and failure contract

## Environment

Requires Python 3.10+ standard library only (`csv`, `sqlite3`, `json`, `hashlib`, etc.). No package installation, network, database server, or Java process is needed. All bundle resources are UTF-8 text. Runtime SVG/CSV/JSON outputs are text; no pre-generated formal-case answer is used.

The platform installs the Skill elsewhere, so invoke `scripts/cleaning_accountability.py` relative to the loaded Skill directory. The script does not import sibling modules and does not create a virtual environment.

## Platform paths

The `run` defaults implement the required contract:

| Purpose | Default |
|---|---|
| Original structured case | `/input/case.json` |
| Original task | `/input/task.md` |
| Work, snapshots, resolved config, log, restore diagnostics | `/app/work/cleaning_accountability/` |
| Final cleaned data, audit, statistics, SVG, report, result | `/app/output/` |

`case.json` must contain `case_id`; `task.md` must be nonempty UTF-8. The original case, task, data and explicit config are hashed. A raw data snapshot and resolved config are copied to work. Do not place restore diagnostics in output as if they were cleaned data.

`result.json` is first persisted as `status="partial"` before config/source processing. On success it contains the exact JSON `case_id`, a copy of the original `output_contract`, every field named by that contract, status, sources, uncertainty, change records, outputs, hashes and errors. Flat dictionaries, arrays of names, and `{"fields":[{"name":"..."}]}` contracts are accepted; nested field definitions are retained verbatim and mirrored by name at the top level. Contract paths are relative to the result file. Unknown task-specific fields remain `null`, are listed in `unpopulated_contract_fields`, and force final `status="partial"`; cleaning success alone does not claim completion of unrelated analyses.

To supply genuine task-specific values, pass `--result-fields /app/work/result_fields.json`. That JSON object may only name fields present in `output_contract`; this prevents silent contract drift. Values must come from actual work, never from dataset labels. If new analyses are added after a cleaning run, rerun with `--overwrite` only after preserving whatever evidence is needed.

## Commands

```bash
# Explicit rules (recommended)
python3 scripts/cleaning_accountability.py run \
  --case /input/case.json --task /input/task.md \
  --config /app/work/cleaning_config.json \
  --work-dir /app/work --output-dir /app/output

# Safe observation-only defaults; duplicates and NULL/empty missingness are flagged
python3 scripts/cleaning_accountability.py run \
  --case /input/case.json --task /input/task.md \
  --input /input/data.tsv --work-dir /app/work --output-dir /app/output

# Verify persisted core hashes and typed reverse replay
python3 scripts/cleaning_accountability.py verify --run-dir /app/output

# Materialize logically restored rows after the same checks
python3 scripts/cleaning_accountability.py restore \
  --run-dir /app/output --output /app/work/restored.csv
```

Output must be empty unless `--overwrite` is explicit. Restore likewise refuses an existing target unless `--overwrite` is given. `run` also accepts `--table` for SQLite and `--input` as an input override.

## Input behavior

- Delimited format defaults to UTF-8 with optional BOM. Set `encoding` for another actual encoding. Delimiter defaults to tab for `.tsv`/`.tab`, comma otherwise; an explicit one-character delimiter is supported.
- CSV records must have exactly the header width. Empty data tables, duplicate headers, blank headers and unsupported values fail rather than being silently discarded.
- SQLite opens with URI `mode=ro` and `PRAGMA query_only=ON`. With one user table/view it can be selected automatically; zero or multiple relations require an explicit choice. Ordinary rowid tables are ordered by rowid. WITHOUT ROWID relations are ordered by all projected columns; identical projected rows are interchangeable in the output order.
- BLOB and non-finite SQLite floats are rejected because portable typed text round trips are not defined for them. SQLite logical recovery does not recreate the database, indexes, schema, rowids or raw bytes.
- Source discovery without `input.path` examines the case directory recursively. Exactly one supported candidate is required; ambiguity is an error. Explicit configuration is preferred.

## Exit codes and partial results

| Code | Meaning |
|---:|---|
| 0 | Cleaning and verification succeeded; inspect result status for full-contract success versus partial |
| 2 | Command-line usage error from argparse |
| 65 | Invalid case/config/rule, schema/parse/audit/hash/reversibility error |
| 66 | Required case/task/input missing or cannot be discovered |
| 70 | Unexpected internal/invariant failure |
| 73 | Output directory/file cannot safely be created or overwritten |

Errors are emitted as compact JSON on stderr. Once the output directory is initialized, `error.json` and final `result.json` record the error code and message. If `cleaned.csv` exists at failure, status is `partial`; otherwise `failed`. Do not interpret an early or stale partial file as successful completion.

`verify` checks every hash listed in `audit.output_hashes` before reverse replay. Tampering with cleaned data, row states, fates, changes, statistics or SVG produces nonzero status. `restore` checks each change's current typed value against `new_value`, applies `old_value` in reverse sequence order, and checks the restored original row hash before writing.

## Scale and operational limits

The engine holds source rows and audit traces in memory and writes full per-row traces; it is intended for ordinary research tables, not distributed/big-data processing. Copying a live SQLite database does not capture a transactional snapshot of concurrent WAL writers, so use a quiescent/checkpointed source or an exported relation. The engine never updates the source database.
