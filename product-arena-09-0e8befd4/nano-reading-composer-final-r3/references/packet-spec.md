# Canonical packet and field specification (v1.2.1)

The packet is the handoff between scientific reading and deterministic assembly. It is a UTF-8 JSON object authored from the **actual current source**, not an answer cache. See `../examples/synthetic_packet.json` for a complete executable synthetic instance.

## Top-level fields

| Field | Required | Meaning |
|---|---:|---|
| `schema_version` | yes | Literal string `"1.0"`. |
| `title` | recommended | Human-readable packet title; source titles remain in `sources`. |
| `language` | no | BCP-47-like HTML language tag; default `en`. |
| `synthetic` | no | Boolean. Must be true for synthetic fixtures; default false. |
| `publication` | no | Optional Nanopublication creation metadata: `created_at` (RFC3339), `agent_label`, and optional `model_identity`. Missing values are explicitly marked “not supplied; omitted rather than fabricated”; they are never inferred from paper metadata or the clock. |
| `nodes` | no | Optional map from local entity keys to `{ "label": "...", "description": "..." }`. Missing labels are derived from local keys and marked `derived-from-local-key`; absolute IRIs without labels are marked `identifier-only`. |
| `sources` | yes | Non-empty array of actual supplied sources. |
| `assertions` | yes | Non-empty array of atomic assertion records. |
| `uncertainty` | no | Array of packet-level limitations, conflicts, missing material, or coverage boundaries. |
| `contract_values` | no | Object mapping exact dynamic `output_contract` paths to task-specific answers. Dotted paths create nested result fields. |

Unknown optional bibliographic values are omitted, not guessed. `contract_values` does not affect content-derived identifiers; semantic/source/assertion/uncertainty content does.

## Source record

```json
{
  "id": "paper-1",
  "title": "Exact supplied title",
  "path": "paper.pdf",
  "sha256": "actual lowercase SHA-256 from source_inventory.json",
  "synthetic": false,
  "authors": ["Only if actually reported"],
  "year": "Only if actually reported",
  "version": "Only if actually reported",
  "doi": "Only if actually reported",
  "url": "Only if actually reported",
  "metadata_notes": "What is unavailable, ambiguous, or transcribed from a particular version"
}
```

- `id`: safe local key matching `[A-Za-z0-9][A-Za-z0-9._-]{0,127}`, unique in `sources`.
- `path`: relative to `--source-root`; absolute paths, `..`, path escapes, missing files, and symlinks are rejected.
- `title`, `path`, and actual matching `sha256` are required. All bibliographic fields are optional and must be grounded in supplied material.
- `authors`: array of exact names, not inferred initials or fabricated creators. `year` may be a string or integer. A URL must be an absolute IRI if present.

## Assertion record

```json
{
  "id": "a001",
  "statement": "One narrow human-readable factual statement.",
  "subject": "local-entity-key",
  "predicate": "nrc:hasMeanScore",
  "object": {"kind": "literal", "value": 4.5, "datatype": "xsd:decimal"},
  "qualifiers": {"score_type": "raw mean", "condition": "Only if actually reported"},
  "evidence": [
    {
      "source_id": "paper-1",
      "quote": "Exact minimum sufficient excerpt.",
      "location": {"page": 4, "section": "Results", "paragraph": 2, "sentence": 1},
      "support": "direct",
      "minimality_note": "Why this is the smallest sufficient exact excerpt."
    }
  ],
  "confidence": {"level": "high", "basis": "Why the quote supports this narrow reading."},
  "uncertainty": ["Assertion-specific limitation, if any."],
  "inference_note": "Required only when evidence support is inferred."
}
```

- `id`: safe unique local key. `statement` must be non-empty and represent the same fact as the triple.
- `kind`: optional `measurement`, `comparison`, `association`, `causal_interpretation`, `method`, `limitation`, `purpose`, or `other`. If omitted, a deterministic kind is inferred from the predicate/object and marked as such.
- `atomicity_note`: optional nonblank string recording why this is one independently assessable fact. It is a review record, not an automated proof.
- `subject`: local node key or absolute IRI. Local keys become content-derived URNs. Do not put a paper DOI here unless it is the actual subject of the assertion.
- `predicate`: exact alias from `predicate_map.json`; unmapped aliases are rejected.
- `object`: either an IRI reference or a typed JSON scalar:

```json
{"kind": "iri", "value": "another-local-key"}
{"kind": "iri", "value": "https://actual.example/entity"}
{"kind": "literal", "value": 24, "datatype": "xsd:integer"}
{"kind": "literal", "value": true, "datatype": "xsd:boolean"}
{"kind": "literal", "value": "text", "datatype": "xsd:string"}
```

  A local object key and an absolute IRI are distinguished by the presence of a URI scheme. The controlled map's `object` expectation is enforced. Null, NaN, infinity, arrays, and arbitrary object structures are not RDF objects in this packet version.

- `qualifiers`: optional JSON object for claim-defining population, condition, comparator, time, dose, matrix, model, units, or modality. It is fingerprinted, exported both canonically and as structured qualifier nodes in the assertion graph, included in `result.json`, and visible in HTML; use `{}` when none apply.
- `evidence`: non-empty array. `source_id` must resolve to `sources`. `quote` and `location` are required. At least one locator from `page`, `section`, `paragraph`, `sentence`, `figure`, `table`, `field`, `formula`, `line`, or `fragment` must be populated; multiple locators are encouraged. For UTF-8 decodable sources, quote must be an exact substring. Binary sources require agent verification.
- `support`: `direct` for quote-level explicit facts; `inferred` for agent reasoning, with mandatory `inference_note`. Inference is not silently promoted to direct evidence.
- `minimality_note`: optional nonblank string explaining excerpt sufficiency. Missing notes produce a completeness finding but do not invalidate an otherwise valid packet.
- `confidence.level`: `high`, `medium`, or `low`; `basis` is required prose. This is not a calibrated score or scientific truth label.
- `uncertainty`: optional array of strings. Keep qualifiers that change interpretation; do not hide them only in prose outside the packet.

## Controlled predicate mapping

`predicate_map.json` is the machine authority. Its `assertion_predicates` maps each allowed alias to a full URI, display label, and expected object kind/datatype. General scientific relations include `hasValue`, `hasNumericValue`, `hasIntegerValue`, `hasBooleanValue`, `hasProperty`, `hasCondition`, `hasComparator`, `hasTimeframe`, `hasUnit`, `usesMethod`, `hasLimitation`, `increases`, `decreases`, `causes`, `associatedWith`, `correlatesWith`, `inhibits`, `activates`, `bindsTo`, `partOf`, `locatedIn`, and the reviewed fallback `reportsFinding` (all with the `nrc:` prefix). The map also contains the following fixture-friendly specializations:

| Alias | Object expectation | Use |
|---|---|---|
| `nrc:hasRecordCount` | `xsd:integer` | Number of records. |
| `nrc:hasGroupCount` | `xsd:integer` | Number of groups. |
| `nrc:hasMeanScore` | `xsd:decimal` | Raw mean score. |
| `nrc:hasScoreDifference` | `xsd:decimal` | Difference with direction retained in subject/statement. |
| `nrc:hasHigherMeanThan` | IRI | Directed mean comparison. |
| `nrc:hasThreshold` | `xsd:decimal` | Threshold value. |
| `nrc:hasAboveThresholdCount` | `xsd:integer` | Count above the stated threshold. |
| `nrc:hasCompleteRecordCount` | `xsd:integer` | Complete-record count. |
| `nrc:hasMissingRecordCount` | `xsd:integer` | Missing-record count. |
| `nrc:hasTransformationOffset` | `xsd:decimal` | Additive score transformation. |
| `nrc:hasTransformedMeanScore` | `xsd:decimal` | Transformed mean. |
| `nrc:hasParticipantType` | `xsd:string` | Explicit participant/record type. |
| `nrc:reportsSignificanceTest` | `xsd:boolean` | Whether a test is reported, never its verdict. |
| `nrc:hasPurpose` | `xsd:string` | Explicitly stated purpose. |

The `nrc:` namespace is `urn:nrc:vocab:`, a local non-resolvable vocabulary. Standard graph structure uses `http://www.nanopub.org/nschema#`; provenance uses W3C PROV; source metadata uses Dublin Core Terms. The local mapping is deliberately small and is not claimed to be a general scientific ontology.

## Identifier and graph contract

For assertion `a001`, the script derives a packet SHA-256 fingerprint and these URNs:

- `urn:nrc:local:<fingerprint>:nanopublication:a001`
- `...:graph:head:a001`
- `...:graph:assertion:a001`
- `...:graph:provenance:a001`
- `...:graph:publication-info:a001`

All are stable for identical semantic content, local, non-resolvable, unsigned, and **not Trusty URIs**. The head links the three component graphs. The assertion graph contains the actual triple, human labels with label-status, structured qualifiers, statement/review metadata, and evidence links. Provenance links the assertion graph to evidence with `prov:wasDerivedFrom`, then binds each excerpt to a structured location and primary source with actual source metadata plus explicit supplied/not-supplied field status; confidence, inference notes, and uncertainty also live here. Publication info records deterministic generator/version, fingerprint, generation activity, explicit complete/partial metadata status, and time/agent values or explicit not-supplied status. When an agent label is supplied, the activity is also linked to that agent with `prov:wasAssociatedWith`.

## Automated quality review

`nano_compose.py review` writes a diagnostic `quality-review.json`; compose/check embed the full review in `result.json` and HTML without emitting an extra artifact and a compact per-assertion summary in the assertion graph. Heuristics flag possible semicolon/contrast/coordinated clauses (with or without a comma), multiple sentences, long statements, long quotes, duplicate semantic triples, numeric statement/triple mismatches, and missing optional review/publication fields. Findings are conservative review candidates, not errors or scientific verdicts. A compound candidate remains exportable so the agent can inspect and split it; this avoids the false-rejection regression seen in stricter prototypes.

## Dynamic output contract

Common forms are recognized: a list of field names/specification objects, `{"fields": [...]}`, `{"required_fields": [...]}`, a direct field map, or a JSON-Schema-like `properties`/`required` object. A field specification may use `path`, `name`, `key`, `field`, or `id`; dotted paths are nested. Standard generated values cover common fields such as `assertions`, `sources`, `status`, `uncertainty`, `change_records`, `artifacts`, `errors`, and `warnings`. Supply other answers through `contract_values`.

Every declared path is created, including nested JSON-Schema-like properties. Required but blank/unfilled or basic-type-invalid values generate warnings and force `partial`; they are never silently omitted or fabricated. Generated fields take precedence over `contract_values`, which cannot override protected result fields.
