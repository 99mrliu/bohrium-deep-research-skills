# Dynamic result contract

Official cases define their own `output_contract`; this Skill does not replace it with a fixed answer schema. `init-result` accepts direct field maps, arrays of field names, arrays of objects with `name`/`field`/`key`, and common `fields`, `properties`, or `required` wrappers.

The final `/app/output/result.json` retains every official field and adds the runtime-required metadata when absent:

- `case_id`: exact value from the current `case.json`;
- `status`: `success`, `partial`, or `failed` at completion;
- `sources`: actual source identifiers and locations;
- `uncertainty`: conflicts, bias, scope gaps, inaccessible files, and unknowns;
- `change_records`: corrections, failed approaches, and scope changes.

A `success` result may not leave required values null or use empty strings, sources, or substantive answer fields. A `partial` or `failed` result must contain substantive, non-null entries explaining limits in `uncertainty`. Contract checking is deliberately independent of scientific quality: valid JSON with every field can still be substantively wrong, so the evidence audit and manual reading remain necessary.

Recommended artifacts are `result.json`, `evidence.json`, `search_protocol.md`, `evidence_audit/audit.json`, and `evidence_audit/audit.md`. Official output fields may embed or reference these artifacts, but no contract field should be renamed.
