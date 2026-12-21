# Dynamic `result.json` and partial-output handling

The case's raw `output_contract` wins. Do not copy the synthetic example's filenames or assume a fixed schema. Read required fields, nested objects, types, enums, `additionalProperties`, and requested artifact names before editing.

## Runtime workflow

1. Write case-specific values to `/app/work/result_values.json`. This is the place for contract fields that generic semantics cannot infer. Use actual paths relative to `/app/output` when possible.
2. Generate only after the corrected artifact and audit exist:

```bash
python /skills/weekly-skill/scripts/build_result.py \
  --case /input/case.json \
  --output-dir /app/output \
  --image /app/output/actual_corrected.png \
  --audit /app/output/actual_label_audit.json \
  --candidate /app/work/result_values.json \
  --status success
```

Add `--svg /app/output/actual_corrected.svg` when requested. `--status success` is a request, not a rubber stamp: missing artifacts, a failed audit, unresolved required values, wrong types, or invalid enums produce a non-success status and exit `1`.

3. Re-read the raw contract and resulting JSON. Check all required keys recursively, exact filenames, and file existence. The stdlib script supports common JSON Schema `properties`/`required`, simple `fields`/`required_fields`, and `schema`/`json_schema` wrappers. It is not a complete JSON Schema implementation. If the case uses another structure or advanced validation, follow the raw contract manually and use the candidate JSON; do not claim the script validated unsupported rules.

## Honest partial output

If the model is unavailable, a call fails, text cannot be read, or a required artifact is missing:

- still run the generator without `--status success`;
- retain only real existing artifact paths;
- preserve the real `case_id` and requested language;
- let unresolved required fields remain null rather than inventing content;
- state exactly what was attempted, what exists, and what remains unchecked in the contract's limitations/notes field;
- inspect stderr and the resulting status.

Example command:

```bash
python /skills/weekly-skill/scripts/build_result.py \
  --case /input/case.json --output-dir /app/output \
  --candidate /app/work/partial_values.json
```

The script writes `/app/output/result.json` even on validation failure and returns nonzero. This makes partial state visible; it does not make an incomplete submission acceptable or contract-valid. If a closed contract has no field for limitations, use its designated status/message fields and record details in the label audit; never add a forbidden key merely to imitate the generic fallback.

## Minimal candidate example

```json
{
  "limitations": [
    "Superscript minus in the unit remained uncertain after OCR; visually inspected at 400% zoom."
  ]
}
```

A nonempty limitations array can accompany success when it transparently describes method scope. Missing mandatory output, failed exact comparison, or an uninvoked required image model cannot accompany success.
