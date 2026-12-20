# Evidence audit

Status: **success**

Exact-text and graph audit only; semantic support and global novelty require Agent review.

Ledger SHA-256: `22acd77e5ef27a6c5618b5156e928644f414f311a4960151550698d73bae4eac`

Protocol: `SP-SYNTH-001`

## Counts

- source_records: 2
- unique_identities: 2
- passages: 3
- comparisons: 1
- claims: 4
- conflicting_claims: 1

## Source identity and hashes

| source | identity | text SHA-256 | artifact SHA-256 |
|---|---|---|---|
| S-A | doi:10.0000/synthetic.a | dc63b616f1455a9e4e8ae1cd723a9e098794b2f7ac3fb1db2d8584500c91fc57 | dc63b616f1455a9e4e8ae1cd723a9e098794b2f7ac3fb1db2d8584500c91fc57 |
| S-B | doi:10.0000/synthetic.b | 700f8d265eecbb05eced3cfe3f339145bdf3992eac56e46ca428d5801e0c93e4 | unavailable |

## Claims and conflicts

- Comparison `N1`: nearest=S-B/P-B1; comparability=comparable
- `C1` (inference): areas=['conflict', 'prior_work']; roles={'supports': 1, 'contradicts': 1}; verified_support=True
- `C2` (inference): areas=['feasibility']; roles={'supports': 2}; verified_support=True
- `C3` (unknown): areas=['research_gap']; roles={'context': 1}; verified_support=False
- `C4` (inference): areas=['novelty']; roles={'supports': 1}; verified_support=True
- Conflict `C1`: adjudicated=True

## Errors

- None

## Warnings

- None

Machine validation does not establish semantic support or global novelty.
