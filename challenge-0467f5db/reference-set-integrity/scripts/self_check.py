#!/usr/bin/env python3
"""Self-check reference-set integrity with synthetic local cases; no network.

All temporary files stay below --root (default: bundled examples/.self_check_tmp)
and are removed on success or failure. Exit 0 means every assertion passed.
"""

import argparse
import csv
import json
from pathlib import Path
import shutil
import subprocess
import sys

NOTICE = "合成示例，非正式案例结果"


def write_json(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def load_json(path):
    return json.loads(path.read_text(encoding="utf-8"))


def run_case(script, root, name, case, expected_exit):
    case_root = root / name
    input_dir = case_root / "input"
    write_json(input_dir / "case.json", case)
    command = [sys.executable, str(script), "--input", str(input_dir),
               "--work", str(case_root / "work"), "--output", str(case_root / "output")]
    completed = subprocess.run(command, text=True, capture_output=True, timeout=30, check=False)
    assert completed.returncode == expected_exit, (
        "%s exit=%s expected=%s stdout=%s stderr=%s" %
        (name, completed.returncode, expected_exit, completed.stdout, completed.stderr))
    output = case_root / "output"
    return {"result": load_json(output / "result.json"),
            "manifest": load_json(output / "denominator_manifest.json"),
            "identity": load_json(output / "identity_decisions.json"),
            "repair": load_json(output / "repair_register.json")}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--script", default=str(Path(__file__).with_name("freeze_reference_set.py")))
    parser.add_argument("--root", default=str(Path(__file__).resolve().parents[1] / "examples" / ".self_check_tmp"))
    args = parser.parse_args()
    script = Path(args.script).resolve()
    root = Path(args.root).resolve()
    assert script.is_file(), "missing freeze_reference_set.py: %s" % script
    assert root.name == ".self_check_tmp", "refusing to clean a root not named .self_check_tmp: %s" % root
    if root.exists():
        shutil.rmtree(root)
    root.mkdir(parents=True)
    checks = []
    try:
        conflict = {
            "case_id": "SELF-SAME-DOI-TITLE-CONFLICT", "notice": NOTICE,
            "reference_set": [
                {"reference_id": "a", "doi": "10.99999/self.conflict", "title": "Synthetic Original Title", "authors": ["A Self"], "year": 2024},
                {"reference_id": "b", "doi": "DOI:10.99999/SELF.CONFLICT", "title": "Synthetic Conflicting Title", "authors": ["B Self"], "year": 2024}
            ],
            "queries": [{"query_id": "q", "phase": "baseline", "query": "10.99999/self.conflict",
                         "hits": [{"doi": "10.99999/self.conflict", "title": "Synthetic Original Title", "authors": ["A Self"], "year": 2024}]}]
        }
        data = run_case(script, root, "same_doi_title_conflict", conflict, 2)
        assert data["manifest"]["counts"]["unique_works"] == 2
        assert data["manifest"]["counts"]["unresolved"] == 2
        assert data["result"]["coverage"]["after"]["strict"]["numerator"] == 0
        assert any(d["type"] == "identity_conflict" for d in data["identity"]["decisions"])
        assert all(len(ledger_row["provenance"]) == 1 for ledger_row in
                   [json.loads(line) for line in (root / "same_doi_title_conflict" / "output" / "reference_ledger.jsonl").read_text(encoding="utf-8").splitlines()])
        checks.append("same DOI + conflicting titles: kept separate, unresolved, zero strict hits")

        title_conflict = {
            "case_id": "SELF-SAME-TITLE-DOI-CONFLICT", "notice": NOTICE,
            "reference_set": [
                {"doi": "10.99999/self.one", "title": "Synthetic Shared Title", "authors": ["A Self"], "year": 2024, "version": "preprint"},
                {"doi": "10.99999/self.two", "title": "Synthetic Shared Title", "authors": ["A Self"], "year": 2024, "version": "vor"}
            ],
            "queries": [{"query_id": "q", "phase": "baseline", "query": "Synthetic Shared Title", "hits": []}]
        }
        data = run_case(script, root, "same_title_doi_conflict", title_conflict, 2)
        assert data["manifest"]["counts"]["unique_works"] == 2
        assert data["manifest"]["counts"]["unresolved"] == 2
        assert any(d["type"] == "identity_conflict" for d in data["identity"]["decisions"])
        checks.append("same title + conflicting DOI/version: no silent preprint/VOR merge")

        empty = {
            "case_id": "SELF-EMPTY-REFERENCE-SET", "notice": NOTICE,
            "reference_set": [],
            "queries": [{"query_id": "q-empty", "phase": "baseline", "query": "no denominator", "hits": []}]
        }
        data = run_case(script, root, "empty_reference_set", empty, 2)
        assert data["result"]["status"] == "partial"
        assert data["manifest"]["counts"]["raw_records"] == 0
        assert data["manifest"]["counts"]["eligible_unique_works"] == 0
        assert data["result"]["coverage"]["after"]["strict"]["coverage"] is None
        checks.append("empty reference set: partial, zero denominator, null coverage")

        malformed = {
            "case_id": "SELF-MALFORMED-NUMERIC-ID", "notice": NOTICE,
            "known_references": [{"reference_id": "bad", "pmid": "PMID:abc123"}],
            "queries": [{"query_id": "q", "phase": "baseline", "query": "PMID:123",
                         "hits": [{"pmid": "123"}]}]
        }
        data = run_case(script, root, "malformed_numeric_id", malformed, 2)
        assert data["manifest"]["counts"]["unresolved"] == 1
        assert data["result"]["coverage"]["after"]["strict"]["numerator"] == 0
        with (root / "malformed_numeric_id" / "output" / "hit_matrix.csv").open(encoding="utf-8", newline="") as handle:
            assert all(row["verified_hit"] == "false" for row in csv.DictReader(handle))
        checks.append("malformed PMID: letters are not stripped to manufacture a strict numeric-ID hit")

        contract = {
            "case_id": "SELF-CONTRACT-FIELDS", "notice": NOTICE,
            "output_contract": {
                "required_fields": ["case_id", "status"],
                "fields": {"coverage_after": "number", "mystery_field": "not mapped"},
                "properties": {"residual_references": "array"},
                "list": ["hit_matrix", "change_log"]
            },
            "known_references": [{"doi": "10.99999/self.ok", "title": "Synthetic Contract Work",
                                   "authors": ["C Self"], "year": 2023}],
            "queries": [{"query_id": "q-ok", "phase": "baseline", "query": "doi:10.99999/self.ok",
                         "hits": [{"DOI": "10.99999/SELF.OK", "title": "Synthetic Contract Work",
                                   "author": [{"family": "Self", "given": "C"}], "published": "2023"}]}]
        }
        data = run_case(script, root, "contract_all_fields", contract, 2)
        result = data["result"]
        expected = {"case_id", "status", "coverage_after", "mystery_field", "residual_references", "hit_matrix", "change_log"}
        assert expected <= set(result), "missing contract fields: %s" % sorted(expected - set(result))
        assert result["mystery_field"] is None
        assert result["coverage_after"] == 1.0
        assert result["residual_references"] == []
        assert result["status"] == "partial"
        assert result["unknown_output_contract_fields"] == ["mystery_field"]
        checks.append("mixed output_contract: all fields emitted; unknown=null and partial")

        print(json.dumps({"status": "ok", "checks": checks, "notice": NOTICE}, ensure_ascii=False, indent=2))
        return 0
    finally:
        if root.exists():
            shutil.rmtree(root)


if __name__ == "__main__":
    sys.exit(main())
