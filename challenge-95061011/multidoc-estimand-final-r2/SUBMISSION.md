# Estimand Stratifier — conservative multi-document comparison

## Good task

Multi-document scientific comparison fails when equal-looking values are treated as interchangeable. This Skill addresses the concrete problem of deciding whether papers share an estimand before making a direction, ranking, transformation, or pooling claim, while retaining a complete descriptive comparison when they do not.

## Good work

The agent reads every supplied document and writes evidence-backed normalized estimands. A deterministic standard-library script verifies exact source quotes, preserves `not_reported`, builds canonical strata, permits only whitelisted exact time/budget conversions, and gates each requested operation. DIRECTION now reports one conservative relation: `consistent` or `divergent` only for identical, fully reported estimands; otherwise `not_assessable`, with an explicit no-consensus caveat. The example is synthetic and demonstrates unlike metrics/pollutants, an unreported budget, exact min-to-hour conversion, blocked fake pooling, and successful descriptive completion.

Run from the Skill directory:

```bash
PYTHONDONTWRITEBYTECODE=1 python3 scripts/run_example.py
PYTHONDONTWRITEBYTECODE=1 python3 -m unittest discover -s tests -v
```

Runtime invocation is documented in `SKILL.md`; the deterministic entry point is `scripts/compare_estimands.py`.

## Good evidence and limits

Four failure reproductions were written before the correction and failed on the archived baseline. After the minimal correction, all four pass and the complete 14-test regression passes. Two independent example runs produce byte-identical artifacts. These are synthetic mechanism checks, not official platform cases, benchmark scores, or claims about unseen papers. No formal submission or GitHub push was performed in this round.
