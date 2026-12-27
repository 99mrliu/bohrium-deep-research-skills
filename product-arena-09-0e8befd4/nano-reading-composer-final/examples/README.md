# Executable synthetic example (not scientific evidence)

This example contains **20 distinct synthetic assertions** about `materials/synthetic_source.md`. It is a software fixture only: no official answer, real paper metadata, scientific conclusion, comparison baseline, or benchmark score is supplied or implied.

From the installed Skill root (`/skills/weekly-skill` in production, or this bundle's `skill/` directory locally), run:

```bash
SKILL_ROOT=/skills/weekly-skill
WORK_DIR="${TMPDIR:-/tmp}/nano-reading-composer-example-work"
python3 "$SKILL_ROOT/scripts/nano_compose.py" compose \
  --case "$SKILL_ROOT/examples/synthetic_case.json" \
  --task "$SKILL_ROOT/examples/synthetic_task.md" \
  --source-root "$SKILL_ROOT/examples/materials" \
  --packet "$SKILL_ROOT/examples/synthetic_packet.json" \
  --work-dir "$WORK_DIR" \
  --output-dir "$SKILL_ROOT/examples/output"
python3 "$SKILL_ROOT/scripts/nano_compose.py" check \
  --case "$SKILL_ROOT/examples/synthetic_case.json" \
  --task "$SKILL_ROOT/examples/synthetic_task.md" \
  --source-root "$SKILL_ROOT/examples/materials" \
  --packet "$SKILL_ROOT/examples/synthetic_packet.json" \
  --work-dir "$WORK_DIR" \
  --output-dir "$SKILL_ROOT/examples/output"
python3 "$SKILL_ROOT/scripts/nano_compose.py" review \
  --case "$SKILL_ROOT/examples/synthetic_case.json" \
  --task "$SKILL_ROOT/examples/synthetic_task.md" \
  --source-root "$SKILL_ROOT/examples/materials" \
  --packet "$SKILL_ROOT/examples/synthetic_packet.json" \
  --work-dir "$WORK_DIR" \
  --output-dir "$SKILL_ROOT/examples/output"
```

For a read-only installed Skill, choose a writable output directory instead of `examples/output`. No installation, network access, or third-party package is needed.

Expected result: 20 Nanopublications, 80 named graphs (four per assertion), 20 HTML assertion sections, all checks passing, preserved case id `synthetic-nrc-demo-001`, and populated custom `demo_summary` plus nested `nested.review_note` contract fields.

Inspect:

- `output/result.json`: human/agent packet content plus dynamic contract coverage.
- `output/nanopublications.trig.txt`: linked head/assertion/provenance/publication-info graphs.
- `output/nanopublications.json`: equivalent JSON-LD named graphs.
- `output/reading.html`: accessible self-contained offline reading view; open directly in a browser.
- `output/checks.json`: machine-check outcomes and explicit non-reasoning scope.
- `output/quality-review.json`: actionable automated review/completeness findings; the enriched fixture should produce zero findings.
- `rdf-validation.json`: independent rdflib 7.6.0 parse result for the included synthetic TriG and JSON-LD; both contain 80 named graphs and 1107 quads, with equal RDF 1.1-normalized quad sets. This report is evidence only; rdflib is not a runtime dependency.
- `failure-reproduction.json`: observed local comparison showing the exact 73-point baseline accepted a compound statement as one assertion, while v1.2 surfaces an actionable non-blocking review candidate; both versions still reject a nonexact quote.

Rerunning compose with unchanged inputs must reproduce byte-identical artifacts. The `check` command independently rebuilds expected text in memory and compares it. A changed source hash, missing evidence/location, non-exact quote in the UTF-8 fixture, duplicate ID, or unmapped predicate is rejected with nonzero status and an honest error checkpoint.

The fixture includes optional `publication`, `nodes`, `kind`, `atomicity_note`, and `minimality_note` fields to demonstrate complete readable exports. The regression suite also removes those fields and verifies that the legacy 73-point baseline packet shape still composes successfully; missing publication metadata is explicitly marked not supplied rather than fabricated.

Run the full local suite from the Skill root:

```bash
python3 -B scripts/run_regression.py
```

It writes `examples/regression-report.json`. The suite is a software check only and does not establish scientific truth, external RDF-processor conformance, official-case performance, or a benchmark score.
