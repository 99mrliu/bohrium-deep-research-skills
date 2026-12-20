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

Fields monitored for conflicts are `doi`, `title`, `year`, `admin_note`, `administrative_note`, and `version_note`. DOI comparison removes `doi:` and DOI-URL prefixes and ignores case; numeric and string year forms are compared consistently. If normalized values still disagree for the same document/field, declare it:

```json
{"document_path": "library/a.txt", "field": "year", "values": ["2025", "2026"], "summary": "Publisher text says 2026; an administrative note says 2025."}
```

Conflicting relation claims for the same document pair, including incompatible reciprocal directions, must be declared with field `version_relation` on either endpoint. A consistent `preprint_of` / `published_version_of` inverse pair is not a conflict. Contradictions remain visible in the final `adjudication` object.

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

For an inference edge, put `rationale` on the edge. Evidence entries use source path, locator, and quote; status and rationale come from the edge. An administrative relation assertion must quote an explicit relational statement that names both file endpoints, such as `a.txt is the preprint of b.txt`; statements that both files are preprints or were published in a year do not establish an edge. If a quote instead identifies the documents by titles or aliases, use `inference` and explain that mapping in the rationale.

`duplicate_of` additionally requires equal SHA-256 hashes, typically cited as:

```json
{"source_path": "library/a.txt", "locator": "file-metadata sha256", "quote": "<exact inspected hash>"}
```

For non-byte-identical bibliographic duplicates, use `same_doi_as`. It must be an inference with a rationale and one quote from each endpoint containing the same normalized DOI:

```json
{
  "source_path": "library/a.txt",
  "target_path": "library/b.txt",
  "relation": "same_doi_as",
  "status": "inference",
  "rationale": "Both sources print 10.1000/example after DOI normalization; this does not assert byte identity or publication version.",
  "evidence": [
    {"source_path": "library/a.txt", "locator": "document", "quote": "DOI: 10.1000/example"},
    {"source_path": "library/b.txt", "locator": "document", "quote": "DOI: https://doi.org/10.1000/Example"}
  ]
}
```

Other relation types cannot rest only on hash evidence. Filenames alone are never version evidence. `published_version_of` is the inverse wording of `preprint_of`; `revision_of` means source is a revision of target; `supplement_of` means source supplements target. `alias_of` records an alias relationship without asserting publication. An `unknown` edge must have `status: unknown` and a `reason`.

## Explicit output-only operations

```json
{"op": "recover_file", "source_path": "library/a.pdf", "expected_sha256": "<inspected hash>", "destination": "recovered/a.pdf"}
{"op": "organize_copy", "source_path": "library/a.txt", "expected_sha256": "<inspected hash>", "destination": "organized/a.txt"}
{"op": "write_json", "destination": "index.json", "value": {"documents": ["recovered/a.pdf"]}}
{"op": "write_text", "destination": "notes.txt", "text": "Requested note\n"}
```

Paths must be relative and cannot contain `..`, backslashes, or `.` segments. `result.json` is reserved for finalization. Destination paths must be unique after Unicode NFC normalization and case folding; do not direct two operations to `Same.txt` and `same.txt`. Copies verify source hashes immediately before reading and require a readable inspected hash. Existing differing destinations require `overwrite: true`. No operation deletes or changes a source.

`execution.json` is written before execution and updated after each completed operation. On failure, it contains a `failed` receipt with the actual error and a `skipped` receipt for every later operation that was not attempted. Run `finalize` after an unrecovered failure: these receipts are copied into the adjudication metadata and inspection/execution errors force top-level `status: partial` and `partial: true`.

## Contract and inspection edge cases

Both JSON Schema-style contracts and direct field maps are accepted. Schema metadata such as `title`, `type`, and `properties` is not emitted as a result field. Direct field maps retain fields whose declared value is an array, boolean, number, string, object, or null. The original `case_id` is always used.

Answers may be nested, but each answer must carry its normalized query ID inside a query/answer/search container unless the contract has exactly one scalar answer/search field. Document metadata objects with a coincident `id` and `value`, arbitrary identifier mappings, logs, statuses, contracts, and definitions do not count as answers. An explicitly identified empty `results` array is a valid no-hit answer; a missing or null answer is not.

Inspection records file and directory permission modes, unreadable files, skipped symlinks, and extraction status. `no_text_extracted` means no usable text was extracted; `ok_with_replacement` means decoding introduced replacement characters; `permission_denied`, `read_failed`, and `extraction_failed` are not clean text evidence. Inspection read failures remain in final errors and force an honest partial result.
