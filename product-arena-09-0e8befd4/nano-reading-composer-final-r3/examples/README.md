# Executable synthetic example (not scientific evidence)

This directory contains one explicitly synthetic software fixture with 20 atomic assertions. It is not a real paper, official answer, prepared case result, or benchmark score. No generated example outputs are bundled; create them in a separate writable directory.

From the Skill root:

```bash
ROOT="$PWD"
WORK="${TMPDIR:-/tmp}/nano-reading-composer-r2-work"
OUT="${TMPDIR:-/tmp}/nano-reading-composer-r2-output"
python3 -B "$ROOT/scripts/nano_compose.py" bootstrap \
  --case "$ROOT/examples/synthetic_case.json" \
  --task "$ROOT/examples/synthetic_task.md" \
  --source-root "$ROOT/examples/materials" \
  --work-dir "$WORK" --output-dir "$OUT"
python3 -B "$ROOT/scripts/nano_compose.py" compose \
  --case "$ROOT/examples/synthetic_case.json" \
  --task "$ROOT/examples/synthetic_task.md" \
  --source-root "$ROOT/examples/materials" \
  --packet "$ROOT/examples/synthetic_packet.json" \
  --work-dir "$WORK" --output-dir "$OUT"
python3 -B "$ROOT/scripts/nano_compose.py" check \
  --case "$ROOT/examples/synthetic_case.json" \
  --task "$ROOT/examples/synthetic_task.md" \
  --source-root "$ROOT/examples/materials" \
  --packet "$ROOT/examples/synthetic_packet.json" \
  --work-dir "$WORK" --output-dir "$OUT"
python3 -B "$ROOT/scripts/nano_compose.py" review \
  --case "$ROOT/examples/synthetic_case.json" \
  --task "$ROOT/examples/synthetic_task.md" \
  --source-root "$ROOT/examples/materials" \
  --packet "$ROOT/examples/synthetic_packet.json" \
  --work-dir "$WORK" --output-dir "$OUT"
```

Expected: 20 Nanopublications, 80 named graphs, case id `synthetic-nrc-demo-001`, populated custom `demo_summary` and nested `nested.review_note`, and all structural checks passing. Inspect `result.json`, `nanopublications.trig.txt`, `nanopublications.json`, `reading.html`, and `checks.json` (quality review is embedded in result/HTML) in the chosen output directory.

Run the standard-library regression suite from the Skill root:

```bash
python3 -B scripts/run_regression.py
```

It prints a JSON report to stdout and deliberately does not write into the submitted Skill tree. The suite covers legacy compatibility, compound-clause review without false hard rejection, coordinated entities, numeric statement/triple consistency review, graph placement, qualifiers, Provenance, PublicationInfo and source metadata completeness, hostile contract overrides, locator/inference types, CRLF quote fidelity, nested contract types, stale-artifact cleanup, determinism, duplicate detection, and HTML escaping. These are software checks, not scientific truth or external RDF-processor certification.
