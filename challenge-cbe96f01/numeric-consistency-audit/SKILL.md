---
name: numeric-consistency-audit
description: Recompute and audit manuscript measurements and statements with explicit formulas, unit conversion, reporting-precision tolerances, evidence locators, six-facet coverage, and delivery QC. Use for numeric/statistical consistency checks across abstracts, text, and tables; percentage, sum, p-value, confidence-interval, sample-size, checkpoint/resume, and result-contract validation tasks.
---

# Numeric Consistency Audit

## Purpose and boundary

Build an agent-authored evidence ledger from the **actual full text**, then use deterministic Python to recalculate numeric and statistical claims. The main line is measurement consistency and process quality, not citation semantics or a citation graph.

The scripts do **not** understand arbitrary PDFs, infer what two measurements mean, or decide whether unlike populations are comparable. The agent must read the supplied PDF/text, assign semantic keys, transcribe exact quotes and locators, and record uncertainties. Never manufacture a ledger merely to make the QC gate pass.

## Runtime contract

The default production layout is:

- `/input/case.json`: case identity, optional expected materials, and the original `output_contract`.
- `/input/task.md`: requested scope and review instructions.
- `/input/*`: actual PDF and/or UTF-8 text materials.
- `/app/work`: manifest, normalized extracted text, agent `ledger.json`, checkpoint, and run log.
- `/app/output`: `result.json`, `report.md`, `qc.json`, and `run_log.jsonl`.

Every path has a CLI override for local use. `result.json` always contains `case_id`, `status`, `findings`, `sources`, `uncertainties`, `unchecked_items`, `coverage`, `change_records`, `run_log`, and `qc`. It also preserves the original `output_contract` object and dynamically retains or fills every top-level field named by that contract; see the schema reference.

## Required workflow

1. **Discover and initialize.** Run:

   ```bash
   python3 /skills/weekly-skill/scripts/prepare_case.py \
     --input-dir /input --work-dir /app/work --output-dir /app/output
   ```

   This hashes the case, task, and materials; extracts only supported UTF-8 text; creates `materials_manifest.json` and `checkpoint.json`; and writes an early blocked/partial result when required inputs are absent or evidence remains unverifiable. Even after successful preparation, the preliminary result remains `partial` with audit pending until recomputation finishes, preventing a stale prior result from masquerading as current. A PDF without registered extracted text is explicitly marked `needs_extraction`, never treated as read.

2. **Read and ledger.** Read `task.md`, the manifest, and every actual source. Create `/app/work/ledger.json` following [references/ledger-and-result-schema.md](references/ledger-and-result-schema.md). Transcribe measurements, significance statements, intervals, sums, non-numeric findings, six-facet coverage, uncertainties, and agent change records. Preserve trailing precision through `reported_decimals`; JSON numeric spelling alone does not preserve it.

   For a PDF, use an available reader outside these scripts to inspect it and save an honest UTF-8 transcription. Register that transcription with `prepare_case.py --extracted-text SOURCE_ID=/app/work/SOURCE_ID.txt --force`, then recheck the source IDs. Page-only evidence without checkable text remains unverified and forces `partial`.

3. **Recalculate and validate.** Run:

   ```bash
   python3 /skills/weekly-skill/scripts/recompute_audit.py \
     --input-dir /input --work-dir /app/work --output-dir /app/output --resume
   ```

   The engine checks percentage/proportion derivations, same-metric cross-location consistency, p-value/alpha wording, interval ordering and estimate containment, and component/total sums. Every check, including passes, records `formula`, `inputs`, `tolerance`, and `rounding`. Related failed checks are clustered into one root-cause finding while all pairwise calculations remain available for audit. The engine merges agent findings for the other facets, validates exact quotes and line/column locators, detects duplicates, evaluates the six-facet QC gate, and writes the result, human report, QC details, and run log.

4. **Review the delivery.** Read `result.json`, `report.md`, and `qc.json`. Intentional findings do not make a run fail: `complete` means the requested audit and evidence QC were completed. Invalid schemas/locators or stale inputs produce `blocked` and a nonzero exit. Insufficient coverage, duplicate findings, unverified evidence, or unresolved extraction produce `partial` and a nonzero exit. Do not relabel either as complete.

5. **Resume or start a new attempt.** `--resume` requires unchanged case/material fingerprints and, after the first audit, an unchanged ledger. It safely replays all deterministic checks after interruption. After editing the ledger, explicitly use `--new-attempt`; do not silently mix checkpoints from different inputs.

## Six facets

| Required review facet | Engine/agent responsibility |
|---|---|
| `fact_checking` | Same metric/population/timepoint across locations, with unit normalization and rounding budgets; factual transcription and sample-size consistency. |
| `citation_support` | Agent checks whether each cited source supports the associated statement; unavailable sources stay unchecked rather than receiving an invented verdict. This Skill deliberately does not build a citation graph. |
| `methods_design` | Agent-reviewed methods, design, analysis-population, and procedural reporting issues. |
| `statistical_reporting` | Numerator/denominator derivations, sums, p-value/alpha wording, interval ordering and estimate containment. |
| `argument_chain` | Agent-reviewed conclusion overreach, generalization, missing premises, and limitation reporting. |
| `academic_integrity` | Agent-reviewed attribution, ethics, data/code availability, conflicts, and other declarations applicable to the material. |

All six require a `covered`, `partial`, `unchecked`, or justified `not_applicable` coverage entry. Only `covered` and substantively justified `not_applicable` pass the delivery gate. `fact_checking` or `statistical_reporting` marked covered must have executed checks. Agent-led facets require source coverage and a rationale; a finding is not mandatory when no issue is found. Every finding carries `issue_type` (`factual_error`, `insufficient_evidence`, `normative_issue`, or `advisory`), severity, evidence, and a finding-specific suggestion.

## Precision policy

The default absolute tolerance for a continuous value reported to `d` decimal places is half a unit in the last place: `0.5 × 10^(-d)`. Discrete participant/event/count values instead default to exact zero tolerance. Comparisons use unrounded Decimal arithmetic. A cross-location pair receives the sum of the two converted reporting budgets; a sum receives the total and component budgets. Thus exact `1/3` is compatible with both `33.3%` and `33%` under their respective precision, while `45.0%` is not. An optional explicit tolerance must include a rationale and may only **tighten**, never widen, the default budget. See [references/review-protocol.md](references/review-protocol.md).

## Exit codes

- `0`: outputs written; audit complete and all QC gates pass.
- `1`: outputs written; partial audit or QC failure.
- `2`: blocked, invalid/stale input, schema/quote failure, or unsafe resume.

Always inspect the files as well as the exit code. Use `--help` for all options.

## Synthetic example

From the `skill/` directory, run:

```bash
bash examples/run_synthetic.sh
```

The runner copies the entirely synthetic case, task, manuscript, and prefilled agent ledger into the workspace `inputs/`, executes both scripts, and writes checked outputs to `outputs/final/example_run/`. Expected defects include a 30/90 versus 45.0% conflict, p=0.08 called significant at alpha=0.05, n=90 versus n=96, an estimate outside its CI, and a component/total mismatch. It also demonstrates that 33.3%, 33%, and 0.333 can agree under their own reported precision.
