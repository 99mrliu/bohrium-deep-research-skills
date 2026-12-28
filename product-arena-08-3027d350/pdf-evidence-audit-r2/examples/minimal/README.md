# Clearly synthetic minimal examples

Every title, value, citation, and scientific-looking statement in these fixtures is invented. They are software tests, not official cases, prepared official answers, or benchmark results. Only UTF-8 text/code is bundled; PDFs and PNGs are generated at runtime outside the Skill.

## Main two-column example

With the skill installed at `/skills/weekly-skill`:

```bash
mkdir -p /app/work/synthetic-minimal/input
python3 /skills/weekly-skill/examples/minimal/generate_example.py \
  --output /app/work/synthetic-minimal/input/synthetic.pdf
python3 /skills/weekly-skill/scripts/pdf_audit.py \
  --case /skills/weekly-skill/examples/minimal/case.json \
  --input-dir /app/work/synthetic-minimal/input \
  --work /app/work/synthetic-minimal/work \
  --output /app/work/synthetic-minimal/output
```

The deterministic two-page PDF contains a title, inline abstract, two columns, level-1 barriers, Greek text, a real superscript span, a ruled 3×3 table and caption, a vector figure, repeated running matter, and references. Expected checks:

- native `parse_status=success` while task `status=partial` and `task_adaptation_required=true`;
- left column before right column within bands, with Results and References correctly delimiting page-two flow;
- one table with three rows/columns and its caption serialized with the table entry;
- one formula candidate with alpha, beta, gamma, and a separate superscript `2` span;
- one clustered-vector candidate linked to its figure caption;
- repeated margins excluded but retained in `blocks.jsonl`;
- zero unaccounted characters and equal source/partition hashes;
- source and annotated PNGs for both pages under `work/previews`.

`case.json` is the textual input contract. `result.json` shows a completed synthetic agent adaptation with stable IDs from the deterministic PDF. After copying/adapting the actual run result, validate it:

```bash
python3 /skills/weekly-skill/scripts/finalize_result.py \
  --case /skills/weekly-skill/examples/minimal/case.json \
  --output /app/work/synthetic-minimal/output --status success
```

The finalizer checks non-null contract types, actual evidence IDs/pages/bboxes, and exact source quote substrings; it does not prove scientific meaning.

## Upgrade regression fixtures

```bash
python3 /skills/weekly-skill/examples/minimal/regression_upgrade.py \
  --output-dir /app/work/synthetic-regression
```

This separate synthetic suite verifies split title blocks, authors, affiliation, inline abstract, reference-entry demotion, Appendix termination, repeated-header continuation grouping, explicit continuation without header deletion, and rejection of an unsupported continuation. It prints a JSON success summary only after all assertions pass. Generated artifacts remain under the specified external directory.

## Release gate

```bash
python3 -B /skills/weekly-skill/examples/minimal/release_gate.py \
  --work /app/work/synthetic-release-gate
```

This verifies byte-identical repeat runs, strict null rejection, boolean placeholder typing, row-major table orientation, sparse-prose table rejection, fabricated-quote rejection, and complete adapted-result finalization. Timestamps use `SOURCE_DATE_EPOCH` (default `0`) rather than wall-clock time.
