# Method boundaries

## What exact verification means

The parser builds a safe AST without `eval`. Exact arithmetic uses `fractions.Fraction` and sparse multivariate polynomials. Rational expressions store scalar-normalized numerator/denominator pairs; equality cross-multiplies exactly, so non-cancelled common polynomial factors do not change the verdict. Expand, simplify, substitution, multiplication, and addition are checked as mathematical zero-forms.

`exact_verified` is conditional on retained premises. It is not a publisher-transcription certificate and not a theorem about unrepresented physical assumptions. A `given` step is a source assertion used as the graph root.

`exp`, `log`, and `sqrt` are opaque atoms keyed by their canonically normalized argument. Thus algebra such as `exp(x)*(a+b) = exp(x)*a+exp(x)*b` can be checked, but `exp(a+b)=exp(a)*exp(b)`, `sqrt(x^2)=x`, and logarithm identities are deliberately not asserted.

## Guards are part of the derivation

Multiplying a zero-form by `f` requires `f != 0` when reversible equivalence is claimed. Division by a symbolic `d` requires a retained nonzero premise. A finite sample with `f != 0` only witnesses that point; it cannot prove the condition over a range. The current implementation intentionally accepts only a directly matching explicit nonzero guard for exact coverage. More powerful inequality implication is out of scope and must remain blocked rather than guessed.

Domain violations, false guards, zero factors, upstream failures, and missing values are different findings and remain visible in the JSON reasons and report. A downstream step cannot inherit exact verification from a blocked or violated dependency.

## Approximation and limit evidence

An approximation witness reports previous/proposed values, relative distance, and optional tolerance. A tolerance is a test criterion supplied by the Agent, not a derived uniform error bound. Without a tolerance, finite agreement is still only a witness.

A limit witness uses finitely many points approaching a finite destination. It does not prove convergence, a rate, or an error bound. Infinite destinations, symbolic asymptotic analysis, and general epsilon-delta proofs are unsupported. These steps never become `exact_verified` merely because samples look close.

## Evidence and uncertainty law

- No detected MathML formula source means `insufficient_evidence` where allowed, otherwise an allowed partial-like status. A supplied derivation is recorded as unevaluated. No scientific expression is reverse-engineered from filenames or expected answers.
- Missing data are unknown, not zero. Bootstrap writes early unknown fields before inspecting artifacts.
- `partial` is honest when some steps are exact but others are witnesses, blocked, or violated. A deliberate contradiction is not converted into a tool success claim.
- Scientific violations can exit zero because output was produced successfully. Empty scaffold explanations likewise produce an explicit completeness issue and `partial`, preserving a handoff-ready result; malformed JSON/schema/case mismatches and unreadable required inputs exit non-zero.
- Sources, uncertainty, and change records survive every final update. Exact checks do not erase the transcription caveat.

## Deliberately out of scope

SI/unit conversion ledgers, quantity-audit residual tables, general MathML-to-AST translation beyond the conservative numeric subset, numerical optimization, arbitrary precision floating-point simulation, computer-algebra factorization beyond the sparse exact operations described here, and general theorem proving. The Skill does combine source forensics with exact zero-form checking, but neither layer proves faithful Agent transcription. No third-party packages, network service, or formal-case answer table is used.

## Numeric and dimensional boundary

The Skill now includes a separate conservative MathML-to-AST evaluator for exact rational substitution. It supports numbers, identifiers/scripts, `+ - * /`, parentheses/implicit multiplication, fractions, integer powers, exact rational square roots, and single-row tables. It evaluates an equation's right-hand side and records the left-minus-right residual. Unsupported constructs are blocked rather than approximated silently.

The dimensional parser compares base-dimension vectors for common SI units, a small set of named derived units, and common SI prefixes such as `ms`, `mM`, `mV`, `nA`, and `µM`. Prefixes are recognized only for dimensional analysis: the parser does not convert units, check numerical scale factors, model affine temperatures, or infer units absent from the source. Addition and subtraction both require matching dimensions. A matching dimension is necessary but not sufficient for physical correctness.
