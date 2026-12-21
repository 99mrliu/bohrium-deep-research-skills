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
```

For a read-only installed Skill, choose a writable output directory instead of `examples/output`. No installation, network access, or third-party package is needed.

Expected result: 20 Nanopublications, 80 named graphs (four per assertion), 20 HTML assertion sections, all 17 checks passing, preserved case id `synthetic-nrc-demo-001`, and populated custom `demo_summary` plus nested `nested.review_note` contract fields. Qualifiers and labels are in assertion graphs; assertion-graph derivation, structured evidence locations, and reading confidence are in Provenance; explicit creation time, reading Agent, and assembly Activity are in PublicationInfo.

Inspect:

- `output/result.json`: human/agent packet content plus dynamic contract coverage.
- `output/nanopublications.trig.txt`: linked head/assertion/provenance/publication-info graphs.
- `output/nanopublications.json`: equivalent JSON-LD named graphs.
- `output/reading.html`: accessible self-contained offline reading view; open directly in a browser.
- `output/checks.json`: machine-check outcomes and explicit non-reasoning scope.

Rerunning compose with unchanged inputs must reproduce byte-identical artifacts. The `check` command independently rebuilds expected text in memory and compares it. A changed source hash, missing evidence/location/publication/node label, compound independent statement, non-exact quote in the UTF-8 fixture, duplicate ID, protected contract override, or unmapped predicate is rejected with nonzero status and an honest error checkpoint; stale machine exports are removed.

Run the additional regression suite from the Skill root:

```bash
python3 -B scripts/run_regression.py
```

`regression-report.json` records the actual 9-test result. The suite includes the baseline compound acceptance defect, legitimate coordinated entities, graph placement, publication metadata, hostile overrides, CRLF quotes, wrong dynamic types, stale-artifact cleanup, and deterministic exports. It remains a local synthetic software test, not scientific or external-parser certification.
