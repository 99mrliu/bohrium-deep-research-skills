# Graph schema and validation rules

## 1. Top-level object

`graph.json` is a UTF-8 JSON object with these fields:

| Field | Required content |
|---|---|
| `schema_version` | `1.0` |
| `case_id` | Exact match to `case.json` and `result.json` |
| `synthetic` | Boolean; must be true for a synthetic case |
| `semantic_method` | States that judgments are agent-authored, not automated entailment |
| `claims` | Non-empty array of atomic manuscript claims |
| `sources` | Array of source identity, version, snapshot, URL, retrieval, and extraction records |
| `evidence` | Array of exact source-text quotations |
| `assessments` | Non-empty array of claim–source citation assessments |
| `facet_reviews` | Six required review facets |
| `argument_links` | Optional explicit premise/conclusion relations |
| `citation_map` | Optional explicit local-label → source-ID map; targets must exist and source aliases must remain globally unique |

IDs are local, stable identifiers. They must be unique within their own array. References are by ID, never by array position.

## 2. Atomic claims

Each claim contains:

- `claim_id`, `text`, `claim_type`, `rationale_for_inclusion`;
- `manuscript_locator`: at least `material_id`; `line_start` is checked when supplied, and `start_offset`-only locators derive citation context from the exact claim occurrence;
- `citation_markers`: explicit local reference labels (string or list). Each must occur in the located manuscript line or declared line range, resolve to exactly one source through `source_id`/`citation_label` or top-level `citation_map`, and have a claim–source assessment.
- optional `numeric_checks`: agent-declared numeric comparisons mechanically recomputed by `compare_numbers`; each check requires `evidence_id` tied to a source assessed for the same claim. A quantitative claim without checks should carry a concrete `numeric_review_note` or receive a warning.

`text` is an exact substring of the manuscript extraction. When the same text occurs more than once, the locator must select exactly one occurrence with offsets. An atomic claim expresses one proposition with one principal modality. Split combinations such as “the intervention improved X and therefore should be standard care.”

## 3. Sources and provenance

Each source contains:

```json
{
  "source_id": "S1",
  "title": "Source title",
  "url": "https://example.org/item",
  "retrieval_date": "2026-12-06",
  "existence_status": "verified",
  "identity_version_status": "verified",
  "version_or_retraction_status": "current",
  "full_text_status": "available",
  "snapshot": {"path": "snapshots/S1.txt", "sha256": "64 lowercase hexadecimal characters"},
  "extracted_text_path": "extracted/S1.txt",
  "version_details": "Agent-checked identity/version statement",
  "retraction_check": {
    "status": "not_retracted",
    "checked_at": "2026-12-06",
    "details": "Method and scope of the check"
  }
}
```

All snapshot and extraction paths resolve inside the work directory. Absolute paths outside it and traversal paths are rejected. `verified` existence requires an actual snapshot whose SHA256 matches. `available` or `abstract_only` text requires an actual extraction. An external source requires an absolute HTTP(S) URL; a supplied local artifact without a URL instead requires `local_identifier`. Record the actual acquisition/retrieval date and explain its meaning when only local acquisition is known.

The source statuses answer different questions:

- existence: is there a concrete source artifact?
- identity/version: is the artifact the cited object and a known version?
- semantic support: does its content support this particular atomic claim?

Do not collapse these into a single “valid reference” flag.

When identity is `verified`, `identity_evidence` is required with `status: "match"`, `method`, `observed_identifier`, `expected_identifier`, and non-placeholder `matched_fields`. Concrete `version_details` are also required. DOI/PMID/PMCID values present on both sides must agree. Snapshot metadata and extraction path must equal those of the material carrying that `source_id`; copying another source's snapshot is rejected. Every source declared by `case.json` must remain in the graph even when it is not used to support a claim.

## 4. Evidence

Each evidence item contains:

- `evidence_id`, `source_id`, `extracted_text_path`;
- `quote`: non-empty exact substring of the referenced extracted text;
- `locator`: requires `line_start` or zero-based `start_offset`; optional `end_offset` is exclusive and must equal start + quote length, and optional `line_end` must contain the final quote character. All supplied fields must identify the same occurrence;
- `relevance`: agent-written explanation of what the passage establishes and its limits;
- optional `evidence_role`, such as `primary_result`, `methods`, `limitations`, or `version_notice`.

Validation uses exact substring positions and requires the supplied locator to select exactly one occurrence. It does not accept a quote because the source starts with similar words, because a normalized/fuzzy match is close, or because the source title looks relevant. When text is unavailable, an `indeterminate` assessment can have no evidence; all other verdicts require substantive full-text or abstract evidence. For `abstract_only`, the assessment also needs `evidence_scope_note`, `confidence=medium|low`, and an open result uncertainty identifying the assessment.

## 5. Citation assessments and six dimensions

An assessment has `assessment_id`, `claim_id`, `source_id`, `evidence_ids`, `support_relation`, `semantic_rationale`, `verdict`, and `dimensions`. An indeterminate assessment also has `indeterminate_reason`.

The dimensions object contains exactly these keys:

- `population`
- `intervention_or_exposure`
- `comparator`
- `outcome`
- `time_or_condition`
- `modality_certainty`

Every dimension value has `claim`, `source`, `match`, and `rationale`. Allowed matches are `aligned`, `partial`, `mismatch`, `not_reported`, `not_applicable`, and `not_assessable`.

`not_applicable` means the claim genuinely has no corresponding component, not that the source omitted it. `not_reported` means the component matters but the full source does not report it. `not_assessable` means the available material cannot resolve the comparison.

### Verdict gates

For `supported`, `partially_supported`, and `unsupported`, all of these must hold:

1. source existence is verified;
2. source identity/version is verified;
3. version/retraction status is current or corrected;
4. full text is available, or an abstract directly and completely supports the bounded judgment with the additional abstract-scope safeguards;
5. at least one exact evidence item is bound to that source.

Additional constraints:

| Verdict | Relation and dimensional constraints |
|---|---|
| `supported` | `supports`; every dimension aligned/not_applicable, at least one aligned |
| `partially_supported` | `mixed`; at least one aligned and at least one partial/mismatch/not_reported/not_assessable |
| `unsupported` | `contradicts` or `irrelevant`; contradiction includes at least one mismatch |
| `indeterminate` | Specific reason required; mandatory if a gate is unresolved |

The validator does not infer a verdict from keywords or dimension labels. It only rejects inconsistent or reliability-violating agent declarations.

### Numeric consistency records

Each `numeric_checks` item requires `check_id`, `claim_value`, `source_value`, concrete `unit`, `comparison`, `status` (`consistent`, `inconsistent`, or `not_comparable`), and `evidence_id`. The evidence must exist and belong to a source assessed for the same claim. Supported comparisons are `equal`, `not_equal`, `greater_than`, `less_than`, `within_tolerance`, and `approximately_equal`; tolerance is a nonnegative number or `{abs, rel}`. Percent-marked values and fraction values are normalized only under explicit `percent`/`fraction` units. Recomputed disagreement with declared status is a QC error. An inconsistent check requires a linked finding or open uncertainty and blocks `supported` for that claim; `not_comparable` also blocks `supported`. `result.numeric_consistency_audit` and the report preserve the declared values, comparison, evidence ID, and recomputed boolean. Numeric agreement is not semantic support.

## 6. Six facet reviews

`facet_reviews` must include each of `fact_checking`, `citation_support`, `methods_design`, `statistical_reporting`, `argument_chain`, and `academic_integrity` once. Each review contains `facet`, `status` (`issue_found`, `no_issue_found`, or `not_assessable`), `summary`, `claim_ids`, and optional `recommendations`.

## 7. Findings, coverage, and no-issue outcomes

Each result finding requires `finding_id` (or `id`), a challenge facet, `issue_type` (`factual_error`, `insufficient_evidence`, `normative_issue`, or `advisory`), `severity` (`critical`, `major`, `minor`, or `advisory`), a finding statement, a specific recommendation, and nonempty `affected_ids`. Every affected ID must resolve to a claim, evidence item, source, or citation assessment in the graph. This keeps the original wording and evidence reachable without duplicating long quotes in the result.

`coverage` is projected from the six facet reviews. `not_assessable` creates an unchecked item and a partial result. A completed review with no defects may legitimately emit `findings: []`; nonempty findings are not a QC requirement. However, `issue_found` requires at least one finding in that facet, and `no_issue_found` must not coexist with a finding in that facet.

The validator adds `result.finding_backlinks`, expanding each finding's `affected_ids` into claim text/locators, exact evidence quote/locators, source snapshot metadata, and assessment references. The report renders these backlinks so a reviewer can reproduce the issue without guessing array positions.

## 8. Dynamic result contract

Every key in `case.output_contract` is copied into `result.json`. A specification can declare `type`, `required`, and `default`. Preparation uses declared defaults where present, then array/object/boolean/scalar defaults. Missing scalar values remain null instead of receiving invented content.

The validator checks required-field presence after mechanically projecting graph `sources` and `assessments`; required arrays may be empty, while required scalar/object fields must be nonempty. Additional case-specific fields are preserved and validated the same way; the implementation is not limited to the synthetic example's keys.

## 9. Outputs and failure behavior

`validate_graph.py` always attempts to leave human-readable `report.md` and machine-readable `qc.json`. `qc_status=pass` corresponds to exit 0; graph/result validation failure corresponds to exit 1; load failure corresponds to exit 2. `result.status` remains partial or blocked on failure. A pass concerns mechanical validity and exact evidence presence, not independent proof of semantic truth.
