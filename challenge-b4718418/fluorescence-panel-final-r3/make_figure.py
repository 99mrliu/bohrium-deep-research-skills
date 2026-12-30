#!/usr/bin/env python3
"""Compile a fluorescence microscopy panel from TIFF pages and physical metadata.

Usage: python -X utf8 make_figure.py INPUT_DIR OUTPUT_DIR
Only numpy, matplotlib and Pillow are required. No tifffile/skimage/network.
"""
from __future__ import annotations

import argparse
import hashlib
import html
import json
import math
import re
import sys
import textwrap
import xml.etree.ElementTree as ET
from pathlib import Path
from typing import Any

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
from PIL import Image


OUTPUTS = ("figure.svg", "figure.pdf", "figure.png", "figure_info.json", "result.json", "render_manifest.json")


def load_json(path: Path) -> Any:
    return json.loads(path.read_text(encoding="utf-8-sig"))


def dump_json(path: Path, value: Any) -> None:
    path.write_text(json.dumps(value, ensure_ascii=False, indent=2, allow_nan=False) + "\n", encoding="utf-8")


def ci_get(mapping: dict[str, Any], key: str, default: Any = None) -> Any:
    wanted = key.casefold()
    for candidate, value in mapping.items():
        if str(candidate).casefold() == wanted:
            return value
    return default


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for block in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def pixel_size_um(value: Any, unit: Any) -> float:
    size = float(value)
    text = html.unescape(str(unit if unit is not None else "µm")).strip()
    folded = text.casefold().replace("μ", "µ")
    factors = {"nm": 0.001, "µm": 1.0, "um": 1.0, "mm": 1000.0}
    if folded not in factors:
        raise ValueError(f"unsupported PhysicalSizeXUnit: {text!r}")
    result = size * factors[folded]
    if not math.isfinite(result) or result <= 0:
        raise ValueError("physical pixel size must be positive and finite")
    return result


def parse_ome(description: str) -> dict[str, Any]:
    root = ET.fromstring(description)
    pixels = next((node for node in root.iter() if node.tag.rsplit("}", 1)[-1] == "Pixels"), None)
    if pixels is None:
        raise ValueError("OME-XML has no Pixels element")
    channels = [node for node in pixels if node.tag.rsplit("}", 1)[-1] == "Channel"]
    if not channels:
        raise ValueError("OME-XML has no Channel elements")
    specs = [{"name": node.attrib.get("Name"), "emission_nm": float(node.attrib["EmissionWavelength"])} for node in channels]
    page_for_channel: dict[int, int] = {}
    tiff_data_count = 0
    for node in pixels:
        if node.tag.rsplit("}", 1)[-1] != "TiffData":
            continue
        tiff_data_count += 1
        first_c = int(node.attrib.get("FirstC", "0"))
        count = int(node.attrib.get("PlaneCount", "1"))
        # OME-XML defines IFD=0 when omitted; FirstC is a logical channel,
        # not a physical TIFF page number.
        ifd = int(node.attrib.get("IFD", "0"))
        for channel_index in range(first_c, first_c + count):
            page_for_channel.setdefault(channel_index, ifd + channel_index - first_c)
    return {
        "pixel_size_um": pixel_size_um(pixels.attrib["PhysicalSizeX"], pixels.attrib.get("PhysicalSizeXUnit", "µm")),
        "bit_depth": int(pixels.attrib.get("SignificantBits", "16")),
        "channels": specs,
        "page_for_channel": page_for_channel,
        "tiff_data_count": tiff_data_count,
        "size_x": int(pixels.attrib["SizeX"]) if "SizeX" in pixels.attrib else None,
        "size_y": int(pixels.attrib["SizeY"]) if "SizeY" in pixels.attrib else None,
    }


def parse_sidecar(path: Path) -> dict[str, Any]:
    document = load_json(path)
    if not isinstance(document, dict):
        raise ValueError(f"sidecar must be a JSON object: {path}")
    raw_channels = ci_get(document, "Channels")
    if not isinstance(raw_channels, list) or not raw_channels:
        raise ValueError(f"sidecar has no Channels list: {path}")
    specs = []
    for item in raw_channels:
        if not isinstance(item, dict):
            raise ValueError("each sidecar channel must be an object")
        spec = {"name": ci_get(item, "Name"), "emission_nm": float(ci_get(item, "EmissionWavelength"))}
        # Channels normally follow TIFF page order.  Honor explicit page indices
        # when present, but never infer channel identity from pixel intensity.
        page_value = next((ci_get(item, key) for key in ("IFD", "Page", "PageIndex", "page_index") if ci_get(item, key) is not None), None)
        if page_value is not None:
            spec["page"] = int(page_value)
        specs.append(spec)
    return {
        "pixel_size_um": pixel_size_um(ci_get(document, "PhysicalSizeX"), ci_get(document, "PhysicalSizeXUnit", "µm")),
        "bit_depth": int(ci_get(document, "SignificantBits", 16)),
        # Sidecar Channels are declared in TIFF page order; canonical column order
        # is obtained later by emission wavelength and channel name.
        "channels": specs,
        "page_for_channel": {},
        "tiff_data_count": 0,
        "size_x": int(ci_get(document, "SizeX")) if ci_get(document, "SizeX") is not None else None,
        "size_y": int(ci_get(document, "SizeY")) if ci_get(document, "SizeY") is not None else None,
    }


def sidecar_for(tiff: Path) -> Path | None:
    name = tiff.name
    stem = name[:-4] if name.casefold().endswith(".tif") else tiff.stem
    if stem.casefold().endswith(".ome"):
        stem = stem[:-4]
    exact = tiff.with_name(stem + ".json")
    if exact.is_file():
        return exact
    wanted = (stem + ".json").casefold()
    return next((item for item in tiff.parent.iterdir() if item.is_file() and item.name.casefold() == wanted), None)


def read_sample(tiff: Path) -> dict[str, Any]:
    metadata_source = ""
    metadata = None
    descriptions: list[str] = []
    pages: dict[int, np.ndarray] = {}
    with Image.open(tiff) as opened:
        page_count = opened.n_frames
        for page_index in range(page_count):
            opened.seek(page_index)
            description = opened.tag_v2.get(270, "")
            if isinstance(description, bytes):
                description = description.decode("utf-8")
            descriptions.append(str(description))
            pages[page_index] = np.array(opened)
    ome_description = next((text for text in descriptions if "OME" in text or "<Pixels" in text), None)
    if ome_description is not None:
        metadata = parse_ome(ome_description)
        metadata_source = "ome"
    else:
        sidecar = sidecar_for(tiff)
        if sidecar is None:
            raise ValueError(f"no OME-XML or same-name JSON metadata for {tiff.name}")
        metadata = parse_sidecar(sidecar)
        metadata_source = "sidecar"
    channels = metadata["channels"]
    if page_count < len(channels):
        raise ValueError(f"{tiff.name}: {page_count} TIFF pages but {len(channels)} metadata channels")
    if metadata.get("tiff_data_count") and set(metadata["page_for_channel"]) != set(range(len(channels))):
        raise ValueError(f"{tiff.name}: OME TiffData does not map every declared channel")
    by_name: dict[str, dict[str, Any]] = {}
    used_pages: dict[int, str] = {}
    for channel_index, spec in enumerate(channels):
        if not spec["name"] or not math.isfinite(spec["emission_nm"]):
            raise ValueError(f"{tiff.name}: every channel needs Name and EmissionWavelength")
        page_index = metadata["page_for_channel"].get(channel_index, spec.get("page", channel_index))
        if page_index not in pages:
            raise ValueError(f"{tiff.name}: missing TIFF page {page_index}")
        if page_index in used_pages:
            raise ValueError(f"{tiff.name}: TIFF page {page_index} is assigned to both {used_pages[page_index]!r} and {spec['name']!r}")
        used_pages[page_index] = spec["name"]
        array = pages[page_index]
        if array.ndim != 2 or array.dtype.kind not in "ui":
            raise ValueError(f"{tiff.name}: page {page_index} is not scalar integer TIFF")
        if metadata.get("size_x") is not None and array.shape[1] != metadata["size_x"]:
            raise ValueError(f"{tiff.name}: TIFF width disagrees with metadata SizeX")
        if metadata.get("size_y") is not None and array.shape[0] != metadata["size_y"]:
            raise ValueError(f"{tiff.name}: TIFF height disagrees with metadata SizeY")
        if spec["name"] in by_name:
            raise ValueError(f"{tiff.name}: duplicate channel name {spec['name']!r}")
        by_name[spec["name"]] = {**spec, "page": page_index, "array": array, "shape": array.shape}
    if len({channel["shape"] for channel in by_name.values()}) != 1:
        raise ValueError(f"{tiff.name}: channel pages do not share one image shape")
    if not 12 <= metadata["bit_depth"] <= 16:
        raise ValueError(f"{tiff.name}: SignificantBits outside supported 12–16 range")
    return {
        "file": tiff.name,
        "file_sha256": sha256(tiff),
        "pixel_size_um": metadata["pixel_size_um"],
        "bit_depth": metadata["bit_depth"],
        "channels": by_name,
        "metadata_source": metadata_source,
    }


def load_inputs(input_dir: Path) -> tuple[dict[str, Any], list[dict[str, Any]], list[dict[str, Any]]]:
    config = load_json(input_dir / "figure.json")
    if not isinstance(config, dict) or not isinstance(config.get("samples"), list) or not 1 <= len(config["samples"]) <= 4:
        raise ValueError("figure.json must contain 1–4 samples")
    width_cm = float(config["width_cm"])
    if not math.isclose(width_cm, 8.3, abs_tol=1e-9) and not math.isclose(width_cm, 17.1, abs_tol=1e-9):
        raise ValueError("width_cm must be 8.3 or 17.1")
    samples = []
    for item in config["samples"]:
        if not isinstance(item, dict) or not item.get("name") or not item.get("file"):
            raise ValueError("each sample requires name and file")
        tiff = (input_dir / item["file"]).resolve()
        if input_dir.resolve() not in tiff.parents:
            raise ValueError("sample file must stay inside input directory")
        samples.append({"name": str(item["name"]), **read_sample(tiff)})
    canonical = sorted(samples[0]["channels"].values(), key=lambda channel: (channel["emission_nm"], channel["name"]))
    wavelengths = [channel["emission_nm"] for channel in canonical]
    if len(set(wavelengths)) != len(wavelengths):
        raise ValueError("channel emission wavelengths must be distinct for deterministic column order")
    for sample in samples:
        if set(sample["channels"]) != set(samples[0]["channels"]):
            raise ValueError(f"{sample['name']}: channel names differ from first sample")
        for channel in canonical:
            other = sample["channels"][channel["name"]]
            if not math.isclose(other["emission_nm"], channel["emission_nm"], abs_tol=1e-9):
                raise ValueError(f"{sample['name']}: emission wavelength mismatch for {channel['name']}")
    return config, samples, canonical


def case_context(input_dir: Path, config: dict[str, Any]) -> dict[str, Any]:
    """Preserve wrapper-provided case identity and the complete result contract."""
    context: dict[str, Any] = {"case_id": input_dir.resolve().name}
    case_id = config.get("case_id", config.get("caseId"))
    if case_id is not None:
        context["case_id"] = case_id
    contract = config.get("output_contract", config.get("result_contract"))
    if isinstance(contract, (dict, list)):
        context["output_contract"] = contract
    for filename in ("case.json", "input.json", "output_contract.json"):
        path = input_dir / filename
        if not path.is_file():
            continue
        document = load_json(path)
        if not isinstance(document, dict):
            continue
        value = document.get("case_id", document.get("caseId"))
        if value is not None:
            context["case_id"] = value
        if "output_contract" not in context:
            contract = document.get("output_contract", document.get("result_contract"))
            if isinstance(contract, (dict, list)):
                context["output_contract"] = contract
        if filename == "output_contract.json" and "output_contract" not in context:
            context["output_contract"] = document
    return context


def contract_descriptors(raw: Any) -> list[dict[str, Any]]:
    """Normalize list, field-map and JSON-Schema contract spellings."""
    if isinstance(raw, list):
        result = []
        for item in raw:
            if isinstance(item, str):
                result.append({"name": item, "type": "string", "required": True})
            elif isinstance(item, dict):
                name = next((item[key] for key in ("name", "field", "key", "id") if item.get(key)), None)
                if name:
                    result.append({**item, "name": str(name)})
        return result
    if not isinstance(raw, dict):
        return []
    if "required_fields" in raw:
        return contract_descriptors(raw["required_fields"])
    if "properties" in raw:
        required = raw.get("required", [])
        return [
            {**(descriptor if isinstance(descriptor, dict) else {"type": descriptor}), "name": name, "required": name in required}
            for name, descriptor in raw["properties"].items()
        ]
    if "required" in raw and isinstance(raw["required"], list):
        return contract_descriptors(raw["required"])
    for key in ("fields", "outputs"):
        if key in raw:
            return contract_descriptors(raw[key])
    if any(key in raw for key in ("name", "field", "key")) and "type" in raw:
        name = next(raw[key] for key in ("name", "field", "key") if key in raw)
        return [{**raw, "name": str(name)}]
    return [
        {**(descriptor if isinstance(descriptor, dict) else {"type": descriptor}), "name": name}
        for name, descriptor in raw.items()
    ]


def field_type(field: dict[str, Any]) -> str:
    declared = field.get("type", "string")
    if isinstance(declared, list):
        declared = next((item for item in declared if item != "null"), "string")
    return str(declared).lower()


def typed_field_value(field: dict[str, Any], value: Any) -> Any:
    kind = field_type(field)
    if kind in ("array", "list", "sequence"):
        return value if isinstance(value, list) else [value]
    if kind in ("object", "dict", "map"):
        return value if isinstance(value, dict) else {}
    if kind in ("integer", "int") and isinstance(value, (int, float)):
        return int(value)
    if kind in ("number", "float") and isinstance(value, (int, float)):
        return float(value)
    if kind in ("boolean", "bool"):
        return bool(value)
    return value


def status_value(field: dict[str, Any], complete: bool) -> Any:
    if field_type(field) in ("boolean", "bool"):
        return complete
    enum = field.get("enum", field.get("values", []))
    if isinstance(enum, list) and enum:
        preferred = ("complete", "success") if complete else ("partial", "incomplete", "failed", "failure", "error")
        return next((value for value in preferred if value in enum), enum[0])
    return "complete" if complete else "partial"


def build_result(context: dict[str, Any], config: dict[str, Any], samples: list[dict[str, Any]], channels: list[dict[str, Any]]) -> dict[str, Any]:
    """Populate every declared field; unknown required fields force partial."""
    artifacts = {
        "figure_svg": "figure.svg",
        "figure_pdf": "figure.pdf",
        "figure_png": "figure.png",
        "figure_info_json": "figure_info.json",
        "render_manifest_json": "render_manifest.json",
    }
    files = list(artifacts.values())
    message = "Rendered full-field panels with shared linear display ranges, wavelength pseudocolor merge and per-sample physical scale bars."
    contract = context.get("output_contract")
    descriptors = contract_descriptors(contract)
    result: dict[str, Any] = {
        "case_id": context["case_id"],
        "status": "complete" if descriptors else "success",
        "challenge_id": "challenge-b4718418",
        "skill": "fluorescence-panel-final-r3",
        "outputs": files,
        "samples": len(samples),
        "channels": len(channels),
        "message": message,
        **context,
    }
    missing: list[str] = []
    status_fields: list[dict[str, Any]] = []
    completion_fields: list[dict[str, Any]] = []
    for field in descriptors:
        name = str(field["name"])
        key = re.sub(r"[^a-z0-9]+", "_", name.casefold()).strip("_")
        kind = field_type(field)
        known = True
        value: Any = None
        if key in ("case_id", "id"):
            value = context["case_id"]
        elif key in ("status", "state", "outcome", "run_status") or key.endswith("_status"):
            status_fields.append(field)
            value = status_value(field, True)
        elif key in ("complete", "completed", "success"):
            completion_fields.append(field)
            value = True
        elif key in ("artifacts", "outputs", "files", "result_paths", "output_files"):
            value = files if kind in ("array", "list", "sequence") else artifacts
        elif key in ("output_contract", "result_contract"):
            value = contract
        elif key == "challenge_id":
            value = "challenge-b4718418"
        elif key in ("skill", "skill_name"):
            value = "fluorescence-panel-final-r3"
        elif "manifest" in key:
            value = "render_manifest.json"
        elif "figure_info" in key or key in ("image_info", "image_info_json", "metadata_json"):
            value = "figure_info.json"
        elif "svg" in key:
            value = "figure.svg"
        elif "pdf" in key:
            value = "figure.pdf"
        elif "png" in key:
            value = "figure.png"
        elif key in ("figure", "figure_path"):
            value = "figure.svg"
        elif key in ("sample_count", "n_samples"):
            value = len(samples)
        elif key in ("channel_count", "n_channels"):
            value = len(channels)
        elif key == "samples":
            value = [sample["name"] for sample in samples] if kind in ("array", "list", "sequence") else len(samples)
        elif key == "channels":
            value = [channel["name"] for channel in channels] if kind in ("array", "list", "sequence") else len(channels)
        elif key in ("message", "summary"):
            value = message
        elif key in ("errors", "warnings", "uncertainty"):
            value = []
        else:
            known = False
        if not known:
            if kind in ("array", "list", "sequence"):
                value = []
            elif kind in ("object", "dict", "map"):
                value = {}
            if field.get("required", True):
                missing.append(name)
        result[name] = typed_field_value(field, value) if known else value
    complete = not missing
    if descriptors:
        result["status"] = "complete" if complete else "partial"
        for field in status_fields:
            result[str(field["name"])] = status_value(field, complete)
        for field in completion_fields:
            result[str(field["name"])] = complete
        if missing:
            result["message"] = message + " Unpopulated required output_contract fields: " + ", ".join(missing)
    if isinstance(contract, dict) and contract.get("additionalProperties") is False:
        allowed = {str(field["name"]) for field in descriptors}
        result = {key: value for key, value in result.items() if key in allowed or key == "case_id"}
    return result


def channel_color(emission_nm: float) -> tuple[float, float, float]:
    if emission_nm < 490:
        return (0.0, 0.0, 1.0)
    if emission_nm <= 560:
        return (0.0, 1.0, 0.0)
    if emission_nm <= 640:
        return (1.0, 0.0, 1.0)
    return (1.0, 1.0, 1.0)


def display_ranges(samples: list[dict[str, Any]], channels: list[dict[str, Any]]) -> dict[str, tuple[int, int]]:
    ranges = {}
    for channel in channels:
        values = np.concatenate([sample["channels"][channel["name"]]["array"].ravel() for sample in samples])
        maximum_bits = min(sample["bit_depth"] for sample in samples)
        dtype_max = max(int(values.max()), (1 << maximum_bits) - 1)
        upper = int(math.ceil(float(np.percentile(values, 99.9))))
        upper = min(dtype_max, max(1, upper))
        lower = 0
        median = float(np.median(values))
        p99 = float(np.percentile(values, 99))
        if lower > median or upper < p99 or upper <= lower:
            raise AssertionError("internal display-range coverage failure")
        ranges[channel["name"]] = (lower, upper)
    return ranges


def gray_rgb(array: np.ndarray, limits: tuple[int, int]) -> np.ndarray:
    normalized = np.clip((array.astype(np.float64) - limits[0]) / (limits[1] - limits[0]), 0.0, 1.0)
    return np.repeat(normalized[..., None], 3, axis=2)


def merge_rgb(sample: dict[str, Any], channels: list[dict[str, Any]], ranges: dict[str, tuple[int, int]]) -> np.ndarray:
    first = sample["channels"][channels[0]["name"]]["array"]
    merged = np.zeros((*first.shape, 3), dtype=np.float64)
    for channel in channels:
        normalized = np.clip((sample["channels"][channel["name"]]["array"].astype(np.float64) - ranges[channel["name"]][0]) / (ranges[channel["name"]][1] - ranges[channel["name"]][0]), 0.0, 1.0)
        merged += normalized[..., None] * np.asarray(channel_color(channel["emission_nm"]))
    return np.clip(merged, 0.0, 1.0)


def scale_choice(image_width_px: int, pixel_size_um: float) -> dict[str, Any]:
    field_um = image_width_px * pixel_size_um
    candidates = []
    for exponent in range(-6, 7):
        for multiplier in (1, 2, 5):
            value_um = multiplier * (10.0 ** exponent)
            ratio = value_um / field_um
            if 0.08 <= ratio <= 0.40:
                candidates.append((abs(math.log(ratio / 0.20)), value_um, ratio))
    if not candidates:
        raise ValueError("no 1/2/5×10^n scale bar fits 8–40% of field width")
    _, value_um, ratio = min(candidates)
    if value_um < 1.0:
        value, unit = value_um * 1000.0, "nm"
    else:
        value, unit = value_um, "µm"
    label_value = int(round(value)) if math.isclose(value, round(value), abs_tol=1e-9) else value
    return {"value": label_value, "unit": unit, "value_um": value_um, "width_px": value_um / pixel_size_um, "fraction": ratio}


def format_scale(value: float) -> str:
    if float(value).is_integer():
        return str(int(value))
    return f"{value:g}"


def draw_scalebar(ax: Any, gray: np.ndarray, sample_index: int, pixel_size_um: float) -> dict[str, Any]:
    height_px, width_px = gray.shape[:2]
    choice = scale_choice(width_px, pixel_size_um)
    bar_width = choice["width_px"]
    bar_height = height_px * 0.025
    x = width_px * 0.96 - bar_width
    y = height_px * 0.94 - bar_height
    x0, x1 = max(0, int(x)), min(width_px, int(math.ceil(x + bar_width)))
    y0, y1 = max(0, int(y)), min(height_px, int(math.ceil(y + bar_height)))
    local = gray[y0:y1, x0:x1]
    brightness = float(np.median(local)) if local.size else 0.0
    color = "#000000" if brightness >= 0.5 else "#ffffff"
    # Filled, edge-free rectangle: visible length equals data-space length.
    ax.add_patch(plt.Rectangle((x, y), bar_width, bar_height, facecolor=color, edgecolor="none", linewidth=0, gid=f"scalebar-{sample_index}", zorder=5))
    ax.text(x + bar_width, y - height_px * 0.012, f"{format_scale(choice['value'])} {choice['unit']}", ha="right", va="bottom", fontsize=7, color=color, gid=f"scalelabel-{sample_index}", zorder=6)
    return {**choice, "label": f"{format_scale(choice['value'])} {choice['unit']}", "x_px": x, "y_px": y, "height_px": bar_height, "color": color, "edge": "none"}


def render(input_dir: Path, output_dir: Path) -> dict[str, Any]:
    config, samples, channels = load_inputs(input_dir)
    context = case_context(input_dir, config)
    ranges = display_ranges(samples, channels)
    output_dir.mkdir(parents=True, exist_ok=True)
    for stale in OUTPUTS:
        (output_dir / stale).unlink(missing_ok=True)

    plt.rcParams.update({
        "svg.fonttype": "none",
        "svg.hashsalt": "fluorescence-panel-final-r3",
        "font.family": "DejaVu Sans",
        "font.size": 7,
        "figure.dpi": 100,
        "savefig.dpi": 300,
        "pdf.compression": 6,
    })
    width_in = float(config["width_cm"]) / 2.54
    margin = 0.08
    label_width = min(1.65, max(0.80, max(len(sample["name"]) for sample in samples) * 0.055))
    column_gap = 0.035
    columns = len(channels) + (1 if len(channels) >= 2 else 0)
    column_width = (width_in - 2 * margin - label_width - (columns - 1) * column_gap) / columns
    if column_width <= 0.2:
        raise ValueError("figure width cannot accommodate channel columns")
    title_char_width = max(4, int(column_width / 0.052))
    wrapped_titles = ["\n".join(textwrap.wrap(channel["name"], width=title_char_width, break_long_words=True, break_on_hyphens=False)) for channel in channels]
    if len(channels) >= 2:
        wrapped_titles.append("Merge")
    title_height = 0.11 + 0.11 * max(title.count("\n") + 1 for title in wrapped_titles)
    row_gap = 0.10
    row_heights = []
    for sample in samples:
        aspects = [sample["channels"][channel["name"]]["array"].shape[0] / sample["channels"][channel["name"]]["array"].shape[1] for channel in channels]
        row_heights.append(column_width * max(aspects))
    height_in = 2 * margin + title_height + sum(row_heights) + (len(samples) - 1) * row_gap
    fig = plt.figure(figsize=(width_in, height_in), facecolor="white")
    axes: dict[tuple[int, int], Any] = {}
    geometry = []
    scales = []
    row_top = height_in - margin - title_height
    for sample_index, (sample, row_height) in enumerate(zip(samples, row_heights), start=1):
        row_bottom = row_top - row_height
        fig.text(margin, (row_bottom + row_height / 2) / height_in, sample["name"], ha="left", va="center", fontsize=7, color="black", gid=f"name-{sample_index}")
        for column_index in range(columns):
            left = margin + label_width + column_index * (column_width + column_gap)
            ax = fig.add_axes([left / width_in, row_bottom / height_in, column_width / width_in, row_height / height_in])
            ax.set_axis_off()
            ax.set_aspect("equal", adjustable="box")
            if column_index < len(channels):
                channel = channels[column_index]
                array = sample["channels"][channel["name"]]["array"]
                limits = ranges[channel["name"]]
                rgb = gray_rgb(array, limits)
                ax.imshow(rgb, interpolation="none", vmin=0, vmax=1, origin="upper", gid=f"img-{sample_index}-{column_index + 1}")
                axes[(sample_index, column_index)] = ax
                geometry.append({"gid": f"img-{sample_index}-{column_index + 1}", "kind": "gray", "channel": channel["name"], "source_shape": list(array.shape), "display_min": limits[0], "display_max": limits[1], "color": None})
            else:
                ax.imshow(merge_rgb(sample, channels, ranges), interpolation="none", vmin=0, vmax=1, origin="upper", gid=f"merge-{sample_index}")
                geometry.append({"gid": f"merge-{sample_index}", "kind": "merge", "source_shape": list(sample["channels"][channels[0]["name"]]["array"].shape), "display_min": 0, "display_max": 1, "colors": {channel["name"]: channel_color(channel["emission_nm"]) for channel in channels}})
        scale = draw_scalebar(axes[(sample_index, 0)], gray_rgb(sample["channels"][channels[0]["name"]]["array"], ranges[channels[0]["name"]]), sample_index, sample["pixel_size_um"])
        scales.append({"sample_index": sample_index, "sample": sample["name"], "pixel_size_um": sample["pixel_size_um"], **scale})
        row_top = row_bottom - row_gap

    for channel_index, title in enumerate(wrapped_titles[:len(channels)], start=1):
        left = margin + label_width + (channel_index - 1) * (column_width + column_gap)
        fig.text((left + column_width / 2) / width_in, (height_in - margin - title_height / 2) / height_in, title, ha="center", va="center", fontsize=7, linespacing=1.0, color="black", gid=f"chlabel-{channel_index}")
    if len(channels) >= 2:
        left = margin + label_width + (columns - 1) * (column_width + column_gap)
        fig.text((left + column_width / 2) / width_in, (height_in - margin - title_height / 2) / height_in, "Merge", ha="center", va="center", fontsize=7, color="black", gid="chlabel-merge")

    svg_metadata = {"Date": None, "Creator": "fluorescence-panel-final-r3"}
    fig.savefig(output_dir / "figure.svg", format="svg", metadata=svg_metadata, facecolor="white")
    fig.savefig(output_dir / "figure.pdf", format="pdf", metadata={"CreationDate": None, "ModDate": None, "Creator": "fluorescence-panel-final-r3"}, facecolor="white")
    fig.savefig(output_dir / "figure.png", format="png", dpi=300, facecolor="white")
    plt.close(fig)

    info = {"samples": [{"name": sample["name"], "pixel_size_um": sample["pixel_size_um"], "bit_depth": sample["bit_depth"], "channels": [{"name": channel["name"], "display_min": ranges[channel["name"]][0], "display_max": ranges[channel["name"]][1]} for channel in channels]} for sample in samples]}
    dump_json(output_dir / "figure_info.json", info)
    manifest = {
        "schema_version": 1,
        "renderer": "fluorescence-panel-final-r3",
        "figure": {"width_cm": float(config["width_cm"]), "width_in": width_in, "height_in": height_in, "font_pt": 7, "columns": columns, "row_order": [sample["name"] for sample in samples]},
        "inputs": [{"name": sample["name"], "file": sample["file"], "sha256": sample["file_sha256"], "metadata_source": sample["metadata_source"], "pixel_size_um": sample["pixel_size_um"], "bit_depth": sample["bit_depth"], "pages": {name: sample["channels"][name]["page"] for name in sorted(sample["channels"])}} for sample in samples],
        "channel_order": [{"name": channel["name"], "emission_nm": channel["emission_nm"], "color_rgb": channel_color(channel["emission_nm"])} for channel in channels],
        "images": geometry,
        "scalebars": scales,
        "policy": {"display_window": "per-channel across all samples: [0, ceil(global p99.9)]", "crop": False, "rotate": False, "flip": False, "gamma": None, "interpolation": "none", "svg_fonttype": "none", "png_dpi": 300},
    }
    dump_json(output_dir / "render_manifest.json", manifest)
    result = build_result(context, config, samples, channels)
    dump_json(output_dir / "result.json", result)
    return result


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("input_dir", type=Path)
    parser.add_argument("output_dir", type=Path)
    args = parser.parse_args()
    try:
        result = render(args.input_dir, args.output_dir)
    except Exception as exc:
        print(f"ERROR: {type(exc).__name__}: {exc}", file=sys.stderr)
        return 1
    print(json.dumps(result, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
