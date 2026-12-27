#!/usr/bin/env python3
"""Independently re-read and audit CSV, SVG XML and JSON outputs."""
from __future__ import annotations

import argparse
import csv
import json
import math
import xml.etree.ElementTree as ET
from collections import defaultdict
from pathlib import Path


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output_dir", type=Path)
    args = parser.parse_args()
    errors = []
    rows = defaultdict(int)
    csv_path = args.output_dir / "data.csv"
    if not csv_path.is_file():
        errors.append("data.csv missing")
    else:
        with csv_path.open(encoding="utf-8", newline="") as handle:
            reader = csv.DictReader(handle)
            if reader.fieldnames != ["series", "x", "y"]:
                errors.append(f"bad CSV header: {reader.fieldnames}")
            for index, row in enumerate(reader, 2):
                try:
                    if not row["series"] or not math.isfinite(float(row["x"])) or not math.isfinite(float(row["y"])):
                        raise ValueError
                    rows[row["series"]] += 1
                except (TypeError, ValueError):
                    errors.append(f"invalid CSV row {index}")
    svg_path = args.output_dir / "figure.svg"
    if not svg_path.is_file():
        errors.append("figure.svg missing")
    else:
        try:
            root = ET.parse(svg_path).getroot()
            ids = [node.attrib["id"] for node in root.iter() if "id" in node.attrib]
            if len(ids) != len(set(ids)):
                errors.append("duplicate SVG IDs")
            if any(node.tag.rsplit("}", 1)[-1] == "image" for node in root.iter()):
                errors.append("SVG contains raster image")
            texts = [node for node in root.iter() if node.tag.rsplit("}", 1)[-1] == "text"]
            if not texts or not any((node.text or "").strip() for node in texts):
                errors.append("SVG lacks live text")
            groups = {node.attrib.get("data-series"): node for node in root.iter()
                      if node.tag.rsplit("}", 1)[-1] == "g" and node.attrib.get("data-series")}
            for name in rows:
                group = groups.get(name)
                if group is None:
                    errors.append(f"missing SVG series group: {name}")
                elif not any(node.tag.rsplit("}", 1)[-1] in ("path", "rect", "line") for node in group.iter()):
                    errors.append(f"missing SVG vectors: {name}")
        except ET.ParseError as exc:
            errors.append(f"SVG XML parse failed: {exc}")
    result_path = args.output_dir / "result.json"
    if not result_path.is_file():
        errors.append("result.json missing")
    else:
        result = json.loads(result_path.read_text(encoding="utf-8"))
        if result.get("status") not in ("complete", "partial", "failed"):
            errors.append("invalid result status")
    report = {"status": "passed" if not errors else "failed", "csv_rows": dict(rows), "errors": errors}
    print(json.dumps(report, ensure_ascii=False, indent=2))
    return 0 if not errors else 1


if __name__ == "__main__":
    raise SystemExit(main())
