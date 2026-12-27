# Actual synthetic example run record

Run date: 2026-12-28 (final minimal executability revision; original baseline run 2026-12-06). This is a **small synthetic software demonstration**, not a formal case answer, experimental result, benchmark comparison, vendor quote, real reservation, or safety/scientific approval.

## Command

From the Skill root:

```bash
PYTHONDONTWRITEBYTECODE=1 \
OPERATIONS_RISK_PREVIEW_DIR=/path/outside/the/skill/bundle \
bash examples/run_example.sh
```

During authoring, both `TMPDIR` and the preview directory were under the permitted `_inbox/cf1995b5-operations-risk-storyboard` location. The script really ran `bootstrap.py` and `compile_runbook.py`, copied only UTF-8 text/JSON/SVG results into `examples/output/`, retained the PNG outside the bundle, and removed temporary negative-test directories on exit.

## Observed successful results

- Bootstrap returned `partial`, read the actual synthetic text material (`text_read` plus content preview), audited all three canonical `version` candidates, wrote the runbook template, and preserved `custom_unmapped_field` as an explicit partial mapping. The template drew budget/deadline from `resource_contract` and registered two `equipment`, one `reagents`, and two generic operator resources with exact section/index source references.
- `CAND-A` and `CAND-B` passed their supplied checks. Deliberately invalid `CAND-C-DELIBERATELY-INVALID` had exactly six failed checks: matrix enum `values`, replicate lower bound, temperature upper bound, line subtotal, total cost, and `est_days <= deadline_days`. Nothing was repaired automatically.
- Compile returned overall `complete` with zero scientific errors, zero schedule errors, nine scheduled baseline tasks and nine scheduled disruption tasks. This status concerns artifact completeness only.
- All nine tasks now include ordered executable `procedure` actions. Candidate `CAND-B` exists and passes the current audit; selecting an unknown or deliberately failed candidate now returns `CANDIDATE_SELECTION_INVALID`, and an empty procedure returns `EXECUTABLE_PROCEDURE_REQUIRED`. Both negative conditions return exit 2 with a persisted blocked result.
- The generated `runbook.md` includes a bounded Optimization review derived from the existing candidate, constraints, bottleneck, what-if, risks and confirmation items. No independent optimizer, inventory schema, or additional report file was introduced.
- Two consecutive compiles with identical inputs, spec and paths produced ten byte-identical output files. Bootstrap/compile/blocked change records no longer contain wall-clock timestamps; authored version/change records remain intact.
- Exact baseline cost: `176` (currency display `176.00`); exact disruption cost: `176`; budget display `200.00`; deadline `1440` minutes. Neither schedule exceeded the deadline.
- Baseline makespan: **480** minutes. `reader_downtime` makespan: **570** minutes. Delta: **+90** minutes; cost delta: **0**.
- Dependency-only critical path: `PREP-CONTROL -> CONDITION-CONTROL -> READ-CONTROL -> ANALYZE -> REPORT`, 270 minutes including the 15-minute outgoing analysis handoff. The longer actual makespan reflects resource/calendar constraints; the separate resource schedule chain is labeled an approximation.

Exact asserted timings (start–end, relative minutes):

| Task | Baseline | EQ-READ [180,240) downtime |
|---|---:|---:|
| PREP-CONTROL | 0–60 | 0–60 |
| CONDITION-CONTROL | 60–90 | 60–90 |
| PREP-TREATED | 60–120 | 60–120 |
| CONDITION-TREATED | 120–150 | 120–150 |
| QC-PREP | 120–180 | 120–180 |
| READ-CONTROL | 120–210 | 300–390 |
| READ-TREATED | 300–390 | 390–480 |
| ANALYZE | 390–435 | 480–525 |
| REPORT | 450–480 | 540–570 |

The reader availability start at 120 delayed the first read; the 240–300 booking gap affected the second baseline read. Downtime then moved the first read to 300 and changed downstream handoffs. Every equipment/operator interval pair in both schedules passed the no-overlap assertion. The analysis-to-report handoff was visible as earliest release 450 in baseline and 540 in disruption.

A separate fixed-delay what-if assertion passed: delaying `PREP-CONTROL` release by 20 minutes produced 20–80 while preserving its 60-minute duration and exact total cost `176`. A calendar-unit assertion produced `ELAPSED=0–15` across a global 10–20 gap while `WORKING=20–35` waited for the next window. A separate 15-minute task against `deadline_days=0.01` produced the exact 14.4-minute deadline, and simultaneous budget exceedance produced `partial` with exactly `DEADLINE_EXCEEDED` and `BUDGET_EXCEEDED`.

Additional regressions actually passed:

- Canonical `22 degree_C` on the 15/5 grid produced `domain:temperature_C:step`; an unlisted matrix failed `domain:matrix:enum`; exact cost 201 against cap 200 and `est_days=2` against one day failed their contract checks.
- Non-object cost items and missing subtotals failed explicitly. A 21-digit by 21-digit product and a `10^28 + 1` sum matched integer-exact expected values; a large-cost schedule did not incur a false budget result from context rounding.
- Authored selected/task parameters produced `PARAMETER_OFF_GRID` and `PARAMETER_ENUM_INVALID`. Looser authored caps exposed both `CONTRACT_*_RELAXED` errors and applied the stricter 144-minute/100-unit contract caps.
- A nonadjacent-overlap probe found both overlaps with one long interval. A repeated compile after changing CAND-A's total to 169 recomputed the failure rather than reusing the old audit, and the changed case bytes produced `SOURCE_HASH_MISMATCH` plus `SOURCE_CURRENT_BYTES_CHANGED` with `blocked` status.
- Bootstrap with a nonexistent case returned 2 and persisted `result.status=blocked`, `failure.stage=bootstrap`, and an explicit unrecoverable-output-contract limitation.

## Observed negative tests

Each case returned process exit **2**, overall `blocked`, retained unscheduled tasks, and still produced SVG plus real PNG review artifacts:

| Negative case | Required observed error |
|---|---|
| Unknown dependency `DOES-NOT-EXIST` | `UNKNOWN_DEPENDENCY` |
| `PREP-CONTROL -> ... -> REPORT -> PREP-CONTROL` cycle | `CYCLE_DETECTED` |
| Proposed 30-minute EQ-READ window for 90-minute reads | `NO_FEASIBLE_SLOT` |
| Undefined `OP-MISSING` assignment | `UNKNOWN_RESOURCE` |

## Preview inspection

The actual RGB PNG was generated solely with Python stdlib (`struct`, `zlib`, `binascii`) and inspected with an image reader. It was **1800 × 1162** pixels and showed two aligned Gantt panels, labeled relative-minute ticks, task/resource rows, readable task bars, dependency lines, and the red 180–240 downtime overlay. The SVG was 1500 × 994 and preserved editable text. An assertion verified exactly two dashed handoff edges (one per panel), corresponding only to `ANALYZE -> REPORT`.

The post-fix authoring preview was retained at `_inbox/cf1995b5-operations-risk-storyboard/final_preview/comparison.png`. `examples/output/comparison.png` was deliberately removed so the shipped bundle remains text-only.

## Limitations

- Scheduling is deterministic lexical-topological serial schedule generation, not a globally optimal RCPSP solver. Dependency critical path and resource schedule-chain approximation are labeled separately.
- The scheduling search horizon is `[0, 1000000000)` relative minutes; tasks beyond it are errors/unscheduled, not dropped.
- The stdlib PNG bitmap font is ASCII-only. Non-ASCII IDs degrade to `?` in PNG; SVG and JSON preserve Unicode. Only the first disruption is rendered when multiple scenarios exist, while `schedule.json` contains all of them.
- PDF text extraction uses `pdftotext -layout` when installed and otherwise records an explicit unread-PDF limitation. This small example exercised actual UTF-8 text reading, not a real PDF.
- Empty calendars impose no computational restriction and do not assert actual 24/7 availability. All real resource use requires separate confirmation.
- Downtime/delay scenarios invent no penalty cost. Any real disruption cost must be separately authored and sourced.
- No comparison score, paper result, measured future performance, or scientific conclusion was generated.
