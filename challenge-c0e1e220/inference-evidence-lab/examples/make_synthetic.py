#!/usr/bin/env python3
"""Generate deterministic synthetic examples; these are never official answers."""
from __future__ import annotations

import csv
import json
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parent
SEED = 20261225
NOTICE = "合成示例：仅用于验证 Skill 流程，不是正式案例答案。"
FIELDS = ["case_id", "cleaning", "descriptive", "hypothesis_test", "effect_size",
          "confidence_interval", "interpretation", "limitations", "sources", "uncertainty",
          "summary", "visualizations"]


def write_example(name: str, shifts: list[float], labels: list[str]) -> None:
    target = ROOT / name
    target.mkdir(parents=True, exist_ok=True)
    rng = np.random.default_rng(SEED + len(labels))
    rows = []
    subject = 1
    for label, shift in zip(labels, shifts):
        for value in rng.normal(50 + shift, 5 if label != labels[-1] else 8, 34):
            rows.append({"record_id": f"R{subject:03d}", "arm": label, "score": f"{value:.8f}", "site": "synthetic"})
            subject += 1
    # Deliberate, disclosed data-quality cases: exact duplicate, missing group,
    # missing/non-numeric outcomes and extreme observations retained for analysis.
    rows.append(dict(rows[0]))
    rows.append({"record_id": f"R{subject:03d}", "arm": "", "score": "51.0", "site": "synthetic"})
    subject += 1
    rows.append({"record_id": f"R{subject:03d}", "arm": labels[0], "score": "", "site": "synthetic"})
    subject += 1
    rows.append({"record_id": f"R{subject:03d}", "arm": labels[-1], "score": "not_reported", "site": "synthetic"})
    subject += 1
    rows.append({"record_id": f"R{subject:03d}", "arm": labels[-1], "score": "95.0", "site": "synthetic"})
    for row in rows:
        row["example_notice"] = NOTICE
    with (target / "observations.csv").open("w", encoding="utf-8", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=["record_id", "arm", "score", "site", "example_notice"])
        writer.writeheader()
        writer.writerows(rows)
    case = {
        "case_id": f"synthetic-{name}-v1",
        "example_notice": NOTICE,
        "data_file": "observations.csv",
        "constraints": {
            "design": "independent groups",
            "group_column": "arm",
            "outcome_column": "score",
            "group_levels": labels,
            "reference_group": labels[0],
            "outcome_unit": "synthetic score unit",
        },
        "output_contract": {"required_fields": FIELDS},
    }
    (target / "case.json").write_text(json.dumps(case, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    task = f"""# {NOTICE}

请比较 `arm` 各独立组的数值结局 `score`。主要目标是各组算术均值及比较组−参照组的均值差；预先采用 Welch 95% CI，给 Hedges g。多组时先给 Welch omnibus，再给全部两两 Welch 比较并做 Holm 校正。报告分布诊断和秩方法敏感性，但不根据正态性 p 值或有利结果切换主分析。保留缺失、完全重复和异常记录的处理依据。观测值使用合成分数单位；不研究因果效应，也不做等效性声明。
"""
    (target / "task.md").write_text(task, encoding="utf-8")
    print(f"generated {NOTICE} {target}")


def main() -> None:
    write_example("two_group", [0.0, 4.0], ["control", "treatment"])
    write_example("multi_group", [0.0, 3.0, -2.0], ["A", "B", "C"])


if __name__ == "__main__":
    main()
