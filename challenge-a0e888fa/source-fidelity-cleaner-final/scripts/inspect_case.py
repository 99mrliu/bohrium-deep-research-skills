#!/usr/bin/env python3
"""Read-only reconnaissance of the actual /input case before writing rules.

This helper never writes to /input and never chooses scientific values.  It
records file hashes, encoding/delimiter evidence, headers, row counts and
column-level token profiles so the agent can transcribe the case dictionary
and workorder without guessing a file name, column name, unit or sentinel.
"""
import argparse
import csv
import hashlib
import io
import json
import sys
from collections import Counter
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import fidelity_clean as fc  # noqa: E402


def sha256(data):
    return hashlib.sha256(data).hexdigest()


def decode_candidates(raw):
    candidates = []
    tests = [("utf-8-sig", raw)]
    if raw.startswith(b"\xff\xfe") or raw.startswith(b"\xfe\xff"):
        tests.insert(0, ("utf-16", raw))
    else:
        even_nul = raw[0::2].count(0) / max(1, len(raw[0::2]))
        odd_nul = raw[1::2].count(0) / max(1, len(raw[1::2]))
        if max(even_nul, odd_nul) > 0.20 and min(even_nul, odd_nul) < 0.05:
            tests.insert(0, ("utf-16-le" if even_nul < odd_nul else "utf-16-be", raw))
    for name in ("gb18030", "cp1252"):
        tests.append((name, raw))
    seen = set()
    for name, data in tests:
        if name in seen:
            continue
        seen.add(name)
        try:
            text = data.decode(name, errors="strict")
        except (UnicodeDecodeError, LookupError):
            continue
        candidates.append({"encoding": name, "strict": True, "chars": len(text), "roundtrip": text.encode(name, errors="strict") == raw})
        if candidates[0]["encoding"] in {"utf-8-sig", "utf-16", "utf-16-le", "utf-16-be"}:
            break
    return candidates


def try_table(text):
    """Return the strongest delimited-table candidate, or None."""
    best = None
    for delimiter in (",", "\t", ";", "|"):
        try:
            records = list(csv.reader(io.StringIO(text, newline=""), delimiter=delimiter))
        except csv.Error:
            continue
        records = [row for row in records if row and any(cell != "" for cell in row)]
        if len(records) < 2:
            continue
        widths = [len(row) for row in records]
        mode = max(set(widths), key=widths.count)
        consistency = widths.count(mode) / len(widths)
        if mode < 2 or consistency < 0.8:
            continue
        score = (consistency, mode, -len(records))
        if best is None or score > best[0]:
            best = (score, delimiter, records)
    return best


def profile_column(headers, rows, index):
    values = [row[index] if index < len(row) else "" for row in rows]
    nonblank = [value for value in values if value.strip() != ""]
    distinct = Counter(nonblank)
    numeric = 0
    nonnumeric = Counter()
    for value in nonblank:
        try:
            token = value.strip()
            if token.startswith("<"):
                token = token[1:].strip()
            components = fc.split_quantity(token, {})
            for component in components.values():
                fc.parse_decimal(component, {})
            numeric += 1
        except ValueError:
            nonnumeric[value] += 1
    return {
        "column": headers[index],
        "rows": len(values),
        "blank": len(values) - len(nonblank),
        "distinct_nonblank": len(distinct),
        "numeric_like_rows": numeric,
        "nonnumeric_rows": len(nonblank) - numeric,
        "nonnumeric_examples": dict(nonnumeric.most_common(10)),
        "most_common_values": [{"value": value, "count": count} for value, count in distinct.most_common(8)],
    }


def inspect(input_dir, case_path, work, max_files=200):
    input_dir = Path(input_dir)
    evidence = {"input_dir": str(input_dir.resolve()), "files": [], "tables": [], "case": None, "documents": []}
    if case_path and Path(case_path).is_file():
        try:
            case = json.loads(Path(case_path).read_text(encoding="utf-8"))
            evidence["case"] = {
                "path": str(Path(case_path).resolve()),
                "sha256": sha256(Path(case_path).read_bytes()),
                "top_level": {str(key): {"type": type(value).__name__, "length": len(value) if hasattr(value, "__len__") else None} for key, value in case.items()} if isinstance(case, dict) else {"type": type(case).__name__},
            }
        except Exception as exc:  # keep reconnaissance non-destructive and explicit
            evidence["case"] = {"path": str(Path(case_path).resolve()), "error": str(exc)}
    files = sorted(path for path in input_dir.rglob("*") if path.is_file()) if input_dir.is_dir() else []
    for path in files[:max_files]:
        if ".git" in path.parts or "__pycache__" in path.parts:
            continue
        raw = path.read_bytes()
        item = {"path": str(path.relative_to(input_dir)), "bytes": len(raw), "sha256": sha256(raw), "first16_hex": raw[:16].hex()}
        evidence["files"].append(item)
        if path.suffix.lower() in {".md", ".txt", ".json", ".yaml", ".yml"} or len(raw) < 4096:
            for encoding in ("utf-8-sig", "utf-16"):
                try:
                    text = raw.decode(encoding, errors="strict")
                    break
                except (UnicodeDecodeError, LookupError):
                    text = None
            if text and path.suffix.lower() in {".md", ".yaml", ".yml"}:
                headings = [line.strip() for line in text.splitlines() if line.lstrip().startswith("#")][:12]
                evidence["documents"].append({"path": item["path"], "headings": headings, "chars": len(text)})
        if path.suffix.lower() not in {".csv", ".tsv", ".txt", ".dat", ""}:
            continue
        candidates = decode_candidates(raw)
        text = None
        for candidate in candidates:
            try:
                decoded = raw.decode(candidate["encoding"], errors="strict")
            except (UnicodeDecodeError, LookupError):
                continue
            text = decoded
            break
        if text is None:
            continue
        table = try_table(text)
        if table is None:
            continue
        score, delimiter, records = table
        headers = records[0]
        rows = records[1:]
        if any(len(row) != len(headers) for row in rows):
            # Profile only the well-formed rows and say so; the cleaner still
            # fails closed on ragged input unless a rule resolves the layout.
            ragged = sum(len(row) != len(headers) for row in rows)
            rows = [row for row in rows if len(row) == len(headers)]
        else:
            ragged = 0
        evidence["tables"].append({
            "path": item["path"],
            "sha256": item["sha256"],
            "bytes": item["bytes"],
            "encoding_candidates": candidates,
            "confidence": {"consistency": score[0], "columns": score[1]},
            "delimiter": delimiter,
            "header": headers,
            "header_repr": [repr(value) for value in headers],
            "data_rows": len(rows),
            "ragged_rows_not_profiled": ragged,
            "record_ordinal_note": "source_row in the cleaner is the 1-based CSV record ordinal including the header.",
            "columns": [profile_column(headers, rows, index) for index in range(len(headers))],
        })
    return evidence


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input", default="/input")
    parser.add_argument("--case", default=None)
    parser.add_argument("--work", default="/app/work")
    args = parser.parse_args()
    case_path = args.case or str(Path(args.input) / "case.json")
    try:
        evidence = inspect(args.input, case_path, args.work)
        work = Path(args.work)
        work.mkdir(parents=True, exist_ok=True)
        (work / "input_scan.json").write_text(json.dumps(evidence, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        print(json.dumps({
            "scan": str(work / "input_scan.json"),
            "files": [item["path"] for item in evidence["files"]],
            "tables": [
                {
                    "path": table["path"],
                    "encoding_candidates": [item["encoding"] for item in table["encoding_candidates"]],
                    "delimiter": table["delimiter"],
                    "header": table["header"],
                    "data_rows": table["data_rows"],
                    "ragged_rows_not_profiled": table["ragged_rows_not_profiled"],
                    "column_profiles": [
                        {key: column[key] for key in ("column", "blank", "distinct_nonblank", "numeric_like_rows", "nonnumeric_examples")}
                        for column in table["columns"]
                    ],
                }
                for table in evidence["tables"]
            ],
            "case_top_level": (evidence.get("case") or {}).get("top_level"),
            "document_headings": evidence["documents"],
        }, ensure_ascii=False, indent=2))
        return 0
    except Exception as exc:
        print("error: " + str(exc), file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
