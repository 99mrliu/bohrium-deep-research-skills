#!/usr/bin/env python3
"""Deterministic field-aware lexical discovery over native evidence.

This is a candidate-finding aid, not a semantic answer engine. Every hit returns
its exact indexed text and native locator. No network access is used.
"""

import argparse
import hashlib
import json
import re
import sys
from pathlib import Path

TOKEN_RE = re.compile(r"[A-Za-z0-9_]+|[\u3400-\u4dbf\u4e00-\u9fff\uf900-\ufaff]")


def tokens(text):
    return [token.casefold() for token in TOKEN_RE.findall(text)]


def normalize_whitespace(text):
    return " ".join(text.split()).casefold()


def pointer_field(token):
    # RFC 6901 decoding order is the reverse of native_index.pointer_token.
    return token.replace("~1", "/").replace("~0", "~")


def native_fields(unit):
    """Return explicit source-native fields without inventing semantic aliases."""
    locator = unit.get("locator")
    if not isinstance(locator, dict):
        return []
    fmt = unit.get("format")
    fields = []

    def add(kind, value):
        if not isinstance(value, str) or value == "":
            return
        item = {"kind": kind, "value": value}
        if item not in fields:
            fields.append(item)

    if fmt in ("json", "jsonl"):
        pointer = locator.get("pointer")
        add("json_pointer", pointer)
        if isinstance(pointer, str):
            for token in pointer.split("/")[1:]:
                decoded = pointer_field(token)
                if not decoded.isdigit():
                    add("json_field", decoded)
    if fmt in ("csv", "tsv"):
        add("column_header", locator.get("header"))
    if fmt == "xlsx":
        add("sheet", locator.get("sheet"))
        add("cell", locator.get("cell"))
    if fmt == "markdown":
        headings = locator.get("heading_context")
        if isinstance(headings, list):
            for heading in headings:
                add("heading_context", heading)
        heading = unit.get("heading")
        if isinstance(heading, dict):
            add("heading", heading.get("title"))
    return fields


def tried_forms(query, query_tokens):
    return [
        {"form": "literal", "value": query},
        {"form": "casefolded", "value": query.casefold()},
        {"form": "whitespace_normalized_casefolded", "value": normalize_whitespace(query)},
        {"form": "lexical_tokens", "value": query_tokens},
    ]


def field_match(query, folded_query, normalized_query, query_tokens, field):
    value = field["value"]
    folded_value = value.casefold()
    normalized_value = normalize_whitespace(value)
    if query == value:
        return 700, "exact"
    if folded_query and folded_query == folded_value:
        return 650, "casefolded_exact"
    if normalized_query and normalized_query == normalized_value:
        return 600, "whitespace_normalized_exact"
    if normalized_query and normalized_query in normalized_value:
        return 450, "whitespace_normalized_substring"
    value_tokens = tokens(value)
    token_set = set(value_tokens)
    matched = [token for token in query_tokens if token in token_set]
    if matched:
        coverage = len(matched) / len(query_tokens)
        return round(80 * coverage, 6), "tokens"
    return 0, None


def load_index(path):
    with open(path, "rb") as handle:
        raw = handle.read()
    data = json.loads(raw.decode("utf-8"))
    if not isinstance(data, dict) or not isinstance(data.get("units"), list):
        raise ValueError("index is not an object with a units list")
    return data, hashlib.sha256(raw).hexdigest()


def search_one(units, query, limit, path_contains=None, formats=None):
    folded_query = query.casefold()
    normalized_query = normalize_whitespace(query)
    query_tokens = list(dict.fromkeys(tokens(query)))
    forms = tried_forms(query, query_tokens)
    ranked = []
    scoped_units = 0
    for unit in units:
        if not isinstance(unit, dict) or not isinstance(unit.get("text"), str):
            continue
        if path_contains and path_contains.casefold() not in unit.get("path", "").casefold():
            continue
        if formats and unit.get("format") not in formats:
            continue
        scoped_units += 1
        folded_text = unit["text"].casefold()
        normalized_text = normalize_whitespace(unit["text"])
        exact = query in unit["text"] if query else False
        phrase = folded_query in folded_text if folded_query else False
        normalized_phrase = normalized_query in normalized_text if normalized_query else False
        text_tokens = tokens(unit["text"])
        token_set = set(text_tokens)
        matched = [token for token in query_tokens if token in token_set]
        matched_fields = []
        for field in native_fields(unit):
            field_score, match_type = field_match(
                query, folded_query, normalized_query, query_tokens, field
            )
            if match_type:
                matched_fields.append(
                    {
                        "kind": field["kind"],
                        "value": field["value"],
                        "match_type": match_type,
                        "score": field_score,
                    }
                )
        if not phrase and not normalized_phrase and not matched and not matched_fields:
            continue
        coverage = len(matched) / len(query_tokens) if query_tokens else 0.0
        frequency = sum(text_tokens.count(token) for token in matched)
        components = {
            "exact_substring": 1200 if exact else 0,
            "casefolded_substring": 1000 if phrase and not exact else 0,
            "whitespace_normalized_substring": (
                800 if normalized_phrase and not phrase else 0
            ),
            "text_token_coverage": round(100 * coverage, 6),
            "text_token_frequency": min(frequency, 50),
            "native_field_best": max(
                (item["score"] for item in matched_fields), default=0
            ),
        }
        score = round(sum(components.values()), 6)
        ranked.append(
            {
                "score": score,
                "score_components": components,
                "match": {
                    "exact_substring": exact,
                    "literal_substring": phrase,
                    "whitespace_normalized_substring": normalized_phrase,
                    "matched_tokens": matched,
                    "token_coverage": coverage,
                    "matched_fields": matched_fields,
                    "semantic_match_claimed": False,
                },
                "evidence_id": unit.get("evidence_id"),
                "path": unit.get("path"),
                "sha256": unit.get("sha256"),
                "format": unit.get("format"),
                "locator": unit.get("locator"),
                "text": unit["text"],
            }
        )
    ranked.sort(
        key=lambda item: (
            -item["score"],
            item.get("path") or "",
            json.dumps(item.get("locator"), ensure_ascii=False, sort_keys=True),
            item.get("evidence_id") or "",
        )
    )
    selected = ranked[:limit]
    return {
        "query": query,
        "status": "ok" if selected else "empty",
        "tried_forms": forms,
        "scope": {
            "path_contains": path_contains,
            "formats": formats or [],
            "eligible_units": scoped_units,
        },
        "result_count": len(selected),
        "total_matching_units": len(ranked),
        "message": (
            None
            if selected
            else "No indexed evidence text or native field matched the recorded lexical forms."
        ),
        "results": selected,
    }


def main(argv=None):
    parser = argparse.ArgumentParser(
        description="Find candidate native evidence with deterministic lexical ranking."
    )
    parser.add_argument("--index", required=True, help="native_index.py JSON output")
    parser.add_argument(
        "--query",
        action="append",
        required=True,
        help="literal/lexical query; repeat for independent searches",
    )
    parser.add_argument("--limit", type=int, default=20, help="maximum hits per query")
    parser.add_argument("--path-contains", help="optional case-insensitive relative-path substring filter")
    parser.add_argument(
        "--format",
        action="append",
        dest="formats",
        help="optional native format filter; repeat to allow multiple formats",
    )
    parser.add_argument("--output", help="write JSON here instead of stdout")
    args = parser.parse_args(argv)
    if args.limit <= 0:
        parser.error("--limit must be positive")
    if any(not query.strip() for query in args.query):
        parser.error("every --query must contain non-whitespace text")
    try:
        index, index_sha = load_index(args.index)
        searches = [
            search_one(index["units"], query, args.limit, args.path_contains, args.formats)
            for query in args.query
        ]
        report = {
            "schema_version": "1.1",
            "method": "deterministic_field_aware_lexical_candidate_discovery",
            "matching_policy": (
                "Literal/casefolded/whitespace-normalized text and explicit native fields; "
                "no synonyms, embeddings, semantic inference, or query expansion."
            ),
            "semantic_answer_claimed": False,
            "index_sha256": index_sha,
            "index_case_id": index.get("case", {}).get("case_id"),
            "status": "ok" if any(item["status"] == "ok" for item in searches) else "empty",
            "searches": searches,
        }
        rendered = json.dumps(report, ensure_ascii=False, indent=2, sort_keys=True) + "\n"
        if args.output:
            output = Path(args.output)
            output.parent.mkdir(parents=True, exist_ok=True)
            output.write_text(rendered, encoding="utf-8")
        else:
            sys.stdout.write(rendered)
    except (OSError, ValueError, UnicodeError, json.JSONDecodeError) as exc:
        print("evidence_search: fatal: " + str(exc), file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
