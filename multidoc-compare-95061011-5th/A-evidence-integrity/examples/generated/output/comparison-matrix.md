# Common-field comparison matrix

Case: `synthetic-evidence-integrity-001`

Values are Agent-authored semantic readings audited against exact paragraph quotes. No pooled or converted quantitative result is calculated.

## Source identity

| Identity | SYN-PAPER-A | SYN-PAPER-B | SYN-PAPER-C |
|---|---|---|---|
| title | reported: Titanium Oxide Batch Decolorization Study A | reported: Titanium Oxide Batch Decolorization Study B | reported: Zinc Oxide Rhodamine Decolorization Study C |
| doi | reported: 10.0000/syn-a | reported: 10.0000/syn-b | unknown: null |
| version_relation | reported: Standalone synthetic version A; no earlier version asserted. | reported: Extended version of Study A; adds a catalyst-dose condition and supersedes A for this example. | reported: Independent synthetic document; no version relationship to A or B. |

## Seven common fields

| Field | SYN-PAPER-A | SYN-PAPER-B | SYN-PAPER-C |
|---|---|---|---|
| research_object | reported: {"material": "TiO2-P25", "pollutant": "methylene blue", "setting": "batch aqueous suspension"} [SYN-PAPER-A@a0003-b740f7fe2009] | reported: {"material": "TiO2-P25", "pollutant": "methylene blue", "setting": "batch aqueous suspension"} [SYN-PAPER-B@a0003-50a428feb468] | reported: {"material": "ZnO", "pollutant": "rhodamine B", "setting": "batch aqueous suspension"} [SYN-PAPER-C@a0003-d7de69b54015] |
| data_source | reported: Three synthetic replicate decolorization curves. [SYN-PAPER-A@a0004-e63bc31e64fb] | reported: Four synthetic replicate decolorization curves. [SYN-PAPER-B@a0004-e77444933501] | reported: Two synthetic replicate decolorization curves. [SYN-PAPER-C@a0004-6b0fee80a22d] |
| method | reported: Stirred batch irradiation; absorbance at 664 nm. [SYN-PAPER-A@a0004-e63bc31e64fb] | reported: Stirred batch irradiation; absorbance at 664 nm. [SYN-PAPER-B@a0004-e77444933501] | reported: Stirred batch irradiation; absorbance at 554 nm. [SYN-PAPER-C@a0004-6b0fee80a22d] |
| conditions | reported: {"catalyst_mass": "20 mg", "duration": "60 min", "initial_concentration": "10 mg/L", "lamp": "20 W synthetic lamp", "pH": "7.0", "temperature": "25 °C", "volume": "100 mL"} [SYN-PAPER-A@a0005-a209f6295ebd] | reported: {"catalyst_mass": "30 mg", "duration": "60 min", "initial_concentration": "10 mg/L", "lamp": "20 W synthetic lamp", "pH": "7.0", "temperature": "25 °C", "volume": "100 mL"} [SYN-PAPER-B@a0005-db03a91a0f98] | reported: {"catalyst_mass": "20 mg", "duration": "60 min", "initial_concentration": "5 mg/L", "lamp": "30 W synthetic lamp", "pH": "6.0", "temperature": "30 °C", "volume": "100 mL"} [SYN-PAPER-C@a0005-c4d2616376ba] |
| metrics | reported: {"definition": "(C0 - Ct) / C0 × 100%", "name": "removal efficiency", "units": "percent; concentration mg/L"} [SYN-PAPER-A@a0006-db02fbea8b49] | reported: {"definition": "(C0 - Ct) / C0 × 100%", "name": "removal efficiency", "units": "percent; concentration mg/L"} [SYN-PAPER-B@a0006-81da5f97d64b] | reported: {"definition": "(C0 - Ct) / C0 × 100%", "name": "removal efficiency", "units": "percent; concentration mg/L"} [SYN-PAPER-C@a0006-4896500f4516] |
| conclusions | reported: Mean removal efficiency 85% at 60 min; removal increases with irradiation time under stated conditions. [SYN-PAPER-A@a0007-76d1c55d3d85] | reported: Mean removal efficiency 92% at 60 min; removal increases with irradiation time under stated conditions. [SYN-PAPER-B@a0007-7596c5fa0f63] | reported: Mean removal efficiency 78% at 60 min; removal increases with irradiation time under stated conditions. [SYN-PAPER-C@a0007-04fd3dde4813] |
| limitations | reported: Single dye; no evidence for other dyes, real wastewater, or longer irradiation. [SYN-PAPER-A@a0008-15a77465906b] | not_reported: null; search_scope: Searched all 8 paragraphs, including the additional scope note; it explicitly supplies no limitation statement. | reported: One dye and one catalyst dose; no cross-dye quantitative ranking supported. [SYN-PAPER-C@a0008-f4315e8b7732] |

## Cross-document relations

| Topic | Sources | Relation | Statement |
|---|---|---|---|
| Direction of removal over time | ["SYN-PAPER-A", "SYN-PAPER-B", "SYN-PAPER-C"] | consistent | All three synthetic papers report increasing removal with irradiation time under their own conditions; this is directional, not a pooled effect. |
| Numerical 60 min removal efficiencies | ["SYN-PAPER-A", "SYN-PAPER-B", "SYN-PAPER-C"] | not_comparable | The values remain separate because pollutant, catalyst and/or catalyst dose differ; no average, ranking, or pooled effect is defensible. |
| Study A and Study B version lineage | ["SYN-PAPER-A", "SYN-PAPER-B"] | partially_consistent | B explicitly extends and supersedes A for the example, while the two records remain separately identified and their changed dose conditions are not merged. |

## Six comparability dimensions (independent; never collapsed into a score)

| Dimension | Status | Rationale |
|---|---|---|
| task | comparable | All tasks concern batch photocatalytic decolorization; this does not make their numerical effects comparable. |
| metric | comparable | All three define removal efficiency with the same stated formula. |
| units | comparable | The efficiency unit is percent and concentration unit is mg/L in all three papers. |
| material | partially_comparable | A and B use TiO2-P25, whereas C uses ZnO; only the A/B material subset aligns. |
| pollutant | not_comparable | A/B study methylene blue but C studies rhodamine B; no cross-dye pooling is allowed. |
| budget | not_comparable | Catalyst mass differs between A and B, and C also changes catalyst, concentration, temperature and lamp power; budgets remain as stated without conversion or synthesis. |
