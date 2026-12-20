---
name: source-version-adjudicator
description: Inspect real document libraries, adjudicate source/version claims with quoted provenance, and organize outputs through hashed plans, resumable journals, coverage verification, idempotency certificates, and safe undo. Use for alias, administrative-note, metadata, duplicate, preprint/published/revision, evidence-conflict, recovery, naming, and batch-organization work; not for literature discovery, close reading, or translation.
---

# Source Version Adjudicator

Use this skill for library repair where upstream evidence, aliases, administrative notes, metadata, search answers, recovery, and version relations must be distinguished. The source material is the authority; filenames and administrative assertions are not silently promoted to publication facts.

## Required workflow

The runtime paths are normally `/input`, `/app/work`, and `/app/output`. The installed script is `/skills/weekly-skill/scripts/adjudicator.py`. Use the actual paths if they differ.

1. **Read the actual request first.** Read `/input/task.md`, `/input/case.json`, and the relevant real source files. Identify requested searches, questions, naming, classification, recovery, and index operations. `output_contract` may be a list or dictionary; custom required fields and queries must also be honored. There are no prepared answers.
2. **Inspect and immediately create a partial result.**

   ```bash
   python3 /skills/weekly-skill/scripts/adjudicator.py inspect \
     --input /input --work /app/work --output /app/output
   ```

   This inventories every regular input file and directory with permission flags, SHA-256 where readable, extraction status, skipped symlinks, duplicate-hash candidates, normalized queries, and required fields. It writes `/app/output/result.json` immediately as honest partial and updates it with scan errors after inspection. One unreadable file does not abort the remaining inventory. It never changes input files.
3. **Read sources within budget.** Start with `inspection.json`, `task.md`, small text files, administrative notes, and files named by the request. Use extraction caches for exact quotes. Optional exact search:

   ```bash
   python3 /skills/weekly-skill/scripts/adjudicator.py search \
     --work /app/work --query "10.5555" --limit 30
   ```

   PDF extraction requires optional `pdftotext`; without it, leave PDF-only claims unknown rather than guessing. `no_text_extracted` identifies a blank or image-only extraction result, `ok_with_replacement` flags decoding replacement characters, and `permission_denied` records an unreadable source. Do not treat any of these as clean text evidence. Do not spend the budget exhaustively transcribing irrelevant documents. Address every explicit case action, and preserve partial output when evidence is unavailable.
4. **Create `/app/work/decisions.json`.** Follow [references/evidence-model.md](references/evidence-model.md). Put contract-shaped values in `output`; attach an evidence claim to every scalar leaf. Record source observations, version relations, contradictions, and explicit operations separately. Account for every input library file through an operation, a cited observation/relation, or an explicit `planned_skipped` entry with `source_path`, `reason`, and `recovery`. Use `null` plus `status: unknown` and a reason when support is absent.
5. **Validate before acting.**

   ```bash
   python3 /skills/weekly-skill/scripts/adjudicator.py validate \
     --input /input --work /app/work --decisions /app/work/decisions.json
   ```

   A nonzero exit means unsupported evidence, a bad quote/locator, an invalid relation, an unsurfaced contradiction, or an unsafe operation. Correct the decisions and rerun. Warnings about missing/unknown evidence are compatible with an honest partial result.
6. **Execute only case-requested output operations.**

   ```bash
   python3 /skills/weekly-skill/scripts/adjudicator.py execute \
     --input /input --work /app/work --output /app/output \
     --decisions /app/work/decisions.json
   ```

   `recover_file` and `organize_copy` copy inspected sources; `write_text` and `write_json` create requested indexes or notes. Before the first mutation, `execute` writes `/app/output/ops_plan.json` with a 64-character `plan_hash`; every receipt is checkpointed to `/app/output/operations.jsonl` and `/app/work/execution.json`. Destinations are output-relative. No source move/delete and no implicit recovery. Differing existing destinations fail by default; set `on_conflict: "rename"` to create a deterministic `-2`, `-3`, … suffix without overwriting, or `overwrite: true` only when replacement is explicitly intended.

   Repeating `execute` verifies each prior destination hash and records `verified_skip` instead of rewriting. For a resumability check, run `execute ... --stop-after 1`; exit 3 is an injected interruption after a consistent checkpoint, then rerun the same command without `--stop-after`. An ordinary operation failure records earlier completed operations, the failed operation, and all later skipped operations. Correct and revalidate decisions before retrying; if recovery is impossible, still run `finalize` to retain an honest partial result.
7. **Verify artifacts and input coverage.**

   ```bash
   python3 /skills/weekly-skill/scripts/adjudicator.py verify \
     --input /input --work /app/work --output /app/output \
     --decisions /app/work/decisions.json
   ```

   `verify` writes `/app/output/verify_report.json`. It checks the current plan and validation hash, operation-to-receipt alignment, planned content hashes, actual destination hashes, and coverage of every input `library_file`. `reviewed_only` records files cited in observations or relations without a copy operation; `unaccounted_library_files` makes omissions actionable. A nonzero exit blocks certification. Explicitly skipped files remain visible in the report and keep the final result partial.
8. **Certify idempotency before finalizing any case with operations.**

   ```bash
   python3 /skills/weekly-skill/scripts/adjudicator.py certify \
     --input /input --work /app/work --output /app/output \
     --decisions /app/work/decisions.json
   ```

   `certify` verifies the plan before and after a rerun, fingerprints the sorted actual operation destinations and SHA-256 values, and compares the fingerprints. `/app/output/idempotency_certificate.json` is granted only when both verification reports pass, the fingerprints match, and the rerun performs zero new executions. External edits, missing files, stale receipts, or unaccounted inputs deny certification; never overwrite a user-modified file merely to obtain a certificate.
9. **Finalize the generic contract.**

   ```bash
   python3 /skills/weekly-skill/scripts/adjudicator.py finalize \
     --input /input --work /app/work --output /app/output \
     --decisions /app/work/decisions.json
   ```

   The original `case_id` always wins. Every discovered original contract/custom required field is retained or inserted as null; JSON Schema keywords such as `title` are not mistaken for output fields, and direct field maps may declare arrays, booleans, numbers, strings, objects, or null. Explicit query IDs are found in nested answer containers; an operation/search log is not an answer. Unanswered queries keep the result partial. The `adjudication` object carries provenance, observations, relations, contradictions, operation receipts, planned skips, plan hash, verification report, idempotency certificate, warnings, and errors (if a contract already uses that name, metadata is placed in `source_version_adjudication` instead). `complete` requires valid evidence, no inspection errors, no unknown/missing required data, successful receipts for all requested operations, a passing current verification report, a current granted certificate whenever operations exist, and no planned skips; otherwise status is `partial`.

   When rollback is requested, run:

   ```bash
   python3 /skills/weekly-skill/scripts/adjudicator.py undo --work /app/work --output /app/output
   ```

   `undo` removes only plan-created files whose current hashes still match their receipts. It preserves inputs, pre-existing outputs, and externally modified files, writes `/app/output/undo_log.json`, and reports partial rollback instead of deleting uncertain targets. After undo, the same `execute → verify → certify → finalize` sequence rebuilds the plan outputs.

## Adjudication rules

- `observed_content`: exact value and quote in the cited source segment.
- `administrative_assertion`: exact assertion in a note or metadata field; label it as an assertion, not publisher truth.
- `inference`: a reasoned conclusion with exact supporting quote(s) and a rationale. It never becomes observed content.
- `unknown`: null output plus a reason; no invented citation.
- Byte-identical hashes support only `duplicate_of`. They do **not** establish `preprint_of`, `published_version_of`, `revision_of`, or publication status.
- Version relations are explicit graph edges: `duplicate_of`, `preprint_of`, `published_version_of`, `revision_of`, `supplement_of`, `alias_of`, or `unknown`. Do not infer any relation from a filename alone.
- Surface conflicting DOI, title, year, administrative/version notes, and relation claims in `contradictions`. Prefer an upstream content quote for observed content while retaining the contradictory administrative observation.
- Never fabricate a quote or locator to make a result complete. Partial with exact provenance is better than polished invention.

## Synthetic example

The example is entirely synthetic and contains no official challenge answer:

```bash
bash /skills/weekly-skill/examples/run_example.sh /tmp/source-version-adjudicator-example
```

It builds real fixture files, runs inspect/search/validate/execute/verify/certify/finalize, compares the deterministic result with `expected_result.synthetic.json`, verifies byte-identical output after a full rerun, and verifies that an unsupported DOI is rejected. Generated files remain under the supplied temporary root.

Additional wholly synthetic regressions cover direct/schema contracts, nested query answers, empty PDF text, decoding replacement, permission denial, and failed/skipped operation receipts:

```bash
python3 /skills/weekly-skill/examples/test_regressions.py \
  --script /skills/weekly-skill/scripts/adjudicator.py \
  --root /tmp/source-version-adjudicator-regressions
```

The permission-denial regression requires a non-root user; run the ordinary example when that privilege condition is unavailable.

Transaction-specific synthetic regressions demonstrate injected interruption, verified resume, plan hashes, certification, conflict renaming, tamper detection, safe undo, and rebuild:

```bash
python3 /skills/weekly-skill/examples/test_transaction_regressions.py \
  --script /skills/weekly-skill/scripts/adjudicator.py \
  --fixture-maker /skills/weekly-skill/examples/make_fixture.py \
  --root /tmp/source-version-adjudicator-transactions
```

Verification-specific regressions add missing final verification, artifact tampering, unaccounted inputs, explicit planned skips, and honest partial finalization:

```bash
python3 /skills/weekly-skill/examples/test_verification_regressions.py \
  --script /skills/weekly-skill/scripts/adjudicator.py \
  --fixture-maker /skills/weekly-skill/examples/make_fixture.py \
  --root /tmp/source-version-adjudicator-verification
```
