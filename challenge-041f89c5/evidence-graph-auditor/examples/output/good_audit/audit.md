# Evidence audit

Status: **success**

Exact-text and graph audit only; semantic support and global novelty require Agent review.

## Counts

- source_records: 2
- unique_identities: 2
- passages: 3
- claims: 4
- conflicting_claims: 1

## Question and decision coverage

- Missing question fields: none
- Missing core decision areas: none
- Search mode: material_inventory
- Search limits: Only two synthetic supplied records; no external literature or global novelty search.
- Search `executed` two supplied synthetic text records: inventory every file under examples/input/materials; hits=2; date=None

## Source identity and hashes

| source | identity | text SHA-256 | artifact SHA-256 |
|---|---|---|---|
| S-A | doi:10.0000/synthetic.a | dc63b616f1455a9e4e8ae1cd723a9e098794b2f7ac3fb1db2d8584500c91fc57 | dc63b616f1455a9e4e8ae1cd723a9e098794b2f7ac3fb1db2d8584500c91fc57 |
| S-B | doi:10.0000/synthetic.b | 700f8d265eecbb05eced3cfe3f339145bdf3992eac56e46ca428d5801e0c93e4 | unavailable |

## Claims and conflicts

- `C1` (inference): roles={'supports': 1, 'contradicts': 1}; verified_support=True
- `C2` (inference): roles={'supports': 2}; verified_support=True
- `C3` (unknown): roles={'context': 1}; verified_support=False
- `C4` (inference): roles={'supports': 2}; verified_support=True
- Conflict `C1`: adjudicated=True

## Errors

- None

## Warnings

- None

Machine validation does not establish semantic support or global novelty.
