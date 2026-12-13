# Input and curation schema

## Official input layout

`--input` names a directory containing `case.json`, normally `task.md`, and any number of nested real documents. Files named exactly `case.json`, `task.md`, and root `curated.json` are controls; other regular files are documents. Nested files with those names are documents. The inventory includes hidden files and records skipped symlinks without following them. Agent-authored curation belongs at `WORK/curated.json` (or an explicit `--curated` path beneath `WORK`); the input tree remains read-only.

The case identifier is `case_id` (with `id` as fallback). The original JSON value is copied to `result.case_id`.

## Questions

Question containers accepted recursively are `questions`, `queries`, `searches`, `search_requests`, `retrieval_requests`, and `asks`. A container can hold strings or objects, or be an ID-keyed object mapping to strings/objects. Objects can use `query`, `question`, `q`, `search`, `text`, or `prompt`, with optional `id`, `question_id`, or `query_id`. Singular top-level/nested `question`, `query`, `q`, `search`, and `prompt` strings are also recognized. Repeated identical ID/query pairs are collapsed.

Example:

```json
{
  "case_id": "library-17",
  "searches": [
    {"id": "q-date", "query": "What is the review date?"},
    {"question_id": "q-owner", "question": "Who owns the archive?"}
  ]
}
```

## Output contracts

`output_contract` can be:

- a list of field names;
- a list of descriptors with `name`, `key`, `field`, or `id`;
- an object whose keys are output field names and whose values are descriptors;
- an object with `fields` in either form;
- a JSON-schema-like object with `properties` and optional `required`.

Descriptors can declare `type`: `string`, `array`/`list`, `object`/`dict`/`mapping`, or `boolean`/`bool`. Standard fields are populated by normalized name: status/partial/completed, summary, documents/catalog/files/library_index, searches/questions/answers, operations/operations_log/change_log, sources, exact-hash version_relations, verification, warnings/errors/skipped/uncertainties, output files, aliases, and counts/paths. Object-typed `answers` becomes a question-ID-to-answer object; object-typed documents/searches become ID-keyed maps.

Unrecognized custom fields are created with honest null/empty/false values and listed in `unresolved_contract_fields`, making the run partial. Key existence is verified separately from semantic completion.

## Optional curated.json

Write agent-authored curation to `/app/work/curated.json`; do not write into `/input`. No curation is required. A generic document entry uses a real input-relative `source` (or an already assigned `doc_id`) and may include:

```json
{
  "documents": [
    {
      "source": "docs/handbook_v2.txt",
      "doc_id": "handbook-current",
      "canonical_name": "Operations Handbook.txt",
      "aliases": ["Operations Bible", "current handbook"],
      "category": "policy_or_procedure",
      "version": "2.0",
      "current": true,
      "preferred": true,
      "metadata": {"department": "Operations"},
      "notes": ["Administrative copy selected for the current catalog shelf."]
    }
  ],
  "aliases": {"handbook-current": ["Ops manual"]},
  "administrative_notes": [
    {"doc_id": "handbook-current", "version": "2.0", "note": "Retain v1 for historical search."}
  ]
}
```

`case.documents`/`case.files` use the same metadata form. Curated sources must match actual documents; bad paths are fatal and leave an error result. Canonical names must be filenames, not paths. IDs become safe lowercase slugs and must be unique. `preferred` or `canonical` influences which member of an exact-hash duplicate group is the canonical copy. `current`, `is_current`, and `preferred` are descriptive flags only.

Aliases can also be a case-level object mapping a document ID/path/name to one alias or an alias list. Reverse alias-to-document mappings are accepted when unambiguous. Alias targets that match no input are errors.

Administrative notes are collected from `administrative_notes`, `admin_notes`, and `version_notes`. A note with `source`, `path`, `file`, `document`, `document_id`, `doc_id`, or `target` attaches to that document; an untargeted note is global and attached to all documents. Notes and detected/declared versions are preserved in each `version_decision`.

## Optional answer overrides

Avoid these for normal official runs. If explicit downstream curation is necessary:

```json
{
  "answer_overrides": {
    "q-date": {
      "document_id": "handbook-current",
      "snippet": "The review date is 18 October 2026.",
      "answer": "The curated answer, supported by the cited passage."
    }
  }
}
```

The snippet must be an exact substring of that document's extracted text. The toolkit returns the cited passage and labels the answer `curated_with_source_passage`. A missing document or unmatched snippet is a nonzero error, not a license to fabricate.
