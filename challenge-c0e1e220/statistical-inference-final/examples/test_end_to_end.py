#!/usr/bin/env python3
"""End-to-end synthetic design, failure, tamper and determinism checks.

All data are generated locally and labelled synthetic; no official case or answer is used.
"""
from __future__ import annotations
import csv
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import numpy as np

ROOT = Path(__file__).resolve().parents[1]
BASE = ROOT / "examples" / "e2e_output"
PYTHON = sys.executable


def run(case: Path, out: Path, work: Path) -> subprocess.CompletedProcess:
    work.mkdir(parents=True, exist_ok=True)
    return subprocess.run([PYTHON, "-B", str(ROOT/"scripts/lineage_pipeline.py"), "--case", str(case),
                           "--task", str(case.parent/"task.md"), "--input-root", str(case.parent),
                           "--work", str(work), "--output", str(out), "--seed", "20261225"],
                          text=True, capture_output=True, env={**os.environ, "PYTHONDONTWRITEBYTECODE": "1"})


def make_case(root: Path, name: str, rows, columns, constraints, task="合成示例，不是正式答案。", contract=None):
    folder = root/name
    folder.mkdir(parents=True, exist_ok=True)
    with (folder/"data.csv").open("w", encoding="utf-8", newline="") as f:
        writer = csv.writer(f, lineterminator="\n"); writer.writerow(columns); writer.writerows(rows)
    case = {"case_id": "synthetic-"+name, "synthetic_example": True, "data_file": "data.csv",
            "constraints": constraints, "output_contract": {"required_fields": contract or [
                "case_id", "status", "cleaning", "descriptive", "hypothesis_test", "effect_size",
                "confidence_interval", "interpretation", "limitations", "sources", "uncertainty", "change_records"]}}
    (folder/"case.json").write_text(json.dumps(case, ensure_ascii=False, indent=2)+"\n", encoding="utf-8")
    (folder/"task.md").write_text(task+"\n", encoding="utf-8")
    return folder/"case.json"


def audit(case: Path, out: Path):
    return subprocess.run([PYTHON, "-B", str(ROOT/"scripts/lineage_check.py"), "--case", str(case), "--output", str(out)],
                          text=True, capture_output=True)


def scientific_projection(value):
    if isinstance(value, dict):
        return {k: scientific_projection(v) for k, v in value.items() if k not in {"started_at", "finished_at", "created_at"}}
    if isinstance(value, list):
        return [scientific_projection(v) for v in value]
    return value


def main():
    if BASE.exists():
        BASE.resolve().relative_to(ROOT.resolve())
        shutil.rmtree(BASE)
    BASE.mkdir(parents=True)
    root = BASE/"inputs"; root.mkdir()
    specs = []
    # Deliberate nonlinearity/outlier and missing y: diagnostics must not switch method.
    rows = [[x, 0.7*x + (x % 3)*0.4 + 1] for x in range(1, 13)]
    rows[3][1] = ""; rows[8][1] = 15
    specs.append(make_case(root, "correlation", rows, ["dose", "response"],
                           {"design": "correlation", "x_column": "dose", "y_column": "response", "alpha": .05}))
    specs.append(make_case(root, "regression", [[x, 2*x+1+((x%2)*.2)] for x in range(1, 13)], ["dose", "response"],
                           {"design": "simple_linear_regression", "x_column": "dose", "y_column": "response"}))
    specs.append(make_case(root, "three_group", [[str(level), 1.0*level+i*.1+(i%2)*.03] for level in (1, 2, 3) for i in range(6)],
                           ["arm", "response"], {"group_column": "arm", "outcome_column": "response", "group_order": ["2", "1", "3"]}))
    specs.append(make_case(root, "zero_variance", [[x, 2*x+1] for x in range(1, 7)], ["dose", "response"],
                           {"design": "simple_linear_regression", "x_column": "dose", "y_column": "response"}))
    specs.append(make_case(root, "correlation_missing_xy", [[x, x*x] for x in range(1, 7)], ["dose", "response"],
                           {"design": "correlation", "outcome_column": "response"}))
    specs.append(make_case(root, "high_missing", [["a", i if i < 4 else ""] for i in range(8)] + [["b", i] for i in range(8)],
                           ["arm", "response"], {"group_column": "arm", "outcome_column": "response"}))
    for case in specs:
        name = case.parent.name; out = BASE/name/"output"; work = BASE/name/"work"
        proc = run(case, out, work)
        assert proc.returncode == 0, (name, proc.stderr)
        result = json.loads((out/"result.json").read_text())
        check = audit(case, out)
        assert check.returncode == 0, (name, check.stdout, check.stderr)
        if name in {"zero_variance", "high_missing", "correlation_missing_xy"}:
            assert result["status"] == "partial", (name, result["status"])
        else:
            assert result["status"] == "completed", (name, result["status"])
        # Second full execution: scientific content must match after excluding declared wall-clock provenance.
        out2 = BASE/name/"output_repeat"
        proc2 = run(case, out2, BASE/name/"work_repeat")
        assert proc2.returncode == 0
        result2 = json.loads((out2/"result.json").read_text())
        left = json.dumps(scientific_projection(result), sort_keys=True).replace(str(out), "<OUTPUT>").replace(str(work), "<WORK>")
        right = json.dumps(scientific_projection(result2), sort_keys=True).replace(str(out2), "<OUTPUT>").replace(str(BASE/name/"work_repeat"), "<WORK>")
        assert left == right, name+" nondeterministic scientific result"
        print("PASS", name, "status="+result["status"], "audit=0", "deterministic_scientific_projection=yes")
    # Report tampering must fail semantic lint even when every other file is untouched.
    report = BASE/"correlation/output/report.md"
    text = report.read_text()
    r = json.loads((BASE/"correlation/output/result.json").read_text())["hypothesis_test"]["r"]
    text = text.replace(f"{r:.8g}", f"{(-r if r else 1):.8g}", 1)
    report.write_text(text)
    tamper = audit(specs[0], BASE/"correlation/output")
    assert tamper.returncode != 0, "report direction tampering accepted"
    report.write_text(text.replace(f"{(-r if r else 1):.8g}", f"{r:.8g}", 1))
    print("PASS report_tamper_rejected")
    # Truly missing input produces failed result with all contract fields, never fabricated numbers.
    failed_dir = BASE/"failure"; failed_dir.mkdir()
    case = {"case_id": "synthetic-no-data", "synthetic_example": True, "output_contract": {"required_fields": ["case_id", "cleaning", "hypothesis_test", "interpretation", "limitations"]}}
    failed_case = failed_dir/"case.json"; failed_case.write_text(json.dumps(case)+"\n")
    (failed_dir/"task.md").write_text("合成示例：无数据失败复现。\n")
    proc = run(failed_case, failed_dir/"output", failed_dir/"work")
    assert proc.returncode == 2
    failed = json.loads((failed_dir/"output/result.json").read_text())
    assert failed["status"] == "failed" and all(k in failed for k in case["output_contract"]["required_fields"])
    assert failed["hypothesis_test"]["status"] == "not_run"
    print("PASS missing_input_failed_honestly")
    for folder in list(BASE.iterdir()):
        if folder.is_dir():
            for generated in ("work", "work_repeat", "output_repeat"):
                target = folder/generated
                if target.exists():
                    shutil.rmtree(target)
    print("ALL END-TO-END CHECKS PASSED")

if __name__ == "__main__":
    main()
