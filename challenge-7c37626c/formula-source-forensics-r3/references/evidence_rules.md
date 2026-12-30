# Evidence and failure rules

## Evidence hierarchy

1. `source_explicit`: the definition/unit/range is stated in supplied material. Preserve concise verbatim `evidence_text` and a precise locator. A paragraph XPath plus page/paragraph is preferred for prose definitions; a formula XPath/source ID is preferred for structure.
2. `context_inferred`: a reasoned reading of supplied context, with `rationale` and locator. Never rewrite it as a direct quote.
3. `common_knowledge`: genuinely general notation, with `rationale`; do not use it to assign paper-specific physical meaning, units, ranges, or numerical values.
4. `not_reported`: the material does not supply the item. Use the literal string `not_reported`; do not use zero, an empty-looking numeric value, or a guessed conventional definition.

Every identifier definition must be authored in `analysis.json`. Extraction only supplies occurrences and nearby context candidates. Multiple definitions for one symbol, a definition for a symbol absent from the catalog, a missing source artifact, an unknown source ID/XPath, and a `not_reported` origin carrying a substantive definition are validation errors. For `source_explicit`, `evidence_text` must occur verbatim after whitespace normalization in the cited XML node (or whole artifact when no `document_xpath` is given); fabricated quotations fail closed.

## Locator rules

The locator path must resolve to an artifact explicitly declared in `case.json`. Optional SHA256 in a locator must match the actual artifact. Formula XPath/source ID pairs must refer to the same catalog node. Prose `document_xpath` is checked against the actual XML tree. Page, paragraph, field, figure, or table locators are accepted when that is the available evidence; do not invent a page number when the XML has none.

## Failure and status behavior

- Bootstrap writes a contract-complete early partial result before XML parsing. Missing declared files remain visible in the manifest and are not replaced with similarly named files.
- Malformed XML, unknown named entities, or forbidden `ENTITY` declarations produce a nonzero extraction exit, a small failed catalog, and a retained `failed` result (or `partial` if that is the only compatible contract state). External JATS `DOCTYPE` is accepted; ElementTree does not fetch the external DTD. A fixed standard-library table resolves standard names such as `&alpha;` and `&nbsp;` only after an undefined-entity parse failure; it does not resolve custom entities or rewrite comments/CDATA.
- No resolvable formula-bearing artifact produces an empty catalog and `insufficient_evidence`, falling back to `partial` only when required by the status enum. An agent may still answer explicitly available prose questions, but may not reconstruct formulas, derivations, predictions, raw values, or zero-fill unknowns.
- One formula file or multiple files without a unique strict superset pair yields `partial`; do not guess publisher/subset roles from filenames.
- Unknown MathML nodes yield warnings and explicit LaTeX placeholders. Conversion warnings remain in the catalog, report, result uncertainties, and ledger.
- A formula explanation's reference and source locator must identify the same catalog formula. Contract payloads are checked against the declared JSON-schema type/enum subset.
- Missing variable definitions or formula explanations are completeness issues and force `partial`. Invalid evidence references, fabricated `not_reported` content, case-ID mismatch, or malformed analysis force `failed` and nonzero finalize exit.
- A discovered omission is a valid audit finding, not a reason to synthesize the omitted derived node. The publisher original remains the evidence for that formula.

## Scope boundaries

No OCR, visual confirmation, unit conversion, or scale audit is implied. Symbolic proof and numerical recomputation are limited to the optional source-bound zero-form graph and conservative exact MathML/dimension checks described in `derivation_schema.md`, `formula_schema.md`, and `method_boundaries.md`. If that evidence is unavailable, state `not_applicable` or `insufficient_evidence`. Do not claim benchmark improvement, official scores, or official-case results from synthetic fixtures.
