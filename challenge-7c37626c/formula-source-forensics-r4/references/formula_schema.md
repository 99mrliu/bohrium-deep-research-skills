# Formula schema and catalog contract

## Extraction unit

A formula is a presentation `<math>` node, not a flattened string and not an annotation nested inside `semantics`. An `id`/`source-id`/`data-source-id` on the `math`, nearest `disp-formula`, or nearest `inline-formula` container becomes `source_id`; absence stays null. IDs on paragraphs, tables, sections, or other ancestors are not formula IDs. A `<label>` within a formula container becomes `formula_number`; a table or section label does not. The locator contains the declared and actual artifact paths, SHA256, absolute document XPath, source ID, formula number, and ancestor IDs/page/paragraph attributes. A generated hash key is never presented as a publisher source ID.

Each `formula_catalog.json` formula contains:

- `source_id`, `formula_number`, `structure_hash`;
- `source_locator` with exact MathML XPath and source hashes;
- `latex`, `tokens`, `structured_tree`, `symbol_occurrences`;
- `annotations`, serialized `mathml`, conversion `warnings`, and source-located `context_candidates`.

`context_candidates` contain nearby enclosing/previous/next prose blocks with exact XPath, normalized text, text SHA256, relation, and artifact SHA256. They are explicitly `context_candidate_not_a_definition`; the Agent must still decide whether a symbol is defined and cite verbatim evidence. External JATS DOCTYPE is accepted; ENTITY declarations are rejected. Undefined standard HTML/MathML entity names are resolved from a fixed standard-library table without fetching the DTD; unknown names remain parse failures.

`symbol_occurrences` are only `mi` occurrences. They explicitly say `identifier_occurrence_not_a_definition`; only the agent-authored, source-validated analysis can define them.

## Structure-preserving conversion

Handled nodes include `math`, `mi`, `mn`, `mo`, `mtext`, `mrow`, `mfrac`, `msub`, `msup`, `msubsup`, `munder`, `mover`, `munderover`, `msqrt`, `mroot`, `mfenced`, `mtable`, `mtr`, `mtd`, `semantics`, `annotation`, `annotation-xml`, `mspace`, `mstyle`, `mpadded`, `merror`, `menclose`, `mphantom`, and `none`. `mrow` grouping, fenced delimiters/separators, table rows/cells, Greek Unicode characters, labels, script order, and fraction numerator/denominator remain structurally distinct.

`semantics` uses presentation MathML for LaTeX and retains annotations separately and in the tree. Invisible operators U+2062/U+2063/U+2061/U+2064 are retained in tokens and emitted as explicit `InvisibleTimes`, `InvisibleComma`, `ApplyFunction`, or `InvisiblePlus` LaTeX operators. Unknown tags produce `unknown_mathml_node` warnings and an explicit `UNKNOWN_NODE` expression containing their text/children. No silent child dropping is allowed.

The structure hash is SHA256 over a namespace-prefix-independent canonical tree with ID attributes excluded, insignificant formatting whitespace removed, attributes sorted, and all other structure/text retained. Excluding IDs permits a secondary exact-structure check; it does not override conflicting IDs.

## Subset audit identities

The publisher/subset pair must be a unique strict structural superset pair. File basenames and declaration labels do not establish this role.

- **matched**: same source ID; or, only when both sides lack a source ID, one unique exact structure-hash match.
- **missing_from_source_formulas / publisher_only**: a publisher formula with no admissible derived match.
- **orphan_source_formulas**: a derived formula with no admissible publisher match.
- **structure_mismatches_for_same_source_id**: equal IDs but different hashes.
- **duplicate_groups**: repeated IDs or repeated structure hashes within either file.
- **ambiguous_unmatched**: absent-ID formulas with zero/multiple candidates; never resolved by position or similarity.

Same structure under a conflicting ID is reported as a candidate conflict, not silently accepted. The catalog lists actual path, SHA256, byte count, root, role, and formula count for every source file.

## Agent analysis.json

```json
{
  "case_id": "must match bootstrap",
  "status": "success | partial | insufficient_evidence",
  "variable_definitions": [{
    "symbol": "exact mi text, e.g. β",
    "definition": "source wording or clearly marked inference; otherwise not_reported",
    "unit": "source unit or not_reported",
    "range": "source range or not_reported",
    "origin": "source_explicit | context_inferred | common_knowledge | not_reported",
    "evidence_text": "required verbatim text for source_explicit",
    "rationale": "required for context_inferred/common_knowledge",
    "source_locator": {
      "artifact_path": "declared relative path or actual path",
      "document_xpath": "/article[1]/body[1]/sec[1]/p[1]",
      "page": "optional",
      "paragraph": "optional"
    }
  }],
  "formula_explanations": [{
    "source_id": "existing catalog source ID; use structure_hash if no ID",
    "explanation": "task-relevant structure/meaning with assumptions and boundaries",
    "source_locator": {"artifact_path": "...", "source_id": "...", "xpath": "..."}
  }],
  "derivations": [],
  "derivation": {
    "case_id": "must match bootstrap",
    "variables": [{"name": "S_1", "definition": "source meaning", "origin": "explicit", "source": {"formula_id": "F1", "page": "3", "section": "Methods"}}],
    "assumptions": [{"id": "A1", "statement": "K+S_1 != 0", "kind": "explicit", "source": {"formula_id": "F1", "page": "3", "section": "Methods"}}],
    "samples": [{"name": "p1", "values": {"S_1": "1/2", "K": "3"}}],
    "steps": [{"id": "s1", "operation": "given", "expression": "v-V*S_1/(K+S_1)", "depends_on": [], "guards": ["A1"], "source": {"formula_id": "F1", "page": "3", "section": "Eq. 1"}}]
  },
  "recomputation": {"status": "not_applicable", "reason": "why"},
  "uncertainties": [],
  "contract_payload": {"answer": "task answer and audit result"},
  "change_records": []
}
```

For a formula without ID, use its exact `structure_hash` in the explanation reference and locator XPath. A `not_reported` variable may use the formula occurrence as locator, but should mark `locator_type: formula_occurrence_not_a_definition`. `contract_payload` supplies the original case-specific required fields; finalize also populates its standard catalog, evidence, status, source, uncertainty, and change fields. Never drop unknown contract fields from the early result. Empty explanations in an otherwise valid scaffold are completeness issues that produce `partial`; fabricated or mismatched formula references remain validation errors.

The optional `derivation` object is checked by `derivation_core.py`; its complete grammar and verdict law are in `derivation_schema.md`. Every derivation variable must have a matching `variable_definitions` entry, and every `source.formula_id` must resolve to a catalog source ID or structure hash. When no formula evidence exists, the derivation is not evaluated. `result.json.recomputation` contains the checked graph rather than only an Agent assertion.

## Numeric checks

`analysis.json.numeric_checks` is an optional array:

```json
[
  {
    "id": "substitute-1",
    "formula_id": "F1",
    "values": {"V": "2", "K": "3", "S": "1", "v": "1/2"},
    "expected_value": "1/2",
    "input_units": {"V": "1", "K": "1", "S": "1", "v": "1"},
    "expected_unit": "1"
  }
]
```

`formula_id` must uniquely resolve to a publisher formula (source ID or structure hash). Values are exact decimal/rational strings. The supported subset includes signed integer literal powers up to absolute value 64, multi-child square roots when the radicand is an exact rational square, and scalar parenthesized expressions. Zero to a negative power and fenced multi-expression sequences are blocked rather than mis-evaluated. For an equation, `exact_value` is the right-hand result and `equation_residual` is left minus right. A nonzero residual, value/tolerance failure, or dimension mismatch is `violated`; missing values/units or unsupported MathML is `blocked`; all requested checks passing is `verified`. Finalize writes `numeric_check.json`, embeds the summary in `result.json.numeric_verification`, and renders it in the report. With no formula evidence, supplied numeric checks are retained as unevaluated `insufficient_evidence`.
