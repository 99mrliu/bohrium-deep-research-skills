#!/usr/bin/env python3
"""Reproduce measurable failures of an older digitizer on synthetic charts."""
from __future__ import annotations

import argparse
import csv
import importlib.util
import json
import math
import subprocess
import sys
from collections import defaultdict
from pathlib import Path

import numpy as np


def load_generator(path: Path):
    spec = importlib.util.spec_from_file_location("fixture_generator", path)
    module = importlib.util.module_from_spec(spec)
    assert spec.loader is not None
    spec.loader.exec_module(module)
    return module


def run_digitizer(script: Path, case_dir: Path, output: Path) -> dict:
    output.mkdir(parents=True, exist_ok=True)
    command = [sys.executable, str(script), str(case_dir / ("chart.jpg" if (case_dir / "chart.jpg").exists() else "chart.png")),
               str(case_dir / "meta.json"), str(output)]
    completed = subprocess.run(command, text=True, capture_output=True, check=False)
    return {"command": command, "returncode": completed.returncode, "stdout": completed.stdout, "stderr": completed.stderr}


def read_csv(path: Path) -> dict[str, list[tuple[float, float]]]:
    rows: dict[str, list[tuple[float, float]]] = defaultdict(list)
    with path.open(encoding="utf-8", newline="") as handle:
        reader = csv.DictReader(handle)
        if reader.fieldnames != ["series", "x", "y"]:
            raise ValueError(f"bad CSV header: {reader.fieldnames}")
        for row in reader:
            rows[row["series"]].append((float(row["x"]), float(row["y"])))
    return rows


def interpolate_truth(x: float, points: list[list[float]], log_y: bool) -> float:
    tx = np.array([point[0] for point in points])
    ty = np.array([point[1] for point in points])
    order = np.argsort(tx)
    tx, ty = tx[order], ty[order]
    if log_y:
        return float(10 ** np.interp(x, tx, np.log10(ty)))
    return float(np.interp(x, tx, ty))


def score_case(case_dir: Path, output: Path) -> dict:
    meta = json.loads((case_dir / "meta.json").read_text(encoding="utf-8"))
    truth = json.loads((case_dir / "truth.json").read_text(encoding="utf-8"))
    truth_map = {item["series"]: item for item in truth["series"]}
    recovered = read_csv(output / "data.csv")
    log_y = meta["y_axis"]["scale"] == "log"
    metrics = {}
    failures = []
    for spec in meta["series"]:
        name = spec["name"]
        observed = sorted(recovered.get(name, []))
        true_points = truth_map[name]["points"]
        if not observed:
            failures.append(f"{name}: no rows")
            continue
        ox = np.array([item[0] for item in observed])
        oy = np.array([item[1] for item in observed])
        if spec["type"] == "line":
            mask = (ox >= min(p[0] for p in true_points)) & (ox <= max(p[0] for p in true_points))
            ox, oy = ox[mask], oy[mask]
            if len(ox) < 20:
                failures.append(f"{name}: only {len(ox)} line points")
                continue
            expected = np.array([interpolate_truth(float(x), true_points, log_y) for x in ox])
            if log_y:
                error = np.abs(np.log10(oy) - np.log10(expected))
                p95 = float(np.quantile(error, 0.95))
                rmse = float(np.sqrt(np.mean(error ** 2)))
            else:
                span = max(float(meta["y_axis"]["max"] - meta["y_axis"]["min"]), 1e-12)
                error = np.abs(oy - expected) / span
                p95 = float(np.quantile(error, 0.95))
                rmse = float(np.sqrt(np.mean(error ** 2)))
            threshold = 0.035 if log_y else 0.035
            if p95 > threshold:
                failures.append(f"{name}: p95 normalized/log error {p95:.5f} > {threshold}")
            metrics[name] = {"kind": "line", "points": len(ox), "p95_error": p95, "rmse_error": rmse}
        else:
            if len(observed) != len(true_points):
                failures.append(f"{name}: expected {len(true_points)} bars, got {len(observed)}")
            paired = []
            for x, y in observed:
                nearest = min(true_points, key=lambda point: abs(point[0] - x))
                paired.append((abs(x - nearest[0]), abs(y - nearest[1]), nearest[1], y))
            max_x = max((item[0] for item in paired), default=999)
            max_y = max((item[1] for item in paired), default=999)
            if max_x > 0.08 or max_y > 1.5:
                failures.append(f"{name}: bar max x/y error {max_x:.4f}/{max_y:.4f}")
            metrics[name] = {"kind": "bar", "bars": len(observed), "max_x_error": max_x, "max_y_error": max_y}
    uncertainty_path = output / "uncertainty.json"
    has_uncertainty = uncertainty_path.exists()
    expected_errors = any(item.get("error_bars") for item in truth["series"])
    if expected_errors and not has_uncertainty:
        failures.append("error bars: uncertainty.json missing")
    return {"metrics": metrics, "failures": failures, "has_uncertainty": has_uncertainty,
            "passed": not failures}


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--fixtures", type=Path, required=True)
    parser.add_argument("--generator", type=Path, required=True)
    parser.add_argument("--digitizer", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--report", type=Path, required=True)
    args = parser.parse_args()
    generator = load_generator(args.generator)
    names = ["linear_lines", "log_lines", "normalized_lines", "negative_bars", "jpeg_lines", "nonuniform_log_ticks", "same_color_lines"]
    records = []
    for name in names:
        case_dir = args.fixtures / name
        if not (case_dir / "meta.json").exists():
            generator.build_case(args.fixtures, name)
        output = args.output / name
        execution = run_digitizer(args.digitizer, case_dir, output)
        record = {"case": name, "execution": execution}
        if (output / "data.csv").exists():
            record["score"] = score_case(case_dir, output)
        else:
            record["score"] = {"passed": False, "failures": [f"digitizer exit {execution['returncode']}"]}
        records.append(record)
        print(name, "PASS" if record["score"]["passed"] else "FAIL", record["score"]["failures"])
    report = {"digitizer": str(args.digitizer), "cases": records,
              "passed": sum(item["score"]["passed"] for item in records), "total": len(records)}
    args.report.parent.mkdir(parents=True, exist_ok=True)
    args.report.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    print(f"passed {report['passed']}/{report['total']}")


if __name__ == "__main__":
    main()
