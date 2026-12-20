# Evidence report

Status: **partial**. Locators are JATS paragraph IDs, not PDF pages. Quotes are checked as exact substrings by `evidence_graph.py`.

## Source inventory and authenticity

| source_id | DOI | title | paragraphs | input SHA256 |
|---|---|---|---:|---|
| synth-a | 10.0000/synthetic.aster.001 | SYNTHETIC: Luma-7 in Aster Resin | 5 | material.json: `317bd9597ea04e403240cb6c72cd4de82f2d8f5dafb26dc9d054068c54af1fd1`<br>primary-material.json: `4548b823801128bc5e7e35e290d360558a71fa5e3a0c7cf19c1c72f221ef360e` |
| synth-b | 10.0000/synthetic.boreal.002 | SYNTHETIC: L7 in Boreal Resin | 4 | material.json: `317bd9597ea04e403240cb6c72cd4de82f2d8f5dafb26dc9d054068c54af1fd1`<br>secondary-material.json: `72a7ba454a46e3afdf9d867e23092a739201108b4a44077d68513e55a5d8cf1a` |

## Nodes and exact evidence

### Node `n-l7`: Luma-7 / L7
- `synth-a` / `a-p02` / author_result: “THIS BAD QUOTE IS NOT IN THE CITED PARAGRAPH”
- `synth-b` / `b-p01` / author_result: “the same silsesquioxane additive formula SSQ-42 called Luma-7”

### Node `n-haze`: Haze
- `synth-a` / `a-p02` / author_result: “reduced haze from 18% to 7% at 25 °C”

### Node `n-modulus-26`: Flexural modulus 2.6 GPa
- `synth-b` / `b-p02` / author_result: “increased flexural modulus from 2.1 GPa to 2.6 GPa at 40 °C”

### Node `n-modulus-24`: Flexural modulus 2.4 GPa (repeat)
- `synth-b` / `b-p04` / author_result: “gave 2.4 GPa rather than 2.6 GPa”

### Node `n-orion-scope`: Orion (optical microscope)
- `synth-a` / `a-p03` / author_result: “Orion denotes our optical microscope”

### Node `n-orion-cell`: Orion (mouse cell line)
- `synth-b` / `b-p03` / author_result: “Orion denotes a synthetic mouse cell line”

### Node `n-dispersion`: Improved SSQ-42 dispersion
- `synth-a` / `a-p04` / author_interpretation: “improved SSQ-42 dispersion limited scattering”

### Node `n-mica`: Mica screen
- `synth-a` / `a-p05` / reported_prior_work: “Mica screen reduced haze in a different resin”

## Edges, semantics, and exact evidence

### Edge `e-l7-haze`: n-l7 —reduces→ n-haze
- direction: `directed`; claim_type: `direct_fact`; evidence_mode: `author_result`; conditions: `["Aster resin", "2% by mass", "25 °C", "haze 18% to 7%"]`
- `synth-a` / `a-p02`: “adding 2% Luma-7 by mass reduced haze from 18% to 7% at 25 °C”

### Edge `e-l7-modulus-26`: n-l7 —increases_to→ n-modulus-26
- direction: `directed`; claim_type: `direct_fact`; evidence_mode: `author_result`; conditions: `["Boreal resin", "1% by mass", "40 °C", "from 2.1 GPa"]`
- `synth-b` / `b-p02`: “adding 1% L7 by mass increased flexural modulus from 2.1 GPa to 2.6 GPa at 40 °C”

### Edge `e-l7-modulus-24`: n-l7 —repeat_measurement_gives→ n-modulus-24
- direction: `directed`; claim_type: `direct_fact`; evidence_mode: `author_result`; conditions: `["Boreal resin", "1% loading", "40 °C", "unresolved repeat"]`
- `synth-b` / `b-p04`: “A repeat Boreal measurement under the same stated 1% loading and 40 °C conditions gave 2.4 GPa rather than 2.6 GPa”

### Edge `e-haze-dispersion`: n-haze —interpreted_as_explained_by→ n-dispersion
- direction: `directed`; claim_type: `interpretation`; evidence_mode: `author_interpretation`; conditions: `["Authors' interpretation only", "No dispersion measurement was performed"]`
- `synth-a` / `a-p04`: “We interpret the haze reduction as evidence that improved SSQ-42 dispersion limited scattering, although no dispersion measurement was performed.”

### Edge `e-mica-haze`: n-mica —reported_to_reduce→ n-haze
- direction: `directed`; claim_type: `prior_work`; evidence_mode: `reported_prior_work`; conditions: `["Different resin in prior work", "Not the current Aster experiment"]`
- prior-work attribution: Chen and colleagues
- `synth-a` / `a-p05`: “Chen and colleagues previously reported that Mica screen reduced haze in a different resin”

## Alignment decisions

- **merge** — Both independent synthetic papers explicitly identify the same SSQ-42 formula; only the concept is merged, never samples, conditions, or results.
- **keep_distinct** — The shared label Orion denotes an optical microscope in synth-a and a mouse cell line in synth-b; type and explicit definitions conflict.

## Conflicts retained

- `conflict-modulus` (retained): Boreal repeat reports 2.4 GPa rather than 2.6 GPa under the same stated conditions; both edges remain.

## Executed queries

- `q-find-l7` / `find`: **hit**; 4 nodes, 3 edges, 8 evidence bindings. Executed against the finalized graph; evidence is bound to exact JATS paragraph quotes.
- `q-neighbors-l7` / `neighbors`: **hit**; 4 nodes, 3 edges, 8 evidence bindings. Executed against the finalized graph; evidence is bound to exact JATS paragraph quotes.
- `q-path-haze-dispersion` / `path`: **hit**; 2 nodes, 1 edges, 3 evidence bindings. One shortest directed path (or undirected path when respect_direction=false).
- `q-evidence-boreal` / `evidence`: **hit**; 1 nodes, 1 edges, 2 evidence bindings. Executed against the finalized graph; evidence is bound to exact JATS paragraph quotes.
- `q-empty-not-asserted` / `find`: **empty**; 0 nodes, 0 edges, 0 evidence bindings. No node label, alias, or id matched the find query; this is unknown, not a negated scientific claim.

## Validation and uncertainty

- ERROR `bad_quote`: n-l7 evidence[0] quote is not an exact substring of the cited paragraph.
- UNCERTAINTY: SYNTHETIC example only; no external scientific claim is made.
- UNCERTAINTY: No PDF page numbers, images, supplements, or underlying measurements are available.
- UNCERTAINTY: Merging Luma-7/L7 does not merge the Aster and Boreal experiments or their conditions.
