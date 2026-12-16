#!/usr/bin/env python3
"""Assertions for the synthetic lifecycle example; not used by the executor itself."""

import hashlib
import json
from pathlib import Path
import sys


def load(path):
    return json.loads(path.read_text(encoding="utf-8"))


def tree_hash(root):
    rows = []
    for path in sorted(root.rglob("*")):
        if path.is_symlink():
            raise AssertionError("unexpected symlink: %s" % path)
        relative = str(path.relative_to(root))
        if path.is_dir():
            rows.append(["dir", relative])
        elif path.is_file():
            rows.append(["file", relative, hashlib.sha256(path.read_bytes()).hexdigest()])
        else:
            raise AssertionError("unexpected file type: %s" % path)
    return hashlib.sha256(json.dumps(rows, sort_keys=True).encode("utf-8")).hexdigest()


def main():
    if len(sys.argv) < 3:
        raise SystemExit("usage: check_example.py MODE DEMO_ROOT [REPORT ...]")
    mode = sys.argv[1]
    root = Path(sys.argv[2])
    library = root / "output" / "repaired_library"
    fixture = load(root / "work" / "fixture.json")
    if mode == "tree-hash":
        print(tree_hash(library))
        return
    if mode == "assert-reapply":
        report = load(Path(sys.argv[3]))
        assert report["status"] == "verified", report
        assert report["operations"], report
        assert all(item["status"] in {"already_applied", "noop"} for item in report["operations"]), report
        journal = load(root / "output" / "transaction-journal.json")
        assert len(journal["active_operations"]) == 5
        assert all(item["status"] == "applied" for item in journal["active_operations"])
    elif mode == "assert-rollback":
        report = load(Path(sys.argv[3]))
        assert report["status"] == "rolled_back", report
        assert report["rollback"]["verification"]["status"] == "passed"
        assert not (library / "papers").exists()
        assert hashlib.sha256((library / "index.json").read_bytes()).hexdigest() == fixture["stale_index_sha256"]
        assert hashlib.sha256((library / "obsolete.tmp").read_bytes()).hexdigest() == fixture["obsolete_sha256"]
        assert hashlib.sha256((library / "incoming" / "location-note.txt").read_bytes()).hexdigest() == fixture["note_sha256"]
        assert not (library / "admin" / "location-note.txt").exists()
        journal = load(root / "output" / "transaction-journal.json")
        assert journal["active"] is False and journal["active_operations"] == []
    elif mode == "assert-final":
        result = load(root / "output" / "result.json")
        case = load(root / "input" / "case.json")
        assert result["status"] == "complete", result.get("completion_issues")
        assert result["case_id"] == case["case_id"]
        assert all(field in result and result[field] is not None for field in case["output_contract"]["fields"])
        assert result["verification"]["status"] == "passed"
        assert result["answers"][0]["citations"][0]["paragraph"] == 2
        assert result["sources"] and result["uncertainty"]
        assert any(item["kind"] == "rollback" for item in result["change_records"])
        journal = load(root / "output" / "transaction-journal.json")
        assert journal["status"] == "verified" and journal["active"] is True
        assert len(journal["active_operations"]) == 5
        assert all(item["status"] == "applied" for item in journal["operations"])
    elif mode == "assert-mismatch":
        report = load(Path(sys.argv[3]))
        assert report["status"] == "failed", report
        assert report["operations"][0]["status"] == "failed"
        assert any("expected-hash mismatch" in error for error in report["operations"][0]["errors"])
        assert hashlib.sha256((root / "output" / "mismatch" / "important.txt").read_bytes()).hexdigest() == fixture["important_sha256"]
    else:
        raise SystemExit("unknown mode: %s" % mode)
    print("PASS %s" % mode)


if __name__ == "__main__":
    main()
