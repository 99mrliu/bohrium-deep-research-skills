#!/usr/bin/env python3
"""End-to-end assertions for the synthetic provenance example."""
import json
import runpy
import subprocess
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "scripts" / "reconcile.py"
CASE = ROOT / "examples" / "case.json"


def invoke(case, output, work):
    return subprocess.run(["python3", str(SCRIPT), "--case", str(case), "--output", str(output), "--work", str(work), "--relative-paths"], text=True, capture_output=True)


def main():
    module = runpy.run_path(str(SCRIPT))
    assert module["version_rank"]("v10") > module["version_rank"]("v2")
    assert module["version_relation_dois"]({"type": "is-preprint-of", "target": "https://doi.org/10.1000/EXAMPLE"}) == {"10.1000/example"}
    assert module["version_relation_dois"]({"update-to": [{"DOI": "10.1000/EXAMPLE"}]}) == set()
    with tempfile.TemporaryDirectory(prefix="provenance-selftest-") as temporary:
        temp = Path(temporary)
        first = invoke(CASE, temp / "out", temp / "work")
        assert first.returncode == 0, first.stderr
        result_path = temp / "out" / "result.json"
        result = json.loads(result_path.read_text(encoding="utf-8"))
        assert result["case_id"] == "synthetic-provenance-001"
        assert result["status"] == "partial"
        assert result["counts"]["new_publication"] == 2, result["counts"]
        assert result["counts"]["preprint_to_published"] == 1, result["counts"]
        assert result["counts"]["version_update"] == 1, result["counts"]
        assert result["counts"]["retraction_or_correction"] == 1, result["counts"]
        assert result["counts"]["needs_review"] == 1, result["counts"]
        assert result["counts"]["outside_window"] == 1, result["counts"]
        assert all(event["identity_keys"] for event in result["events"])
        late = [event for event in result["new_publications"] if event["late_indexing_of_older_publication"]]
        assert len(late) == 1
        merged = [event for event in result["new_publications"] if event["source_count_current"] == 2]
        assert len(merged) == 1
        assert len(result["notifications"]) == 5
        assert all(item["state"] == "prepared_not_sent" for item in result["notifications"])
        for name in ("audit.jsonl", "digest.md", "normalized_current.json"):
            assert (temp / "out" / name).is_file(), name
        before = {name: (temp / "out" / name).read_bytes() for name in ("result.json", "audit.jsonl", "digest.md")}
        second = invoke(CASE, temp / "out", temp / "work")
        assert second.returncode == 0, second.stderr
        after = {name: (temp / "out" / name).read_bytes() for name in before}
        assert before == after, "Repeated execution must be byte-identical and idempotent."
        bad_case = json.loads(CASE.read_text(encoding="utf-8"))
        bad_case["window"]["start"] = "2026-12-08 00:00:00"
        bad_path = temp / "bad_case.json"
        bad_path.write_text(json.dumps(bad_case), encoding="utf-8")
        failed = invoke(bad_path, temp / "bad_out", temp / "bad_work")
        assert failed.returncode != 0, "Naive window timestamps must be rejected."
    print("PASS: synthetic events, late indexing, version chain, contract, failure handling, and byte-identical rerun")


if __name__ == "__main__":
    main()
