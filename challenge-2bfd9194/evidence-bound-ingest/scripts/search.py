#!/usr/bin/env python3
"""Case-insensitive substring search over evidence-bound text-line index entries."""
from __future__ import annotations

import argparse
import json
from pathlib import Path
import sys


def main() -> int:
    parser = argparse.ArgumentParser(description="Search decoded source lines without claiming to parse unsupported formats.")
    parser.add_argument("--index", required=True, type=Path)
    parser.add_argument("--query", required=True)
    parser.add_argument("--context", type=int, default=60, help="Characters shown on each side of a match (default: 60).")
    args = parser.parse_args()
    if args.context < 0:
        parser.error("--context must be non-negative")
    query_folded = args.query.casefold()
    count = 0
    try:
        with args.index.open(encoding="utf-8") as handle:
            for line_number, raw in enumerate(handle, start=1):
                if not raw.strip():
                    continue
                try:
                    entry = json.loads(raw)
                except json.JSONDecodeError as exc:
                    raise ValueError(f"Invalid JSON at index line {line_number}: {exc}") from exc
                if not entry.get("indexed"):
                    continue
                text = str(entry.get("text", ""))
                folded = text.casefold()
                start = 0
                while True:
                    position = folded.find(query_folded, start)
                    if position < 0:
                        break
                    # Case folding can change length. Such lines still match; show the full line
                    # if a byte-for-byte position cannot safely be mapped back.
                    if len(folded) == len(text):
                        left = max(0, position - args.context)
                        right = min(len(text), position + len(args.query) + args.context)
                        snippet = text[left:right]
                    else:
                        snippet = text
                    print(json.dumps({"path": entry.get("path"), "line": entry.get("line"),
                                      "locator": entry.get("locator"), "snippet": snippet}, ensure_ascii=False))
                    count += 1
                    start = position + max(1, len(query_folded))
                    if not query_folded:
                        break
        print(json.dumps({"matches": count, "query": args.query}, ensure_ascii=False), file=sys.stderr)
        return 0
    except (OSError, ValueError) as exc:
        print(json.dumps({"error": str(exc)}, ensure_ascii=False), file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
