#!/usr/bin/env python3
"""Check numerical fidelity and per-object editability of the synthetic bars."""
import argparse
import csv
import json
import xml.etree.ElementTree as ET
from collections import defaultdict
from pathlib import Path


def rows(path: Path):
    grouped = defaultdict(list)
    with path.open(encoding="utf-8", newline="") as handle:
        reader = csv.DictReader(handle)
        assert reader.fieldnames == ["series", "x", "y"]
        for row in reader:
            grouped[row["series"]].append((float(row["x"]), float(row["y"])))
    return grouped


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--truth", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    truth, actual = rows(args.truth), rows(args.output / "data.csv")
    assert set(truth) == set(actual)
    metrics = {}
    for name, expected_rows in truth.items():
        assert len(expected_rows) == len(actual[name]) == 3
        errors = []
        for expected_x, expected_y in expected_rows:
            observed_x, observed_y = min(actual[name], key=lambda point: abs(point[0] - expected_x))
            assert abs(observed_x - expected_x) < 0.035, (name, expected_x, observed_x)
            errors.append(abs(observed_y - expected_y))
        assert max(errors) < 1.5, (name, errors)
        metrics[name] = {"bars": len(errors), "max_absolute_y_error": max(errors)}
    root = ET.parse(args.output / "figure.svg").getroot()
    rectangles = [element for element in root.iter() if element.tag.endswith("rect") and "data-x" in element.attrib]
    assert len(rectangles) == 6
    assert all(element.attrib.get("id") for element in rectangles)
    assert not any(element.tag.endswith("image") for element in root.iter())
    audit = json.loads((args.output / "svg_audit.json").read_text(encoding="utf-8"))
    result = json.loads((args.output / "result.json").read_text(encoding="utf-8"))
    assert audit["status"] == "passed" and result["status"] == "complete"
    report = {"synthetic_example": True, "official_benchmark": False, "passed": True,
              "editable_bar_count": len(rectangles), "metrics": metrics}
    (args.output / "verification.json").write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    main()
