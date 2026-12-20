# Decisions and evidence model

`decisions.json` is the agent-authored bridge between inspected sources and the requested result. It is not an official answer template. Omit optional arrays when unused, but keep `output` an object.

```json
{
  "output": {"documents": [{"path": "library/a.txt", "doi": null}]},
  "evidence": [],
  "observations": [],
  "relations": [],
  "contradictions": [],
  "operations": []
}
```

## Field-level provenance

Each `evidence` item uses a JSON Pointer into `output` (`~0` escapes `~`, `~1` escapes `/`). Its `value` must exactly equal the value at that pointer. Cite scalar leaves rather than whole arrays/objects.

```json
{
  "field": "/documents/0/doi",
  "value": "10.1000/example",
  "status": "observed_content",
  "source_path": "library/a.txt",
  "locator": "page 1",
  "quote": "DOI: 10.1000/example"
}
```

Supported locators are `document`, `page N` for extracted PDF pages, `line N` for a single extracted text line, and `file-metadata sha256` for the inventory hash. Quotes are compared after whitespace normalization, but must occur inside the cited locator segment. For observed content and administrative assertions, the scalar value must also occur in the quote. Thus a title cannot be silently normalized and still called observed content.

An administrative assertion uses the same citation shape with `status: administrative_assertion`. An inference adds a nonempty `rationale`; its conclusion need not literally occur in the quote:

```json
{
  "field": "/classification",
  "value": "research article",
  "status": "inference",
  "source_path": "library/a.txt",
  "locator": "document",
  "quote": "Methods and Results",
  "rationale": "The article has explicit methods and results sections."
}
```

For an unknown field, use null and a reason, with no invented source:

```json
{"field": "/documents/0/doi", "value": null, "status": "unknown", "reason": "No DOI was visible in readable sources."}
```

Missing evidence produces a partial-result warning. Invalid evidence is an error and validation exits nonzero.

## Observations and contradictions

Observations preserve competing claims even when only one is selected for output:

```json
{
  "document_path": "library/a.txt",
  "field": "year",
  "value": "2025",
  "status": "administrative_assertion",
  "source_path": "library/admin.txt",
  "locator": "document",
  "quote": "a.txt was published in 2025"
}
```

Fields monitored for conflicts are `doi`, `title`, `year`, `admin_note`, `administrative_note`, and `version_note`. If normalized values disagree for the same document/field, declare it:

```json
{"document_path": "library/a.txt", "field": "year", "values": ["2025", "2026"], "summary": "Publisher text says 2026; an administrative note says 2025."}
```

Conflicting relation claims for the same source must be declared with field `version_relation`. Contradictions remain visible in the final `adjudication` object.

## Version graph

An edge names two distinct inspected input paths:

```json
{
  "source_path": "library/preprint.txt",
  "target_path": "library/published.txt",
  "relation": "preprint_of",
  "status": "administrative_assertion",
  "evidence": [{"source_path": "library/admin.txt", "locator": "document", "quote": "preprint.txt is the preprint of published.txt"}]
}
```

For an inference edge, put `rationale` on the edge. Evidence entries use source path, locator, and quote; status and rationale come from the edge. `duplicate_of` additionally requires equal SHA-256 hashes, typically cited as:

```json
{"source_path": "library/a.txt", "locator": "file-metadata sha256", "quote": "<exact inspected hash>"}
```

Other relation types cannot rest only on hash evidence. Filenames alone are never version evidence. `published_version_of` is the inverse wording of `preprint_of`; `revision_of` means source is a revision of target; `supplement_of` means source supplements target. `alias_of` records an alias relationship without asserting publication. An `unknown` edge must have `status: unknown` and a `reason`.

## Explicit output-only operations

```json
{"op": "recover_file", "source_path": "library/a.pdf", "expected_sha256": "<inspected hash>", "destination": "recovered/a.pdf"}
{"op": "organize_copy", "source_path": "library/a.txt", "expected_sha256": "<inspected hash>", "destination": "organized/a.txt"}
{"op": "write_json", "destination": "index.json", "value": {"documents": ["recovered/a.pdf"]}}
{"op": "write_text", "destination": "notes.txt", "text": "Requested note\n"}
```

Paths must be relative and cannot contain `..`, backslashes, or `.` segments. `result.json` is reserved for finalization. Copies verify source hashes immediately before reading and require a readable inspected hash. Existing differing destinations fail by default. Add `"on_conflict": "rename"` to an operation to preserve the existing file and write `name-2.ext` (then `name-3.ext`, etc.); the receipt records `actual_destination`. Use `overwrite: true` only for explicit replacement. No operation deletes or changes a source.

When an inspected source genuinely cannot or should not be processed, declare a planned skip instead of silently omitting it:

```json
{"source_path": "library/unreadable.pdf", "reason": "No text layer is available and the file cannot be read with the provided tools.", "recovery": "Provide an OCR text layer, then re-inspect and add evidence-backed assignments."}
```

`planned_skipped` is a top-level decisions list. Each entry requires an inspected `source_path`, nonempty `reason`, and nonempty `recovery`; the same source cannot also have a copy operation. Planned skips are included in `ops_plan.json` and covered by its hash. They allow coverage accounting to finish, but finalization keeps `status: partial` and records the reason and recovery in `uncertainties`.

`execution.json` and `operations.jsonl` are checkpointed after each operation. On failure, they contain a `failed` receipt with the actual error and a `skipped` receipt for every later operation that was not attempted. Run `finalize` after an unrecovered failure: these receipts are copied into the adjudication metadata and inspection/execution errors force top-level `status: partial` and `partial: true`.

## Hashed plan, resume, certificate, and undo

`execute` writes `ops_plan.json` before any operation. Its `plan_hash` is the canonical SHA-256 of the complete validated decisions, so changed decisions require validation and a new execution. Repeating the same plan verifies prior destination hashes and emits `verified_skip` without rewriting. `execute ... --stop-after N` is a test-only injected interruption: it exits 3 after N new operations and a consistent checkpoint; rerun without the option to resume.

`verify` writes `verify_report.json` and returns nonzero when validation or the plan is stale, execution is incomplete, receipts do not align, actual destination hashes differ, or any input `library_file` is unaccounted. A file is accounted when it is a copy source, is cited as `source_path`, `target_path`, or `document_path` in evidence/observations/relations, or has an explicit planned skip. `reviewed_only` distinguishes cited inputs from copied inputs; do not create unrequested copies merely to improve coverage. Verification recomputes expected content hashes from the plan rather than trusting receipt hashes alone.

`certify` computes a fingerprint from sorted `actual_destination:sha256` entries, reruns the plan, and recomputes it. `granted=true` requires passing verification before and after the rerun, equal fingerprints, and `second_run_new_executions=0`. It never includes logs or `result.json` in the artifact fingerprint. A passing current verification report and granted current certificate are mandatory for a complete result whenever operations exist. External modifications or missing destinations deny certification and remain visible rather than being overwritten automatically.

`undo --work /app/work --output /app/output` traverses receipts in reverse and removes only files marked `created=true` whose current SHA-256 still matches. It preserves pre-existing, non-created, missing, or externally modified targets and writes `undo_log.json`. Overwritten pre-existing files are not restorable by this mechanism; their presence makes rollback partial. After a successful undo, rerun `execute`, `verify`, `certify`, and `finalize` to rebuild.

## Contract and inspection edge cases

Both JSON Schema-style contracts and direct field maps are accepted. Schema metadata such as `title`, `type`, and `properties` is not emitted as a result field. Direct field maps retain fields whose declared value is an array, boolean, number, string, object, or null. The original `case_id` is always used.

Answers may be nested, but each answer must carry its normalized query ID unless the contract has exactly one scalar answer/search field. Logs, statuses, contracts, and definitions do not count as answers. An explicitly identified empty `results` array is a valid no-hit answer; a missing or null answer is not.

Inspection records file and directory permission modes, unreadable files, skipped symlinks, and extraction status. `no_text_extracted` means no usable text was extracted; `ok_with_replacement` means decoding introduced replacement characters; `permission_denied`, `read_failed`, and `extraction_failed` are not clean text evidence. Inspection read failures remain in final errors and force an honest partial result.
