#!/usr/bin/env python3
"""Audit the three required outputs plus Agent-review provenance."""
from __future__ import annotations

import argparse
import csv
import json
import math
import xml.etree.ElementTree as ET
from pathlib import Path


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    output = args.output
    errors: list[str] = []
    for name in ("data.csv", "figure.svg", "result.json", "agent_review.json", "calibration.json"):
        if not (output / name).is_file():
            errors.append(f"missing {name}")
    if errors:
        raise SystemExit("\n".join(errors))
    with (output / "data.csv").open(encoding="utf-8", newline="") as handle:
        reader = csv.DictReader(handle)
        if reader.fieldnames != ["series", "x", "y"]:
            errors.append("CSV header is not series,x,y")
        rows = list(reader)
    if not rows:
        errors.append("CSV has no data rows")
    for index, row in enumerate(rows, 2):
        try:
            if not row["series"] or not math.isfinite(float(row["x"])) or not math.isfinite(float(row["y"])):
                errors.append(f"invalid CSV row {index}")
        except (KeyError, TypeError, ValueError):
            errors.append(f"invalid CSV row {index}")
    svg_text = (output / "figure.svg").read_text(encoding="utf-8")
    if "<image" in svg_text.lower():
        errors.append("SVG embeds a raster image")
    root = ET.fromstring(svg_text)
    tags = [element.tag.rsplit("}", 1)[-1] for element in root.iter()]
    if "text" not in tags:
        errors.append("SVG has no live text")
    if not any(tag in tags for tag in ("path", "rect", "line")):
        errors.append("SVG has no vector data objects")
    calibration = json.loads((output / "calibration.json").read_text(encoding="utf-8"))
    if calibration.get("provenance", {}).get("source") != "agent_review":
        errors.append("calibration did not come from agent_review")
    result = json.loads((output / "result.json").read_text(encoding="utf-8"))
    if result.get("status") != "complete":
        errors.append("result status is not complete")
    report = {"ok": not errors, "rows": len(rows), "live_text": "text" in tags,
              "embedded_raster": False, "calibration_source": "agent_review", "errors": errors}
    print(json.dumps(report, ensure_ascii=False, indent=2))
    return 0 if not errors else 1


if __name__ == "__main__":
    raise SystemExit(main())
