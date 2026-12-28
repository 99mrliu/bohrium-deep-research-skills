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

The deterministic two-page PDF contains a title, inline abstract, two columns, level-1 barriers, Greek text, a real superscript span, a ruled 3×3 table and caption, a vector figure, repeated running matter, and references. Expected checks (exact counts depend on the installed PyMuPDF version's table finder):

- native `parse_status=success` while task `status=partial` and `task_adaptation_required=true`;
- left column before right column within bands, with Results and References correctly delimiting page-two flow;
- the ruled 3×3 table on page one with its caption serialized with the table entry; page two may also yield a low-fill text-strategy candidate flagged `structure_confidence="text_fallback_low_fill"` (columnar body text, not a real table) — disclosed in `uncertainty`, not trusted;
- one formula candidate with alpha, beta, gamma, and a separate superscript `2` span (`script_structure`/`baseline_offset`);
- one clustered-vector candidate linked to its figure caption, with `caption_text` and a caption `figure_ids` back-link;
- repeated margins excluded but retained in `blocks.jsonl`;
- zero unaccounted characters and equal source/partition hashes, plus a per-page conservation report in `audit_report.md`;
- a section outline in `document_outline.md` and `document_index`/`page_provenance` in `result.json`;
- source and annotated PNGs for both pages under `work/previews`.

`case.json` is the textual input contract. `result.json` shows a completed synthetic agent adaptation with stable IDs from the deterministic PDF. After copying/adapting the actual run result, validate it:

```bash
python3 /skills/weekly-skill/scripts/finalize_result.py \
  --case /skills/weekly-skill/examples/minimal/case.json \
  --output /app/work/synthetic-minimal/output --status success
```

The finalizer checks the contract and actual evidence IDs/pages/bboxes; it does not prove scientific meaning.

## Upgrade regression fixtures

```bash
python3 /skills/weekly-skill/examples/minimal/regression_upgrade.py \
  --output-dir /app/work/synthetic-regression
```

This separate synthetic suite verifies split title blocks, authors, affiliation, inline abstract, reference-entry demotion, Appendix termination, repeated-header continuation grouping, explicit continuation without header deletion, and rejection of an unsupported continuation. It prints a JSON success summary only after all assertions pass. Generated artifacts remain under the specified external directory.

## Content-completeness regression

```bash
python3 /skills/weekly-skill/examples/minimal/regression_content.py \
  --output-dir /app/work/synthetic-content
```

This synthetic suite builds a two-page fixture with a numbered section/subsection, a layered (rowspan+colspan) table header, sub/superscript formula spans, a vector figure with caption, running matter, and references. It checks nine additive content surfaces (C0 parse validity plus C1–C8: section/paragraph structure, document outline, table header context and span-aware HTML, formula script structure, symbol inventory, figure caption back-link, per-page conservation report, and result `document_index`/`page_provenance`). It prints a per-check JSON report and exits non-zero if any content check fails. On the 1.1 baseline it reports 1/9 (only C0 passes), demonstrating the content gaps; on 1.2 it reports 9/9. Use `--skill PATH` to test another skill root. Generated artifacts remain under the specified external directory.
