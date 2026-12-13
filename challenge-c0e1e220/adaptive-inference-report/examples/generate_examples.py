#!/usr/bin/env python3
"""Generate the tiny, clearly synthetic CSV/case/task/contract fixtures."""
import argparse
import csv
import json
from pathlib import Path

FIELDS = ["case_id", "status", "cleaning", "descriptive", "hypothesis_test", "effect_size",
          "confidence_interval", "interpretation", "limitations", "visualizations", "uncertainty",
          "exceptions", "change_records", "sources"]


def write_json(path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def write_csv(path, fieldnames, rows):
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=fieldnames)
        writer.writeheader()
        writer.writerows(rows)


def write_fixtures(root):
    root = Path(root)
    independent = [
        {"row_id": "c1", "group": "control", "score": 1},
        {"row_id": "c2", "group": "control", "score": 2},
        {"row_id": "c3", "group": "control", "score": 3},
        {"row_id": "c4", "group": "control", "score": 4},
        {"row_id": "c5", "group": "control", "score": 5},
        {"row_id": "t1", "group": "treatment", "score": 2},
        {"row_id": "t2", "group": "treatment", "score": 3},
        {"row_id": "t3", "group": "treatment", "score": 4},
        {"row_id": "t4", "group": "treatment", "score": 5},
        {"row_id": "t5", "group": "treatment", "score": 6},
        # Exact duplicate: drop_beyond_first leaves the ten observations above unchanged.
        {"row_id": "c1", "group": "control", "score": 1},
        # Missing outcome: excluded only from the score analysis and counted.
        {"row_id": "cx", "group": "control", "score": ""},
    ]
    write_csv(root / "independent.csv", ["row_id", "group", "score"], independent)
    # y = 1 + 2*x + residual, residuals [-1,1,0,0,1,-1].  Residuals sum to
    # zero and are orthogonal to x, so OLS slope/intercept are exactly 2/1.
    xs = [1, 2, 3, 4, 5, 6]
    ys = [2, 6, 7, 9, 12, 12]
    write_csv(root / "regression.csv", ["id", "dose", "response"],
              [{"id": i + 1, "dose": x, "response": y} for i, (x, y) in enumerate(zip(xs, ys))])
    case = {
        "case_id": "c0e1e220-synthetic-independent",
        "synthetic": True,
        "design": "independent",
        "group": "group",
        "group_order": ["control", "treatment"],
        "outcome": "score",
        "alpha": 0.05,
        "unit": "points",
        "duplicate_policy": "drop_beyond_first",
        "data_file": "independent.csv",
        "note": "纯合成教学数据；不代表任何真实研究。"
    }
    write_json(root / "case.json", case)
    (root / "task.md").write_text(
        "# 合成独立两组任务\n\n"
        "估计 treatment − control 的总体均值差。使用 Welch 默认路线，不以正态性检验选择检验。\n"
        "报告原始观测、均值差及 95% CI；不要自动删除异常值。\n\n"
        "显式字段如下（task 中的键值会覆盖 case 同名字段）：\n"
        "design: independent\n"
        "group: group\n"
        "outcome: score\n"
        "alpha: 0.05\n",
        encoding="utf-8")
    write_json(root / "output_contract.json", {"required_fields": FIELDS})


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--input-dir", default=str(Path(__file__).resolve().parent / "example_input"))
    args = parser.parse_args()
    write_fixtures(args.input_dir)
    print(Path(args.input_dir).resolve())


if __name__ == "__main__":
    main()
