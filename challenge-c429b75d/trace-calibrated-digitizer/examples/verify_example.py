#!/usr/bin/env python3
"""Independent numerical and structural checks for the synthetic example."""
import argparse
import csv
import json
from collections import defaultdict
from pathlib import Path

import numpy as np


def read_rows(path: Path) -> dict[str, list[tuple[float, float]]]:
    rows = defaultdict(list)
    with path.open(encoding="utf-8", newline="") as handle:
        reader = csv.DictReader(handle)
        assert reader.fieldnames == ["series", "x", "y"], reader.fieldnames
        for row in reader:
            rows[row["series"]].append((float(row["x"]), float(row["y"])))
    return rows


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--truth", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    truth, recovered = read_rows(args.truth), read_rows(args.output / "data.csv")
    assert set(truth) == set(recovered), (set(truth), set(recovered))
    metrics = {}
    for name, true_rows in truth.items():
        observed = sorted(recovered[name])
        assert len(observed) >= 20, (name, len(observed))
        ox = np.array([row[0] for row in observed])
        oy = np.array([row[1] for row in observed])
        tx = np.array([row[0] for row in true_rows])
        ty = np.array([row[1] for row in true_rows])
        mask = (tx >= ox.min()) & (tx <= ox.max())
        predicted = np.power(10.0, np.interp(tx[mask], ox, np.log10(oy)))
        relative = np.abs(predicted - ty[mask]) / ty[mask]
        metrics[name] = {"points": len(observed), "median_relative_error": float(np.median(relative)),
                         "p95_relative_error": float(np.quantile(relative, 0.95))}
        assert metrics[name]["p95_relative_error"] < 0.20, (name, metrics[name])
    svg = (args.output / "figure.svg").read_text(encoding="utf-8")
    assert "<text" in svg and "<image" not in svg
    result = json.loads((args.output / "result.json").read_text(encoding="utf-8"))
    assert result["case_id"] == "synthetic-log-lines-01" and result["status"] == "complete"
    report = {"synthetic_example": True, "official_benchmark": False, "passed": True, "metrics": metrics}
    (args.output / "verification.json").write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    main()
