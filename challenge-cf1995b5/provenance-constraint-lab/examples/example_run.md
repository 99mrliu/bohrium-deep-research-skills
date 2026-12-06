# SMALL SYNTHETIC EXAMPLE run record

This record documents only a local synthetic smoke test. It is not an organizer case, hidden-test result, baseline comparison, benchmark score, measured experiment, scientific validation, vendor quote, booking, or safety approval.

## Environment

- Date of local run: 2026-12-06 (runtime context date; no timestamp is embedded in generated artifacts).
- Python: 3.12.14.
- matplotlib: 3.11.2, Agg backend.
- Network: not used.
- The script otherwise uses Python standard library. PDF extraction was not needed for this Markdown-only fixture.

## Exact invocation

From the challenge worktree, the final recorded run was:

```sh
TMPDIR=/Users/liuhengshen/Desktop/bhr_product/_inbox/cf1995b5-provenance-constraint-lab/main_tmp \
EXAMPLE_PREVIEW_COPY=/Users/liuhengshen/Desktop/bhr_product/_inbox/cf1995b5-provenance-constraint-lab/final_preview.png \
/Users/liuhengshen/Desktop/bhr_product/5th/experiment/cf1995b5__provenance-constraint-lab/skill/examples/run_example.sh
```

`run_example.sh` resolves the bundle from its own location, creates an isolated temporary directory, and itself executes both subcommands with explicit overrides equivalent to:

```sh
python3 ../scripts/evidence_plan.py bootstrap \
  --case synthetic_case.json --task task.md --materials materials \
  --work "$TMP_ROOT/work" --output "$TMP_ROOT/output" --spec "$TMP_ROOT/plan_spec.json"
cp plan_spec.json "$TMP_ROOT/plan_spec.json"
python3 ../scripts/evidence_plan.py compile \
  --case synthetic_case.json --task task.md --materials materials \
  --work "$TMP_ROOT/work" --output "$TMP_ROOT/output" --spec "$TMP_ROOT/plan_spec.json"
```

The final run created an isolated temporary directory under the shown `TMPDIR` and removed it on successful exit. The overall shell exit code was **0**. Exact console output:

```text
PASS early partial + real material catalog
PASS complete status, dynamic fields, 5 quotes, 18 pointers, exact costs/grid/violations, real PNG
PASS normalized-whitespace quote with actual raw locator
negative bad quote exit=2
PASS negative bad quote: nonzero, partial, exact rejection
negative invalid pointer exit=2
PASS negative invalid JSON pointer: nonzero and partial
negative malformed candidate exit=2
PASS malformed candidate isolation: peers C1=16.4 and C3=90 retained
PASS unknown dynamic field: present, explicit partial, no fabricated mapping
PASS exact grid: 1e-41 offset rejected; 41-digit valid grid accepted; nearest distance exact
PASS forced matplotlib absence in render_comparison: fallback SVG, no fake PNG
SYNTHETIC PNG inspection copy: /Users/liuhengshen/Desktop/bhr_product/_inbox/cf1995b5-provenance-constraint-lab/final_preview.png
ALL SYNTHETIC POSITIVE AND NEGATIVE TESTS PASSED
```

## Assertions that actually ran

### Bootstrap and early partial

- Real Markdown material discovery returned exactly one source, `SRC_10CED20F4C84`, status `extracted_utf8`, with a 64-character SHA256.
- Early `result.json` had `case_id=synthetic-provenance-grid-001`, `status=partial`, and `validation.status=not_run` before the authored spec was compiled.

### Successful compile

- `validation.status=pass`, `errors=[]`, and `result.status=complete`.
- All nine dynamic required fields were present; `output_contract.unknown_fields=[]`.
- Five material quotes and 18 case JSON pointers verified; nine assumptions remained explicitly labeled rather than “verified”. Three declared source groups covered all 32 evidence IDs exactly once.
- The Q_TEMP quote locator had actual line 5 and nonnegative raw and normalized offsets.
- `result.synthetic_example=true`; scientific/safety approval remained false.
- The PNG had the real PNG magic bytes and was larger than 1000 bytes; the SVG parsed as generated XML text.

### Exact candidate forensics

| Candidate | Asserted original defect | Asserted deterministic result |
|---|---|---|
| C1_ARITHMETIC_ERROR | `1.9×1` declared as `1.8`; total declared `15` | Exact corrections `1.9` and `16.4`; recomputed total `16.4 SYN_CNY` |
| C2_OFF_GRID_TIE | `32.5 degC` is equally distant from grid values 30 and 35 | `30 degC`, distance `2.5 degC`, smaller-numeric-value tie break; no scientific superiority claim |
| C3_OVER_CONSTRAINTS | 45 degC and 35 min out of range; total declared 80; est_days 2 | Exact total `90 SYN_CNY`; nearest grid proposals 40 degC and 30 min; over-budget excess 10 and over-deadline excess 1 day remain; candidate decision `reject` |

C3's mechanical repair explicitly retained `remaining_blocking_issue_codes_after_mechanical_repair=[over_budget, over_deadline]`, with no price, quantity, or est_days changes. The revised three-step plan independently recomputed to `16.4 SYN_CNY` and `0.05 day` by serial sum.

A separate positive compile replaced spaces in Q_TEMP with a newline and tab. The quote still verified once with actual raw line 5, confirming that whitespace normalization does not weaken non-whitespace verbatim matching.

### Negative and isolation cases

1. **Bad quote:** one quote was replaced by text absent from the real synthetic note. Compile exited **2**, result was partial, Q_TEMP was rejected, and the other four quotes still verified.
2. **Invalid pointer:** `/research_goal` was changed to `/does_not_exist`. Compile exited **2**, result was partial, one pointer was rejected and 17 remained verified.
3. **Malformed candidate:** C2's cost item was changed to `null`. Compile exited **2**, C2 was marked malformed, while C1=`16.4` and C3=`90` peer audits remained available.
4. **Unknown dynamic field:** `organizer_novel_payload` was appended to required_fields. Compile validation passed and the process returned 0, but result stayed partial; the unknown field was present with `partial=true` and no invented mapping.
5. **Forced optional-import failure:** inside one Python process, the matplotlib import was blocked while calling the real `render_comparison`. It returned `png_ready=false`, emitted a warning, wrote fallback SVG, and created no PNG. This targeted test avoided a local launcher that otherwise interprets an intentionally failed matplotlib import as a missing runtime.

### Arbitrary-precision helper check

A separate `python3 -B` check compared `exact_product` and `exact_sum` on values with more than 40 significant digits against `fractions.Fraction`; it printed:

```text
PASS arbitrary-precision exact_product and exact_sum against Fraction
```

`-B` avoided bytecode/cache creation.

### Exact finite-grid regression

The final `run_example.sh` also called the real grid functions with `0.30000000000000000000000000000000000000001` on a 0/0.1 grid and a 41-digit valid integer on a unit grid. The first produced exactly one `parameter_off_grid` issue, nearest value 0.3, grid index 3, and exact distance `1e-41`; the second was accepted without a false `parameter_not_decimal` error. This checks membership, large-index arithmetic, nearest-value selection, and distance rendering beyond the 40-digit Decimal context.

## PNG inspection and text-only retention

The generated preview was copied outside the bundle to:

```text
/Users/liuhengshen/Desktop/bhr_product/_inbox/cf1995b5-provenance-constraint-lab/final_preview.png
```

It was opened with an image reader after the final run. The three panels were visible and not clipped: exact recomputed candidate cost with budget 80, declared days with deadline 1, and evidence admission counts 5/18/9. The title explicitly said `SYNTHETIC EXAMPLE` and `no scientific optimization claim`. C3 visibly exceeded both constraint lines.

The source bundle retains only JSON, Markdown, shell, Python, and the real SVG from the successful run. `run_example.sh` deliberately does **not** copy the runtime PNG into `examples/output`; the only PNG is the external inspection copy above.

## Limitations

- No PDF/OCR path was exercised by this fixture; PDF support depends on actual `pdftotext` availability and extraction success at runtime.
- Matplotlib availability was exercised here. A targeted in-process import-failure test also verified fallback SVG/no fake PNG; the full compile status logic was reviewed but that fallback branch was not run through the local external launcher.
- This small fixture does not establish scientific entailment, assay validity, safety, actual resource availability, scheduling feasibility, quality gain, efficiency gain, or superiority over any baseline.
- No organizer fixed case or whiteboard was accessed, and no benchmark comparison was performed.
- All source text outputs under `examples/output/` are illustrative synthetic artifacts. Their absolute runtime paths describe this local run and are not dependencies of the Skill.
