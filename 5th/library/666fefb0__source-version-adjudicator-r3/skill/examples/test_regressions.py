#!/usr/bin/env python3
"""Synthetic regression tests for contract, inspection, and recovery behavior."""
from __future__ import annotations

import argparse
import importlib.util
import json
import os
from pathlib import Path
import stat
import subprocess
import sys


def load_module(script: Path):
    spec = importlib.util.spec_from_file_location("adjudicator_under_test", script)
    module = importlib.util.module_from_spec(spec)
    assert spec.loader is not None
    spec.loader.exec_module(module)
    return module


def write_json(path: Path, value) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")


def run_cli(script: Path, *arguments: str) -> subprocess.CompletedProcess:
    return subprocess.run(
        [sys.executable, str(script), *arguments],
        capture_output=True,
        text=True,
        check=False,
    )


def make_blank_pdf(path: Path) -> None:
    """Create a valid, wholly synthetic one-page PDF with no text stream."""
    objects = [
        b"<< /Type /Catalog /Pages 2 0 R >>",
        b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
        b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 200 200] >>",
    ]
    data = bytearray(b"%PDF-1.4\n")
    offsets = [0]
    for number, body in enumerate(objects, 1):
        offsets.append(len(data))
        data.extend(f"{number} 0 obj\n".encode("ascii") + body + b"\nendobj\n")
    xref = len(data)
    data.extend(f"xref\n0 {len(objects) + 1}\n".encode("ascii"))
    data.extend(b"0000000000 65535 f \n")
    for offset in offsets[1:]:
        data.extend(f"{offset:010d} 00000 n \n".encode("ascii"))
    data.extend(
        f"trailer\n<< /Size {len(objects) + 1} /Root 1 0 R >>\nstartxref\n{xref}\n%%EOF\n".encode("ascii")
    )
    path.write_bytes(data)


def test_contract_and_queries(module) -> None:
    schema_case = {
        "case_id": "synthetic-schema",
        "output_contract": {
            "title": "Schema title, not an output field",
            "type": "object",
            "properties": {
                "documents": {"type": "array"},
                "flag": {"type": "boolean"},
            },
            "required": ["documents"],
        },
    }
    fields = module.required_fields(schema_case)
    assert fields == ["documents", "flag"], fields

    direct_case = {
        "case_id": "synthetic-direct-contract",
        "output_contract": {
            "documents": [],
            "flag": False,
            "count": 0,
            "note": "",
            "nothing": None,
            "nested": {"type": "string"},
        },
    }
    fields = module.required_fields(direct_case)
    assert fields == ["documents", "flag", "count", "note", "nothing", "nested"], fields

    query_case = {"queries": [{"id": "q1", "question": "Synthetic question"}]}
    unanswered = module.unanswered_queries(query_case, {"search_log": "This is only an operation log."})
    assert unanswered == ["q1"], unanswered
    unanswered = module.unanswered_queries(
        query_case,
        {"payload": {"answers": [{"query_id": "q1", "answer": "synthetic answer"}]}},
    )
    assert unanswered == [], unanswered


def test_inspection_failures(module, script: Path, root: Path) -> None:
    input_dir = root / "input"
    library = input_dir / "library"
    library.mkdir(parents=True)
    write_json(input_dir / "case.json", {"case_id": "synthetic-inspection", "output_contract": {}})
    (input_dir / "task.md").write_text("Wholly synthetic inspection regression.\n", encoding="utf-8")
    make_blank_pdf(library / "blank.pdf")
    (library / "replacement.txt").write_bytes(b"synthetic invalid UTF-8: \xff\n")
    denied = library / "denied.txt"
    denied.write_text("synthetic denied content\n", encoding="utf-8")
    denied.chmod(0)
    try:
        if os.access(denied, os.R_OK):
            raise AssertionError("Permission regression requires a non-root test user.")
        completed = run_cli(
            script,
            "inspect",
            "--input", str(input_dir),
            "--work", str(root / "work"),
            "--output", str(root / "output"),
        )
        assert completed.returncode == 0, completed.stderr
    finally:
        denied.chmod(stat.S_IRUSR | stat.S_IWUSR)
    inspection = json.loads((root / "work/inspection.json").read_text(encoding="utf-8"))
    inventory = {item["path"]: item for item in inspection["inventory"]}
    blank = inventory["library/blank.pdf"]
    denied_item = inventory["library/denied.txt"]
    assert blank["extraction_status"] == "no_text_extracted", blank
    assert inventory["library/replacement.txt"]["extraction_status"] == "ok_with_replacement", inventory["library/replacement.txt"]
    assert denied_item["extraction_status"] == "permission_denied", denied_item
    assert denied_item["sha256"] is None, denied_item
    assert denied_item["permissions"]["mode"] == oct(0), denied_item
    assert any(item["path"] == "library" for item in inspection["directories"]), inspection["directories"]
    assert any("permission_denied" in warning for warning in inspection["warnings"]), inspection["warnings"]
    result = json.loads((root / "output/result.json").read_text(encoding="utf-8"))
    assert result["status"] == "partial" and result["partial"] is True, result
    assert any("library/denied.txt: permission_denied" in error for error in result["errors"]), result
    decisions = {"output": {}, "evidence": [], "observations": [], "relations": [], "contradictions": [], "operations": []}
    write_json(root / "decisions.json", decisions)
    common = ("--input", str(input_dir), "--work", str(root / "work"), "--decisions", str(root / "decisions.json"))
    validated = run_cli(script, "validate", *common)
    assert validated.returncode == 0, validated.stderr
    finalized = run_cli(script, "finalize", *common, "--output", str(root / "output"))
    assert finalized.returncode != 0, finalized.stdout
    result = json.loads((root / "output/result.json").read_text(encoding="utf-8"))
    assert result["status"] == "partial" and result["partial"] is True, result
    assert any("library/denied.txt: permission_denied" in error for error in result["errors"]), result


def test_failed_operation_receipts(script: Path, root: Path) -> None:
    input_dir = root / "input"
    input_dir.mkdir(parents=True)
    write_json(input_dir / "case.json", {"case_id": "synthetic-recovery", "output_contract": {}})
    (input_dir / "task.md").write_text("Wholly synthetic failed-operation regression.\n", encoding="utf-8")
    source = input_dir / "source.txt"
    source.write_text("synthetic recovery payload\n", encoding="utf-8")
    output = root / "output"
    output.mkdir()
    (output / "blocked.txt").write_text("pre-existing differing output\n", encoding="utf-8")
    inspect = run_cli(
        script, "inspect", "--input", str(input_dir), "--work", str(root / "work"), "--output", str(output)
    )
    assert inspect.returncode == 0, inspect.stderr
    inspection = json.loads((root / "work/inspection.json").read_text(encoding="utf-8"))
    digest = next(item["sha256"] for item in inspection["inventory"] if item["path"] == "source.txt")
    decisions = {
        "output": {},
        "evidence": [],
        "observations": [],
        "relations": [],
        "contradictions": [],
        "operations": [
            {"op": "recover_file", "source_path": "source.txt", "expected_sha256": digest, "destination": "recovered/source.txt"},
            {"op": "write_text", "destination": "blocked.txt", "text": "new synthetic content\n"},
            {"op": "write_text", "destination": "never-written.txt", "text": "must be skipped\n"},
        ],
    }
    write_json(root / "decisions.json", decisions)
    common = ("--input", str(input_dir), "--work", str(root / "work"), "--decisions", str(root / "decisions.json"))
    validated = run_cli(script, "validate", *common)
    assert validated.returncode == 0, validated.stderr
    validation = json.loads((root / "work/validation.json").read_text(encoding="utf-8"))
    assert "" not in validation["missing_evidence"], validation
    executed = run_cli(script, "execute", *common, "--output", str(output))
    assert executed.returncode != 0, executed.stdout
    execution = json.loads((root / "work/execution.json").read_text(encoding="utf-8"))
    statuses = [item["status"] for item in execution["operations"]]
    assert statuses == ["completed", "failed", "skipped"], execution
    assert not any("operation 1: operation 1:" in error for error in execution["errors"]), execution
    assert (output / "recovered/source.txt").read_bytes() == source.read_bytes()
    assert not (output / "never-written.txt").exists()
    finalized = run_cli(script, "finalize", *common, "--output", str(output))
    assert finalized.returncode != 0, finalized.stdout
    result = json.loads((output / "result.json").read_text(encoding="utf-8"))
    assert result["status"] == "partial" and result["partial"] is True, result
    assert result["errors"], result
    assert [item["status"] for item in result["adjudication"]["operations"]] == statuses, result


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--script", type=Path, required=True)
    parser.add_argument("--root", type=Path, required=True)
    args = parser.parse_args()
    script = args.script.resolve()
    root = args.root.resolve()
    root.mkdir(parents=True, exist_ok=True)
    module = load_module(script)
    tests = [
        ("contract_and_queries", lambda: test_contract_and_queries(module)),
        ("inspection_failures", lambda: test_inspection_failures(module, script, root / "inspection")),
        ("failed_operation_receipts", lambda: test_failed_operation_receipts(script, root / "recovery")),
    ]
    failures = []
    for name, test in tests:
        try:
            test()
        except Exception as exc:
            failures.append({"test": name, "error": str(exc)})
            print(json.dumps({"test": name, "passed": False, "error": str(exc)}, ensure_ascii=False))
        else:
            print(json.dumps({"test": name, "passed": True}, ensure_ascii=False))
    print(json.dumps({"synthetic_regressions": "passed" if not failures else "failed", "failures": failures}, ensure_ascii=False))
    return 1 if failures else 0


if __name__ == "__main__":
    raise SystemExit(main())
