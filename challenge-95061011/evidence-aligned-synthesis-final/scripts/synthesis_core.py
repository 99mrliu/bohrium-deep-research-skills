#!/usr/bin/env python3
"""Evidence-linked cross-document alignment and consensus synthesis.

The agent supplies semantic claims and explanations. This module validates their
exact source links, computes conservative consensus classes, and renders auditable
reports. It never infers a scientific claim from numeric coincidence.
"""
from __future__ import annotations

import copy
import json
from collections import Counter
from typing import Any, Dict, List, Mapping, Sequence

from estimand_core import (
    DIMENSIONS, NOT_REPORTED, SchemaError, is_unknown, stratum_components, unknown_paths,
)

POLARITIES = {"supports", "opposes", "mixed", "not_reported"}
DIRECTIONS = {"increase", "decrease", "no_change", "mixed", "not_reported"}
STRENGTHS = {"quantitative", "qualitative", "mixed", "not_reported"}
EXPLANATION_CATEGORIES = {
    "sample", "dataset", "method", "condition", "metric", "budget", "unresolved", "other",
}
EXPLANATION_STATUSES = {"supported", "plausible", "unresolved"}
CORE_FIELD_PATHS = (
    "outcome", "metric.name", "metric.definition", "population", "material", "pollutant",
    "intervention", "condition", "budget", "time", "unit", "scale", "estimate.value",
    "estimate.unit", "estimate.direction",
)


def _require_mapping(value: Any, label: str, keys: Sequence[str]) -> None:
    if not isinstance(value, Mapping):
        raise SchemaError(f"{label} must be an object")
    for key in keys:
        if key not in value:
            raise SchemaError(f"{label} lacks {key}")


def _require_string(value: Any, label: str) -> str:
    if not isinstance(value, str) or not value.strip():
        raise SchemaError(f"{label} must be a nonempty string")
    return value


def _require_string_list(value: Any, label: str, nonempty: bool = False) -> List[str]:
    if not isinstance(value, list) or (nonempty and not value):
        raise SchemaError(f"{label} must be a {'nonempty ' if nonempty else ''}list")
    result = []
    for index, item in enumerate(value):
        result.append(_require_string(item, f"{label}[{index}]").strip())
    if len(result) != len(set(result)):
        raise SchemaError(f"{label} must contain unique values")
    return result


def path_exists(record: Mapping[str, Any], path: str) -> bool:
    current: Any = record
    for part in path.split("."):
        if not isinstance(current, Mapping) or part not in current:
            return False
        current = current[part]
    return True


def value_at_path(record: Mapping[str, Any], path: str) -> Any:
    current: Any = record
    for part in path.split("."):
        current = current[part]
    return current


def validate_evidence_item(item: Any, documents: Mapping[str, Any], label: str,
                           expected_source: str | None = None,
                           record: Mapping[str, Any] | None = None) -> Dict[str, Any]:
    _require_mapping(item, label, ("source_document_id", "paragraph_id", "quote"))
    source_id = item["source_document_id"]
    paragraph_id = item["paragraph_id"]
    quote = item["quote"]
    if source_id not in documents:
        raise SchemaError(f"{label}: unknown source_document_id {source_id!r}")
    if expected_source is not None and source_id != expected_source:
        raise SchemaError(f"{label}: evidence source differs from its record/claim source")
    if paragraph_id not in documents[source_id]["paragraphs"]:
        raise SchemaError(f"{label}: unknown paragraph {source_id}/{paragraph_id}")
    if not isinstance(quote, str) or not quote or quote not in documents[source_id]["paragraphs"][paragraph_id]:
        raise SchemaError(f"{label}: quote is not an exact substring of {source_id}/{paragraph_id}")
    validated = {
        "source_document_id": source_id,
        "paragraph_id": paragraph_id,
        "quote": quote,
    }
    if "fields" in item:
        fields = _require_string_list(item["fields"], f"{label}.fields", nonempty=True)
        if record is None:
            raise SchemaError(f"{label}.fields requires a normalized record context")
        for field in fields:
            if not path_exists(record, field):
                raise SchemaError(f"{label}.fields references unknown record path {field!r}")
        validated["fields"] = fields
    return validated


def validate_record_limitations(records: Sequence[Mapping[str, Any]],
                                documents: Mapping[str, Any]) -> Dict[str, List[Dict[str, Any]]]:
    """Validate optional per-record limitation cards without making them mandatory."""
    result: Dict[str, List[Dict[str, Any]]] = {}
    for record in records:
        estimand_id = record["estimand_id"]
        for evidence_index, evidence in enumerate(record["evidence"]):
            validate_evidence_item(evidence, documents, f"{estimand_id}.evidence[{evidence_index}]",
                                   expected_source=record["source_document_id"], record=record)
        limitations = record.get("limitations", [])
        if not isinstance(limitations, list):
            raise SchemaError(f"{estimand_id}.limitations must be a list")
        validated = []
        seen = set()
        for index, limitation in enumerate(limitations):
            label = f"{estimand_id}.limitations[{index}]"
            _require_mapping(limitation, label, ("limitation_id", "statement", "evidence"))
            limitation_id = _require_string(limitation["limitation_id"], f"{label}.limitation_id")
            if limitation_id in seen:
                raise SchemaError(f"{label}: duplicate limitation_id {limitation_id!r}")
            seen.add(limitation_id)
            statement = _require_string(limitation["statement"], f"{label}.statement")
            evidence = limitation["evidence"]
            if not isinstance(evidence, list) or not evidence:
                raise SchemaError(f"{label}.evidence must be a nonempty list")
            validated.append({
                "limitation_id": limitation_id,
                "statement": statement,
                "evidence": [
                    validate_evidence_item(item, documents, f"{label}.evidence[{evidence_index}]",
                                           expected_source=record["source_document_id"], record=record)
                    for evidence_index, item in enumerate(evidence)
                ],
            })
        result[estimand_id] = validated
    return result


def validate_synthesis_topics(topics: Any, indexed: Mapping[str, Mapping[str, Any]],
                              documents: Mapping[str, Any]) -> List[Dict[str, Any]]:
    if topics is None:
        return []
    if not isinstance(topics, list) or not topics:
        raise SchemaError("synthesis_topics must be a nonempty list when supplied")
    validated: List[Dict[str, Any]] = []
    topic_ids = set()
    claim_ids = set()
    explanation_ids = set()
    for topic_index, topic in enumerate(topics):
        label = f"synthesis_topics[{topic_index}]"
        _require_mapping(topic, label, ("topic_id", "question", "scope", "alignment_dimensions",
                                        "claims", "synthesis"))
        topic_id = _require_string(topic["topic_id"], f"{label}.topic_id")
        if topic_id in topic_ids:
            raise SchemaError(f"{label}: duplicate topic_id {topic_id!r}")
        topic_ids.add(topic_id)
        question = _require_string(topic["question"], f"{label}.question")
        scope = _require_string(topic["scope"], f"{label}.scope")
        alignment_dimensions = _require_string_list(topic["alignment_dimensions"],
                                                     f"{label}.alignment_dimensions", nonempty=True)
        claims = topic["claims"]
        if not isinstance(claims, list) or not claims:
            raise SchemaError(f"{label}.claims must be a nonempty list")
        validated_claims = []
        for claim_index, claim in enumerate(claims):
            claim_label = f"{label}.claims[{claim_index}]"
            _require_mapping(claim, claim_label, ("claim_id", "estimand_id", "polarity", "direction",
                                                  "strength", "statement", "evidence"))
            claim_id = _require_string(claim["claim_id"], f"{claim_label}.claim_id")
            if claim_id in claim_ids:
                raise SchemaError(f"{claim_label}: duplicate claim_id {claim_id!r}")
            claim_ids.add(claim_id)
            estimand_id = claim["estimand_id"]
            if estimand_id not in indexed:
                raise SchemaError(f"{claim_label}: unknown estimand_id {estimand_id!r}")
            record = indexed[estimand_id]
            polarity = claim["polarity"]
            direction = claim["direction"]
            strength = claim["strength"]
            if polarity not in POLARITIES:
                raise SchemaError(f"{claim_label}: unsupported polarity {polarity!r}")
            if direction not in DIRECTIONS:
                raise SchemaError(f"{claim_label}: unsupported direction {direction!r}")
            if strength not in STRENGTHS:
                raise SchemaError(f"{claim_label}: unsupported strength {strength!r}")
            statement = _require_string(claim["statement"], f"{claim_label}.statement")
            evidence = claim["evidence"]
            if not isinstance(evidence, list) or not evidence:
                raise SchemaError(f"{claim_label}.evidence must be a nonempty list")
            validated_claims.append({
                "claim_id": claim_id,
                "estimand_id": estimand_id,
                "source_document_id": record["source_document_id"],
                "polarity": polarity,
                "direction": direction,
                "strength": strength,
                "statement": statement,
                "evidence": [
                    validate_evidence_item(item, documents, f"{claim_label}.evidence[{evidence_index}]",
                                           expected_source=record["source_document_id"], record=record)
                    for evidence_index, item in enumerate(evidence)
                ],
            })
        synthesis = topic["synthesis"]
        _require_mapping(synthesis, f"{label}.synthesis",
                         ("consensus_statement", "divergence_statement", "limitations"))
        consensus_statement = _require_string(synthesis["consensus_statement"],
                                              f"{label}.synthesis.consensus_statement")
        divergence_statement = _require_string(synthesis["divergence_statement"],
                                               f"{label}.synthesis.divergence_statement")
        limitations = _require_string_list(synthesis["limitations"],
                                           f"{label}.synthesis.limitations")
        explanations = topic.get("explanations", [])
        if not isinstance(explanations, list):
            raise SchemaError(f"{label}.explanations must be a list")
        validated_explanations = []
        for explanation_index, explanation in enumerate(explanations):
            explanation_label = f"{label}.explanations[{explanation_index}]"
            _require_mapping(explanation, explanation_label,
                             ("explanation_id", "category", "dimensions", "statement", "status", "evidence"))
            explanation_id = _require_string(explanation["explanation_id"],
                                             f"{explanation_label}.explanation_id")
            if explanation_id in explanation_ids:
                raise SchemaError(f"{explanation_label}: duplicate explanation_id {explanation_id!r}")
            explanation_ids.add(explanation_id)
            category = explanation["category"]
            if category not in EXPLANATION_CATEGORIES:
                raise SchemaError(f"{explanation_label}: unsupported category {category!r}")
            status = explanation["status"]
            if status not in EXPLANATION_STATUSES:
                raise SchemaError(f"{explanation_label}: unsupported status {status!r}")
            dimensions = _require_string_list(explanation["dimensions"],
                                              f"{explanation_label}.dimensions", nonempty=True)
            statement = _require_string(explanation["statement"], f"{explanation_label}.statement")
            evidence = explanation["evidence"]
            if not isinstance(evidence, list) or not evidence:
                raise SchemaError(f"{explanation_label}.evidence must be a nonempty list")
            validated_explanations.append({
                "explanation_id": explanation_id,
                "category": category,
                "dimensions": dimensions,
                "statement": statement,
                "status": status,
                "evidence": [
                    validate_evidence_item(item, documents,
                                           f"{explanation_label}.evidence[{evidence_index}]")
                    for evidence_index, item in enumerate(evidence)
                ],
            })
        validated.append({
            "topic_id": topic_id,
            "question": question,
            "scope": scope,
            "alignment_dimensions": alignment_dimensions,
            "claims": sorted(validated_claims, key=lambda item: item["claim_id"]),
            "synthesis": {
                "consensus_statement": consensus_statement,
                "divergence_statement": divergence_statement,
                "limitations": limitations,
            },
            "explanations": sorted(validated_explanations, key=lambda item: item["explanation_id"]),
        })
    return sorted(validated, key=lambda item: item["topic_id"])


def _field_is_linked(field: str, declared_fields: Sequence[str]) -> bool:
    for declared in declared_fields:
        if field == declared or field.startswith(declared + ".") or declared.startswith(field + "."):
            return True
    return False


def build_field_coverage(indexed: Mapping[str, Mapping[str, Any]]) -> List[Dict[str, Any]]:
    coverage = []
    for estimand_id, record in indexed.items():
        declared_fields = []
        for evidence in record["evidence"]:
            declared_fields.extend(evidence.get("fields", []))
        linked = [field for field in CORE_FIELD_PATHS if _field_is_linked(field, declared_fields)]
        unlinked = [field for field in CORE_FIELD_PATHS if field not in linked]
        coverage.append({
            "estimand_id": estimand_id,
            "source_document_id": record["source_document_id"],
            "linked_fields": linked,
            "unlinked_fields": unlinked,
            "coverage_ratio": round(len(linked) / len(CORE_FIELD_PATHS), 6),
        })
    return coverage


def _alignment_for_topic(topic: Mapping[str, Any], indexed: Mapping[str, Mapping[str, Any]]) -> List[Dict[str, Any]]:
    records = [indexed[claim["estimand_id"]] for claim in topic["claims"]]
    alignment = []
    for dimension in topic["alignment_dimensions"]:
        values = []
        for claim, record in zip(topic["claims"], records):
            if not path_exists(record, dimension):
                raise SchemaError(f"{topic['topic_id']}: alignment dimension {dimension!r} is absent from records")
            values.append({"estimand_id": claim["estimand_id"], "value": value_at_path(record, dimension)})
        canonical = [json.dumps(item["value"], ensure_ascii=False, sort_keys=True, separators=(",", ":"))
                     for item in values]
        unknown = any(is_unknown(item["value"]) or unknown_paths(item["value"], dimension) for item in values)
        alignment.append({
            "dimension": dimension,
            "state": "unknown" if unknown else ("aligned" if len(set(canonical)) == 1 else "divergent"),
            "values": values,
        })
    return alignment


def _divergence_dimensions(indexed: Mapping[str, Mapping[str, Any]],
                           claims: Sequence[Mapping[str, Any]]) -> List[str]:
    records = [indexed[claim["estimand_id"]] for claim in claims]
    components = [stratum_components(record) for record in records]
    divergent = []
    for dimension in DIMENSIONS:
        values = [json.dumps(item[dimension], ensure_ascii=False, sort_keys=True, separators=(",", ":"))
                  for item in components]
        if len(set(values)) > 1:
            divergent.append(dimension)
    return divergent


def classify_topic(topic: Mapping[str, Any]) -> Dict[str, str]:
    claims = topic["claims"]
    source_count = len({claim["source_document_id"] for claim in claims})
    determinate = [claim for claim in claims if claim["polarity"] in {"supports", "opposes"}]
    if source_count < 2 or not determinate:
        classification = "insufficient_evidence"
        reason = "Fewer than two sources or no determinate claim; no consensus is inferred."
    else:
        polarities = {claim["polarity"] for claim in determinate}
        directions = {claim["direction"] for claim in determinate}
        strengths = {claim["strength"] for claim in determinate}
        if len(polarities) > 1 or len(directions - {"mixed", "not_reported"}) > 1:
            classification = "disagreement"
            reason = "Claims disagree in polarity or direction."
        elif (len(determinate) < len(claims) or "mixed" in directions or "not_reported" in directions
              or len(strengths) > 1 or "mixed" in strengths or "not_reported" in strengths):
            classification = "partial_consensus"
            reason = "Claims share a direction/polarity, but coverage or strength is not fully aligned."
        else:
            classification = "consensus"
            reason = "All supplied claims agree in polarity, direction, and strength within the stated topic scope."
    return {"classification": classification, "classification_reason": reason}


def build_synthesis(topics: Sequence[Mapping[str, Any]], indexed: Mapping[str, Mapping[str, Any]],
                    limitations: Mapping[str, Sequence[Mapping[str, Any]]]) -> Dict[str, Any]:
    rendered_topics = []
    for topic in topics:
        item = copy.deepcopy(topic)
        item.update(classify_topic(topic))
        item["source_coverage"] = sorted({claim["source_document_id"] for claim in topic["claims"]})
        item["claim_count"] = len(topic["claims"])
        item["alignment"] = _alignment_for_topic(topic, indexed)
        item["divergence_dimensions"] = _divergence_dimensions(indexed, topic["claims"])
        if "directional" in topic["scope"].lower():
            item["quantitative_scope_state"] = "not_applicable"
        else:
            item["quantitative_scope_state"] = (
                "aligned" if all(row["state"] == "aligned" for row in item["alignment"]) else "not_established"
            )
        rendered_topics.append(item)
    counts = Counter(item["classification"] for item in rendered_topics)
    limitation_cards = [card for cards in limitations.values() for card in cards]
    return {
        "topics": rendered_topics,
        "summary": {
            "topic_count": len(rendered_topics),
            "claim_count": sum(item["claim_count"] for item in rendered_topics),
            "classification_counts": {key: counts.get(key, 0) for key in
                                      ("consensus", "partial_consensus", "disagreement", "insufficient_evidence")},
            "limitation_card_count": len(limitation_cards),
        },
    }


def _md(value: Any) -> str:
    return str(value).replace("|", "\\|").replace("\n", "<br>")


def render_synthesis_report(case_id: str, task_id: str, synthesis: Mapping[str, Any],
                            coverage: Sequence[Mapping[str, Any]], sources: Sequence[Mapping[str, Any]],
                            limitations: Mapping[str, Sequence[Mapping[str, Any]]]) -> str:
    lines = [
        "# Cross-document evidence synthesis", "", f"Case: `{case_id}`", f"Task: `{task_id}`", "",
        "This report separates claim consensus from quantitative comparability. A shared direction does not "
        "make unlike metrics, pollutants, methods, or budgets poolable. Every claim and explanation below "
        "carries an exact source-document/paragraph/quote link.", "",
        "## Coverage and completeness", "",
        f"- Corpus documents: **{len(sources)}**",
        f"- Normalized estimands: **{len(coverage)}**",
        f"- Synthesis topics: **{synthesis['summary']['topic_count']}**",
        f"- Evidence-linked claims: **{synthesis['summary']['claim_count']}**",
        f"- Limitation cards: **{synthesis['summary']['limitation_card_count']}**", "",
    ]
    if coverage:
        lines.extend([
            "| estimand_id | source_document_id | linked core fields | unlinked core fields | coverage |",
            "| --- | --- | --- | --- | --- |",
        ])
        for row in coverage:
            lines.append("| " + " | ".join([
                _md(row["estimand_id"]), _md(row["source_document_id"]),
                _md(", ".join(row["linked_fields"]) or "none_declared"),
                _md(", ".join(row["unlinked_fields"]) or "none"),
                _md(row["coverage_ratio"]),
            ]) + " |")
        lines.append("")
    lines.extend(["## Executive synthesis", ""])
    if not synthesis["topics"]:
        lines.extend(["No synthesis topics were supplied; claim-level consensus cannot be established.", ""])
    for topic in synthesis["topics"]:
        lines.extend([
            f"### {topic['topic_id']} — {topic['classification']}", "",
            f"Question: {topic['question']}", "",
            f"Scope: `{topic['scope']}`", "",
            f"Classification reason: {topic['classification_reason']}", "",
            f"Consensus statement: {topic['synthesis']['consensus_statement']}", "",
            f"Divergence statement: {topic['synthesis']['divergence_statement']}", "",
            f"Sources: {', '.join('`' + item + '`' for item in topic['source_coverage'])}", "",
            f"Quantitative scope state: **{topic['quantitative_scope_state']}**", "",
        ])
        if topic["alignment"]:
            lines.extend(["| alignment dimension | state | values |", "| --- | --- | --- |"])
            for row in topic["alignment"]:
                values = "; ".join(f"{item['estimand_id']}={json.dumps(item['value'], ensure_ascii=False, sort_keys=True)}"
                                   for item in row["values"])
                lines.append(f"| {_md(row['dimension'])} | {_md(row['state'])} | {_md(values)} |")
            lines.append("")
        lines.extend(["#### Evidence-linked claims", "",
                      "| claim_id | source | estimand_id | polarity | direction | strength | statement |",
                      "| --- | --- | --- | --- | --- | --- | --- |"])
        for claim in topic["claims"]:
            lines.append("| " + " | ".join(_md(item) for item in (
                claim["claim_id"], claim["source_document_id"], claim["estimand_id"], claim["polarity"],
                claim["direction"], claim["strength"], claim["statement"],
            )) + " |")
        lines.append("")
        for claim in topic["claims"]:
            lines.extend([f"**{claim['claim_id']} evidence**", ""])
            for evidence in claim["evidence"]:
                lines.extend([
                    f"Source: `{evidence['source_document_id']}`; paragraph: `{evidence['paragraph_id']}`"
                    + (f"; fields: {', '.join('`' + field + '`' for field in evidence['fields'])}"
                       if evidence.get("fields") else ""),
                    "", "> " + evidence["quote"], "",
                ])
        if topic["explanations"]:
            lines.extend(["#### Difference explanations", ""])
            for explanation in topic["explanations"]:
                lines.extend([
                    f"- **{explanation['explanation_id']}** ({explanation['category']}; {explanation['status']}; "
                    f"dimensions: {', '.join(explanation['dimensions'])}): {explanation['statement']}",
                ])
                for evidence in explanation["evidence"]:
                    lines.extend([
                        f"  - Source: `{evidence['source_document_id']}`; paragraph: `{evidence['paragraph_id']}`",
                        "", "    > " + evidence["quote"], "",
                    ])
        if topic["synthesis"]["limitations"]:
            lines.extend(["#### Topic limitations", ""])
            lines.extend(f"- {item}" for item in topic["synthesis"]["limitations"])
            lines.append("")
    lines.extend(["## Record-level limitations", ""])
    any_limitations = False
    for estimand_id, cards in limitations.items():
        for card in cards:
            any_limitations = True
            lines.append(f"- `{estimand_id}` / `{card['limitation_id']}`: {card['statement']}")
            for evidence in card["evidence"]:
                lines.append(f"  - `{evidence['source_document_id']}` / `{evidence['paragraph_id']}`: "
                             f"\"{evidence['quote']}\"")
    if not any_limitations:
        lines.append("No record-level limitation cards were supplied.")
    lines.extend([
        "", "## Reproduction checklist", "",
        "1. Re-read every declared corpus document and verify each quote at its cited paragraph.",
        "2. Recompute field coverage from `evidence[].fields`; unlinked fields are visible, not silently assumed.",
        "3. Recompute topic classes from claim polarity/direction/strength and confirm the stated scope.",
        "4. Recheck every difference explanation against its exact evidence; `unresolved` remains unresolved.",
        "5. Re-run `scripts/compare_estimands.py` and compare `evidence-cards.jsonl.txt`, this report, and `result.json`.",
        "",
    ])
    return "\n".join(lines)


def render_evidence_cards(synthesis: Mapping[str, Any]) -> str:
    cards = []
    for topic in synthesis["topics"]:
        for claim in topic["claims"]:
            cards.append({
                "card_type": "claim",
                "topic_id": topic["topic_id"],
                "topic_classification": topic["classification"],
                "claim_id": claim["claim_id"],
                "estimand_id": claim["estimand_id"],
                "source_document_id": claim["source_document_id"],
                "statement": claim["statement"],
                "polarity": claim["polarity"],
                "direction": claim["direction"],
                "strength": claim["strength"],
                "evidence": claim["evidence"],
            })
        for explanation in topic["explanations"]:
            cards.append({
                "card_type": "difference_explanation",
                "topic_id": topic["topic_id"],
                "explanation_id": explanation["explanation_id"],
                "category": explanation["category"],
                "status": explanation["status"],
                "dimensions": explanation["dimensions"],
                "statement": explanation["statement"],
                "source_document_ids": sorted({item["source_document_id"] for item in explanation["evidence"]}),
                "evidence": explanation["evidence"],
            })
    cards.sort(key=lambda item: (item["topic_id"], item.get("claim_id", item.get("explanation_id", ""))))
    return "".join(json.dumps(card, ensure_ascii=False, sort_keys=True, separators=(",", ":")) + "\n"
                   for card in cards)
