---
name: source-version-adjudicator
description: Inspect real document libraries, adjudicate source/version claims with field-level quoted provenance, validate contradictions and relations, and perform explicit output-only recovery and organization. Use for alias, administrative-note, metadata, duplicate, preprint/published/revision, and evidence-conflict work; not for literature discovery, close reading, translation, or transaction/idempotency-only processing.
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
4. **Create `/app/work/decisions.json`.** Follow [references/evidence-model.md](references/evidence-model.md). Put contract-shaped values in `output`; attach an evidence claim to every scalar leaf. Record source observations, version relations, contradictions, and explicit operations separately. Use `null` plus `status: unknown` and a reason when support is absent.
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

   `recover_file` and `organize_copy` copy inspected sources; `write_text` and `write_json` create requested indexes or notes. Destinations are output-relative and must be unique after Unicode NFC normalization and case folding, preventing two inputs from silently sharing one output name. No source move/delete, no implicit recovery, and no overwriting differing output unless `overwrite: true` is explicit. If an operation fails, `execution.json` records earlier `completed` operations, the `failed` operation, and all later `skipped` operations. Correct and revalidate the decisions before retrying; if recovery is impossible, still run `finalize` so `result.json` retains the failure receipts and remains partial.
7. **Finalize the generic contract.**

   ```bash
   python3 /skills/weekly-skill/scripts/adjudicator.py finalize \
     --input /input --work /app/work --output /app/output \
     --decisions /app/work/decisions.json
   ```

   The original `case_id` always wins. Every discovered original contract/custom required field is retained or inserted as null; JSON Schema keywords such as `title` are not mistaken for output fields, and direct field maps may declare arrays, booleans, numbers, strings, objects, or null. Explicit query IDs are found in nested answer containers; document metadata with a coincident `id`/`value`, identifier mappings, and operation/search logs are not answers. Unanswered queries keep the result partial. The `adjudication` object carries provenance, observations, relations, contradictions, operation receipts, warnings, and errors (if a contract already uses that name, metadata is placed in `source_version_adjudication` instead). `complete` requires valid evidence, no inspection errors, no unknown/missing required data, and successful receipts for all requested operations; otherwise status is `partial`.

## Adjudication rules

- `observed_content`: exact value and quote in the cited source segment.
- `administrative_assertion`: exact assertion in a note or metadata field; label it as an assertion, not publisher truth.
- `inference`: a reasoned conclusion with exact supporting quote(s) and a rationale. It never becomes observed content.
- `unknown`: null output plus a reason; no invented citation.
- Byte-identical hashes support only `duplicate_of`. They do **not** establish `preprint_of`, `published_version_of`, `revision_of`, or publication status. Use `same_doi_as` for bibliographic deduplication of non-byte-identical sources: it requires a rationale and matching normalized DOI quotes from both endpoints, and never establishes byte identity or publication version.
- Relations are explicit graph edges: `duplicate_of`, `same_doi_as`, `preprint_of`, `published_version_of`, `revision_of`, `supplement_of`, `alias_of`, or `unknown`. Do not infer any relation from a filename alone. An administrative relation quote must explicitly relate both file endpoints with language such as `preprint of` or `published version of`; use an inference with rationale when titles/aliases require interpretation. Surface incompatible reciprocal claims as contradictions.
- DOI comparison removes `doi:` and DOI-URL prefixes and ignores case; year comparison treats numeric and string forms consistently. Genuine differences still require `contradictions`. Surface conflicting title, administrative/version notes, and relation claims as before. Prefer an upstream content quote for observed content while retaining the contradictory administrative observation.
- Never fabricate a quote or locator to make a result complete. Partial with exact provenance is better than polished invention.

## Synthetic example

The example is entirely synthetic and contains no official challenge answer:

```bash
bash /skills/weekly-skill/examples/run_example.sh /tmp/source-version-adjudicator-example
```

It builds real fixture files, runs inspect/search/validate/execute/finalize, compares the deterministic result with `expected_result.synthetic.json`, verifies byte-identical output after a full rerun, and verifies that an unsupported DOI is rejected. Generated files remain under the supplied temporary root.

Additional wholly synthetic regressions cover direct/schema contracts, nested query answers, empty PDF text, decoding replacement, permission denial, and failed/skipped operation receipts:

```bash
python3 /skills/weekly-skill/examples/test_regressions.py \
  --script /skills/weekly-skill/scripts/adjudicator.py \
  --root /tmp/source-version-adjudicator-regressions
```

The permission-denial regression requires a non-root user; run the ordinary example when that privilege condition is unavailable.

Accuracy-specific synthetic regressions cover DOI/year normalization, same-DOI deduplication, relation language and direction, portable naming collisions, and query false positives:

```bash
python3 /skills/weekly-skill/examples/test_accuracy_regressions.py \
  --script /skills/weekly-skill/scripts/adjudicator.py \
  --root /tmp/source-version-adjudicator-accuracy
```
