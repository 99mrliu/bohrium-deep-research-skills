---
name: recovery-search-indexer
description: Recover and repair document libraries by building an alias-aware searchable index over real files, returning deterministic source-grounded answers, and delivering verified HTML/JSON/CSV/Markdown catalogs. Use for document classification, naming, deduplication, administrative version notes, recovery copies, downstream retrieval, source locators, and result.json contracts; this is downstream recovery/retrieval/rendering, not transaction processing or upstream evidence adjudication.
---

# Recovery Search Indexer

Use this skill when the real task is to make a document library recoverable, inspectable, searchable, and deliverable. Keep classification/naming/version metadata subordinate to retrieval quality and verified recovery. Do not reduce the task to a transaction, idempotency, undo, or evidence-truth workflow.

## Run the toolkit

From the installed skill, use explicit directories and do not write into the input:

```sh
PYTHONDONTWRITEBYTECODE=1 python3 /skills/weekly-skill/scripts/recovery_search_indexer.py \
  --input /input --work /app/work --output /app/output
```

All three directory arguments are required. The input must contain `case.json`; normal official inputs also contain `task.md` and the real library files. To supply generic library decisions, write `/app/work/curated.json` and rerun the same command (or pass `--curated /app/work/curated.json`); an organizer-supplied `/input/curated.json` is also accepted, but the agent must never create or edit files under `/input`. The script uses only the Python standard library, except that PDF extraction uses `pdftotext` when available. An unavailable extractor is reported as a skipped/partial item rather than silently replaced with invented text.

For another installation root, replace `/skills/weekly-skill` with that root; the script has no working-directory dependency. Operational/input/verification failures exit nonzero. A successfully verified but incomplete run exits zero with `status: "partial"`, the reason in `summary`, and details in `skipped`, `uncertainties`, `errors`, or `unresolved_contract_fields`.

## Required delivery behavior

1. Read `case.json` and `task.md`; inspect actual files rather than relying on names alone. Preserve the original `case_id`.
2. Let the toolkit write an early partial `/app/output/result.json`. It then inventories every input file, including control files and skipped symlinks, and records SHA-256 hashes.
3. Recover every ordinary document by copying it under `output/documents/`. Never modify, move, or delete an input. Extract searchable text into `work/text/` and deliver a copy under `output/text/`. Recovery and extraction/index operations are explicit in `operations`.
4. Inspect the first-pass catalog against the actual task. When classification, canonical names, aliases, version flags, or answer wording need correction, write `/app/work/curated.json` using the reference schema and rerun the same command. Apply curated classification, canonical name, aliases, descriptive version selection, current flags, and administrative notes. Exact-content duplicates are hash-grouped and linked with `duplicate_of`; no duplicate is destroyed. Filename classifications/versions are heuristic unless curated. Administrative notes remain notes, not evidence adjudication.
5. Collect questions from varied question/query/search keys. Retrieval ranks exact extracted-text passages deterministically using term coverage, phrase/term frequency, aliases, and metadata. Each passage carries an exact snippet plus character, line, and page locators. Answers are extractive and cite returned passages; unanswered questions stay null and become uncertainties.
6. Deliver `index.html`, `catalog.json`, `catalog.csv`, `catalog.md`, and `result.json`. The HTML is static and self-contained, exposes metadata/status, filters aliases locally, and uses relative links to recovered source and extracted text.
7. Confirm the final verification object reports input accounting, recovered hashes, resolving catalog links, exact snippet/source agreement, returned citations, and existence of every `output_contract` key. Inspect the actual result and catalog before finishing. Do not claim `complete` when extraction, answering, or custom contract population remains unresolved.

## Curate without fabricating

Normally no curated file is needed. Use it for library metadata, not to inject official prepared answers. See [references/input-schema.md](references/input-schema.md) for accepted document metadata, aliases, notes, question keys, and output contracts.

If a human/agent must override an answer, `curated.json` permits `answer_overrides` only with an exact source snippet and indexed `document_id`. The toolkit rejects an unmatched snippet and returns nonzero. The override is marked `curated_with_source_passage` and its citation is included in returned passages. Prefer editing the query or library metadata and using extractive answers when no explicit curation is required.

See [references/operations-and-verification.md](references/operations-and-verification.md) for ranking, file safety, supported extraction, status semantics, and manual inspection checks. A minimal clearly labeled synthetic fixture and runnable script are in [examples/synthetic-minimal](examples/synthetic-minimal); its generated output must go to a temporary run root, never into the bundle or official output.

## Limitations to preserve in the result

- PDFs without `pdftotext`, malformed documents, empty text, non-UTF-8 text, unsupported binaries, and symlinks are not searchable; they remain accounted for and are honestly skipped or failed.
- Exact SHA-256 deduplication does not claim semantic near-duplicate detection. Version notes and current flags describe library handling; the toolkit does not decide which competing evidence is true.
- Extractive answers can be incomplete or lack inference. Query coverage is lexical, not a factuality score. No match produces `answer: null`, never a fabricated response.
- Unknown custom contract fields remain null/empty and are listed in `unresolved_contract_fields`; their presence alone does not satisfy their task-specific semantics.
