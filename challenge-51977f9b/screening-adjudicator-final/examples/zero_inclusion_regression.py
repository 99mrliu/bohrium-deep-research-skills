#!/usr/bin/env python3
"""合成回归：合法零纳入可完成，夹带未纳入证据仍须失败。"""
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys


def load(path):
    return json.loads(Path(path).read_text(encoding="utf-8"))


def save(path, value):
    Path(path).write_text(json.dumps(value, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def execute(command):
    return subprocess.run(command, text=True, capture_output=True, check=False,
                          env=dict(os.environ, PYTHONDONTWRITEBYTECODE="1"))


def main():
    if len(sys.argv) != 2:
        print("Usage: zero_inclusion_regression.py OUTPUT_DIR", file=sys.stderr)
        return 64
    here = Path(__file__).resolve().parent
    scripts = here.parent / "scripts"
    root = Path(sys.argv[1]).resolve()
    root.mkdir(parents=True, exist_ok=True)
    fixtures = root / "fixtures"
    fixtures.mkdir(exist_ok=True)
    for name in ("records.jsonl", "reviewer_a.jsonl", "reviewer_b.jsonl"):
        rows = [line for line in (here / name).read_text(encoding="utf-8").splitlines()
                if '"R06"' in line]
        assert rows, name
        (fixtures / name).write_text("\n".join(rows) + "\n", encoding="utf-8")
    (fixtures / "arbitrations.jsonl").write_text("", encoding="utf-8")
    (fixtures / "claims.json").write_text("[]\n", encoding="utf-8")
    (fixtures / "quality.json").write_text("[]\n", encoding="utf-8")
    (fixtures / "evidence.jsonl").write_text("", encoding="utf-8")
    values = load(here / "result-values.json")
    values["review"] = {
        "title": "零纳入合成综述 / synthetic, illustrative",
        "summary": "唯一合成记录 R06 经双人 TA 纳入和双人 FT 一致排除；筛选已完成，纳入集为空。"
    }
    values["conflicts"] = ["无纳入研究，不能进行纳入研究间的证据冲突综合。"]
    values["research_gaps"] = ["在本合成检索与筛选范围内，没有研究满足全文纳排标准。"]
    values["uncertainty"] = ["结论仅限单条合成记录与既定协议，不表示真实领域没有研究。"]
    save(fixtures / "values.json", values)

    out = root / "positive"
    commands = [
        [sys.executable, str(scripts / "init_result.py"), "--case", str(here / "case.json"),
         "--task", str(here / "task.md"), "--work-dir", str(root / "work"), "--output-dir", str(out)],
        [sys.executable, str(scripts / "adjudicate.py"), "--case", str(here / "case.json"),
         "--records", str(fixtures / "records.jsonl"), "--baseline-protocol", str(here / "protocol.frozen.json"),
         "--protocol", str(here / "protocol.frozen.json"), "--reviewer", f"reviewer_a={fixtures / 'reviewer_a.jsonl'}",
         "--reviewer", f"reviewer_b={fixtures / 'reviewer_b.jsonl'}", "--arbitrations", str(fixtures / "arbitrations.jsonl"),
         "--synthetic", "--output-dir", str(out)],
        [sys.executable, str(scripts / "finalize_result.py"), "--case", str(here / "case.json"),
         "--output-dir", str(out), "--values", str(fixtures / "values.json"),
         "--quality", str(fixtures / "quality.json"), "--claims", str(fixtures / "claims.json"),
         "--evidence-matrix", str(fixtures / "evidence.jsonl"), "--search-strategy", str(here / "search_strategy.json")],
    ]
    for index, command in enumerate(commands):
        completed = execute(command)
        (root / f"step-{index + 1}.stdout.log").write_text(completed.stdout, encoding="utf-8")
        (root / f"step-{index + 1}.stderr.log").write_text(completed.stderr, encoding="utf-8")
        assert completed.returncode == 0, (index + 1, completed.stderr)

    result = load(out / "result.json")
    flow = load(out / "flow.json")
    report_text = (out / "review.md").read_text(encoding="utf-8")
    assert result["status"] == "complete" and result["case_id"] == "synthetic-screening-001"
    assert result["claims"] == [] and result["evidence_matrix"] == [] and result["quality_assessments"] == []
    assert flow["included_record_ids"] == [] and flow["prisma_counts"]["studies_included"] == 0
    assert flow["prisma_counts"]["reports_excluded_ft"] == 1
    assert "去重后题录清单大小" in report_text and "除去重前识别数" not in report_text

    negative = root / "negative-unsupported-evidence"
    if negative.exists():
        shutil.rmtree(negative)
    shutil.copytree(out, negative)
    rejected = execute([
        sys.executable, str(scripts / "finalize_result.py"), "--case", str(here / "case.json"),
        "--output-dir", str(negative), "--claims", str(here / "claims.json"),
        "--evidence-matrix", str(here / "evidence_matrix.jsonl")])
    (root / "negative.stdout.log").write_text(rejected.stdout, encoding="utf-8")
    (root / "negative.stderr.log").write_text(rejected.stderr, encoding="utf-8")
    negative_result = load(negative / "result.json")
    assert rejected.returncode == 2 and negative_result["status"] == "partial"
    assert any("零纳入时 claims 必须为空数组" in error for error in negative_result["validation_errors"])
    assert any("零纳入时 evidence_matrix 必须为空数组" in error for error in negative_result["validation_errors"])

    checks = {
        "synthetic_notice": "合成示例 / synthetic, illustrative；不代表真实研究结论。",
        "zero_inclusion_complete": {
            "status": "passed", "result_status": result["status"],
            "included_record_ids": flow["included_record_ids"], "prisma_counts": flow["prisma_counts"]
        },
        "unsupported_evidence_rejected": {
            "status": "passed", "actual_exit_code": rejected.returncode,
            "result_status": negative_result["status"]
        },
        "prisma_deduplicated_wording": {"status": "passed"},
        "overall_status": "passed"
    }
    save(root / "checks.json", checks)
    print(json.dumps({"overall_status": "passed", "checks": str(root / "checks.json")}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
