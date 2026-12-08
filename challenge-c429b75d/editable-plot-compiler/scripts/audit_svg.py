#!/usr/bin/env python3
"""Audit semantic SVG/CSV bindings and write a machine-readable report."""
from __future__ import annotations

import argparse
import csv
import json
import xml.etree.ElementTree as ET
from pathlib import Path


def audit(output: Path) -> dict:
    checks = []
    def check(name: str, passed: bool, detail: object = None) -> None:
        checks.append({"check": name, "passed": bool(passed), "detail": detail})
    with (output / "data.csv").open(encoding="utf-8", newline="") as handle:
        reader = csv.DictReader(handle)
        check("csv_exact_header", reader.fieldnames == ["series", "x", "y"], reader.fieldnames)
        rows = list(reader)
    for index, row in enumerate(rows, 2):
        try:
            float(row["x"]), float(row["y"])
        except (ValueError, TypeError):
            check("csv_numeric_row_%d" % index, False, row)
    root = ET.parse(output / "figure.svg").getroot()
    elements = list(root.iter())
    ids = [element.attrib["id"] for element in elements if "id" in element.attrib]
    check("unique_element_ids", len(ids) == len(set(ids)))
    check("no_embedded_raster", not any(element.tag.rsplit("}", 1)[-1] == "image" for element in elements))
    texts = ["".join(element.itertext()) for element in elements if element.tag.rsplit("}", 1)[-1] == "text"]
    check("live_text_present", len(texts) >= 2, texts)
    paths = [element for element in elements if element.tag.rsplit("}", 1)[-1] == "path" and "data-series" in element.attrib]
    bars = [element for element in elements if element.tag.rsplit("}", 1)[-1] == "rect" and "data-x" in element.attrib]
    svg_rows = sum(int(element.attrib.get("data-rows", "0")) for element in paths) + len(bars)
    check("svg_csv_row_accounting", svg_rows == len(rows), {"svg_rows": svg_rows, "csv_rows": len(rows)})
    csv_series = {row["series"] for row in rows}
    svg_series = {element.attrib["data-series"] for element in paths + bars}
    check("series_identity_match", csv_series == svg_series, {"csv": sorted(csv_series), "svg": sorted(svg_series)})
    for element in paths:
        check("path_%s_has_d" % element.attrib.get("id", "unknown"), bool(element.attrib.get("d", "").startswith("M ")))
    for element in bars:
        check("bar_%s_numeric_binding" % element.attrib.get("id", "unknown"),
              all(key in element.attrib for key in ("data-x", "data-y")))
    passed = all(item["passed"] for item in checks)
    report = {"status": "passed" if passed else "failed", "checks": checks,
              "counts": {"csv_rows": len(rows), "line_segments": len(paths), "bars": len(bars), "text_elements": len(texts)}}
    (output / "svg_audit.json").write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return report


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    report = audit(args.output)
    print(json.dumps(report["counts"], sort_keys=True))
    return 0 if report["status"] == "passed" else 2


if __name__ == "__main__":
    raise SystemExit(main())
