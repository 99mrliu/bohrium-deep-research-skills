# Evidence audit

Status: **failed**

Exact-text and graph audit only; semantic support and global novelty require Agent review.

## Counts

- source_records: 1
- unique_identities: 1
- passages: 1
- claims: 1
- conflicting_claims: 0

## Source identity and hashes

| source | identity | text SHA-256 | artifact SHA-256 |
|---|---|---|---|
| S-A | doi:10.0000/synthetic.a | dc63b616f1455a9e4e8ae1cd723a9e098794b2f7ac3fb1db2d8584500c91fc57 | unavailable |

## Claims and conflicts

- `C-WRONG` (fact): areas=[]; roles={'supports': 1}; verified_support=False

## Errors

- question must be an object
- search must be an object
- P-WRONG: quote is not an exact whitespace-normalized substring
- C-WRONG: decision_areas must be a nonempty array
- C-WRONG: fact lacks a verified supports passage
- decision coverage missing: feasibility, novelty, prior_work, research_gap

## Warnings

- None

Machine validation does not establish semantic support or global novelty.
