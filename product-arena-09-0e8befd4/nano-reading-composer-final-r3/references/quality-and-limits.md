# Authoring, review, and limitations

## Atomicity and evidence review

The composer intentionally does not automate scientific reading. Before export, review each packet row by asking:

1. Could this statement be false while another clause in the same statement remains true? If yes, split it.
2. Are subject, relation direction, object, qualifiers, units, and population preserved? If not, narrow or correct the triple.
3. Does the exact quote alone support a direct assertion, or is reasoning required? Mark inferred support and add the inference note.
4. Is this the smallest sufficient excerpt, with a locator that distinguishes it from nearby text? Add a second excerpt only when necessary.
5. Are two assertions duplicates in meaning? Keep distinct facts separate; do not create duplicate IDs or paraphrase one fact into artificial volume.
6. Does the task ask for something outside the closed predicate map? Answer through a declared contract field or report the mapping limitation rather than forcing a misleading predicate.

Confidence is a transparent reading assessment, not an automated claim verdict. Conflicting evidence, inaccessible pages, ambiguous abbreviations, missing denominators, and incomplete figure extraction belong in uncertainty.

The `review` command adds conservative, non-blocking lint for possible compound clauses, multiple sentences, long statements/quotes, duplicate semantic triples, and missing optional review/publication fields. A finding is a prompt for agent review, not a truth label. In particular, coordinated entity names are not automatically treated as compound facts, and a candidate statement is not hard-rejected. This preserves backward compatibility while making splitting opportunities visible in `result.json`, the assertion graph, and HTML; the standalone `review` command also writes `quality-review.json`.

## Source handling

- Hash actual files at bootstrap and verify hashes again at compose/check. If material changes, update the packet deliberately and review all evidence.
- Read PDFs with available runtime tools. The bundled script does not parse PDF or OCR; binary quote matching is therefore not claimed.
- Record the supplied version when known. Do not turn filename fragments into authors, years, or DOIs.
- Do not treat the synthetic example's values, source metadata, assertions, or titles as templates for real answers.

## Serialization and safety boundaries

- RDF IRIs are validated as absolute and serialized with forbidden characters percent-encoded; malformed percent escapes, whitespace, controls, and unpaired surrogates are rejected.
- RDF string literals escape backslash, quote, newline, carriage return, tab, backspace, form feed, and remaining controls. Non-finite numbers are rejected.
- HTML uses `html.escape(..., quote=True)` for packet-derived text and safe generated internal anchors. It loads no external resources or scripts.
- JSON uses deterministic sorted keys, UTF-8, no NaN, and a final newline. TriG and HTML are generated from the same in-memory graph/packet model.
- Identifiers are content-derived local URNs, not resolvable URLs, signed identifiers, or Trusty URIs. Changing semantic packet content intentionally changes the fingerprint.

## What checks do and do not establish

Passing checks establish only the reported structural properties: expected four graphs per assertion, head-component links, triple preservation, assertion-graph-to-evidence provenance derivation, structured qualifiers, human labels with status, source metadata supplied/not-supplied status, PublicationInfo complete/partial status and values or explicit not-supplied notices, exported review summaries, unique generated/scoped IDs, required source/evidence fields, actual source hashes, exact UTF-8 quote substrings, nested declared contract path/type coverage, artifact presence, deterministic regeneration, and basic self-contained HTML structure.

They do not establish claim truth, complete or atomic extraction, minimal sufficient evidence, correct scientific relation choice, bibliographic completeness beyond supplied metadata, accessibility conformance certification, external-parser conformance, ontology alignment, full RDF reasoning, or logical consistency. Manual source review remains necessary.

## Status semantics

- `success`: packet validation and structural checks passed, and all required dynamic fields are filled. This is not a scientific correctness certification.
- `partial`: some deliverable or required field remains incomplete; warnings/uncertainty identify the gap.
- `error`: validation or runtime failure prevented assembly; rejected content must not be treated as a nanopublication result.

The early bootstrap result is intentionally `partial`. The best-effort failure checkpoint is intentionally `error`. Both preserve `case_id` and recognized dynamic output-contract paths whenever the case/task can be read.
