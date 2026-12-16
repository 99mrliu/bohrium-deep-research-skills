# Evidence explorer — SYNTHETIC-MISSING-PROVENANCE-001

> Generated from local JSON by the offline renderer. This is not a remote coverage or novelty claim.

**Input mode:** `candidates\_unmerged`. **Identity policy:** no merged identities were supplied or selected; occurrences are not deduplicated.

**Counts:** total 2; include 1; exclude 0; pending 1.

HTML deep links use the corresponding `evidence_explorer.html#E###` anchors. QC failures remain visible below.

## Evidence cards

### E001 — Synthetic candidate with traceable provenance

[HTML deep link](evidence_explorer.html#E001) · **Decision: PENDING** · **Identity: unmerged\_input** · **Deduplication: not\_performed\_no\_merged\_identity**

- **Screening reason:** Pending: no screening decision was supplied; manual review is required.
- **Relevance basis:** MISSING — no relevance rationale supplied.
- **Authors:** unknown
- **Year / venue:** unknown / unknown
- **Identifiers:** \{\}
- **Record key / fingerprint:** d1db4d5bcf8cbdad6a477a566ee08bdbc757a5ee336d1fc166bcff4bca5d72ba / d1db4d5bcf8cbdad6a477a566ee08bdbc757a5ee336d1fc166bcff4bca5d72ba
- **Annotation:** index ; source none
- **Process extensions:** \{\}
- **Source / query / raw locator:**
  - Source **crossref** (registered); query **q-cr** (registered): synthetic missing provenance; raw crossref.json\#/message/items/0 (verified).
- **QC issues:** missing\_screening\_reason: Screening reason was not supplied.; missing\_relevance\_rationale: Relevance rationale was not supplied.

### E002 — Synthetic candidate missing all provenance

[HTML deep link](evidence_explorer.html#E002) · **Decision: INCLUDE** · **Identity: unmerged\_input** · **Deduplication: not\_performed\_no\_merged\_identity**

- **Screening reason:** Synthetic example decision supplied to isolate the missing-provenance failure.
- **Relevance basis:** Synthetic example relevance supplied; source, query and raw locator are deliberately absent.
- **Authors:** unknown
- **Year / venue:** unknown / unknown
- **Identifiers:** \{\}
- **Record key / fingerprint:** eb8f4868d6d027e79cb29670382e02ec7c47f276641e8cfae2a9c2b8e3314a44 / eb8f4868d6d027e79cb29670382e02ec7c47f276641e8cfae2a9c2b8e3314a44
- **Annotation:** index ; source none
- **Process extensions:** \{\}
- **Source / query / raw locator:**
  - MISSING — no provenance supplied.
- **QC issues:** missing\_provenance: No source/query/raw locator provenance was supplied.

## Process ledger

**Active materials:** \["candidates.json"\]

**Material selection:** \{"status": "implicit\_single\_or\_raw"\}

### reference_graph

\[\]

### query_ledger

\[\]

### iterations

\[\]

### quality_states

\[\]

### import_states

\[\]

### Raw locators

\[\{"evidence\_id": "E001", "identity\_id": null, "locator\_status": "verified", "query\_id": "q-cr", "raw\_locator": \{"file": "crossref.json", "json\_pointer": "/message/items/0"\}, "record\_key": "d1db4d5bcf8cbdad6a477a566ee08bdbc757a5ee336d1fc166bcff4bca5d72ba", "source\_id": "crossref"\}\]

Links and identity are not inferred from titles, DOIs, citations or process ordering.

## QC summary

Total QC issues: 5.

- **WARNING `merged\_identity\_absent`** (global): No merged identities were supplied. Cards represent unmerged occurrences; no deduplication was performed.
- **WARNING `missing\_screening\_reason`** (E001): Screening reason was not supplied.
- **WARNING `missing\_relevance\_rationale`** (E001): Relevance rationale was not supplied.
- **ERROR `missing\_provenance`** (E002): No source/query/raw locator provenance was supplied.
- **ERROR `contract\_field\_partial`** (global): Contract field 'evidence\_cards' is only partially resolved because evidence QC failed.
