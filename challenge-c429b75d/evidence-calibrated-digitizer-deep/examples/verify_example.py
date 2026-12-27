#!/usr/bin/env python3
"""Independent numerical, uncertainty and SVG checks for all synthetic cases."""
from __future__ import annotations

import argparse
import csv
import json
import sys
from collections import defaultdict
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from audit_output import audit  # noqa: E402


CASES = ("linear_lines", "log_lines", "normalized_lines", "negative_bars", "jpeg_lines",
         "nonuniform_log_ticks", "same_color_lines")


def read_rows(path: Path) -> dict[str, list[tuple[float, float]]]:
    rows: dict[str, list[tuple[float, float]]] = defaultdict(list)
    with path.open(encoding="utf-8", newline="") as handle:
        reader = csv.DictReader(handle)
        assert reader.fieldnames == ["series", "x", "y"], reader.fieldnames
        for row in reader:
            rows[row["series"]].append((float(row["x"]), float(row["y"])))
    return rows


def verify_case(fixtures: Path, outputs: Path, name: str) -> dict:
    case_dir, output = fixtures / name, outputs / name
    meta = json.loads((case_dir / "meta.json").read_text(encoding="utf-8"))
    truth = json.loads((case_dir / "truth.json").read_text(encoding="utf-8"))
    recovered = read_rows(output / "data.csv")
    truth_map = {item["series"]: item for item in truth["series"]}
    log_y = meta["y_axis"]["scale"] == "log"
    metrics = {}
    for spec in meta["series"]:
        series = spec["name"]
        observed = sorted(recovered[series])
        true_points = truth_map[series]["points"]
        ox = np.array([item[0] for item in observed])
        oy = np.array([item[1] for item in observed])
        if spec["type"] == "line":
            assert len(ox) >= 100, (name, series, len(ox))
            tx = np.array([item[0] for item in true_points])
            ty = np.array([item[1] for item in true_points])
            expected = 10 ** np.interp(ox, tx, np.log10(ty)) if log_y else np.interp(ox, tx, ty)
            error = np.abs(np.log10(oy) - np.log10(expected)) if log_y else np.abs(oy - expected) / (meta["y_axis"]["max"] - meta["y_axis"]["min"])
            p95 = float(np.quantile(error, 0.95))
            assert p95 < 0.035, (name, series, p95)
            metrics[series] = {"points": len(ox), "p95_error": p95, "rmse_error": float(np.sqrt(np.mean(error ** 2)))}
        else:
            assert len(observed) == len(true_points), (name, series, len(observed))
            errors = []
            for x, y in observed:
                nearest = min(true_points, key=lambda point: abs(point[0] - x))
                errors.append((abs(x - nearest[0]), abs(y - nearest[1])))
            max_x, max_y = max(errors)
            assert max_x < 0.08 and max_y < 0.5, (name, series, max_x, max_y)
            metrics[series] = {"bars": len(observed), "max_x_error": max_x, "max_y_error": max_y}
    uncertainty = json.loads((output / "uncertainty.json").read_text(encoding="utf-8"))
    if name == "linear_lines":
        expected_errors = truth_map["signal"]["error_bars"]
        observed_errors = uncertainty["series"][0]["error_bars"]
        assert len(observed_errors) == len(expected_errors) == 5
        endpoint_error = max(max(abs(got["y_lower"] - want["y_lower"]), abs(got["y_upper"] - want["y_upper"]))
                             for got, want in zip(observed_errors, expected_errors))
        assert endpoint_error < 0.08, endpoint_error
        metrics["signal"]["error_bar_endpoint_max_error"] = endpoint_error
    if name in ("jpeg_lines", "nonuniform_log_ticks"):
        assert uncertainty["summary"]["error_bar_stems"] == 0
    audit_report = audit(output)
    assert audit_report["status"] == "passed", audit_report["errors"]
    (output / "svg_audit.json").write_text(json.dumps(audit_report, indent=2) + "\n", encoding="utf-8")
    result = json.loads((output / "result.json").read_text(encoding="utf-8"))
    assert result["status"] == "complete", result
    return {"case": name, "passed": True, "metrics": metrics, "audit": audit_report}


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--fixtures", type=Path, required=True)
    parser.add_argument("--outputs", type=Path, required=True)
    parser.add_argument("--report", type=Path, required=True)
    args = parser.parse_args()
    records = [verify_case(args.fixtures, args.outputs, name) for name in CASES]
    report = {"synthetic_example": True, "official_benchmark": False, "passed": True,
              "cases_passed": len(records), "cases_total": len(CASES), "cases": records}
    args.report.parent.mkdir(parents=True, exist_ok=True)
    args.report.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({"passed": True, "cases_passed": len(records), "report": str(args.report)}, indent=2))


if __name__ == "__main__":
    main()
