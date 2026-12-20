# Dynamic result contract

Official cases define their own `output_contract`; this Skill does not replace it with a fixed answer schema. `init-result` accepts direct field maps, arrays of field names, arrays of objects with `name`/`field`/`key`, and schema-like `fields`, `properties`, or `required` wrappers. In a direct map, names such as `title`, `description`, `type`, `fields`, and `properties` remain ordinary contract fields unless the enclosing object is actually schema-like.

The final `/app/output/result.json` retains every official field and adds the runtime-required metadata when absent:

- `case_id`: exact value from the current `case.json`;
- `evidence_sha256`: the canonical ledger hash reported as `ledger_sha256` by the current audit;
- `status`: `success`, `partial`, or `failed` at completion;
- `sources`: actual source identifiers and locations;
- `uncertainty`: conflicts, bias, scope gaps, inaccessible files, and unknowns;
- `change_records`: corrections, failed approaches, and scope changes.

A `success` result may not leave required values null or use empty strings, sources, or substantive answer fields. A `partial` or `failed` result must contain substantive, non-null entries explaining limits in `uncertainty`.

Run `check-result` with both `--audit /app/output/evidence_audit/audit.json` and `--ledger /app/output/evidence.json`. In addition to field checks, this verifies case identity, blocks `success` when the audit is not successful, rejects unknown `claim_id`, `passage_id`, `source_id`, and `comparison_id` references, and requires every audited prior-work, novelty, feasibility, and research-gap claim to appear inside the original official fields. It also requires `audit.ledger_sha256 == result.evidence_sha256 == canonical_sha256(evidence.json)`.

The official fields must contain `question_definition` exactly equal to ledger `question` and `search_coverage` exactly equal to ledger `search`. Every novelty claim, including `unknown → unresolved`, needs its audited `novelty_status` and every non-unknown claim needs a full comparison card whose values match the linked ledger comparison. Comparisons are JSON-type exact, and every repeated question, protocol, status, or comparison card must agree; a correct index cannot hide an incorrect primary decision. This detects omitted, stale, or weakened decisions even when their identifiers remain present. References confined to runtime metadata, an extra index, or an attachment do not satisfy this decision-delivery check.

The official fields must contain the actual question decomposition, search coverage, evidence links, conflicts, synthesis, and candidate research gap; a path such as `/app/output/evidence.json` is only a supplement. Do not rename official fields to fit the evidence ledger. Contract checking is independent of scientific quality: valid JSON with every field can still be substantively wrong, so the evidence audit and manual reading remain necessary.

Required artifacts are `result.json`, `evidence.json`, `search_protocol.md`, `evidence_audit/audit.json`, `evidence_audit/audit.md`, and `result_validation.json`. Repeat audit and result validation after substantive edits; their deterministic outputs should be byte-identical when inputs are unchanged.
