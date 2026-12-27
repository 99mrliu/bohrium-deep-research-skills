#!/usr/bin/env python3
"""Search the deterministic line index and return evidence locators, not answers."""

import argparse
import json
import os
import sys


def snippet(text, needle, radius=120):
    folded = text.casefold()
    position = folded.find(needle)
    if position < 0:
        return text[:2 * radius]
    start = max(0, position - radius)
    end = min(len(text), position + len(needle) + radius)
    return ("…" if start else "") + text[start:end] + ("…" if end < len(text) else "")


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--index", required=True, help="Path to search_index.jsonl")
    parser.add_argument("--query", required=True)
    parser.add_argument("--source", default=None, help="Optional exact source_path filter")
    parser.add_argument("--limit", type=int, default=100)
    args = parser.parse_args(argv)
    if args.limit < 1:
        print(json.dumps({"status": "error", "error": "--limit must be positive"}), file=sys.stderr)
        return 2
    needle = args.query.casefold()
    matches = []
    scanned = 0
    try:
        with open(args.index, "r", encoding="utf-8") as handle:
            for index_line, line in enumerate(handle, 1):
                if not line.strip():
                    continue
                record = json.loads(line)
                if args.source is not None and record.get("source_path") != args.source:
                    continue
                if not record.get("indexed"):
                    continue
                scanned += 1
                text = record.get("text", "")
                if needle in text.casefold():
                    matches.append({
                        "index_line": index_line,
                        "source_path": record.get("source_path"),
                        "archive_path": record.get("archive_path"),
                        "sha256": record.get("sha256"),
                        "line": record.get("line"),
                        "locator": record.get("locator"),
                        "snippet": snippet(text, needle),
                    })
                    if len(matches) >= args.limit:
                        break
    except (OSError, UnicodeError, json.JSONDecodeError) as exc:
        print(json.dumps({"status": "error", "error": str(exc)}, ensure_ascii=False), file=sys.stderr)
        return 2
    response = {
        "status": "ok", "index": os.path.abspath(args.index), "query": args.query,
        "source_filter": args.source, "scanned_index_lines": scanned,
        "match_count": len(matches), "truncated_by_limit": len(matches) >= args.limit,
        "matches": matches,
        "note": "Matches locate archived text evidence only; the agent must answer the task and cite locators.",
    }
    print(json.dumps(response, ensure_ascii=False, indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    sys.exit(main())
