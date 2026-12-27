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

For every assertion:

- Express one independently assessable subject–predicate–object fact. Split conjunctions, lists, and distinct causes/effects. Preserve population, comparator, direction, units, conditions, time frame, and modality in the `qualifiers` object and uncertainty notes rather than broadening a claim.
- When available, add `kind` and a short `atomicity_note`. These are review records, not proof of atomicity. If omitted, the exporter records a deterministic inferred kind and an explicit completeness note instead of rejecting the packet.
- Bind the smallest sufficient exact quote. Give page/section/paragraph/sentence, table, figure, field, formula, line, or fragment locators that let a reviewer return to the original. Use multiple evidence items only when jointly necessary.
- When available, add an evidence-level `minimality_note` explaining why the excerpt is sufficient. It remains optional so a valid legacy packet is not blocked.
- Mark `support` as `direct` or `inferred`. An inferred assertion requires `inference_note`; never disguise inference as direct quotation.
- Use only a predicate alias in the controlled map. If no predicate fits, narrow/reframe the assertion or leave it as an uncertainty; do not silently invent a URI.
- Transcribe real source title, authors, year, version, DOI, and URL only when actually present. Omit unknown optional fields and explain in `metadata_notes`/`uncertainty`; **never fabricate a DOI, author, year, affiliation, or identifier**.
- Copy the actual file's SHA-256 from `source_inventory.json`. `path` is relative to `/input`. For UTF-8 sources, quotes must be exact substrings; for binary PDFs, the agent remains responsible for exact transcription and location.
- Give a qualitative reading-confidence basis, not an automated probability or truth verdict. Record missing data, conflicts, ambiguous entities, and inaccessible figures as uncertainty.

Optional readability metadata is strongly recommended but never required for backward compatibility:

- `publication.created_at`: actual packet-authoring RFC3339 time; `publication.agent_label`: honest reading-agent role; optional `publication.model_identity`. If absent, PublicationInfo explicitly says “not supplied; omitted rather than fabricated” and never invents a timestamp or agent.
- `nodes`: map each local entity key to `{"label": "...", "description": "..."}`. If a label is absent, the exporter derives a clearly marked human-readable label from the local key.

The exporter also records source metadata completeness (required title/path/hash plus which optional bibliographic fields were supplied or not supplied) and PublicationInfo metadata status. Missing optional source fields and missing publication values remain explicitly absent rather than fabricated.

After drafting the packet, run the non-blocking review command:

```bash
python3 /skills/weekly-skill/scripts/nano_compose.py review \
  --case /input/case.json --task /input/task.md --source-root /input \
  --work-dir /app/work --packet /app/work/packet.json --output-dir /app/output
```

The separate `review` subcommand writes a diagnostic `quality-review.json`; `compose` keeps the same review inside `result.json` and HTML and prints actionable candidates for compound statements (including coordinated clauses without a comma), duplicate triples, statement/triple numeric mismatches, long evidence excerpts, missing atomicity/minimality notes, and incomplete publication metadata. Fix true issues in the packet; the command does not decide scientific truth and does not reject a packet merely because a heuristic fired.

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

- `/app/output/result.json`: preserved `case_id`, generated assertions and graph links, real source metadata, dynamic contract coverage, status, uncertainty, errors/warnings, artifacts, and deterministic `change_records`.
- `/app/output/nanopublications.trig.txt`: one Nanopublication per assertion; each has a head plus separate assertion, provenance, and publication-info named graphs.
- `/app/output/nanopublications.json`: equivalent JSON-LD 1.1 named graphs.
- `/app/output/reading.html`: self-contained UTF-8 offline view with inline CSS, skip link, assertion index, accessible headings/lists/definitions, quotes, locations, sources, confidence, and uncertainty. It has no scripts, web fonts, CDN, or external resource dependency.
- `/app/output/checks.json`: explicit structural check outcomes and scope.

`result.json` and the HTML view include the full quality review. Assertion graphs contain structured qualifier nodes and a compact review summary; Provenance links the assertion graph to evidence with `prov:wasDerivedFrom` and records source metadata completeness; PublicationInfo records generation activity plus explicit time/agent values, an explicit metadata status, or explicit missing-value status. TriG uses readable prefixes and component comments; JSON-LD uses the same compact prefix context.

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

The checks cover graph cardinality/head links, subject–predicate–object preservation, assertion-graph provenance derivation, structured qualifiers, human labels, PublicationInfo completeness or explicit missing-value status, exported quality review, duplicate IDs, source hashes and evidence fields, exact quotes for UTF-8 sources, nested dynamic contract paths/types, `case_id`, artifact existence, deterministic in-memory regeneration, and basic offline HTML structure. They do **not** prove scientific semantic correctness, atomicity/minimality beyond the recorded review, complete paper coverage, full TriG/JSON-LD conformance with an external parser, or RDF logical consistency.

### 5. Partial, unable-to-determine, and error behavior

- Missing optional metadata: omit it and explain; this alone is not failure.
- Unsupported assertion: remove it from factual assertions and record the gap in uncertainty or a task-specific answer field. Never create a claim-verdict automation layer.
- Unreadable/missing source, conflicting passages, missing figure/text layer, or unmapped required contract field: keep available verified outputs, use `partial`, identify the exact handoff location, and do not fill gaps by guessing.
- Invalid packet (missing evidence/location/source, quote mismatch in UTF-8 material, hash mismatch, duplicate ID, unsafe value, or unmapped predicate): `compose` exits nonzero and preserves an `error` `result.json` plus `checks.json` without presenting rejected assertions as output.
- Unexpected runtime failure: the command makes a best-effort honest error checkpoint. Do not claim success from file existence alone.

## Executable synthetic example

From the Skill root, see `examples/README.md`. The example uses an explicitly synthetic source, 20 distinct assertions, no official answers, no invented bibliographic metadata, and no benchmark scores. Generated example artifacts are intentionally not bundled; recreate them in a separate writable directory with Python 3 alone.

Run the failure/export/backward-compatibility suite with:

```bash
python3 -B scripts/run_regression.py
```

It covers legacy packets without the new optional fields, compound-statement review without hard rejection, legitimate coordinated entities, numeric statement/triple consistency review, graph placement, qualifiers, publication time/agent or explicit absence, source/publication metadata completeness, hostile contract overrides, locator/inference-note types, CRLF quote fidelity, nested contract types, stale-artifact cleanup, deterministic readable exports, the `review` command, duplicate detection, source metadata, and HTML escaping. It prints its report to stdout and never writes into the submitted tree.

## Maintenance

Version: 1.2.1. No installation or third-party package is required. This revision is backward compatible with the 73-point baseline packet shape: new review/readability fields are optional, heuristic findings are non-blocking, and unknown publication/source metadata is explicitly marked rather than fabricated. Extend the closed predicate mapping deliberately and review its datatype/object expectations; do not silently broaden it during a case. Keep scientific reading in the agent-authored packet and deterministic serialization in the script so changes remain reviewable.
