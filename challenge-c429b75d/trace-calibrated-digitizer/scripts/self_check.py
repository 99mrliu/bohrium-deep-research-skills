#!/usr/bin/env python3
"""Contract and meaningful-failure regression checks (no benchmark data)."""
import json
import subprocess
import sys
import tempfile
from pathlib import Path

import digitize as d


def main() -> None:
    assert d.number("50%") == 0.5
    assert d.parse_rgb("tab:blue").tolist() == [31.0, 119.0, 180.0]
    assert d.parse_rgb([0, 0.5, 1]).tolist() == [0.0, 127.5, 255.0]
    categorical = d.axis_spec({"x_ticks": ["Before", "After"]}, "x")
    assert categorical["ticks"] == [0.0, 1.0] and categorical["tick_labels"] == ["Before", "After"]
    axis = d.axis_spec({"x_axis": {"ticks": [2, 4], "min": 0, "max": 10}}, "x")
    calibration = d.Calibration(axis, [100, 600], "x")
    assert abs(calibration.pixels[0] - 200) < 1e-9 and abs(calibration.pixels[1] - 300) < 1e-9
    case = {"case_id": "contract-test", "output_contract": {"fields": ["case_id", "data_csv", "figure_svg", "status"]}}
    result = d.result_document(case, "complete")
    assert result == {"case_id": "contract-test", "status": "complete", "data_csv": "data.csv", "figure_svg": "figure.svg",
                      "calibration": "calibration.json", "quality_report": "recovery_qc.json"}
    unknown = d.result_document({"case_id": "u", "output_contract": {"required_field": "string"}}, "complete")
    assert unknown["status"] == "partial" and unknown["required_field"] is None
    with tempfile.TemporaryDirectory(prefix="digitizer-failure-") as directory:
        root = Path(directory)
        (root / "bad.json").write_text(json.dumps({"case_id": "bad", "series": []}), encoding="utf-8")
        completed = subprocess.run([sys.executable, str(Path(__file__).with_name("digitize.py")),
                                    str(root / "missing.png"), str(root / "bad.json"), str(root / "output")], check=False)
        assert completed.returncode == 3
        failure = json.loads((root / "output" / "result.json").read_text(encoding="utf-8"))
        assert failure["case_id"] == "bad" and failure["status"] == "failed"
    print("Self-check PASS: units, colors, categorical axes, explicit ranges, contracts, fatal checkpoint.")


if __name__ == "__main__":
    main()
