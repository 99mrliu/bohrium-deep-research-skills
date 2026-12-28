#!/usr/bin/env python3
"""SYNTHETIC failure reproduction for OCR fidelity, determinism, and package rules."""
import argparse
import hashlib
import importlib.util
import json
from pathlib import Path
import subprocess
import sys

HERE = Path(__file__).resolve().parent
SKILL = HERE.parents[1]


def run(cmd):
    return subprocess.run(cmd, text=True, stdout=subprocess.PIPE, stderr=subprocess.PIPE)


def snapshot(root):
    return {str(p.relative_to(root)): hashlib.sha256(p.read_bytes()).hexdigest()
            for p in sorted(root.rglob("*")) if p.is_file()}


def load(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--work", required=True)
    args = ap.parse_args()
    root = Path(args.work).resolve()
    root.mkdir(parents=True, exist_ok=True)
    checks = []

    def check(name, fn):
        try:
            checks.append({"name": name, "pass": True, "detail": fn()})
        except Exception as exc:
            checks.append({"name": name, "pass": False, "detail": str(exc)})

    proc = run([sys.executable, str(SKILL / "scripts/make_synthetic_fixture.py"), "--output-dir", str(root)])
    assert proc.returncode == 0, proc.stderr
    case_path = root / "input/case.json"
    out = root / "output"
    cmd = [sys.executable, str(SKILL / "scripts/scan_ocr_guard.py"), "--case", str(case_path),
           "--input-dir", str(root / "input"), "--work", str(root / "work"), "--output", str(out),
           "--ocr-backend", "tesseract"]
    assert run(cmd).returncode == 0, run(cmd).stderr
    first = snapshot(out)

    def determinism():
        assert run(cmd).returncode == 0
        changed = sorted(k for k in first.keys() | snapshot(out).keys() if first.get(k) != snapshot(out).get(k))
        assert not changed, "non-deterministic artifacts: " + ", ".join(changed)
        return {"files_compared": len(first)}

    check("repeat_run_byte_determinism", determinism)
    check("text_only_package_extensions", lambda: {"unsupported": []}
          if not list(SKILL.rglob("*.swift")) else (_ for _ in ()).throw(AssertionError("bundle contains unsupported .swift source")))
    blocks = [json.loads(line) for line in (out / "blocks.jsonl").read_text(encoding="utf-8").splitlines() if line]
    ocr_blocks = [b for b in blocks if b.get("backend") == "tesseract"]
    check("dual_pass_consensus_recorded", lambda: {"blocks": len(ocr_blocks)}
          if ocr_blocks and all("consensus_score" in b for b in ocr_blocks)
          else (_ for _ in ()).throw(AssertionError("OCR blocks lack dual-pass consensus_score")))

    finalizer = load("ocr_failure_finalizer", SKILL / "scripts/finalize_result.py")
    check("strict_contract_type_helper", lambda: {"present": True}
          if hasattr(finalizer, "type_matches") and not finalizer.type_matches(None, {"type": "string"})
          else (_ for _ in ()).throw(AssertionError("no strict non-null contract validator")))

    def quote_gate():
        assert ocr_blocks, "no OCR block available for negative test"
        result = json.loads((out / "result.json").read_text(encoding="utf-8"))
        block = ocr_blocks[0]
        result["evidence"] = [{"block_id": block["block_id"], "page": block["page"],
                               "bbox": block["bbox"], "quote": "FABRICATED OCR TEXT"}]
        (out / "result.json").write_text(json.dumps(result) + "\n", encoding="utf-8")
        proc = run([sys.executable, str(SKILL / "scripts/finalize_result.py"), "--case", str(case_path),
                    "--output", str(out), "--status", "partial"])
        assert proc.returncode == 2 and "quote" in proc.stderr.lower(), proc.stderr or "fabricated quote accepted"
        return {"rejection": proc.stderr.strip()}

    check("fabricated_quote_rejected", quote_gate)
    report = {"synthetic": True, "status": "success" if all(c["pass"] for c in checks) else "failed", "checks": checks}
    (root / "failure_checks.json").write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(report, indent=2))
    return 0 if report["status"] == "success" else 1


if __name__ == "__main__":
    raise SystemExit(main())
