# Dynamic result contract

Official cases define their own `output_contract`; this Skill does not replace it with a fixed answer schema. `init-result` accepts direct field maps, arrays of field names, arrays of objects with `name`/`field`/`key`, and schema-like `fields`, `properties`, or `required` wrappers. In a direct map, names such as `title`, `description`, `type`, `fields`, and `properties` remain ordinary contract fields unless the enclosing object is actually schema-like.

The final `/app/output/result.json` retains every official field and adds the runtime-required metadata when absent:

- `case_id`: exact value from the current `case.json`;
- `status`: `success`, `partial`, or `failed` at completion;
- `sources`: actual source identifiers and locations;
- `uncertainty`: conflicts, bias, scope gaps, inaccessible files, and unknowns;
- `change_records`: corrections, failed approaches, and scope changes.

A `success` result may not leave required values null or use empty strings, sources, or substantive answer fields. A `partial` or `failed` result must contain substantive, non-null entries explaining limits in `uncertainty`.

Run `check-result` with `--audit /app/output/evidence_audit/audit.json`. In addition to field checks, this verifies that the audit belongs to the same case, blocks `success` when the audit is not successful, rejects unknown `claim_id`, `passage_id`, and `source_id` references, and requires every audited prior-work, novelty, feasibility, and research-gap claim to appear inside the original official fields. References confined to runtime metadata, an extra index, or an attachment do not satisfy this decision-delivery check.

The official fields must contain the actual question decomposition, search coverage, evidence links, conflicts, synthesis, and candidate research gap; a path such as `/app/output/evidence.json` is only a supplement. Do not rename official fields to fit the evidence ledger. Contract checking is independent of scientific quality: valid JSON with every field can still be substantively wrong, so the evidence audit and manual reading remain necessary.

Required artifacts are `result.json`, `evidence.json`, `search_protocol.md`, `evidence_audit/audit.json`, `evidence_audit/audit.md`, and `result_validation.json`. Repeat audit and result validation after substantive edits; their deterministic outputs should be byte-identical when inputs are unchanged.
