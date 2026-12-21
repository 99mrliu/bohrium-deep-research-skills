---
name: nano-reading-composer
description: Assemble agent-authored, evidence-linked scientific assertions from actual supplied papers into deterministic standards-shaped Nanopublications, TriG, JSON-LD, and an accessible offline HTML reading view. Use for downstream semantic packaging, source/evidence completeness checks, machine export, and readable review; not for evidence retrieval or automated claim verdicts.
---

# Nano Reading Composer

## Scope and non-scope

Use this Skill **after reading the actual supplied material**. The agent authors a canonical semantic packet; the bundled Python 3 standard-library script validates and deterministically exports it. The script does not retrieve papers, extract evidence, infer missing bibliographic metadata, decide whether a scientific claim is true, sign a nanopublication, mint a Trusty URI, or perform full RDF reasoning.

The outputs use the standard Nanopublication `np:Nanopublication`, `np:hasAssertion`, `np:hasProvenance`, and `np:hasPublicationInfo` links, PROV provenance, and Dublin Core source metadata. The `nrc:` vocabulary is explicitly local and non-resolvable; it is not represented as a community standard.

## Production workflow (required paths)

The evaluator installs this Skill at `/skills/weekly-skill`. Work only in `/app/work`; write final artifacts to `/app/output`.

### 1. Read inputs and checkpoint immediately

Read `/input/task.md`, `/input/case.json`, its **dynamic** `output_contract`, and the actual supplied material inventory. Do not assume a paper's topic, metadata, or content from labels. Run:

```bash
python3 /skills/weekly-skill/scripts/nano_compose.py bootstrap \
  --case /input/case.json \
  --task /input/task.md \
  --source-root /input \
  --work-dir /app/work \
  --output-dir /app/output
```

This writes `/app/output/result.json` early with `case_id`, all recognized declared contract paths, honest `partial` status, sources/hashes, uncertainty, errors, and change records. It also writes `/app/work/source_inventory.json`. Do not delete this checkpoint before a replacement is ready.

### 2. Read the paper and author the semantic packet

Use the runtime's available PDF/text/render/OCR tools as appropriate. Read actual text and inspect tables/figures when relevant; a file inventory is not paper comprehension. If a PDF has no usable text layer, report that limitation and use available OCR/rendering rather than inventing content.

Copy `/skills/weekly-skill/examples/synthetic_packet.json` only as a **schema example**, never as case content. Author `/app/work/packet.json` from the current paper using `/skills/weekly-skill/references/packet-spec.md` and the closed `/skills/weekly-skill/references/predicate_map.json`.

Before assertions, populate `publication.created_at` with the actual packet-authoring RFC3339 time and an honest `publication.agent_label` (use a generic reading-agent role if the model identity is unavailable). Populate `nodes` with a source-grounded human label for every local subject/object key. These fields are fingerprinted; do not substitute paper authors/year for Nanopublication creator/time.

For every assertion:

- Express one independently assessable subject–predicate–object fact. Split conjunctions, lists, and distinct causes/effects. Classify `kind` as measurement, comparison, association, causal interpretation, method, limitation, purpose, or other, and record a concrete `atomicity_note`. Preserve population, comparator, direction, units, conditions, time frame, and modality in `qualifiers`; these become structured assertion-graph nodes, not merely prose.
- Bind the smallest sufficient exact quote and explain that choice in each evidence item's `minimality_note`. Give page/section/paragraph/sentence, table, figure, field, formula, line, or fragment locators that let a reviewer return to the original. Use multiple evidence items only when jointly necessary.
- Mark `support` as `direct` or `inferred`. An inferred assertion requires `inference_note`; never disguise inference as direct quotation.
- Use only a predicate alias in the controlled map. If no predicate fits, narrow/reframe the assertion or leave it as an uncertainty; do not silently invent a URI.
- Transcribe real source title, authors, year, version, DOI, and URL only when actually present. Omit unknown optional fields and explain in `metadata_notes`/`uncertainty`; **never fabricate a DOI, author, year, affiliation, or identifier**.
- Copy the actual file's SHA-256 from `source_inventory.json`. `path` is relative to `/input`. For UTF-8 sources, quotes must be exact substrings; for binary PDFs, the agent remains responsible for exact transcription and location.
- Give a qualitative reading-confidence basis, not an automated probability or truth verdict. Record missing data, conflicts, ambiguous entities, and inaccessible figures as uncertainty.

For task-specific dynamic output fields, put their actual answers in `packet.contract_values` using the exact declared path (including dotted nested paths). Standard generated fields are populated automatically. An unfilled required field stays explicitly `null`, produces a warning, and keeps status `partial`.

### 3. Assemble and export

```bash
python3 /skills/weekly-skill/scripts/nano_compose.py compose \
  --case /input/case.json \
  --task /input/task.md \
  --source-root /input \
  --work-dir /app/work \
  --packet /app/work/packet.json \
  --output-dir /app/output
```

`compose` checkpoints again, rejects invalid packets with nonzero exit status, and otherwise writes:

- `/app/output/result.json`: preserved `case_id`, generated assertions with local keys and human labels, graph links, real source metadata, dynamic contract coverage, status, uncertainty, errors/warnings, artifacts, and deterministic `change_records`.
- `/app/output/nanopublications.trig.txt`: one Nanopublication per assertion; each has a head plus separate assertion, provenance, and publication-info named graphs.
- `/app/output/nanopublications.json`: equivalent JSON-LD 1.1 named graphs.
- `/app/output/reading.html`: self-contained UTF-8 offline view with inline CSS, skip link, assertion index, accessible headings/lists/definitions, quotes, locations, sources, confidence, and uncertainty. It has no scripts, web fonts, CDN, or external resource dependency.
- `/app/output/checks.json`: explicit structural check outcomes and scope.

Local URNs have the form `urn:nrc:local:<packet-content-sha256>:...`. They are stable for identical semantic packet content, explicitly **non-resolvable**, and **NOT Trusty URIs**. No network lookup, signature, timestamp, random identifier, or current-time value enters the artifacts.

### 4. Independently recheck and inspect

```bash
python3 /skills/weekly-skill/scripts/nano_compose.py check \
  --case /input/case.json \
  --task /input/task.md \
  --source-root /input \
  --work-dir /app/work \
  --packet /app/work/packet.json \
  --output-dir /app/output
```

Inspect the actual HTML and machine exports, not only the exit code. Confirm the requested claims are covered, each quote supports its narrow assertion, subjects and relation directions are correct, and unknown metadata remains absent. Open `reading.html` offline when browser tooling is available. Fix the packet and rerun both commands after any correction.

The checks cover graph cardinality/head links, assertion-graph derivation in Provenance, structured qualifiers, publication time/agent, subject–predicate–object preservation, human labels, duplicate IDs, source hashes and evidence fields, exact quotes for UTF-8 sources, dynamic contract paths and basic types, `case_id`, artifact existence, deterministic in-memory regeneration, and basic offline HTML structure. They do **not** prove scientific semantic correctness, atomicity/minimality beyond the recorded review and conservative lint, complete paper coverage, full TriG/JSON-LD conformance with an external parser, or RDF logical consistency.

### 5. Partial, unable-to-determine, and error behavior

- Missing optional metadata: omit it and explain; this alone is not failure.
- Unsupported assertion: remove it from factual assertions and record the gap in uncertainty or a task-specific answer field. Never create a claim-verdict automation layer.
- Unreadable/missing source, conflicting passages, missing figure/text layer, or unmapped required contract field: keep available verified outputs, use `partial`, identify the exact handoff location, and do not fill gaps by guessing.
- Invalid packet (missing evidence/location/source/publication/node label, compound independent clauses, quote mismatch in UTF-8 material, hash mismatch, duplicate ID, unsafe value, protected contract override, or unmapped predicate): `compose` exits nonzero, removes stale TriG/JSON-LD/HTML, and preserves an `error` `result.json` plus `checks.json` without presenting rejected assertions as output. A post-export check failure also downgrades `result.json` to `error`.
- Unexpected runtime failure: the command makes a best-effort honest error checkpoint. Do not claim success from file existence alone.

## Executable synthetic example

From the Skill root, see `examples/README.md`. The example uses an explicitly synthetic source, 20 distinct assertions, no official answers, no invented bibliographic metadata, and no benchmark scores. Generated example artifacts are included for inspection and can be recreated with Python 3 alone.

Run the additional failure/export suite with:

```bash
python3 -B scripts/run_regression.py
```

It covers the previously accepted compound statement, legitimate coordinated entities, graph placement, qualifiers, publication metadata, hostile contract overrides, invalid locators/inference notes, CRLF quote fidelity, dynamic types, stale-artifact cleanup, and deterministic readable exports. Actual local results are in `examples/regression-report.json`.

## Maintenance

Version: 1.1.0. No installation or third-party package is required. Extend the closed predicate mapping deliberately and review its datatype/object expectations; do not silently broaden it during a case. Keep scientific reading in the agent-authored packet and deterministic serialization in the script so changes remain reviewable.
