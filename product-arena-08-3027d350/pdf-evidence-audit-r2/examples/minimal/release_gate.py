#!/usr/bin/env python3
"""SYNTHETIC release gate for deterministic artifacts and strict evidence/contracts."""
import argparse
import hashlib
import importlib.util
import json
from pathlib import Path
import shutil
import subprocess
import sys

HERE = Path(__file__).resolve().parent
SKILL = HERE.parents[1]


def load(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def snapshot(root):
    return {str(p.relative_to(root)): hashlib.sha256(p.read_bytes()).hexdigest()
            for p in sorted(root.rglob("*")) if p.is_file() and p.suffix != ".png"}


def run(cmd):
    return subprocess.run(cmd, text=True, stdout=subprocess.PIPE, stderr=subprocess.PIPE)


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--work", required=True)
    args = ap.parse_args()
    root = Path(args.work).resolve()
    root.mkdir(parents=True, exist_ok=True)
    checks = []

    def check(name, fn):
        try:
            detail = fn()
            checks.append({"name": name, "pass": True, "detail": detail})
        except Exception as exc:
            checks.append({"name": name, "pass": False, "detail": str(exc)})

    generate = HERE / "generate_example.py"
    pdf = root / "synthetic.pdf"
    proc = run([sys.executable, str(generate), "--output", str(pdf)])
    assert proc.returncode == 0, proc.stderr
    inp = root / "input"
    inp.mkdir(exist_ok=True)
    shutil.copyfile(pdf, inp / pdf.name)
    case = {"case_id": "SYNTHETIC-release-gate", "synthetic": True,
            "question": "Synthetic transcription and provenance test only.",
            "output_contract": {"answer": {"type": "string"}, "found": {"type": "boolean"},
                                "count": {"type": "integer"}, "evidence": {"type": "array"}}}
    case_path = root / "case.json"
    case_path.write_text(json.dumps(case) + "\n", encoding="utf-8")
    out = root / "output"
    cmd = [sys.executable, str(SKILL / "scripts/pdf_audit.py"), "--case", str(case_path),
           "--input-dir", str(inp), "--work", str(root / "work"), "--output", str(out)]
    assert run(cmd).returncode == 0
    first = snapshot(out)

    def determinism():
        assert run(cmd).returncode == 0
        second = snapshot(out)
        changed = sorted(k for k in first.keys() | second.keys() if first.get(k) != second.get(k))
        assert not changed, "non-deterministic artifacts: " + ", ".join(changed)
        return {"files_compared": len(second)}

    check("repeat_run_byte_determinism", determinism)

    finalizer = load("release_finalizer", SKILL / "scripts/finalize_result.py")
    parser = load("release_parser", SKILL / "scripts/pdf_audit.py")
    check("nonnullable_contract_rejects_null", lambda: (_ for _ in ()).throw(AssertionError("None accepted"))
          if finalizer.type_matches(None, {"type": "string"}) else {"string_null": "rejected"})
    check("boolean_placeholder_has_boolean_type", lambda: {"placeholder": parser.placeholder_for({"type": "boolean"})}
          if parser.placeholder_for({"type": "boolean"}) is False else (_ for _ in ()).throw(AssertionError("boolean placeholder is not false")))

    def no_sparse_prose_table():
        tables = json.loads((out / "tables.json").read_text(encoding="utf-8"))["tables"]
        assert len(tables) == 1 and tables[0]["page"] == 1, [(t["page"], t["detection_strategy"]) for t in tables]
        assert tables[0]["data"] == [["Sample", "Alpha", "Beta"], ["S1", "1.0", "2.0"], ["S2", "3.0", "4.0"]]
        return {"table_count": len(tables), "sparse_page_2_rejected": True}

    check("sparse_prose_not_misclassified_as_table", no_sparse_prose_table)

    def fabricated_quote():
        result = json.loads((out / "result.json").read_text(encoding="utf-8"))
        block = next(json.loads(line) for line in (out / "blocks.jsonl").read_text(encoding="utf-8").splitlines() if line)
        result.update({"answer": "Synthetic only", "found": True, "count": 1,
                       "task_adaptation_required": False, "result_scope": "synthetic_transcription",
                       "change_records": [{"event": "agent_adaptation_synthetic"}],
                       "evidence": [{"id": block["block_id"], "kind": "block", "page": block["page"],
                                     "bbox": block["bbox"], "quote": "FABRICATED TEXT NOT IN SOURCE"}]})
        (out / "result.json").write_text(json.dumps(result) + "\n", encoding="utf-8")
        proc = run([sys.executable, str(SKILL / "scripts/finalize_result.py"), "--case", str(case_path),
                    "--output", str(out), "--status", "success"])
        assert proc.returncode == 2, "finalizer accepted a fabricated quote"
        assert "quote" in proc.stderr.lower(), proc.stderr
        return {"rejection": proc.stderr.strip()}

    check("fabricated_quote_rejected", fabricated_quote)

    def valid_finalization():
        result = json.loads((out / "result.json").read_text(encoding="utf-8"))
        block = next(json.loads(line) for line in (out / "blocks.jsonl").read_text(encoding="utf-8").splitlines() if line)
        result["evidence"] = [{"id": block["block_id"], "kind": "block", "page": block["page"],
                               "bbox": block["bbox"], "quote": block["text"]}]
        (out / "result.json").write_text(json.dumps(result) + "\n", encoding="utf-8")
        proc = run([sys.executable, str(SKILL / "scripts/finalize_result.py"), "--case", str(case_path),
                    "--output", str(out), "--status", "success"])
        assert proc.returncode == 0, proc.stderr
        audit = json.loads((out / "delivery_audit.json").read_text(encoding="utf-8"))
        assert audit["status"] == "success" and audit["citation_checks"] == "passed"
        return audit

    check("adapted_result_end_to_end_success", valid_finalization)
    report = {"synthetic": True, "status": "success" if all(c["pass"] for c in checks) else "failed", "checks": checks}
    (root / "release_checks.json").write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(report, indent=2))
    return 0 if report["status"] == "success" else 1


if __name__ == "__main__":
    raise SystemExit(main())
