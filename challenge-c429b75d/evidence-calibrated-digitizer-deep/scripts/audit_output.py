#!/usr/bin/env python3
"""Independent CSV/SVG/result audit for a digitization output directory."""
from __future__ import annotations

import argparse
import csv
import json
import math
import xml.etree.ElementTree as ET
from collections import Counter
from pathlib import Path


def audit(output: Path) -> dict:
    errors = []
    checks = {}
    csv_path = output / "data.csv"
    rows = []
    if csv_path.exists():
        with csv_path.open(encoding="utf-8", newline="") as handle:
            reader = csv.DictReader(handle)
            checks["csv_header_exact"] = reader.fieldnames == ["series", "x", "y"]
            if not checks["csv_header_exact"]:
                errors.append("data.csv header is not exactly series,x,y")
            for index, row in enumerate(reader, 2):
                try:
                    x, y = float(row["x"]), float(row["y"])
                    if not (math.isfinite(x) and math.isfinite(y)):
                        raise ValueError
                    rows.append((row["series"], x, y))
                except Exception:
                    errors.append(f"non-numeric CSV row {index}")
    else:
        errors.append("data.csv missing")
    counts = Counter(name for name, _, _ in rows)
    checks["csv_nonempty"] = bool(rows)
    if not rows:
        errors.append("data.csv has no data rows")
    svg_path = output / "figure.svg"
    if svg_path.exists():
        text = svg_path.read_text(encoding="utf-8")
        checks["no_embedded_raster"] = "<image" not in text.lower()
        checks["contains_live_text"] = "<text" in text.lower()
        if not checks["no_embedded_raster"]:
            errors.append("SVG embeds a raster image")
        if not checks["contains_live_text"]:
            errors.append("SVG has no live text")
        try:
            root = ET.fromstring(text)
            ids = [element.attrib["id"] for element in root.iter() if "id" in element.attrib]
            checks["unique_ids"] = len(ids) == len(set(ids))
            if not checks["unique_ids"]:
                errors.append("SVG IDs are not unique")
            groups = {element.attrib.get("data-series"): element for element in root.iter()
                      if element.tag.endswith("g") and "data-series" in element.attrib}
            checks["all_series_grouped"] = set(counts).issubset(groups)
            if not checks["all_series_grouped"]:
                errors.append("one or more CSV series lack an SVG data group")
            object_counts = {}
            for name, group in groups.items():
                object_counts[name] = sum(1 for element in group.iter()
                                          if element.tag.endswith(("path", "rect", "line", "circle")))
            checks["all_series_have_vectors"] = all(object_counts.get(name, 0) > 0 for name in counts)
            if not checks["all_series_have_vectors"]:
                errors.append("one or more series have no SVG vector objects")
            checks["svg_series_object_counts"] = object_counts
        except ET.ParseError as exc:
            errors.append(f"SVG XML parse failed: {exc}")
    else:
        errors.append("figure.svg missing")
    uncertainty_path = output / "uncertainty.json"
    if uncertainty_path.exists():
        uncertainty = json.loads(uncertainty_path.read_text(encoding="utf-8"))
        stems = sum(len(item.get("error_bars", [])) for item in uncertainty.get("series", []))
        checks["uncertainty_present"] = True
        checks["uncertainty_error_bar_stems"] = stems
    else:
        checks["uncertainty_present"] = False
        errors.append("uncertainty.json missing")
    result_path = output / "result.json"
    if result_path.exists():
        result = json.loads(result_path.read_text(encoding="utf-8"))
        checks["result_status_valid"] = result.get("status") in ("complete", "partial", "failed")
        checks["result_status"] = result.get("status")
        if not checks["result_status_valid"]:
            errors.append("result.json has invalid status")
    else:
        errors.append("result.json missing")
    return {"status": "passed" if not errors else "failed", "checks": checks, "errors": errors,
            "csv_rows": len(rows), "csv_series_rows": dict(counts)}


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    report = audit(args.output)
    (args.output / "svg_audit.json").write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(report, indent=2))
    return 0 if report["status"] == "passed" else 1


if __name__ == "__main__":
    raise SystemExit(main())
