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


def tokens(text):
    return [token.casefold() for token in TOKEN_RE.findall(text)]


def load_index(path):
    with open(path, "rb") as handle:
        raw = handle.read()
    data = json.loads(raw.decode("utf-8"))
    if not isinstance(data, dict) or not isinstance(data.get("units"), list):
        raise ValueError("index is not an object with a units list")
    return data, hashlib.sha256(raw).hexdigest()


def search_one(units, query, limit, path_contains=None, formats=None):
    folded_query = query.casefold()
    query_tokens = list(dict.fromkeys(tokens(query)))
    ranked = []
    for unit in units:
        if not isinstance(unit, dict) or not isinstance(unit.get("text"), str):
            continue
        if path_contains and path_contains.casefold() not in unit.get("path", "").casefold():
            continue
        if formats and unit.get("format") not in formats:
            continue
        folded_text = unit["text"].casefold()
        phrase = folded_query in folded_text if folded_query else False
        text_tokens = tokens(unit["text"])
        token_set = set(text_tokens)
        matched = [token for token in query_tokens if token in token_set]
        if not phrase and not matched:
            continue
        coverage = len(matched) / len(query_tokens) if query_tokens else 0.0
        frequency = sum(text_tokens.count(token) for token in matched)
        score = (1000 if phrase else 0) + round(100 * coverage, 6) + min(frequency, 50)
        ranked.append(
            {
                "score": score,
                "match": {
                    "literal_substring": phrase,
                    "matched_tokens": matched,
                    "token_coverage": coverage,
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
        "result_count": len(selected),
        "total_matching_units": len(ranked),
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
            "schema_version": "1.0",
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
