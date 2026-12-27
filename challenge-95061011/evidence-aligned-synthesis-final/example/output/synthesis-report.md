# Cross-document evidence synthesis

Case: `synthetic-estimand-case-001`
Task: `synthetic-decolorization-comparison-v1`

This report separates claim consensus from quantitative comparability. A shared direction does not make unlike metrics, pollutants, methods, or budgets poolable. Every claim and explanation below carries an exact source-document/paragraph/quote link.

## Coverage and completeness

- Corpus documents: **3**
- Normalized estimands: **3**
- Synthesis topics: **2**
- Evidence-linked claims: **6**
- Limitation cards: **4**

| estimand_id | source_document_id | linked core fields | unlinked core fields | coverage |
| --- | --- | --- | --- | --- |
| a-decolorization | paper-a | outcome, metric.name, metric.definition, population, material, pollutant, intervention, condition, budget, time, unit, scale, estimate.value, estimate.unit, estimate.direction | none | 1.0 |
| b-adsorption | paper-b | outcome, metric.name, metric.definition, population, material, pollutant, intervention, condition, budget, time, unit, scale, estimate.value, estimate.unit, estimate.direction | none | 1.0 |
| c-decolorization-hours | paper-c | outcome, metric.name, metric.definition, population, material, pollutant, intervention, condition, budget, time, unit, scale, estimate.value, estimate.unit, estimate.direction | none | 1.0 |

## Executive synthesis

### dye-removal-direction — consensus

Question: Do the reported interventions decrease the dye-related outcome?

Scope: `directional_only`

Classification reason: All supplied claims agree in polarity, direction, and strength within the stated topic scope.

Consensus statement: All three papers report a decrease in their respective dye-related outcomes.

Divergence statement: The agreement is directional only: Paper B uses a different metric, pollutant, material, and intervention, and its budget is unreported, so the equal 92% values are not a cross-paper effect-size consensus.

Sources: `paper-a`, `paper-b`, `paper-c`

Quantitative scope state: **not_applicable**

| alignment dimension | state | values |
| --- | --- | --- |
| estimate.direction | aligned | a-decolorization="decrease"; b-adsorption="decrease"; c-decolorization-hours="decrease" |

#### Evidence-linked claims

| claim_id | source | estimand_id | polarity | direction | strength | statement |
| --- | --- | --- | --- | --- | --- | --- |
| a-direction-claim | paper-a | a-decolorization | supports | decrease | quantitative | Paper A reports 92% decolorization, a decrease in the absorbance-based outcome. |
| b-direction-claim | paper-b | b-adsorption | supports | decrease | quantitative | Paper B reports 92% adsorption removal, a decrease in the concentration-based outcome. |
| c-direction-claim | paper-c | c-decolorization-hours | supports | decrease | quantitative | Paper C reports 92% decolorization, a decrease in the same absorbance-based outcome as Paper A. |

**a-direction-claim evidence**

Source: `paper-a`; paragraph: `p2`; fields: `estimate`, `outcome`, `metric`

> In a batch test at room temperature, synthetic textile wastewater containing Reactive Red 195 received UV/H2O2 treatment; after a 90 min observation horizon with a 90 min exposure budget, the decolorization efficiency, defined as the percentage reduction in baseline-corrected UV-vis absorbance at the dye peak, was 92%.

**b-direction-claim evidence**

Source: `paper-b`; paragraph: `p2`; fields: `estimate`, `outcome`, `metric`

> In a batch test at room temperature, synthetic aqueous dye solution containing Methylene Blue contacted activated carbon; at a fixed 90 min observation horizon, the adsorption removal fraction, defined as the percentage reduction in measured aqueous Methylene Blue concentration from initial concentration, was 92%.

**c-direction-claim evidence**

Source: `paper-c`; paragraph: `p2`; fields: `estimate`, `outcome`, `metric`

> In a batch test at room temperature, synthetic textile wastewater containing Reactive Red 195 received UV/H2O2 treatment; after a 1.5 h observation horizon with a 1.5 h exposure budget, the decolorization efficiency, defined as the percentage reduction in baseline-corrected UV-vis absorbance at the dye peak, was 92%.

#### Difference explanations

- **budget-reporting-difference** (budget; supported; dimensions: budget): Paper B does not report its adsorbent-mass budget, while Papers A and C report exposure budgets that become exactly equal after the requested min-to-hour conversion.
  - Source: `paper-b`; paragraph: `p3`

    > The adsorbent-mass budget was not reported

  - Source: `paper-a`; paragraph: `p2`

    > after a 90 min observation horizon with a 90 min exposure budget

  - Source: `paper-c`; paragraph: `p2`

    > after a 1.5 h observation horizon with a 1.5 h exposure budget

  - Source: `paper-c`; paragraph: `p3`

    > The time and exposure-budget conversions use 1 h = 60 min exactly

- **metric-target-method-difference** (metric; supported; dimensions: metric, pollutant, material, intervention): Papers A and C measure absorbance-based decolorization of Reactive Red 195 under UV/H2O2, whereas Paper B measures concentration-based Methylene Blue removal by activated-carbon adsorption.
  - Source: `paper-a`; paragraph: `p2`

    > synthetic textile wastewater containing Reactive Red 195 received UV/H2O2 treatment

  - Source: `paper-a`; paragraph: `p2`

    > the decolorization efficiency, defined as the percentage reduction in baseline-corrected UV-vis absorbance at the dye peak

  - Source: `paper-b`; paragraph: `p2`

    > synthetic aqueous dye solution containing Methylene Blue contacted activated carbon

  - Source: `paper-b`; paragraph: `p2`

    > the adsorption removal fraction, defined as the percentage reduction in measured aqueous Methylene Blue concentration from initial concentration

#### Topic limitations

- The corpus is synthetic and cannot support empirical generalization.
- Directional consensus does not establish exchangeability or justify pooling.

### quantitative-comparability — partial_consensus

Question: Which papers can enter the same quantitative estimand stratum?

Scope: `quantitative_after_exact_transform`

Classification reason: Claims share a direction/polarity, but coverage or strength is not fully aligned.

Consensus statement: Papers A and C enter one quantitative stratum only after the explicitly audited 90 min to 1.5 h time and budget conversion.

Divergence statement: Paper B remains outside that stratum because its metric, pollutant, material, intervention, and budget do not align; its numeric 92% is descriptive only.

Sources: `paper-a`, `paper-b`, `paper-c`

Quantitative scope state: **not_established**

| alignment dimension | state | values |
| --- | --- | --- |
| task_id | aligned | a-decolorization="synthetic-decolorization-comparison-v1"; b-adsorption="synthetic-decolorization-comparison-v1"; c-decolorization-hours="synthetic-decolorization-comparison-v1" |
| metric | divergent | a-decolorization={"definition": "percentage reduction in baseline-corrected UV-vis absorbance at the dye peak", "name": "decolorization_efficiency"}; b-adsorption={"definition": "percentage reduction in measured aqueous Methylene Blue concentration from initial concentration", "name": "adsorption_removal_fraction"}; c-decolorization-hours={"definition": "percentage reduction in baseline-corrected UV-vis absorbance at the dye peak", "name": "decolorization_efficiency"} |
| population | divergent | a-decolorization="batch photocatalytic test specimens"; b-adsorption="batch adsorption test specimens"; c-decolorization-hours="batch photocatalytic test specimens" |
| material | divergent | a-decolorization="synthetic textile wastewater"; b-adsorption="synthetic aqueous dye solution"; c-decolorization-hours="synthetic textile wastewater" |
| pollutant | divergent | a-decolorization="Reactive Red 195"; b-adsorption="Methylene Blue"; c-decolorization-hours="Reactive Red 195" |
| intervention | divergent | a-decolorization="UV/H2O2 treatment"; b-adsorption="activated carbon adsorption"; c-decolorization-hours="UV/H2O2 treatment" |
| condition | aligned | a-decolorization="batch; room temperature"; b-adsorption="batch; room temperature"; c-decolorization-hours="batch; room temperature" |
| budget | unknown | a-decolorization={"unit": "min", "value": 90}; b-adsorption={"unit": "not_reported", "value": "not_reported"}; c-decolorization-hours={"unit": "h", "value": 1.5} |
| time | divergent | a-decolorization={"unit": "min", "value": 90}; b-adsorption={"unit": "min", "value": 90}; c-decolorization-hours={"unit": "h", "value": 1.5} |
| unit | aligned | a-decolorization="%"; b-adsorption="%"; c-decolorization-hours="%" |
| scale | aligned | a-decolorization="percentage points on closed interval [0,100]"; b-adsorption="percentage points on closed interval [0,100]"; c-decolorization-hours="percentage points on closed interval [0,100]" |

#### Evidence-linked claims

| claim_id | source | estimand_id | polarity | direction | strength | statement |
| --- | --- | --- | --- | --- | --- | --- |
| a-stratum-claim | paper-a | a-decolorization | supports | not_reported | quantitative | Paper A defines the 90 min Reactive Red 195 UV/H2O2 estimand. |
| b-stratum-claim | paper-b | b-adsorption | mixed | not_reported | quantitative | Paper B reports a numeric removal fraction but lacks the budget and uses a different metric and pollutant. |
| c-stratum-claim | paper-c | c-decolorization-hours | supports | not_reported | quantitative | Paper C defines the same Reactive Red 195 UV/H2O2 estimand as Paper A after exact 90 min to 1.5 h conversion. |

**a-stratum-claim evidence**

Source: `paper-a`; paragraph: `p2`; fields: `metric`, `material`, `pollutant`, `intervention`, `condition`, `budget`, `time`

> In a batch test at room temperature, synthetic textile wastewater containing Reactive Red 195 received UV/H2O2 treatment; after a 90 min observation horizon with a 90 min exposure budget, the decolorization efficiency, defined as the percentage reduction in baseline-corrected UV-vis absorbance at the dye peak, was 92%.

**b-stratum-claim evidence**

Source: `paper-b`; paragraph: `p2`; fields: `metric`, `pollutant`, `estimate`

> the adsorption removal fraction, defined as the percentage reduction in measured aqueous Methylene Blue concentration from initial concentration, was 92%.

Source: `paper-b`; paragraph: `p3`; fields: `budget`

> The adsorbent-mass budget was not reported

**c-stratum-claim evidence**

Source: `paper-c`; paragraph: `p2`; fields: `metric`, `material`, `pollutant`, `intervention`, `condition`, `budget`, `time`

> In a batch test at room temperature, synthetic textile wastewater containing Reactive Red 195 received UV/H2O2 treatment; after a 1.5 h observation horizon with a 1.5 h exposure budget, the decolorization efficiency, defined as the percentage reduction in baseline-corrected UV-vis absorbance at the dye peak, was 92%.

Source: `paper-c`; paragraph: `p3`; fields: `time`, `budget`

> The time and exposure-budget conversions use 1 h = 60 min exactly

#### Difference explanations

- **a-c-exact-time-alignment** (condition; supported; dimensions: time, budget): Paper A reports 90 min and Paper C reports 1.5 h; the exact identity 1 h = 60 min aligns both observation horizon and exposure budget without rounding.
  - Source: `paper-a`; paragraph: `p2`

    > after a 90 min observation horizon with a 90 min exposure budget

  - Source: `paper-c`; paragraph: `p2`

    > after a 1.5 h observation horizon with a 1.5 h exposure budget

  - Source: `paper-c`; paragraph: `p3`

    > The time and exposure-budget conversions use 1 h = 60 min exactly

- **b-outside-stratum** (metric; supported; dimensions: metric, pollutant, material, intervention, budget): Paper B uses a different measurement construct and dye, and its adsorbent-mass budget is absent, so no exact unit transform can bring it into the A/C stratum.
  - Source: `paper-b`; paragraph: `p2`

    > synthetic aqueous dye solution containing Methylene Blue contacted activated carbon

  - Source: `paper-b`; paragraph: `p2`

    > the adsorption removal fraction, defined as the percentage reduction in measured aqueous Methylene Blue concentration from initial concentration

  - Source: `paper-b`; paragraph: `p3`

    > The adsorbent-mass budget was not reported

#### Topic limitations

- Stratum identity is necessary but not sufficient for inferential pooling.
- No pooled effect or heterogeneity statistic is computed.

## Record-level limitations

- `a-decolorization` / `a-synthetic-fixture`: This is synthetic fixture text, not a real publication or empirical estimate.
  - `paper-a` / `p1`: "Synthetic Paper A reports a photocatalytic textile-wastewater experiment; it is fixture text, not a real publication."
- `b-adsorption` / `b-budget-not-reported`: The adsorbent-mass budget is not reported, so quantitative ranking or pooling cannot be justified.
  - `paper-b` / `p3`: "The adsorbent-mass budget was not reported; a decrease in aqueous dye concentration was the qualitative direction."
- `b-adsorption` / `b-synthetic-fixture`: This is synthetic fixture text, not a real publication or empirical estimate.
  - `paper-b` / `p1`: "Synthetic Paper B reports an adsorption experiment on a different dye; it is fixture text, not a real publication."
- `c-decolorization-hours` / `c-synthetic-fixture`: This is synthetic fixture text, not a real publication or empirical estimate.
  - `paper-c` / `p1`: "Synthetic Paper C independently repeats the same normalized estimand as Paper A with hours rather than minutes; it is fixture text, not a real publication."

## Reproduction checklist

1. Re-read every declared corpus document and verify each quote at its cited paragraph.
2. Recompute field coverage from `evidence[].fields`; unlinked fields are visible, not silently assumed.
3. Recompute topic classes from claim polarity/direction/strength and confirm the stated scope.
4. Recheck every difference explanation against its exact evidence; `unresolved` remains unresolved.
5. Re-run `scripts/compare_estimands.py` and compare `evidence-cards.jsonl.txt`, this report, and `result.json`.
