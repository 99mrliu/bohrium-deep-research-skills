#!/usr/bin/env python3
"""Compare all generated text artifacts from two independent example roots."""
from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("first", type=Path)
    parser.add_argument("second", type=Path)
    parser.add_argument("--report", type=Path, required=True)
    args = parser.parse_args()
    names = ("data.csv", "figure.svg", "calibration.json", "uncertainty.json", "recovery_qc.json",
             "svg_manifest.json", "style.json", "result.json", "svg_audit.json")
    records, errors = [], []
    for case in ("linear_lines", "log_lines", "normalized_lines", "negative_bars", "jpeg_lines",
                 "nonuniform_log_ticks", "same_color_lines"):
        for name in names:
            a = args.first / "output" / case / name
            b = args.second / "output" / case / name
            if not a.exists() or not b.exists():
                errors.append(f"missing {case}/{name}")
                continue
            ha, hb = hashlib.sha256(a.read_bytes()).hexdigest(), hashlib.sha256(b.read_bytes()).hexdigest()
            records.append({"case": case, "file": name, "first_sha256": ha, "second_sha256": hb,
                            "byte_identical": ha == hb})
            if ha != hb:
                errors.append(f"mismatch {case}/{name}")
    report = {"status": "passed" if not errors else "failed", "compared_files": len(records),
              "byte_identical": sum(item["byte_identical"] for item in records), "errors": errors, "records": records}
    args.report.parent.mkdir(parents=True, exist_ok=True)
    args.report.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({key: value for key, value in report.items() if key != "records"}, indent=2))
    raise SystemExit(0 if not errors else 1)


if __name__ == "__main__":
    main()
