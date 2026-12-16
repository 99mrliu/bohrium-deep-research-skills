# Provenance-bound numerical execution audit

- Result status: **partial**
- Execution completion: **complete**
- Plan SHA-256: `5fc1ea53805a9661322b70a1ff705b3c14f252f58030f464f72ad25ec2057e8b`

> This ledger records what ran. Candidate-reported values and paper targets are not independent mathematical truth.

## Parameter decisions

- `n` = `100`; basis `paper_explicit`; source `methods_note` at Methods note, paragraph 2.

## Actual candidate runs

### trapezoid_n100

- argv: `["python3", "candidate_trapezoid.py", "--n", "100"]`
- exit code: `0`; timed out: `False`
- parse: **parsed**

- integral: **mismatched**; actual=1.9998355038874434; paper=2.0; error=0.00016449611255664465; bound=5e-05.

stdout:

```text
{"method": "trapezoid", "n": 100, "integral": 1.9998355038874434}

```

stderr:

```text

```

### simpson_n100

- argv: `["python3", "candidate_simpson.py", "--n", "100"]`
- exit code: `0`; timed out: `False`
- parse: **parsed**

- integral: **matched**; actual=2.0000000108245044; paper=2.0; error=1.0824504403927904e-08; bound=5e-05.

stdout:

```text
{"method": "composite_simpson", "n": 100, "integral": 2.0000000108245044}

```

stderr:

```text

```

## Sources and hashes

- `case.json`: /Users/liuhengshen/Desktop/bhr_product/5th/reading/da62e8d4__numeric-evidence-audit/skill/examples/case.json; loaded=True; sha256=31250b30b3d3e9a00254073ce3deb3293dc6f307d42268a1aee12906d303f4db.
- `task.md`: /Users/liuhengshen/Desktop/bhr_product/5th/reading/da62e8d4__numeric-evidence-audit/skill/examples/task.md; loaded=True; sha256=0d998b2a699e34867c41548c0b7e2fe42b0ca6efa2b2fa2cd9ad295120897490.
- `synthetic paper-like methods and target note`: /Users/liuhengshen/Desktop/bhr_product/5th/reading/da62e8d4__numeric-evidence-audit/skill/examples/paper.txt; loaded=True; sha256=382a7be51309d374ae25adfd6e69a0fd197c06cf9602efffbb9451e483fb3c69.
- `synthetic repository-default conflict note`: /Users/liuhengshen/Desktop/bhr_product/5th/reading/da62e8d4__numeric-evidence-audit/skill/examples/repository_defaults.txt; loaded=True; sha256=f0d0d104299e4af8ccc420bcfb93ba3cc8745faa4aee1a4a6fd3fa3c9959e5c7.
- `candidate source`: /Users/liuhengshen/Desktop/bhr_product/5th/reading/da62e8d4__numeric-evidence-audit/skill/examples/candidate_trapezoid.py; loaded=True; sha256=e40f565fa5b9dc1e43313237a12587ed1981066aa035bfdc5e9608169439f526.
- `candidate source`: /Users/liuhengshen/Desktop/bhr_product/5th/reading/da62e8d4__numeric-evidence-audit/skill/examples/candidate_simpson.py; loaded=True; sha256=9c1bd40fac3ac532368076d1ea88c3198b6b6d2b5360f7c4fd908627c30d5e9b.

## Uncertainty

- This runner does not infer original authorship, recover absent repositories/data, or provide an independent mathematical oracle.
- Metric agreement is limited to declared metrics, sources, conditions, and pre-run tolerances.
- Synthetic organizer-written fixture: not an original paper, author code, physical experiment, raw-data reproduction, or full benchmark reproduction.
