#!/usr/bin/env python3
"""Generate a clearly synthetic battery CSV/request pair for local smoke tests."""
from __future__ import annotations

import csv
import json
from pathlib import Path
import sys


def main() -> int:
    if len(sys.argv) != 2:
        print("Usage: python generate_case.py <output-directory>", file=sys.stderr)
        return 2
    out = Path(sys.argv[1])
    out.mkdir(parents=True, exist_ok=True)
    fields = ["Cycle ID", "Step ID", "Step Type", "Time(s)", "Voltage(V)", "Current(mA)", "Capacity(Ah)"]
    rows = []
    for cycle in range(1, 6):
        charge_step = 0.0015 * (1.0 - 0.03 * (cycle - 1))
        discharge_step = charge_step * 1.8
        rows.extend([
            [cycle, 1, "Rest", 0, 3.5, 0, 0],
            [cycle, 2, "CC_Chg", 1, 3.0, 2, 0],
            [cycle, 2, "CC_Chg", 2, 3.7, 2, charge_step],
            [cycle, 3, "CV_Chg", 3, 3.7, 1, 0],
            [cycle, 3, "CV_Chg", 4, 4.2, 1, charge_step],
            [cycle, 4, "Rest", 5, 4.2, 0, 0],
            [cycle, 5, "CC_DChg", 6, 4.2, -2, 0],
            [cycle, 5, "CC_DChg", 7, 3.7, -2, discharge_step * 0.75],
            [cycle, 5, "CC_DChg", 8, 3.0, -2, discharge_step],
        ])
    with (out / "synthetic.csv").open("w", encoding="utf-8", newline="") as handle:
        writer = csv.writer(handle)
        writer.writerow(fields)
        writer.writerows(rows)
    (out / "request.json").write_text(json.dumps({
        "case_id": "synthetic-battery-example",
        "active_mass": 2.0,
        "active_mass_unit": "mg",
        "cycles": [1, 2, 5, 10],
        "retention_base_cycle": 1,
        "retention_of": "discharge",
        "coulombic_efficiency": "discharge/charge",
        "width_cm": 8.3,
    }, indent=2) + "\n", encoding="utf-8")
    print(out)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
