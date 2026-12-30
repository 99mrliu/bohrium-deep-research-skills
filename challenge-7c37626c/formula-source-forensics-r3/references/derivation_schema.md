# Derivation JSON schema and I/O contract

## Files

- Inputs: `/input/case.json`, `/input/task.md`, and declared source artifacts.
- Work: `/app/work/bootstrap_manifest.json`, `formula_catalog.json`, and Agent-authored `analysis.json`.
- Final: `/app/output/result.json`, `derivation_check.json`, `formula_report.md`, `formula_catalog.json`, and `provenance_ledger.json`.
- The derivation graph is the optional `analysis.json.derivation` object; `finalize.py` validates and checks it after source extraction.

`bootstrap.py` writes a contract-shaped early result before artifact inspection. All JSON is UTF-8. Invalid input/checker failure exits 2; a completed check containing scientific VIOLATED/BLOCKED exits 0 because the finding itself is valid output. No formula source means a supplied derivation is not evaluated.

## derivation.json

```json
{
  "case_id": "must match case.json",
  "synthetic": false,
  "variables": [
    {
      "name": "S_1",
      "definition": "source meaning",
      "unit": "only if explicit; otherwise omit",
      "range": "only if explicit; otherwise omit",
      "origin": "explicit | inferred | missing",
      "source": {"formula_id": "F1", "page": "3", "section": "Methods"}
    }
  ],
  "assumptions": [
    {
      "id": "A1",
      "statement": "K+S != 0",
      "kind": "explicit | inferred | missing",
      "source": {"formula_id": "F1", "page": "3", "section": "Methods"}
    }
  ],
  "samples": [
    {"name": "p1", "values": {"S_1": "1/2", "K": "3"}}
  ],
  "steps": []
}
```

Variable names use `[A-Za-z_][A-Za-z0-9_]*`. Numeric strings are parsed with `fractions.Fraction`; JSON floats are accepted but exact decimal strings or rational strings are preferred. A step-level `samples` array overrides global samples for that step. Missing numeric values cause a blocked sample, not a zero substitution.

When the MathML symbol is not an ASCII identifier (for example `β`), keep a safe expression name such as `beta` and add `"symbol": "β"` to the derivation variable. Source binding checks the `symbol` against `variable_definitions` while the expression parser uses `name`.

Every step has:

```json
{
  "id": "s2",
  "operation": "multiply_nonzero",
  "expression": "v*(K+S)-V*S",
  "depends_on": ["s1"],
  "guards": ["A1"],
  "source": {"formula_id": "F1", "page": "3", "section": "Eq. 2 derivation"}
}
```

Dependencies must refer to earlier steps, making the file a topological derivation graph. Source locations are retained in every output step. The tool checks internal algebra, not whether the Agent copied MathML faithfully.

## Operations

All expressions are zero-forms. Except `given`, exact operations have exactly one dependency.

| operation | Extra fields | Exact adjudication |
|---|---|---|
| `given` | none | Accepts a located source zero-form; guards and samples are still checked. |
| `expand` | none | Current expression must be exactly equal to its dependency. |
| `simplify` | none | Same exact equality test; the label does not weaken proof. |
| `substitute` | `substitutions: {name: expression}` | Simultaneous AST substitution, then exact equality. Replacements are not recursively applied to themselves. |
| `multiply_nonzero` | `factor` | Target must equal dependency times factor; a nonconstant factor needs a matching explicit `!=` guard. |
| `add_term` | `term` | Target must equal dependency plus term. |
| `approximation` | optional `tolerance`, optional step `samples` | Compares previous and proposed zero-forms at finite points. Pass yields `numeric_witness`; exceeding declared tolerance yields `violated`. No tolerance means no claimed error bound. |
| `limit` | `variable`, finite `to`, `direction=left|right|both`, optional `tolerance` | Evaluates the previous expression at distances `10^-1` through `10^-6` from the destination and compares with the target. Pass is only `numeric_witness`. Target may not contain the limit variable. |

The approximation convention compares the two zero-forms directly. For example, `v-V*S/(K+S) ≈ v-V` is a proposed high-S approximation, not an exact rewrite.

## Guards and domains

A guard is either an assumption ID or a direct comparison using `!=`, `=`, `==`, `>`, `<`, `>=`, `<=`. Direct comparisons are sample witnesses only. An `explicit` comparison assumption can serve as an exact premise; `inferred` lowers a step to at most `numeric_witness`; `missing` blocks it.

For `multiply_nonzero` and syntactic divisors, the explicit guard must have the direct zero-form `factor-or-divisor != 0` (or its exact negation, as in `0 != ...`). The checker does not infer `K+S != 0` from separate inequalities. Unsupported textual premises are retained as textual assumptions but cannot cover a symbolic divisor.

Every available sample evaluates intermediate current/reference values. Missing values block numeric evaluation; division by zero and function domain failures are violations. Numeric agreement never upgrades an algebraic mismatch.

## Expression grammar

```text
sum       := product (('+' | '-') product)*
product   := unary (('*' | '/') unary)*
unary     := ('+' | '-') unary | power
power     := primary ('^' NONNEGATIVE_INTEGER_LITERAL)?
primary   := NUMBER | IDENTIFIER | '(' sum ')' | FUNCTION '(' sum ')'
FUNCTION  := exp | log | sqrt
```

No implicit multiplication, equations inside an expression, negative/fractional powers, chained powers, or arbitrary function calls. Safety limits cap input length, tokens, nesting, power, and polynomial work/terms. `0^0` follows polynomial convention and normalizes to 1; avoid using it as a domain claim.

## result.json and derivation_check.json

`result.json` preserves every original `output_contract.required_fields` entry and the early contract-shaped fields. `status` is chosen only from `status_enum` (a JSON-schema-style `status.enum` is also accepted). Required fields receive type-aware defaults; unknown numeric science remains `null`. Existing required fields are never dropped.

`derivation_check.json` contains case id, synthetic marker, overall status, four verdict counts, variables, assumptions, uncertainties, source-binding errors, and per-step source/dependencies/normalized expression/guards/samples/reasons. It is embedded in `result.json.recomputation`; `formula_report.md` renders the findings for human inspection.

`numeric_check.json` is independent of the zero-form graph. It records exact publisher-MathML substitutions and optional dimensional checks; see `formula_schema.md`. A valid scientific mismatch is a partial finding, while an unknown formula reference is a validation failure.
