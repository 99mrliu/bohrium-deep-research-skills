# Chart-evidence audit

**SYNTHETIC example**

- Case ID: `synthetic-evidence-001`
- Status: **success** — All requested supplied-material work is dispositioned; the caption-only Figure 2 is an explicit nonblocking scope gap.
- Structural gate: **PASS**
- Scientific correctness: **not proved by this gate**; source inspection and scientific review remain necessary.

## Source registry

| Source | Kind | Path | SHA-256 | Locator |
|---|---|---|---|---|
| src-0001 | caption | caption.txt | `9de074b67945801cebafad5d1288a67a845568ef71d9abdc4d472c37eba57772` | — |
| src-0002 | case | case.json | `021c5fc7a2176422903d3c0d849813d32081ab44b5d30f23141d5a353f9c7268` | — |
| src-0003 | original_figure | figure.svg | `d757898e64d1e04d25e7e32fbf86f5e894c2e26a806e3fcad79b28fb3e83db0a` | Figure 1 |
| src-0004 | original_table | table.csv | `a883177ffb86029b1ece47baa6ef36a03ca0932a01ba24aca2f1ff8a1db48494` | Table 1 |
| src-0005 | task | task.md | `15b0140fe71ac630ebeec6e89c55b3c2d6024364366dc54666b5531499f3b21b` | — |

## Required-element dispositions

| Requirement | Element | Figure / panel / table | Disposition | Details |
|---|---|---|---|---|
| req-figure-1 | figure | Figure 1 | observed | One supplied two-panel SVG. |
| req-panel-a | panel | Figure 1 / A | observed | Panel A label and two bars are present. |
| req-panel-b | panel | Figure 1 / B | observed | Panel B label and one unlabeled-height bar are present. |
| req-axis-a-y | axis | Figure 1 / A | observed | Response (mg/L) label is present; no numeric extraction from this axis is claimed. |
| req-axis-b-y | axis | Figure 1 / B | observed | Response (mg/L), ticks 0 and 20 are present. |
| req-legend-a | legend | Figure 1 | observed | Blue=Control and orange=Treated; panel B uses the orange Treated label. |
| req-series-a-control | series | Figure 1 / A | observed | Blue Control bar with printed 8.0. |
| req-series-a-treated | series | Figure 1 / A | observed | Orange Treated bar with printed 12.0. |
| req-series-b-treated | series | Figure 1 / B | observed | Orange Treated bar; numeric height is estimated rather than printed. |
| req-series-b-control | series | Figure 1 / B | not_visible | No Control bar or Control label is visible in panel B. |
| req-error-a | error_bar | Figure 1 / A | not_reported | Caption explicitly says error bars are not reported. |
| req-error-b | error_bar | Figure 1 / B | not_reported | Caption explicitly says error bars are not reported. |
| req-significance-a | significance | Figure 1 / A | not_reported | Caption explicitly says significance tests are not reported. |
| req-table-1 | table | Table 1 | observed | CSV has Group, Mean response, SD, and n columns with Control and Treated rows. |
| req-cell-control-mean | table_cell | Table 1 | observed | Control / Mean response cell is 8.0. |
| req-cell-treated-mean | table_cell | Table 1 | observed | Treated / Mean response cell is 12.0. |
| req-caption-1 | caption | — | observed | Caption text is supplied and quoted in relevant observations. |
| req-caption-figure-2 | caption_mentioned_figure | Figure 2 | missing_material | Figure 2 is mentioned only in the caption; no pixels are supplied or constructed. |

## Observation ledger

| Observation | Reading | Subject | Value | Sources / locators | Uncertainties |
|---|---|---|---|---|---|
| obs-control-mean | direct | Table 1 / Control | 8.0 mg/L | {   "cell": {     "column": "Mean response (mg/L)",     "row": "Control"   },   "source_id": "src-0004",   "table_id": "Table 1" } | — |
| obs-control-sd | direct | Table 1 / Control | 0.6 mg/L | {   "cell": {     "column": "SD (mg/L)",     "row": "Control"   },   "source_id": "src-0004",   "table_id": "Table 1" } | — |
| obs-control-n | direct | Table 1 / Control | 3 (dimensionless) | {   "cell": {     "column": "n",     "row": "Control"   },   "source_id": "src-0004",   "table_id": "Table 1" } | — |
| obs-treated-mean | direct | Table 1 / Treated | 12.0 mg/L | {   "cell": {     "column": "Mean response (mg/L)",     "row": "Treated"   },   "source_id": "src-0004",   "table_id": "Table 1" } | — |
| obs-panelb-treated | estimate | Figure 1 / B / series-b-treated | 12.5 mg/L | {   "figure_id": "Figure 1",   "panel_id": "B",   "region": "orange unlabeled Treated bar between 0 and 20 mg/L ticks",   "source_id": "src-0003" } | unc-panelb-reading |
| obs-caption-no-tests | direct | Figure 1 | not reported | {   "figure_id": "Figure 1",   "quote": "Error bars and significance tests are not reported in this synthetic fixture.",   "source_id": "src-0001" } | — |
| obs-figure2-gap | not_determinable | Figure 2 | not determinable | {   "figure_id": "Figure 2",   "quote": "Caption-only supplementary pathway schematic; pixels are not supplied",   "source_id": "src-0001" } | unc-figure2-missing |

## Claim ledger

| Claim | Strength | Statement | Supporting observations | Uncertainties |
|---|---|---|---|---|
| claim-control-summary | direct | Control mean is 8.0 mg/L with SD 0.6 mg/L and n=3, all directly reported in Table 1. | obs-control-mean, obs-control-sd, obs-control-n | — |
| claim-panelb-estimate | estimate | Panel B Treated bar height is approximately 12.5 mg/L, with explicit visual-reading uncertainty. | obs-panelb-treated | unc-panelb-reading |
| claim-treated-comparison | inference | Subtracting the two directly reported Table 1 means gives a 4.0 mg/L higher Treated mean; this arithmetic comparison is an inference, not a significance finding. | obs-control-mean, obs-treated-mean | — |
| claim-figure2-not-determinable | not_determinable | No Figure 2 pathway claim can be made from caption-only material. | obs-figure2-gap | unc-figure2-missing |

## Uncertainties

- **unc-panelb-reading**: The panel B bar has no printed numeric label; 12.5 mg/L is an approximate SVG-geometry reading with about 0.2 mg/L reading granularity, not an exact observation or a digitized dataset.
- **unc-figure2-missing**: Figure 2 pixels are absent. The caption establishes only its existence and broad label, not its visual or numeric content.

## Conflicts and gaps

- Gap **gap-figure2-pixels** (missing_material, blocks_success=false): Caption mentions Figure 2 but supplies no pixels; it is outside the required supplied-pixel work and remains explicitly unconstructed.

## Pending work and input errors

- None.

## Change records

- `change-0001` / sequence 1 / **inventory_and_read**: Registered all five supplied text fixtures and dispositioned every task-derived required element.
- `change-0002` / sequence 2 / **claim_quality_gate**: Separated direct table/caption readings, one estimate, one arithmetic inference, and one not-determinable caption-only figure; finalized without pending required work.

## Review boundary

This audit verifies structure, identifiers, declared provenance, scope dispositions, and representable consistency rules. It does not verify that a reader transcribed a figure correctly, chose the right scientific interpretation, or performed valid statistics.
