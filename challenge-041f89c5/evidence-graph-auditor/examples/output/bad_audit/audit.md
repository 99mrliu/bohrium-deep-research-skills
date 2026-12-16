# Evidence audit

Status: **failed**

Exact-text and graph audit only; semantic support and global novelty require Agent review.

## Counts

- source_records: 1
- unique_identities: 1
- passages: 1
- claims: 1
- conflicting_claims: 0

## Question and decision coverage

- Missing question fields: object, variables, comparator, outcome, falsification_condition
- Missing core decision areas: feasibility, novelty, prior_work
- Search mode: None
- Search limits: None

## Source identity and hashes

| source | identity | text SHA-256 | artifact SHA-256 |
|---|---|---|---|
| S-A | doi:10.0000/synthetic.a | dc63b616f1455a9e4e8ae1cd723a9e098794b2f7ac3fb1db2d8584500c91fc57 | unavailable |

## Claims and conflicts

- `C-WRONG` (fact): roles={'supports': 1}; verified_support=False

## Errors

- P-WRONG: quote is not an exact whitespace-normalized substring
- C-WRONG: fact lacks a verified supports passage

## Warnings

- question object is required for falsifiable problem definition
- incomplete question fields: object, variables, comparator, outcome, falsification_condition
- search protocol is required; use prospective mode for planned searches
- search.mode must be one of ['executed', 'material_inventory', 'mixed', 'prospective']
- search.entries must be an array
- search protocol has no executed or planned entries
- search.limits must state coverage and stopping limits
- C-WRONG: decision_area must list valid assessment areas
- decision coverage missing: feasibility, novelty, prior_work

Machine validation does not establish semantic support or global novelty.
