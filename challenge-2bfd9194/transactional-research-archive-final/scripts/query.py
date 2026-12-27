#!/usr/bin/env python3
"""Search source/archive paths, hashes, explicit metadata, and version evidence."""

import argparse
import json
import os
import sys

SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))  # Do not resolve manifest from cwd implicitly.


def searchable(record):
    return {
        "source_path": record.get("source_path"),
        "archive_path": record.get("archive_path"),
        "sha256": record.get("sha256"),
        "exact_alias_of": record.get("exact_alias_of"),
        "exact_aliases": record.get("exact_aliases"),
        "metadata": record.get("metadata"),
        "superseded_by": record.get("superseded_by"),
        "search_index": record.get("search_index"),
    }


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--manifest", required=True)
    parser.add_argument("--query", required=True)
    args = parser.parse_args(argv)
    needle = args.query.casefold()
    matches = []
    try:
        with open(args.manifest, "r", encoding="utf-8") as handle:
            for line_number, line in enumerate(handle, 1):
                if not line.strip():
                    continue
                record = json.loads(line)
                evidence = searchable(record)
                matched_fields = []
                for key, value in evidence.items():
                    if value is not None and needle in json.dumps(value, ensure_ascii=False, sort_keys=True).casefold():
                        matched_fields.append(key)
                if matched_fields:
                    matches.append({"manifest_line": line_number, "matched_fields": matched_fields,
                                    "source_path": record.get("source_path"),
                                    "archive_path": record.get("archive_path"),
                                    "sha256": record.get("sha256"), "evidence": evidence})
    except (OSError, UnicodeError, json.JSONDecodeError) as exc:
        print(json.dumps({"status": "error", "error": str(exc)}, ensure_ascii=False), file=sys.stderr)
        return 2
    response = {"status": "ok", "manifest": os.path.abspath(args.manifest), "query": args.query,
                "match_count": len(matches), "matches": matches,
                "note": "Matches locate evidence only; task-specific answers must be supplied by the agent with sources."}
    print(json.dumps(response, ensure_ascii=False, indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    sys.exit(main())
