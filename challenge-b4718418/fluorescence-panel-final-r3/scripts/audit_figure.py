#!/usr/bin/env python3
"""Independently audit a fluorescence panel against its source TIFFs.

Usage: python -X utf8 scripts/audit_figure.py INPUT_DIR OUTPUT_DIR
Writes OUTPUT_DIR/audit_report.json and exits nonzero on any contract failure.
"""
from __future__ import annotations

import argparse
import base64
import hashlib
import io
import json
import math
import re
import xml.etree.ElementTree as ET
from pathlib import Path
from typing import Any

import numpy as np
from PIL import Image

SVG = "{http://www.w3.org/2000/svg}"


def load(path: Path) -> Any:
    return json.loads(path.read_text(encoding="utf-8-sig"))


def ci(mapping: dict[str, Any], key: str, default: Any = None) -> Any:
    return next((value for name, value in mapping.items() if str(name).casefold() == key.casefold()), default)


def unit_um(value: Any, unit: Any) -> float:
    unit = str(unit or "µm").strip().casefold().replace("μ", "µ")
    return float(value) * {"nm": 0.001, "um": 1.0, "µm": 1.0}[unit]


def source_channels(path: Path) -> tuple[float, int, list[dict[str, Any]]]:
    with Image.open(path) as image:
        pages = []
        descriptions = []
        for index in range(image.n_frames):
            image.seek(index)
            description = image.tag_v2.get(270, "")
            if isinstance(description, bytes):
                description = description.decode("utf-8")
            descriptions.append(str(description))
            pages.append(np.array(image))
    description = next((text for text in descriptions if "OME" in text or "<Pixels" in text), "")
    if "<Pixels" in description:
        root = ET.fromstring(description)
        pixels = next(node for node in root.iter() if node.tag.rsplit("}", 1)[-1] == "Pixels")
        channels = [node for node in pixels if node.tag.rsplit("}", 1)[-1] == "Channel"]
        specs = [{"name": node.attrib["Name"], "nm": float(node.attrib["EmissionWavelength"])} for node in channels]
        mapping: dict[int, int] = {}
        for node in pixels:
            if node.tag.rsplit("}", 1)[-1] == "TiffData":
                first = int(node.attrib.get("FirstC", 0))
                count = int(node.attrib.get("PlaneCount", 1))
                ifd = int(node.attrib.get("IFD", "0"))
                for channel_index in range(first, first + count):
                    mapping.setdefault(channel_index, ifd + channel_index - first)
        size = unit_um(pixels.attrib["PhysicalSizeX"], pixels.attrib.get("PhysicalSizeXUnit", "µm"))
        bits = int(pixels.attrib.get("SignificantBits", 16))
    else:
        stem = path.name[:-4] if path.name.casefold().endswith(".tif") else path.stem
        if stem.casefold().endswith(".ome"):
            stem = stem[:-4]
        sidecar = next(item for item in path.parent.iterdir() if item.name.casefold() == (stem + ".json").casefold())
        meta = load(sidecar)
        specs = []
        for item in ci(meta, "Channels"):
            spec = {"name": ci(item, "Name"), "nm": float(ci(item, "EmissionWavelength"))}
            page_value = next((ci(item, key) for key in ("IFD", "Page", "PageIndex", "page_index") if ci(item, key) is not None), None)
            if page_value is not None:
                spec["page"] = int(page_value)
            specs.append(spec)
        mapping = {}
        size = unit_um(ci(meta, "PhysicalSizeX"), ci(meta, "PhysicalSizeXUnit", "µm"))
        bits = int(ci(meta, "SignificantBits", 16))
    for index, spec in enumerate(specs):
        spec["array"] = pages[mapping.get(index, spec.get("page", index))]
    return size, bits, sorted(specs, key=lambda item: (item["nm"], item["name"]))


def expected_gray(array: np.ndarray, limits: tuple[int, int]) -> np.ndarray:
    normalized = np.clip((array.astype(np.float64) - limits[0]) / (limits[1] - limits[0]), 0, 1)
    return np.repeat(np.rint(normalized * 255).astype(np.uint8)[..., None], 3, axis=2)


def color(nm: float) -> tuple[float, float, float]:
    if nm < 490:
        return (0, 0, 1)
    if nm <= 560:
        return (0, 1, 0)
    if nm <= 640:
        return (1, 0, 1)
    return (1, 1, 1)


def expected_merge(channels: list[dict[str, Any]], ranges: dict[str, tuple[int, int]]) -> np.ndarray:
    merged = np.zeros((*channels[0]["array"].shape, 3), dtype=np.float64)
    for channel in channels:
        limits = ranges[channel["name"]]
        normalized = np.clip((channel["array"].astype(np.float64) - limits[0]) / (limits[1] - limits[0]), 0, 1)
        merged += normalized[..., None] * np.asarray(color(channel["nm"]))
    return np.rint(np.clip(merged, 0, 1) * 255).astype(np.uint8)


def path_bbox(element: ET.Element) -> tuple[float, float, float, float]:
    path = next((node for node in element.iter() if node.tag == SVG + "path"), element)
    values = [float(value) for value in re.findall(r"[-+]?(?:\d*\.\d+|\d+)(?:[eE][-+]?\d+)?", path.attrib["d"])]
    if len(values) < 8 or len(values) % 2:
        raise ValueError("scalebar path is not a closed rectangle")
    xs, ys = values[0::2], values[1::2]
    return min(xs), min(ys), max(xs), max(ys)


def text_content(element: ET.Element) -> str:
    parts = [(node.text or "").strip() for node in element.iter(SVG + "text") if (node.text or "").strip()]
    if not parts:
        parts = [(node.text or "").strip() for node in element.iter(SVG + "tspan") if (node.text or "").strip()]
    return " ".join(parts)


def audit(input_dir: Path, output_dir: Path) -> dict[str, Any]:
    errors: list[str] = []
    checks: list[dict[str, Any]] = []

    def check(name: str, condition: bool, detail: Any = "") -> None:
        checks.append({"name": name, "ok": bool(condition), "detail": detail})
        if not condition:
            errors.append(f"{name}: {detail}")

    required = ("figure.svg", "figure.pdf", "figure.png", "figure_info.json", "result.json", "render_manifest.json")
    for name in required:
        check(f"exists:{name}", (output_dir / name).is_file() and (output_dir / name).stat().st_size > 0)
    if errors:
        return {"ok": False, "checks": checks, "errors": errors}
    config = load(input_dir / "figure.json")
    info = load(output_dir / "figure_info.json")
    manifest = load(output_dir / "render_manifest.json")
    result = load(output_dir / "result.json")
    sources = [source_channels(input_dir / item["file"]) for item in config["samples"]]
    channels = sources[0][2]
    names = [channel["name"] for channel in channels]
    ranges = {channel["name"]: (0, 0) for channel in channels}
    for channel in channels:
        values = np.concatenate([source[2][names.index(channel["name"])]["array"].ravel() for source in sources])
        ranges[channel["name"]] = (0, int(math.ceil(float(np.percentile(values, 99.9)))))
    check("sample_order", [item["name"] for item in info["samples"]] == [item["name"] for item in config["samples"]])
    check("result_status", result.get("status") in ("success", "complete"))
    check("result_case_id", isinstance(result.get("case_id"), (str, int)) and str(result.get("case_id")) != "")
    check("manifest_input_hashes", all(item["sha256"] == hashlib.sha256((input_dir / item["file"]).read_bytes()).hexdigest() for item in manifest["inputs"]))
    for sample_index, (sample, source, recorded) in enumerate(zip(config["samples"], sources, info["samples"]), start=1):
        size, bits, _ = source
        check(f"pixel_size:{sample_index}", math.isclose(recorded["pixel_size_um"], size, rel_tol=0, abs_tol=1e-12), recorded["pixel_size_um"])
        check(f"bit_depth:{sample_index}", recorded["bit_depth"] == bits)
        check(f"channel_order:{sample_index}", [item["name"] for item in recorded["channels"]] == names)
        for channel in recorded["channels"]:
            expected = ranges[channel["name"]]
            check(f"range_record:{sample_index}:{channel['name']}", (channel["display_min"], channel["display_max"]) == expected)
            values = np.concatenate([item[2][names.index(channel["name"])]["array"].ravel() for item in sources])
            check(f"range_coverage:{channel['name']}", channel["display_min"] <= np.median(values) and channel["display_max"] >= np.percentile(values, 99))

    root = ET.parse(output_dir / "figure.svg").getroot()
    elements = {element.get("id"): element for element in root.iter() if element.get("id")}
    expected_ids = {f"name-{index}" for index in range(1, len(sources) + 1)}
    expected_ids |= {f"chlabel-{index}" for index in range(1, len(channels) + 1)}
    if len(channels) >= 2:
        expected_ids.add("chlabel-merge")
    for index in range(1, len(sources) + 1):
        expected_ids |= {f"scalebar-{index}", f"scalelabel-{index}"}
        expected_ids |= {f"img-{index}-{channel_index}" for channel_index in range(1, len(channels) + 1)}
        if len(channels) >= 2:
            expected_ids.add(f"merge-{index}")
    check("gid_set", set(elements) >= expected_ids, sorted(expected_ids - set(elements)))
    text_elements = list(root.iter(SVG + "text"))
    font_sizes = []
    for element in text_elements:
        match = re.search(r"font-size:\s*([0-9.]+)px", element.get("style", ""))
        font_sizes.append(float(match.group(1)) if match else -1)
    text_ids = {f"name-{index}" for index in range(1, len(sources) + 1)} | {f"chlabel-{index}" for index in range(1, len(channels) + 1)} | {f"scalelabel-{index}" for index in range(1, len(sources) + 1)}
    if len(channels) >= 2:
        text_ids.add("chlabel-merge")
    check("live_text", all(any(True for _ in elements[gid].iter(SVG + "text")) for gid in text_ids), len(text_elements))
    check("font_size_6_8_pt", bool(font_sizes) and all(6 <= value <= 8 for value in font_sizes), font_sizes)
    for index, sample in enumerate(config["samples"], start=1):
        check(f"name_text:{index}", text_content(elements[f"name-{index}"]) == sample["name"])
    for index, channel in enumerate(channels, start=1):
        check(f"channel_text:{index}", text_content(elements[f"chlabel-{index}"]) == channel["name"])
    if len(channels) >= 2:
        check("merge_text", text_content(elements["chlabel-merge"]) == "Merge")

    image_rects: dict[str, tuple[float, float, float, float]] = {}
    for sample_index, (sample, source) in enumerate(zip(config["samples"], sources), start=1):
        sample_channels = source[2]
        for channel_index, channel in enumerate(sample_channels, start=1):
            gid = f"img-{sample_index}-{channel_index}"
            element = elements[gid]
            matrix = [float(value) for value in re.findall(r"[-+]?(?:\d*\.\d+|\d+)", element.get("transform", ""))]
            width = float(element.get("width")) * matrix[0]
            height = float(element.get("height")) * matrix[3]
            image_rects[gid] = (matrix[4], matrix[5], width, height)
            source_height, source_width = channel["array"].shape
            check(f"aspect:{gid}", abs((width / height) / (source_width / source_height) - 1) < 0.01, width / height)
            href = next(value for key, value in element.attrib.items() if key.endswith("href"))
            embedded = np.array(Image.open(io.BytesIO(base64.b64decode(href.split(",", 1)[1]))).convert("RGB"))
            check(f"embedded_size:{gid}", embedded.shape[1] >= min(source_width, math.floor(width / 72 * 300)) and embedded.shape[0] >= min(source_height, math.floor(height / 72 * 300)), embedded.shape)
            limits = ranges[channel["name"]]
            expected = expected_gray(channel["array"], limits)
            check(f"gray_pixels:{gid}", embedded.shape == expected.shape and int(np.max(np.abs(embedded.astype(int) - expected.astype(int)))) <= 1)
            check(f"gray_neutral:{gid}", int(np.max(embedded[..., 0].astype(int) - embedded[..., 1].astype(int))) == 0 and int(np.max(embedded[..., 1].astype(int) - embedded[..., 2].astype(int))) == 0)
        if len(channels) >= 2:
            gid = f"merge-{sample_index}"
            element = elements[gid]
            matrix = [float(value) for value in re.findall(r"[-+]?(?:\d*\.\d+|\d+)", element.get("transform", ""))]
            width = float(element.get("width")) * matrix[0]
            height = float(element.get("height")) * matrix[3]
            image_rects[gid] = (matrix[4], matrix[5], width, height)
            href = next(value for key, value in element.attrib.items() if key.endswith("href"))
            embedded = np.array(Image.open(io.BytesIO(base64.b64decode(href.split(",", 1)[1]))).convert("RGB"))
            expected = expected_merge(sample_channels, ranges)
            check(f"merge_pixels:{gid}", embedded.shape == expected.shape and int(np.max(np.abs(embedded.astype(int) - expected.astype(int)))) <= 1)

        bar = path_bbox(elements[f"scalebar-{sample_index}"])
        x, y, bar_width, bar_height = image_rects[f"img-{sample_index}-1"]
        center_x, center_y = (bar[0] + bar[2]) / 2, (bar[1] + bar[3]) / 2
        check(f"scalebar_inside:{sample_index}", x <= center_x <= x + bar_width and y <= center_y <= y + bar_height)
        fraction = (bar[2] - bar[0]) / bar_width
        measured_um = fraction * sample_channels[0]["array"].shape[1] * source[0]
        recorded = manifest["scalebars"][sample_index - 1]
        relative_error = abs(measured_um / recorded["value_um"] - 1)
        check(f"scalebar_fraction:{sample_index}", 0.08 <= fraction <= 0.40, fraction)
        check(f"scalebar_error:{sample_index}", relative_error < 0.01, relative_error)
        label = text_content(elements[f"scalelabel-{sample_index}"])
        check(f"scalebar_label:{sample_index}", label == recorded["label"] and ("um" not in label.replace("µm", "")), label)
        check(f"scalebar_no_stroke:{sample_index}", "stroke:" not in elements[f"scalebar-{sample_index}"][0].get("style", ""))

    with Image.open(output_dir / "figure.png") as png:
        dpi = png.info.get("dpi", (0, 0))
        check("png_300dpi", all(abs(value - 300) < 0.01 for value in dpi), dpi)
    check("pdf_nonempty", (output_dir / "figure.pdf").stat().st_size > 1000)
    report = {"ok": not errors, "checks_passed": sum(item["ok"] for item in checks), "checks_total": len(checks), "errors": errors, "checks": checks}
    (output_dir / "audit_report.json").write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return report


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("input_dir", type=Path)
    parser.add_argument("output_dir", type=Path)
    args = parser.parse_args()
    report = audit(args.input_dir, args.output_dir)
    print(json.dumps({key: value for key, value in report.items() if key != "checks"}, ensure_ascii=False, indent=2))
    return 0 if report["ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
