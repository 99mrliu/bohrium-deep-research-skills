#!/usr/bin/env python3
"""Semantic-compiler unit checks and fatal-path verification."""
import json
import subprocess
import sys
import tempfile
from pathlib import Path

import digitize as d
from result_contract import descriptors, make_result


def main() -> None:
    assert d.numeric("25%") == 0.25
    assert d.color_hex("tab:green") == "#2ca02c"
    assert d.color_hex([1, 0, 0.5]) == "#ff0080"
    axis = d.parse_axis({"x_axis": {"ticks": ["Before", "After"]}}, "x")
    assert axis["ticks"] == [0.0, 1.0] and axis["tick_labels"] == ["Before", "After"]
    ranged = d.parse_axis({"x_axis": {"ticks": [2, 4], "range": [0, 10]}}, "x")
    mapper = d.AxisMap(ranged, (100, 600))
    assert abs(mapper.pixels[0] - 200) < 1e-9 and abs(mapper.pixels[1] - 300) < 1e-9
    forms = [{"outputs": ["data_csv", "figure_svg"]}, [{"field": "data_csv"}], {"data_csv": {"type": "string"}}]
    assert all(len(descriptors(form)) == (2 if index == 0 else 1) for index, form in enumerate(forms))
    case = {"case_id": "objects", "output_contract": {"case_id": "string", "data_csv": "string", "figure_svg": "string", "status": "string"}}
    result = make_result(case, "complete")
    assert result["case_id"] == "objects" and result["status"] == "complete"
    partial = make_result({"case_id": "unknown", "output_contract": {"new_required_output": "string"}}, "complete")
    assert partial["status"] == "partial" and partial["new_required_output"] is None
    with tempfile.TemporaryDirectory(prefix="svg-compiler-failure-") as directory:
        root = Path(directory)
        (root / "bad.json").write_text(json.dumps({"case_id": "bad-svg", "series": []}), encoding="utf-8")
        process = subprocess.run([sys.executable, str(Path(__file__).with_name("digitize.py")),
                                  str(root / "absent.png"), str(root / "bad.json"), str(root / "out")], check=False)
        assert process.returncode == 3
        failure = json.loads((root / "out" / "result.json").read_text(encoding="utf-8"))
        assert failure["case_id"] == "bad-svg" and failure["status"] == "failed"
    print("Self-check PASS: contracts, colors, units, axis ranges, fatal result checkpoint.")


if __name__ == "__main__":
    main()
