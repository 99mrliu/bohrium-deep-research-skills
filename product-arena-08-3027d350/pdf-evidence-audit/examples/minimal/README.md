# Clearly synthetic minimal example

This is a software fixture only. Every title, value, citation, and scientific-looking statement is invented; it is not an official case, prepared official answer, or benchmark result.

`case.json` is the textual input contract. `generate_example.py` creates the PDF at runtime, so no PDF, PNG, cache, or other binary is stored in the skill. `result.json` shows a case-specific agent adaptation after parsing; the parser itself initially leaves contracted answer fields empty.

## Run outside the skill directory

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

The generated first page has a title, two columns, a numbered heading crossing the gutter, Greek text, a real superscript span, a ruled 3x3 table, and a vector figure with native caption. Both pages have the same running header and individual folios. The second page has another two-column passage and references.

Expected parser behavior for this fixture:

- overall native parse status `success` unless the runtime cannot render or open the generated file;
- one table with three rows and three columns;
- a formula/symbol candidate containing alpha, beta, gamma, and a separate superscript `2` span;
- a clustered-vector candidate for the figure region linked to its native caption in `figures.json`;
- repeated header/footer spans excluded from narrative but retained in `blocks.jsonl`;
- left column before right column within column bands, with the wide heading used as a barrier;
- zero unaccounted characters and equal source/partition character hashes;
- source and annotated PNGs for both pages under `work/previews`.

Inspect those PNGs rather than relying only on the status. Then fill the case contract using targeted block/table/formula IDs as illustrated in `result.json`. IDs depend on the generated source-byte hash, so regenerate citations from actual output if generator or PDF library versions change.
