# Result contract, status, and failures

## Early and final writes

`prepare_case.py` reads `case.json` and `task.md`, normalizes `output_contract`, and writes `/app/output/result.json` **before** source/PDF extraction. This guarantees an inspectable partial artifact if later work stops. It writes again after preparation, and `audit_assertions.py` atomically writes the final audited result. Writes use a temporary file in the destination directory followed by `os.replace`.

The result retains the input `case_id`, every dynamically declared field, `status`, `assertions`, `sources`, `uncertainties`, `change_records`, `warnings`, `errors`, and `audit_summary`. Additional canonical diagnostics such as `contract_validation`, `duplicate_candidates`, and `conflict_candidates` are included. If a schema sets `additionalProperties: false`, these extras are reported honestly as contract issues rather than hidden.

## Supported contract forms

### JSON schema

```json
{
  "type": "object",
  "required": ["case_id", "assertions"],
  "properties": {
    "case_id": {"type": "string"},
    "assertions": {"type": "array"},
    "task_specific_answer": {"type": ["string", "null"], "default": null}
  }
}
```

A schema wrapped in `schema` or `json_schema` is also accepted. Objects recursively receive defaults for all declared properties. Explicit `default`/`const` values are copied; arrays default to `[]`; unknown non-nullable scalars default to `null` so missing agent work is not fabricated. Contract validation then identifies unresolved values.

### List

```json
["case_id", "assertions", {"name": "task_specific_answer", "type": "string"}]
```

String entries become fields with null defaults. Object entries accept `name` (also `key` or `field`) plus schema-like settings.

### Dict mapping

```json
{
  "case_id": "string",
  "assertions": {"type": "array"},
  "task_specific_answer": {"default": "unresolved"}
}
```

A wrapper with `fields` is accepted, including an optional `required` list. Plain non-dict values in a field mapping are treated as defaults.

For every form, the agent can populate custom fields in `assertions.json`:

```json
{
  "result_overrides": {
    "task_specific_answer": "Agent-authored answer grounded in the actual materials"
  }
}
```

Overrides cannot replace audit-critical status, provenance, assertions, uncertainties, errors/warnings, or change records. Unknown custom fields are preserved as supplied, but may produce schema diagnostics.

## Implemented schema-validation subset

The validator checks `type` (including a type list), `required`, `properties`, `items`, `enum`, `const`, `additionalProperties: false`, `minItems`, `maxItems`, and `minLength`. `default` is used during template construction. Other JSON Schema keywords are not claimed as validated. `contract_validation.issues` contains paths and explanations; unresolved issues force at least `partial` status.

## Status and process exit codes

| Situation | Result status | Audit/prepare process |
|---|---|---|
| All assertion-level structural checks and contract validation pass, with no extraction warning | `success` | audit `0` |
| Some valid assertions remain but others fail | `partial` | audit `2` |
| No assertion errors, but extraction warnings or contract issues remain | `partial` | audit `0`; inspect warnings |
| No assertions, all assertions invalid, or no usable source | `error` | audit `2` |
| Input/parse/runtime failure | `error` when emergency write succeeds | prepare/audit `2` |
| Preparation finds no supported readable source | `error` | prepare `3` |

Preparation initially writes `partial` because semantic authoring has not happened. `success` is narrowly a structural workflow state. Every final audit retains `semantic_verification: not_performed`; literal checks do not certify scientific correctness.

## Failure handling

- **Missing/invalid case or task:** emergency result with error and change record when possible.
- **Unavailable `pdftotext` or PDF extraction failure:** source warning; unresolved PDF evidence remains a limitation.
- **No PDF text layer:** explicit OCR/manual-reading warning; no fabricated text or assertions.
- **Unsupported material:** named skip warning; other sources can still yield a partial result.
- **Unreadable/non-UTF-8 text:** replacement characters are warned and affected quotes require manual review.
- **Missing evidence or mismatched anchor/quote:** assertion error with source/paragraph context.
- **Contract-only unresolved fields:** null/default remains visible, with uncertainty and contract issues.
- **Audit exception:** existing early result is updated to `error` rather than discarded.

Inspect `work/run_state.json` for the handoff stage and `work/audit.json` for full diagnostics. Runtime counts are reproducibility diagnostics, not official scores or quality comparisons.
