# Evidence explorer — SYNTHETIC-RENDER-001

> Generated from local JSON by the offline renderer. This is not a remote coverage or novelty claim.

**Input mode:** `merged`. **Identity policy:** upstream merged identities are displayed as supplied; identity was not recomputed.

**Counts:** total 3; include 1; exclude 1; pending 1.

HTML deep links use the corresponding `evidence_explorer.html#E###` anchors. QC failures remain visible below.

## Evidence cards

### E001 — Synthetic evidence rendering study alpha

[HTML deep link](evidence_explorer.html#E001) · **Decision: INCLUDE** · **Identity: merged\_input** · **Deduplication: upstream\_merged\_identity\_accepted\_not\_recomputed**

- **Screening reason:** Synthetic example: title and supplied abstract surrogate match the rendering topic.
- **Relevance basis:** Synthetic example: explicitly concerns traceable evidence displays.
- **Authors:** A. Synthetic
- **Year / venue:** 2025 / Synthetic Journal
- **Identifiers:** \{"doi": "10.0000/synthetic.alpha"\}
- **Record key / fingerprint:** b14ec44d3c6f1703f76be1d5d88abc0b5fb580d8f1a68843a0eb3a09cbc036bb / b14ec44d3c6f1703f76be1d5d88abc0b5fb580d8f1a68843a0eb3a09cbc036bb
- **Annotation:** index ; source none
- **Process extensions:** \{"change\_records": \[\{"action": "screening-update", "iteration": 2\}\], "citation\_edges": \[\{"from\_identity\_id": "syn-work-001", "to\_identity\_id": "syn-work-002"\}\], "conflicts": \[\], "import\_status": "imported-at-iteration-1", "ranking": \{"basis": "synthetic input order metadata", "iteration": 2, "rank": 1\}, "reference\_assertions": \[\{"assertion\_id": "syn-assert-001", "evidence\_id": "E002", "status": "supplied"\}\], "references": \[\{"evidence\_id": "E002", "identity\_id": "syn-work-002", "relation": "synthetic-reference"\}\], "score": \{"synthetic\_upstream\_score": 0.5\}, "screening\_history": \[\{"decision": "pending", "iteration": 1\}, \{"decision": "include", "iteration": 2\}\]\}
- **Source / query / raw locator:**
  - Source **crossref** (registered); query **q-cr** (registered): synthetic evidence rendering; raw crossref.json\#/message/items/0 (verified).
  - Source **europepmc** (registered); query **q-epmc** (registered): synthetic evidence rendering; raw europepmc.json\#/resultList/result/1 (verified).
- **QC issues:** none at card level.

### E002 — Synthetic unrelated laboratory methods record

[HTML deep link](evidence_explorer.html#E002) · **Decision: EXCLUDE** · **Identity: merged\_input** · **Deduplication: upstream\_merged\_identity\_accepted\_not\_recomputed**

- **Screening reason:** Synthetic annotation: exclude because the supplied metadata describe an unrelated methods record.
- **Relevance basis:** Synthetic annotation: no supplied evidence connects this record to evidence rendering.
- **Authors:** B. Example
- **Year / venue:** 2024 / Synthetic Methods
- **Identifiers:** \{"pmid": "SYNTHETIC-002"\}
- **Record key / fingerprint:** c1730e23237983d6bcbc56e3c22779f4faa35e17b52975c9be3af3126d6eec25 / c1730e23237983d6bcbc56e3c22779f4faa35e17b52975c9be3af3126d6eec25
- **Annotation:** index 0; source annotations.json
- **Process extensions:** \{\}
- **Source / query / raw locator:**
  - Source **europepmc** (registered); query **q-epmc** (registered): synthetic evidence rendering; raw europepmc.json\#/resultList/result/0 (verified).
- **QC issues:** none at card level.

### E003 — Synthetic publisher-only evidence note

[HTML deep link](evidence_explorer.html#E003) · **Decision: PENDING** · **Identity: merged\_input** · **Deduplication: upstream\_merged\_identity\_accepted\_not\_recomputed**

- **Screening reason:** Pending: no screening decision was supplied; manual review is required.
- **Relevance basis:** MISSING — no relevance rationale supplied.
- **Authors:** C. Example
- **Year / venue:** 2026 / Synthetic Publisher
- **Identifiers:** \{\}
- **Record key / fingerprint:** dcd2c661642db982a09edd32715f4981bd8285d9887cdd9cf437963e15df6ada / dcd2c661642db982a09edd32715f4981bd8285d9887cdd9cf437963e15df6ada
- **Annotation:** index ; source none
- **Process extensions:** \{\}
- **Source / query / raw locator:**
  - Source **publisher** (registered); query **q-pub** (registered): synthetic evidence rendering; raw publisher.json\#/records/0 (verified).
- **QC issues:** missing\_screening\_reason: Screening reason was not supplied.; missing\_relevance\_rationale: Relevance rationale was not supplied.

## Process ledger

**Active materials:** \["merged.json"\]

**Material selection:** \{"policy": "Only explicitly selected materials contribute cards; other snapshots remain available for QC.", "requested": \["merged.json"\], "status": "explicit"\}

### reference_graph

\[\{"file": "merged.json", "json\_pointer": "/reference\_graph", "value": \{"edges": \[\{"from\_identity\_id": "syn-work-001", "relation": "synthetic-reference", "to\_identity\_id": "syn-work-002"\}\], "nodes": \[\{"evidence\_id": "E001", "identity\_id": "syn-work-001"\}, \{"evidence\_id": "E002", "identity\_id": "syn-work-002"\}\], "synthetic": true\}\}\]

### query_ledger

\[\{"file": "merged.json", "json\_pointer": "/query\_ledger", "value": \[\{"iteration": 1, "query\_id": "q-cr", "source\_id": "crossref", "status": "imported"\}, \{"iteration": 2, "query\_id": "q-epmc", "source\_id": "europepmc", "status": "imported"\}, \{"iteration": 2, "query\_id": "q-pub", "source\_id": "publisher", "status": "imported"\}\]\}\]

### iterations

\[\{"file": "merged.json", "json\_pointer": "/iterations", "value": \[\{"iteration": 1, "operation": "initial-import", "record\_count": 2\}, \{"iteration": 2, "operation": "incremental-import", "record\_count": 1\}\]\}, \{"file": "merged.json", "json\_pointer": "/incremental", "value": \{"baseline": "iteration-1", "change\_records": \[\{"action": "add", "evidence\_id": "E003", "iteration": 2, "sequence": 1\}\], "current": "iteration-2"\}\}\]

### quality_states

\[\{"file": "merged.json", "json\_pointer": "/quality\_state", "value": \{"status": "locally-reviewed", "synthetic": true\}\}\]

### import_states

\[\{"file": "merged.json", "json\_pointer": "/import\_state", "value": \{"imported\_occurrences": 3, "status": "complete", "synthetic": true\}\}\]

### Raw locators

\[\{"evidence\_id": "E001", "identity\_id": "syn-work-001", "locator\_status": "verified", "query\_id": "q-cr", "raw\_locator": \{"file": "crossref.json", "json\_pointer": "/message/items/0"\}, "record\_key": "b14ec44d3c6f1703f76be1d5d88abc0b5fb580d8f1a68843a0eb3a09cbc036bb", "source\_id": "crossref"\}, \{"evidence\_id": "E001", "identity\_id": "syn-work-001", "locator\_status": "verified", "query\_id": "q-epmc", "raw\_locator": \{"file": "europepmc.json", "json\_pointer": "/resultList/result/1"\}, "record\_key": "b14ec44d3c6f1703f76be1d5d88abc0b5fb580d8f1a68843a0eb3a09cbc036bb", "source\_id": "europepmc"\}, \{"evidence\_id": "E002", "identity\_id": "syn-work-002", "locator\_status": "verified", "query\_id": "q-epmc", "raw\_locator": \{"file": "europepmc.json", "json\_pointer": "/resultList/result/0"\}, "record\_key": "c1730e23237983d6bcbc56e3c22779f4faa35e17b52975c9be3af3126d6eec25", "source\_id": "europepmc"\}, \{"evidence\_id": "E003", "identity\_id": "syn-work-003", "locator\_status": "verified", "query\_id": "q-pub", "raw\_locator": \{"file": "publisher.json", "json\_pointer": "/records/0"\}, "record\_key": "dcd2c661642db982a09edd32715f4981bd8285d9887cdd9cf437963e15df6ada", "source\_id": "publisher"\}\]

Links and identity are not inferred from titles, DOIs, citations or process ordering.

## QC summary

Total QC issues: 2.

- **WARNING `missing\_screening\_reason`** (E003): Screening reason was not supplied.
- **WARNING `missing\_relevance\_rationale`** (E003): Relevance rationale was not supplied.
