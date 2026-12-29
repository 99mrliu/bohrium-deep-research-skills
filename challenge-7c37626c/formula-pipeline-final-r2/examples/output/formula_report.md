# SYNTHETIC — Formula Source Forensics Report

- case_id: `synthetic-formula-source-forensics`
- status: `success`
- scope: publisher MathML structure, source locators, variable-definition evidence, derived-subset completeness, source-bound derivations, and exact numeric/dimension checks
- visual confirmation: **not performed; MathML evidence only**
- reverse engineering / zero filling: **not performed**

## Source files

| Role | Declared path | Actual path | SHA256 | Formula count |
|---|---|---|---|---:|
| publisher_source_by_structural_superset | artifacts/publisher-source.xml.txt | /Users/liuhengshen/Desktop/bhr_product/5th/reading/7c37626c__final-r2/validation/synthetic-tmp/formula-source-forensics.xK9c5G/main/input/artifacts/publisher-source.xml.txt | `7475352ece4ab6b81ba012c20aa9c8f3b954a82938b608fb87fa9c846cd23704` | 3 |
| derived_source_formula_subset | artifacts/source-formulas.xml.txt | /Users/liuhengshen/Desktop/bhr_product/5th/reading/7c37626c__final-r2/validation/synthetic-tmp/formula-source-forensics.xK9c5G/main/input/artifacts/source-formulas.xml.txt | `d08d281459f38500eeca687dca9fdbddb79b7d47b3a33be19e9a489d7791220b` | 2 |

## Derived-subset completeness

- comparison status: `compared`
- publisher formulas: 3
- derived formulas: 2
- missing from source-formulas / publisher-only: 1
- orphan derived formulas: 0
- same-ID structure mismatches: 0
- duplicate groups: 0
- matching rule: Source ID first; only a unique exact structure hash may match formulas lacking IDs. No positional/fuzzy identity claims.

- **MISSING / PUBLISHER ONLY**: `eq-energy`; hash `fc1164524f29ca4fdf378d52b3a05e80dd40a75b50f2f20407dfe1483db306e5`

## Formula catalog

### artifacts/publisher-source.xml.txt

#### eq-energy

- formula number: (1)
- MathML XPath: `/article[1]/body[1]/disp-formula[1]/math[1]`
- structure SHA256: `fc1164524f29ca4fdf378d52b3a05e80dd40a75b50f2f20407dfe1483db306e5`

```latex
{{E}_{k}^{2}=\frac{{{m}_{k}^{2}\mathbin{\operatorname{InvisibleTimes}}{c}^{4}}}{\sqrt{{1-{\beta}_{k}^{2}}}}}
```

- identifier occurrences (not definitions): `E`, `k`, `m`, `k`, `c`, `β`, `k`


#### eq-residual

- formula number: (2)
- MathML XPath: `/article[1]/body[1]/disp-formula[2]/math[1]`
- structure SHA256: `356f74075f5d0164decff51b663a4bf9e9af36c3e6f90151a67b53657ad0cc8e`

```latex
{{Q}_{i}={\sqrt{{{x}_{i}^{2}+\lambda}}+\delta}}
```

- identifier occurrences (not definitions): `Q`, `i`, `x`, `i`, `λ`, `δ`


#### F1

- formula number: (3)
- MathML XPath: `/article[1]/body[1]/disp-formula[3]/math[1]`
- structure SHA256: `0bc35fcfd7cb89d120511c9d4abb2825eb73793aac5e7bbeb1d26745c2966eb1`

```latex
{v=\frac{{VS}}{{K+S}}}
```

- identifier occurrences (not definitions): `v`, `V`, `S`, `K`, `S`


### artifacts/source-formulas.xml.txt

#### eq-residual

- formula number: (2)
- MathML XPath: `/derived-formulas[1]/disp-formula[1]/math[1]`
- structure SHA256: `356f74075f5d0164decff51b663a4bf9e9af36c3e6f90151a67b53657ad0cc8e`

```latex
{{Q}_{i}={\sqrt{{{x}_{i}^{2}+\lambda}}+\delta}}
```

- identifier occurrences (not definitions): `Q`, `i`, `x`, `i`, `λ`, `δ`


#### F1

- formula number: (3)
- MathML XPath: `/derived-formulas[1]/disp-formula[2]/math[1]`
- structure SHA256: `0bc35fcfd7cb89d120511c9d4abb2825eb73793aac5e7bbeb1d26745c2966eb1`

```latex
{v=\frac{{VS}}{{K+S}}}
```

- identifier occurrences (not definitions): `v`, `V`, `S`, `K`, `S`


## Agent-authored variable evidence

| Symbol | Definition | Unit | Range | Origin | Precise source |
|---|---|---|---|---|---|
| `E` | Synthetic total energy for state k | J | not_reported | source_explicit | artifacts/publisher-source.xml.txt; document_xpath=/article[1]/body[1]/sec[1]/p[1]; page=1; paragraph=1 |
| `k` | Synthetic positive integer state index | 1 | positive integer; upper bound not_reported | source_explicit | artifacts/publisher-source.xml.txt; document_xpath=/article[1]/body[1]/sec[1]/p[1]; page=1; paragraph=1 |
| `m` | Synthetic rest mass for state k | kg | m_k > 0 | source_explicit | artifacts/publisher-source.xml.txt; document_xpath=/article[1]/body[1]/sec[1]/p[1]; page=1; paragraph=1 |
| `c` | Synthetic speed parameter; no physical identification beyond the fixture is claimed | m s^-1 | c > 0 | source_explicit | artifacts/publisher-source.xml.txt; document_xpath=/article[1]/body[1]/sec[1]/p[1]; page=1; paragraph=1 |
| `β` | Synthetic dimensionless ratio for state k | 1 | 0 <= beta_k < 1 | source_explicit | artifacts/publisher-source.xml.txt; document_xpath=/article[1]/body[1]/sec[1]/p[1]; page=1; paragraph=1 |
| `Q` | Synthetic auxiliary root quantity | not_reported | not_reported | source_explicit | artifacts/publisher-source.xml.txt; document_xpath=/article[1]/body[1]/sec[1]/p[2]; page=1; paragraph=2 |
| `i` | Synthetic positive integer state index | 1 | positive integer; upper bound not_reported | source_explicit | artifacts/publisher-source.xml.txt; document_xpath=/article[1]/body[1]/sec[1]/p[2]; page=1; paragraph=2 |
| `x` | Synthetic real input for state i | not_reported | real; x_i^2 + lambda >= 0 | source_explicit | artifacts/publisher-source.xml.txt; document_xpath=/article[1]/body[1]/sec[1]/p[2]; page=1; paragraph=2 |
| `λ` | Synthetic non-negative shift | not_reported | lambda >= 0 | source_explicit | artifacts/publisher-source.xml.txt; document_xpath=/article[1]/body[1]/sec[1]/p[2]; page=1; paragraph=2 |
| `δ` | not_reported | not_reported | not_reported | not_reported | artifacts/publisher-source.xml.txt; xpath=/article[1]/body[1]/disp-formula[2]/math[1]; source_id=eq-residual |
| `V` | SYNTHETIC fictional limiting rate | not_reported | not_reported | source_explicit | artifacts/publisher-source.xml.txt; document_xpath=/article[1]/body[1]/sec[1]/p[3]; page=1; paragraph=3 |
| `K` | SYNTHETIC fictional positive constant | not_reported | K > 0 | source_explicit | artifacts/publisher-source.xml.txt; document_xpath=/article[1]/body[1]/sec[1]/p[3]; page=1; paragraph=3 |
| `S` | SYNTHETIC fictional substrate variable | not_reported | S >= 0 | source_explicit | artifacts/publisher-source.xml.txt; document_xpath=/article[1]/body[1]/sec[1]/p[3]; page=1; paragraph=3 |
| `v` | SYNTHETIC corresponding rate | not_reported | not_reported | source_explicit | artifacts/publisher-source.xml.txt; document_xpath=/article[1]/body[1]/sec[1]/p[3]; page=1; paragraph=3 |

## Formula explanations

### eq-energy

SYNTHETIC equation (1) equates E_k squared to a fraction: m_k squared invisibly multiplied by c to the fourth, divided by the square root of 1 minus beta_k squared. The stated beta range makes the radicand positive; no further physical interpretation is added.

Source: artifacts/publisher-source.xml.txt; xpath=/article[1]/body[1]/disp-formula[1]/math[1]; source_id=eq-energy; page=1

### eq-residual

SYNTHETIC equation (2) defines Q_i as the square root of x_i squared plus lambda, followed by addition of delta. Delta has no supplied definition, unit, or range; the real-root condition applies only to the radicand.

Source: artifacts/publisher-source.xml.txt; xpath=/article[1]/body[1]/disp-formula[2]/math[1]; source_id=eq-residual; page=1

### F1

SYNTHETIC equation (3) defines v = V*S/(K+S). The exact derivation multiplies by the explicitly non-zero K+S, expands, and substitutes rational values; it does not infer an approximation from samples.

Source: artifacts/publisher-source.xml.txt; xpath=/article[1]/body[1]/disp-formula[3]/math[1]; source_id=F1; page=1


## Derivations and recomputation

No readable prose derivation was claimed.

- checked overall: `complete`
- verdict counts: `{"blocked": 0, "exact_verified": 4, "numeric_witness": 0, "violated": 0}`

- `s1` **EXACT_VERIFIED** — `v - V*S/(K+S)`; source `{'formula_id': 'F1', 'page': '1', 'section': 'equation (3)'}`
  - witness value: `0`; reference: `not_applicable`
  - source-declared zero-form; transcription is not independently proved
- `s2` **EXACT_VERIFIED** — `v*(K+S) - V*S`; source `{'formula_id': 'F1', 'page': '1', 'section': 'exact multiplication'}`
  - witness value: `0`; reference: `0`
  - requested exact transformation matches target
- `s3` **EXACT_VERIFIED** — `v*K + v*S - V*S`; source `{'formula_id': 'F1', 'page': '1', 'section': 'exact expansion'}`
  - witness value: `0`; reference: `0`
  - exact sparse-polynomial/rational equality
- `s4` **EXACT_VERIFIED** — `1/2*3 + 1/2*1 - 2*1`; source `{'formula_id': 'F1', 'page': '1', 'section': 'synthetic substitution'}`
  - witness value: `0`; reference: `0`
  - simultaneous substitution is exactly equal

```json
{
  "case_id": "synthetic-formula-source-forensics",
  "synthetic": true,
  "overall_status": "complete",
  "verdict_counts": {
    "exact_verified": 4,
    "numeric_witness": 0,
    "blocked": 0,
    "violated": 0
  },
  "uncertainty": [],
  "source_binding_errors": []
}
```
## Numeric substitution and dimension checks

- overall: `complete`

- `synthetic-F1-substitution` **VERIFIED** — value `1/2`; formula `F1`
  - dimension: `1`; expected: `1`
  - exact rational substitution and requested dimension checks passed

## Uncertainties and validation

- SYNTHETIC delta is intentionally not_reported; its occurrence in equation (2) is not a definition.
- The omitted eq-energy entry is an observed derived-subset completeness defect, not a missing publisher formula.
- No visual rendering or OCR confirmation was performed. Exact derivation checking is limited to the source-bound F1 graph; the separate F1 numeric check verifies rational substitution and dimensionless consistency only.
- validation errors: 0
- validation completeness issues: 0
- contract required fields present: True
