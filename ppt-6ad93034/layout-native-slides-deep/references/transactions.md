# Transaction schema and optimistic concurrency

## Unit of work

`slide-transaction-v1` is a compare-and-swap batch against one inspected PPTX. It is not a deck-description format and not a full paper-to-deck compiler. A transaction has:

```json
{
  "schema_version": "slide-transaction-v1",
  "transaction_id": "agent-chosen-unique-id",
  "base": {"source_sha256": "from inspection", "deck_fingerprint": "from inspection"},
  "audit": {"overlap_allowlist": [["slide-2:shape-4", "slide-2:shape-7"]]},
  "operations": []
}
```

Both base values are mandatory. The binary hash detects any replacement of the current file; the canonical deck fingerprint detects object/order/text/style/geometry and inherited template-part drift. Every operation requires a unique `op_id`, an explicit `reason`, an applicable `expected_before`, and at least one `source_refs` item. The entire batch is preflighted before mutation. A bad quote, missing target, stale shape guard, stale base, invalid geometry or failed grounding guard rejects the batch; no candidate replaces `presentation.pptx` or `work/current.pptx`.

## Runtime inputs and template inheritance

Inspect reads the actual `case.json` and `task.md`, plus `material.json` and `artifacts/slide-workorder.json` when present. Workorder mode/material fields take precedence over filename guesses. Create removes template example slides while retaining the template package's masters, layouts, themes and inherited presentation properties. Edit/adapt keeps the real starting deck. `template_audit.json` compares byte hashes of those inherited parts before and after the transaction.

## Targets and identities

- `slide_index` is a 1-based existing page. `shape_id` is the PPTX `cNvPr` id on that page.
- Preferred shape target is `shape_key`, copied exactly from inspection as `slide-N:shape-ID`. The page prefix must agree with `slide_index`; shape ids are page-local.
- `add_slide` declares a new `slide_key` alias. Later operations in the same transaction use that alias. Creation does not renumber existing slides.
- `add_text` and `add_image` declare a transaction-local `shape_key` so later operations can target the new object.
- `fill_placeholder` targets `placeholder_idx` or `placeholder_type` on an existing or newly created page. It fills the inherited slot instead of covering it with a free textbox.
- Page relationships, layout/master part names and bytes, notes, image hashes, shape bbox, text and representative run/paragraph styling are fingerprinted. Unrequested slides, masters, layouts and shapes are not reconstructed.

## Operations

### Create (also accepted where meaningful in an existing deck)

- `add_slide`: `slide_key`, `layout_name`, `layout_part` or zero-based `layout_index`; `expected_before: {"slide_absent": true}`. With `master_index`, `layout_index` is local to that master; otherwise it is global across masters. Uses an actual layout in the opened template.
- `add_text`: page target, new `shape_key`, `bbox_in` with `left/top/width/height` inches, `text`, optional `font_size_pt` and `name`; `expected_before: {"shape_absent": true}`.
- `add_image`: page target, new `shape_key`, PNG/JPEG `path` (relative to `/input` or absolute), `bbox_in`, optional `name`; `expected_before: {"shape_absent": true}`. The picture is aspect-fit and centered inside `bbox_in`, with no cropping or stretching.
- `fill_placeholder`: page target, `placeholder_idx` or `placeholder_type`, replacement `text`, optional `font_size_pt`; expected exact old text or a fingerprint guard.
- `set_notes`: page target, `notes`, and exact prior notes text or `{"notes_sha256": "..."}`. An empty string is the correct guard for empty notes.

### Edit/adapt

- `update_text`: page + shape target, replacement `text`, optional `font_size_pt`; expected exact old text, `{"text_sha256": "..."}`, or `{"object_fingerprint": "..."}`.
- `replace_text_in_shape`: page + shape target, non-empty `old`, `new`, optional `font_size_pt`; the same guard choices. `old` must occur in the guarded text. Replacement is performed inside existing runs when possible, retaining rich text and paragraph properties.
- `move_or_resize`: page + shape target, partial `bbox_in` (any of `left/top/width/height` inches), normally an object-fingerprint guard. Omitted coordinates stay unchanged; width and height must remain positive.
- `set_notes` and `fill_placeholder`: as above. Notes-only edits may legitimately produce zero visible pixels on their target page.

The implementation intentionally omits delete/reorder/replace-image rather than pretending to support unsafe operations. Version snapshots, not synthetic inverse operations, provide rollback.

## Source references and grounding

Each operation carries at least one:

```json
{"source": "paper.pdf", "page": 3, "quote": "A verbatim passage from that page"}
```

`source` resolves to a declared file under the input directory (input-relative path preferred; an unambiguous basename is accepted); PDF pages are 1-based. Text/Markdown/CSV/TSV inputs have logical page 1. Quote comparison only normalizes whitespace. A quote must occur on the declared page before any mutation.

Every text/notes operation also requires:

```json
"grounding": {
  "kind": "paraphrase",
  "text": "exact mutated text, replacement fragment or notes",
  "source_ref_index": 0,
  "required_terms": ["37 ms"],
  "number_policy": "subset"
}
```

- `text` must exactly equal the operation's mutated value.
- `source_ref_index` selects one already-verified quote.
- `required_terms` must occur in both the mutated text and the bound quote after whitespace/case normalization.
- `number_policy=subset` requires every numeric token in the mutated text to occur in the bound quote. Units and qualifiers should be included in `required_terms`.
- `kind=verbatim` additionally requires the mutated text to be a contiguous whitespace-normalized fragment of the quote.
- `kind=navigation` is only for non-factual navigation and rejects numeric tokens.

Geometry, image and slide-creation operations still need source refs to explain the request, but do not use a text grounding block. These checks verify source consistency, not scientific entailment; the Agent remains responsible for faithful scope and interpretation.

## Publication, rendering and versions

The engine applies to a hidden candidate, reopens it, fingerprints it, renders baseline/final independently in a hidden work staging directory, and writes staged audits. Before publication it requires:

1. no untargeted rendered page changed;
2. PPTX/PDF/PNG page counts and comparable page dimensions agree;
3. expected text is present in the correct PDF page and no PDF text span is outside the page;
4. inherited master/layout/theme parts are byte-unchanged.
5. the candidate slide count equals the workorder count when one is declared.

A critical failure exits nonzero and leaves the formal PPTX and prior formal render tree untouched. Only after these gates pass does the engine publish the staged render tree, save previous/after snapshots, update `versions/index.json`, and atomically replace current and formal PPTX. `transaction/transaction.json` records before/after hashes, target pages, verified refs, grounding checks and an executable rollback command.

Rollback copies the selected immutable snapshot to both current and formal PPTX, compares the restored canonical fingerprint with the ledger, and rerenders that restored snapshot to PDF/PNG. It marks diff unavailable rather than reusing an unrelated transaction diff.

## Failure semantics

- A stale guard is a concurrency conflict, not a prompt to bypass the guard. Re-run `inspect`, review the other change and author a new transaction.
- Any preflight error exits nonzero with a JSON path such as `operations.operations[2].grounding.number_policy`.
- A prepublication audit failure preserves the previous formal PPTX and records `transaction/prepublication_failure.json`.
- Missing LibreOffice can still leave an editable PPTX, but status is partial and no PDF/diff success is claimed.
