# Transaction schema and optimistic concurrency

## Unit of work

`slide-transaction-v1` is a compare-and-swap batch against one inspected PPTX. It is not a deck-description format and not a source-claim compiler. A transaction has:

```json
{
  "schema_version": "slide-transaction-v1",
  "transaction_id": "agent-chosen-unique-id",
  "base": {"source_sha256": "from inspection", "deck_fingerprint": "from inspection"},
  "audit": {"overlap_allowlist": [["slide-2:shape-4", "slide-2:shape-7"]]},
  "operations": []
}
```

Both base values are mandatory. The binary hash detects any replacement of the current file; the canonical deck fingerprint detects object/order/text/style/geometry drift. Every operation requires a unique `op_id`, an explicit `reason`, an applicable `expected_before`, and at least one `source_refs` item. The entire batch is preflighted before mutation. A bad quote, missing target, stale shape guard, stale base or invalid geometry rejects the batch; no candidate replaces `presentation.pptx` or `work/current.pptx`.

## Targets and identities

- `slide_index` is a 1-based existing page. `shape_id` is the PPTX `cNvPr` id on that page.
- Preferred shape target is `shape_key`, copied exactly from inspection as `slide-N:shape-ID`. Shape ids are only page-local; never use one without its page.
- `add_slide` declares a new `slide_key` alias. Later operations in the same transaction use that alias. Creation does not renumber existing slides.
- `add_text` and `add_image` declare a transaction-local `shape_key` so later operations can target the new object.
- Page relationships, layout/master part names, notes, image hashes, shape bbox, text and representative run/paragraph styling are fingerprinted. Unrequested slides, masters, layouts and shapes are not reconstructed.
- Inherited slide masters, slide layouts, themes, fonts and template properties have canonical-XML part fingerprints. Every pre-existing part must remain unchanged after apply; additions caused by speaker-note infrastructure are allowed. `template_audit.json` records the before/after evidence.

## Operations

### Create (also accepted where meaningful in an existing deck)

- `add_slide`: `slide_key`, `layout_name` **or** zero-based `layout_index`; `expected_before: {"slide_absent": true}`. Uses an actual layout in the opened template.
- `add_text`: page target, new `shape_key`, `bbox_in` with `left/top/width/height` inches, `text`, optional `font_size_pt` and `name`; `expected_before: {"shape_absent": true}`.
- `add_image`: page target, new `shape_key`, PNG/JPEG `path` (relative to `/input` or absolute), `bbox_in`, optional `name`; `expected_before: {"shape_absent": true}`. The image must be supplied locally; no downloading. The picture is aspect-fit and centered inside `bbox_in`, with no cropping or stretching.
- `set_notes`: page target, `notes`, and exact prior notes text or `{"notes_sha256": "..."}`. An empty string is the correct guard for empty notes.

### Edit/adapt

- `update_text`: page + shape target, replacement `text`, optional `font_size_pt`; expected exact old text, `{"text_sha256": "..."}`, or `{"object_fingerprint": "..."}`.
- `replace_text_in_shape`: page + shape target, non-empty `old`, `new`, optional `font_size_pt`; the same guard choices. `old` must occur in the guarded text. All occurrences are replaced deliberately within each paragraph; unaffected runs keep their formatting. A replacement spanning paragraphs is rejected rather than flattening the object.
- `move_or_resize`: page + shape target, partial `bbox_in` (any of `left/top/width/height` inches), normally an object-fingerprint guard. Omitted coordinates stay unchanged; width and height must remain positive.
- `set_notes`: as above. Notes-only edits may legitimately produce zero visible pixels on their target page.

The implementation intentionally omits delete/reorder/replace-image rather than pretending to support unsafe operations. Version snapshots, not synthetic inverse operations, provide rollback.

## Source references

Each operation carries:

```json
{"source": "paper.pdf", "page": 3, "quote": "A verbatim passage from that page"}
```

`source` resolves to a declared file under the input directory (input-relative path preferred; an unambiguous basename is accepted); PDF pages are 1-based. Text/Markdown/CSV/TSV inputs have logical page 1. Quote comparison only normalizes whitespace. A quote must occur on the declared page before any mutation. For `add_text`, `update_text` and `replace_text_in_shape`, every numeric value in the new visible text must also occur with the same normalized numeric value in at least one verified quote for that operation. This catches unsupported numeric drift early; it does not prove units, causality, terminology or scientific entailment. The Agent remains responsible for accurately representing the source. Geometry and notes operations also carry refs to explain their requested change. Never invent a quote for a purely aesthetic change: if no material supports the request, leave it unapplied and record the limitation.

## Publication and versions

The engine applies to a hidden candidate, reopens it, fingerprints it, renders baseline/final independently, and writes audits. It then saves a previous-version snapshot and an after-version snapshot, updates `versions/index.json`, and atomically replaces the current and formal PPTX. `transaction/transaction.json` records before/after hashes, target pages, verified refs and an executable rollback command. `rollback_command.txt` contains that command with `PREVIOUS_VERSION` resolved.

Rollback copies the selected immutable snapshot to both current and formal PPTX and compares the restored canonical object/text/style/relationship/geometry fingerprint with the ledger. Binary PPTX bytes are not required to match. Candidate PPTX files use fixed ZIP entry timestamps and permissions, so identical source bytes plus identical operations produce identical PPTX bytes. This does not claim byte-identical PDFs, whose renderer metadata may vary. Rollback does not silently rerender old `render/final.*`; result uncertainty states that those previews belong to the last applied transaction until a new apply/render cycle.

## Failure semantics

- A stale guard is a concurrency conflict, not a prompt to bypass the guard. Re-run `inspect`, review the other change and author a new transaction.
- Any preflight error exits nonzero with a JSON path such as `operations.operations[2].expected_before`.
- An audit failure after application is explicit and does not get relabeled success. Read the journal and snapshots; roll back if needed.
- Missing LibreOffice can still leave an editable PPTX, but status is partial and no PDF/diff success is claimed.
