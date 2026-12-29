#!/usr/bin/env python3
"""Generate clearly labelled synthetic cases for local verification only."""
from __future__ import annotations

import argparse
import csv
import json
from pathlib import Path


def make_case(root: Path, scenario: str = "linear_sem") -> tuple[Path, Path]:
    root.mkdir(parents=True, exist_ok=True)
    if scenario == "paired_ci95":
        design = {
            "columns": {"group": "condition", "unit": "donor", "technical": None, "value": "response"},
            "groups": ["Baseline", "Day 1", "Day 7"], "paired": True, "error_bar": "CI95",
            "scale": "linear", "y_label": "Response (AU)", "unit_name": "donors", "width_cm": 8.3,
        }
        rows = [
            ["Baseline", "R01", 10], ["Day 1", "R01", 12], ["Day 7", "R01", 15],
            ["Baseline", "R02", 11], ["Day 1", "R02", 13], ["Day 7", "R02", 14],
            ["Baseline", "R03", 9], ["Day 1", "R03", 11], ["Day 7", "R03", 16],
            ["Baseline", "R04", 12], ["Day 1", "R04", 14],
            ["QC", "R01", 999],
        ]
    elif scenario == "log_sd":
        design = {
            "columns": {"group": "treatment", "unit": "mouse", "technical": "well", "value": "count"},
            "groups": ["Vehicle", "LPS"], "paired": False, "error_bar": "SD",
            "scale": "log", "y_label": "Colony count", "unit_name": "mice", "width_cm": 6.2,
        }
        rows = []
        for group, values in {
            "Vehicle": {"M01": [1, 10], "M02": [100, 1000], "M03": [10000, 100000]},
            "LPS": {"M04": [2, 20], "M05": [200, 2000], "M06": [20000, 200000]},
        }.items():
            for unit, reps in values.items():
                for well, value in enumerate(reps, 1):
                    rows.append([group, unit, well, value])
    elif scenario == "no_tech":
        design = {
            "columns": {"group": "arm", "unit": "culture", "technical": None, "value": "viability"},
            "groups": ["Control", "Drug"], "paired": False, "error_bar": "SEM",
            "scale": "linear", "y_label": "Viability (%)", "unit_name": "independent cultures", "width_cm": 5.5,
        }
        rows = [["Control", "1", 40], ["Control", "2", 50], ["Control", "3", 60],
                ["Drug", "1", 20], ["Drug", "2", 30], ["Drug", "3", 45]]
    else:
        design = {
            "columns": {"group": "treatment", "unit": "mouse", "technical": "well", "value": "IL6"},
            "groups": ["Control", "Drug A", "Drug B"], "paired": False, "error_bar": "SEM",
            "scale": "linear", "y_label": "IL-6 (pg/mL)", "unit_name": "mice", "width_cm": 8.3,
        }
        rows = []
        values = {
            "Control": {"C1": [1, 2, 3], "C2": [4, 6, 8], "C3": [9, 12, 15]},
            "Drug A": {"D1": [2, 4, 6], "D2": [8, 12, 16], "D3": [18, 24, 30]},
            "Drug B": {"E1": [3, 6, 9], "E2": [12, 18, 24], "E3": [24, 36, 48]},
        }
        for group, units in values.items():
            for unit, reps in units.items():
                for well, value in enumerate(reps, 1):
                    rows.append([group, unit, well, value])
    raw = root / "raw.csv"
    with raw.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.writer(handle)
        cols = design["columns"]
        if cols["technical"] is None:
            writer.writerow([cols["group"], cols["unit"], cols["value"]])
        else:
            writer.writerow([cols["group"], cols["unit"], cols["technical"], cols["value"]])
        writer.writerows(rows)
    design_path = root / "design.json"
    design_path.write_text(json.dumps(design, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return raw, design_path


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    parser.add_argument("--scenario", choices=["linear_sem", "paired_ci95", "log_sd", "no_tech"], default="linear_sem")
    args = parser.parse_args()
    raw, design = make_case(args.output, args.scenario)
    print(f"synthetic case: {raw}\nsynthetic design: {design}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
