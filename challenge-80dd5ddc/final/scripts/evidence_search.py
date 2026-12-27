#!/usr/bin/env python3
"""Deterministic lexical discovery over a native-coordinate evidence index.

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
CJK_RE = re.compile(r"[\u3400-\u4dbf\u4e00-\u9fff\uf900-\ufaff]+")


def tokens(text):
    return [token.casefold() for token in TOKEN_RE.findall(text)]


def normalize(text):
    return " ".join(text.casefold().split())


def term_forms(text):
    """Conservative query forms for recall; never used to validate quotations."""
    forms = set()
    for token in tokens(text):
        forms.add(token)
        if len(token) > 4 and token.endswith("ies"):
            forms.add(token[:-3] + "y")
        elif len(token) > 4 and token.endswith("es"):
            forms.add(token[:-2])
            forms.add(token[:-1])
        elif len(token) > 3 and token.endswith("s") and not token.endswith("ss"):
            forms.add(token[:-1])
        if len(token) > 5 and token.endswith("ing"):
            forms.add(token[:-3])
        elif len(token) > 4 and token.endswith("ed"):
            forms.add(token[:-2])
    # A Chinese question should not be reduced to unrelated single characters.
    # Bigrams retain local phrases while allowing punctuation/spacing changes.
    for run in CJK_RE.findall(text):
        compact = "".join(run.split())
        if len(compact) == 1:
            forms.add(compact)
        else:
            forms.update(compact[index:index + 2] for index in range(len(compact) - 1))
    return sorted(forms)


def document_terms(text):
    """Use the same CJK n-gram inventory for documents as for queries."""
    forms = set(tokens(text))
    for run in CJK_RE.findall(text):
        compact = "".join(run.split())
        if len(compact) == 1:
            forms.add(compact)
        else:
            forms.update(compact[index:index + 2] for index in range(len(compact) - 1))
    return forms


def unit_fields(unit):
    locator = unit.get("locator") if isinstance(unit.get("locator"), dict) else {}
    fields = {
        "text": unit.get("text", ""),
        "path": unit.get("path", ""),
        "search_context": unit.get("search_context", ""),
        "locator": json.dumps(locator, ensure_ascii=False, sort_keys=True),
    }
    for key in ("pointer", "header", "heading_context", "sheet", "cell", "heading"):
        value = locator.get(key, unit.get(key))
        if value is not None:
            fields["locator." + key] = value if isinstance(value, str) else json.dumps(value, ensure_ascii=False)
    return fields


def load_index(path):
    with open(path, "rb") as handle:
        raw = handle.read()
    data = json.loads(raw.decode("utf-8"))
    if not isinstance(data, dict) or not isinstance(data.get("units"), list):
        raise ValueError("index is not an object with a units list")
    return data, hashlib.sha256(raw).hexdigest()


def search_one(units, query, limit, path_contains=None, formats=None, match="any", exclude_paths=None, per_path_limit=None):
    folded_query = normalize(query)
    query_tokens = list(dict.fromkeys(term_forms(query)))
    ranked = []
    for unit in units:
        if not isinstance(unit, dict) or not isinstance(unit.get("text"), str):
            continue
        if path_contains and path_contains.casefold() not in unit.get("path", "").casefold():
            continue
        if formats and unit.get("format") not in formats:
            continue
        if exclude_paths and any(part.casefold() in unit.get("path", "").casefold() for part in exclude_paths):
            continue
        fields = unit_fields(unit)
        folded_fields = {name: normalize(str(value)) for name, value in fields.items()}
        phrase_fields = [name for name, value in folded_fields.items() if folded_query and folded_query in value]
        phrase = "text" in phrase_fields
        field_matches = sorted(name for name in phrase_fields if name != "text")
        searchable = " ".join(folded_fields.values())
        text_tokens = tokens(searchable)
        token_set = document_terms(searchable)
        matched = [token for token in query_tokens if token in token_set]
        # Multi-word ASCII queries still require every lexical term in --all
        # mode; CJK bigrams make this useful without single-character noise.
        if match == "all" and query_tokens and len(matched) != len(query_tokens):
            continue
        if not phrase_fields and not matched:
            continue
        coverage = len(matched) / len(query_tokens) if query_tokens else 0.0
        frequency = sum(text_tokens.count(token) for token in matched)
        score = (
            (1000 if phrase else 0)
            + (120 if field_matches else 0)
            + round(100 * coverage, 6)
            + min(frequency, 50)
        )
        ranked.append(
            {
                "score": score,
                "match": {
                    "literal_substring": phrase,
                    "normalized_substring_fields": phrase_fields,
                    "matched_tokens": matched,
                    "matched_cjk_bigrams": sorted(token for token in matched if CJK_RE.fullmatch(token) and len(token) == 2),
                    "token_coverage": coverage,
                    "matched_fields": field_matches,
                    "match_mode": match,
                    "semantic_match_claimed": False,
                },
                "evidence_id": unit.get("evidence_id"),
                "path": unit.get("path"),
                "sha256": unit.get("sha256"),
                "format": unit.get("format"),
                "locator": unit.get("locator"),
                "text": unit["text"],
                "search_context": unit.get("search_context"),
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
    selected = []
    path_counts = {}
    for item in ranked:
        path = item.get("path") or ""
        if per_path_limit is not None and path_counts.get(path, 0) >= per_path_limit:
            continue
        selected.append(item)
        path_counts[path] = path_counts.get(path, 0) + 1
        if len(selected) >= limit:
            break
    return {
        "query": query,
        "status": "ok" if selected else "empty",
        "result_count": len(selected),
        "total_matching_units": len(ranked),
        "scope": {
            "path_contains": path_contains,
            "exclude_paths": exclude_paths or [],
            "formats": formats or [],
            "match": match,
            "per_path_limit": per_path_limit,
        },
        "selection": {
            "limit": limit,
            "returned": len(selected),
            "matching_but_not_returned": max(0, len(ranked) - len(selected)),
            "returned_paths": path_counts,
        },
        "message": None if selected else "No indexed evidence unit matched this lexical query.",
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
    parser.add_argument("--per-path-limit", type=int, help="optional cap per file to avoid duplicate/version crowding")
    parser.add_argument("--path-contains", help="optional case-insensitive relative-path substring filter")
    parser.add_argument("--exclude-path", action="append", help="exclude paths containing this text; repeatable")
    parser.add_argument("--match", choices=("any", "all"), default="any", help="require any or all query terms")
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
    if args.per_path_limit is not None and args.per_path_limit <= 0:
        parser.error("--per-path-limit must be positive")
    if any(not query.strip() for query in args.query):
        parser.error("every --query must contain non-whitespace text")
    try:
        index, index_sha = load_index(args.index)
        searches = [
            search_one(
                index["units"], query, args.limit, args.path_contains,
                args.formats, args.match, args.exclude_path, args.per_path_limit,
            )
            for query in args.query
        ]
        report = {
            "schema_version": "2.1",
            "method": "deterministic_lexical_candidate_discovery",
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
