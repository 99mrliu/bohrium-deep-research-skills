# Synthetic renamed-schema example

Every value is invented solely to exercise semantics; this is not laboratory data or an official answer. The schema deliberately uses `site_code`, `parameter`, `concentration`, `concentration_unit`, `collected_at`, and `operator`, not the old fixed `value` schema. Units `ppb`/`ppm` and all bounds are arbitrary example declarations, not cleaner constants.

From this bundle directory:

```bash
python3 scripts/ledger_clean.py \
  --case examples/case.json --table examples/input.csv --rules examples/rules.json \
  --work /tmp/cleaning-lab-work --output /tmp/cleaning-lab-output
python3 scripts/ledger_verify.py \
  --case examples/case.json --table examples/input.csv --rules examples/rules.json \
  --output /tmp/cleaning-lab-output --result /tmp/cleaning-lab-output/result.json
```

`examples/expected/` is a regenerated, independently verifier-passed run using bundle-local scratch (removed afterward). `case.json` pins the exact `input_sha256` and demonstrates `fields` as a list of field/default objects. Expected outcomes:

- `River-A` / `river-a` and `Lead` / `lead` collide after trim/casefold. Their raw payloads conflict, so source rows 1–2 both remain in cleaned and both are copied to quarantine.
- The two `Well B` nitrate rows have identical raw payloads after key normalization. Source row 3 is kept; row 4 is **excluded from cleaned** and archived. Both original zero cells remain observed in the canonical field metrics.
- `-999` means `below_detection_limit`; `NA` means `not_recorded`. Their cleaned concentration cells are empty and neither becomes zero.
- Exact declared conversion is `1250 ppb × 0.001 = 1.250 ppm`; `12000 ppb` becomes `12.000 ppm` and receives `qc_out_of_range` because the inclusive QC maximum is `10`.
- Seven input rows produce **six cleaned rows + one archive row**. Two quarantine rows are a non-additive subset of cleaned. Thus `7 = 6 + 1`, not `7 = 6 + 1 + 2`.
- `unlisted_delivery` is intentionally unknown: its top-level result value is `null`, it appears in `unmapped_output_contract_fields`, and it is one review item. Final status is `partial` because of that field, the conflict rows, and the QC flag; independent `verification_status` is `passed`.

Expected manifest/result paths record the bundle-local generation run and are informational. Their source, artifact, and verification hashes are checked. The example's conflict/QC/unmapped review items are intentional, so `partial` is a successful usable-output outcome rather than a verification failure.
