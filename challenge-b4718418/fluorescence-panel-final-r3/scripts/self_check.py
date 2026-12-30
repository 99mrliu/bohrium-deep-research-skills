#!/usr/bin/env python3
"""Generate synthetic fluorescence cases, run the fixed CLI and audit outputs.

Usage: python -X utf8 scripts/self_check.py WORK_DIR [--public PUBLIC_INPUT_DIR]
No network, tifffile or scikit-image is used.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import shutil
import subprocess
import sys
import time
import xml.etree.ElementTree as ET
from pathlib import Path

import numpy as np
from PIL import Image

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
sys.dont_write_bytecode = True
sys.path.insert(0, str(HERE))
from audit_figure import audit  # noqa: E402


def write_json(path: Path, value: object) -> None:
    path.write_text(json.dumps(value, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def signal(shape: tuple[int, int], bits: int, seed: int, offset: tuple[float, float]) -> np.ndarray:
    rng = np.random.default_rng(seed)
    yy, xx = np.indices(shape)
    maximum = (1 << bits) - 1
    cx, cy = shape[1] * offset[0], shape[0] * offset[1]
    blob = np.exp(-(((xx - cx) / (shape[1] * 0.13)) ** 2 + ((yy - cy) / (shape[0] * 0.16)) ** 2) * 2)
    ring = np.exp(-((np.sqrt(((xx - cx) / (shape[1] * 0.18)) ** 2 + ((yy - cy) / (shape[0] * 0.22)) ** 2) - 1) / 0.09) ** 2)
    values = 0.008 + rng.random(shape) * 0.015 + blob * 0.42 + ring * 0.25
    return np.rint(np.clip(values, 0, 1) * maximum).astype(np.uint16)


def save_ome(path: Path, arrays: list[np.ndarray], specs: list[dict[str, object]], page_order: list[int], size_um: float, unit: str | None, bits: int) -> None:
    channels = "".join(f'<Channel Name="{spec["name"]}" EmissionWavelength="{spec["nm"]}"/>' for spec in specs)
    tiff_data = "".join(f'<TiffData FirstC="{channel_index}" IFD="{page_order[channel_index]}" PlaneCount="1"/>' for channel_index in range(len(specs)))
    unit_attribute = "" if unit is None else f' PhysicalSizeXUnit="{unit}"'
    xml = f'<OME xmlns="http://www.openmicroscopy.org/Schemas/OME/2016-06"><Image><Pixels Type="uint16" SignificantBits="{bits}" SizeX="{arrays[0].shape[1]}" SizeY="{arrays[0].shape[0]}" SizeC="{len(specs)}" PhysicalSizeX="{size_um}"{unit_attribute}>{channels}{tiff_data}</Pixels></Image></OME>'
    pages = [Image.fromarray(arrays[index]) for index in page_order]
    pages[0].save(path, save_all=True, append_images=pages[1:], tiffinfo={270: xml.encode("utf-8")})


def save_sidecar(path: Path, arrays: list[np.ndarray], specs: list[dict[str, object]], page_order: list[int], size_um: float, unit: str, bits: int | None) -> None:
    pages = [Image.fromarray(arrays[index]) for index in page_order]
    pages[0].save(path, save_all=True, append_images=pages[1:])
    stem = path.name[:-4] if path.name.casefold().endswith(".tif") else path.stem
    if stem.casefold().endswith(".ome"):
        stem = stem[:-4]
    document = {
        "PHYSICALSIZEX": size_um,
        "physicalSizeXUnit": unit,
        "channels": [{"name": specs[index]["name"], "emissionwavelength": specs[index]["nm"]} for index in page_order],
        "SizeX": arrays[0].shape[1],
        "SizeY": arrays[0].shape[0],
    }
    if bits is not None:
        document["significantbits"] = bits
    write_json(path.with_name(stem + ".json"), document)


def make_mixed_case(case: Path) -> None:
    case.mkdir(parents=True)
    specs = [
        {"name": "Blue", "nm": 470},
        {"name": "Green", "nm": 520},
        {"name": "Magenta", "nm": 610},
        {"name": "FarRed", "nm": 670},
    ]
    samples = []
    settings = [
        ("Alpha", "a.ome.tif", (384, 256), 100.0, "nm", 12, [2, 0, 3, 1], "ome"),
        ("Beta", "b.ome.tif", (512, 320), 0.2, "um", 16, [1, 3, 0, 2], "sidecar"),
        ("Gamma", "c.tif", (256, 384), 0.065, "µm", 14, [3, 2, 1, 0], "sidecar"),
        ("Delta", "d.ome.tif", (768, 512), 0.5, None, 16, [0, 2, 1, 3], "ome"),
    ]
    for sample_index, (name, filename, shape, size, unit, bits, order, kind) in enumerate(settings):
        arrays = [signal(shape, bits, 100 + sample_index * 10 + channel_index, (0.35 + 0.1 * channel_index, 0.4 + 0.05 * channel_index)) for channel_index in range(4)]
        path = case / filename
        if kind == "ome":
            save_ome(path, arrays, specs, order, size, unit, bits)
        else:
            save_sidecar(path, arrays, specs, order, size, unit, bits)
        samples.append({"name": name, "file": filename})
    write_json(case / "figure.json", {"width_cm": 17.1, "samples": samples})


def make_single_case(case: Path) -> None:
    case.mkdir(parents=True)
    specs = [{"name": "DAPI", "nm": 461}]
    arrays = [signal((256, 256), 16, 900, (0.42, 0.45))]
    save_sidecar(case / "one.ome.tif", arrays, specs, [0], 0.108, "um", None)
    write_json(case / "figure.json", {"width_cm": 8.3, "samples": [{"name": "Only", "file": "one.ome.tif"}]})


def make_two_case(case: Path) -> None:
    case.mkdir(parents=True)
    specs = [{"name": "Alexa Fluor 488", "nm": 520}, {"name": "Alexa Fluor 568", "nm": 610}]
    samples = []
    for index, shape in enumerate(((320, 256), (256, 320))):
        arrays = [signal(shape, 12, 1200 + index * 10 + channel_index, (0.4, 0.45)) for channel_index in range(2)]
        filename = f"two{index}.ome.tif"
        save_ome(case / filename, arrays, specs, [1, 0], 0.15, None, 12)
        samples.append({"name": f"Two-{index}", "file": filename})
    write_json(case / "figure.json", {"width_cm": 8.3, "samples": samples})


def make_ome_default_ifd_case(case: Path) -> None:
    case.mkdir(parents=True)
    yy, xx = np.indices((256, 256))
    green = (1000 + yy.astype(np.uint16) * 7).astype(np.uint16)
    blue = (1000 + xx.astype(np.uint16) * 7).astype(np.uint16)
    xml = (
        '<OME xmlns="http://www.openmicroscopy.org/Schemas/OME/2016-06">'
        '<Image><Pixels Type="uint16" SignificantBits="12" SizeX="256" SizeY="256" '
        'SizeC="2" PhysicalSizeX="100" PhysicalSizeXUnit="nm">'
        '<Channel Name="Green" EmissionWavelength="520"/>'
        '<Channel Name="Blue" EmissionWavelength="470"/>'
        '<TiffData FirstC="0" IFD="1" PlaneCount="1"/>'
        '<TiffData FirstC="1" PlaneCount="1"/>'
        '</Pixels></Image></OME>'
    )
    Image.fromarray(blue).save(case / "mapped.ome.tif", save_all=True,
                               append_images=[Image.fromarray(green)],
                               tiffinfo={270: xml.encode("utf-8")})
    write_json(case / "figure.json", {"width_cm": 8.3, "samples": [{"name": "Mapped", "file": "mapped.ome.tif"}]})


def make_sidecar_explicit_case(case: Path) -> None:
    case.mkdir(parents=True)
    yy, xx = np.indices((256, 256))
    green = (1000 + yy.astype(np.uint16) * 7).astype(np.uint16)
    blue = (1000 + xx.astype(np.uint16) * 7).astype(np.uint16)
    Image.fromarray(blue).save(case / "explicit.tif", save_all=True,
                               append_images=[Image.fromarray(green)])
    write_json(case / "explicit.json", {
        "physicalsizex": 100, "physicalSizeXUnit": "nm", "significantbits": 12,
        "channels": [
            {"name": "Green", "emissionwavelength": 520, "page": 1},
            {"name": "Blue", "emissionwavelength": 470, "ifd": 0},
        ],
    })
    write_json(case / "figure.json", {"width_cm": 8.3, "samples": [{"name": "Explicit", "file": "explicit.tif"}]})


def make_duplicate_page_case(case: Path) -> None:
    case.mkdir(parents=True)
    array = signal((256, 256), 16, 3100, (0.4, 0.4))
    xml = (
        '<OME xmlns="http://www.openmicroscopy.org/Schemas/OME/2016-06">'
        '<Image><Pixels Type="uint16" SignificantBits="16" SizeX="256" SizeY="256" '
        'SizeC="2" PhysicalSizeX="0.1">'
        '<Channel Name="A" EmissionWavelength="470"/>'
        '<Channel Name="B" EmissionWavelength="520"/>'
        '<TiffData FirstC="0" IFD="0" PlaneCount="1"/>'
        '<TiffData FirstC="1" IFD="0" PlaneCount="1"/>'
        '</Pixels></Image></OME>'
    )
    Image.fromarray(array).save(case / "duplicate.ome.tif", save_all=True,
                                append_images=[Image.fromarray(array)],
                                tiffinfo={270: xml.encode("utf-8")})
    write_json(case / "figure.json", {"width_cm": 8.3, "samples": [{"name": "Duplicate", "file": "duplicate.ome.tif"}]})


def make_bad_case(case: Path) -> None:
    case.mkdir(parents=True)
    Image.fromarray(signal((256, 256), 16, 2000, (0.4, 0.4))).save(case / "bad.tif")
    write_json(case / "figure.json", {"width_cm": 8.3, "samples": [{"name": "Bad", "file": "bad.tif"}]})


def run_cli(case: Path, output: Path) -> subprocess.CompletedProcess[str]:
    return subprocess.run([sys.executable, "-X", "utf8", str(ROOT / "make_figure.py"), str(case), str(output)], text=True, capture_output=True, timeout=120)


def hashes(output: Path) -> dict[str, str]:
    return {path.name: hashlib.sha256(path.read_bytes()).hexdigest() for path in sorted(output.iterdir()) if path.is_file() and path.name != "audit_report.json"}


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("work_dir", type=Path)
    parser.add_argument("--public", type=Path)
    args = parser.parse_args()
    work = args.work_dir.resolve()
    if work.exists():
        shutil.rmtree(work)
    work.mkdir(parents=True)
    cases = []
    make_mixed_case(work / "mixed")
    make_single_case(work / "single")
    make_two_case(work / "two")
    make_ome_default_ifd_case(work / "ome-default-ifd")
    make_sidecar_explicit_case(work / "sidecar-explicit")
    make_duplicate_page_case(work / "duplicate-page")
    make_bad_case(work / "bad-metadata")
    if args.public:
        cases.append(("public", args.public.resolve()))
    cases += [("mixed", work / "mixed"), ("single", work / "single"), ("two", work / "two"), ("ome-default-ifd", work / "ome-default-ifd"), ("sidecar-explicit", work / "sidecar-explicit")]
    results = []
    for name, case in cases:
        output = work / "out" / name
        started = time.monotonic()
        process = run_cli(case, output)
        elapsed = time.monotonic() - started
        if process.returncode != 0:
            results.append({"case": name, "ok": False, "stage": "render", "stderr": process.stderr})
            continue
        report = audit(case, output)
        results.append({"case": name, "ok": report["ok"], "stage": "audit", "seconds": round(elapsed, 3), "checks": report["checks_total"], "errors": report["errors"]})
    repeat = work / "out" / "mixed-repeat"
    process = run_cli(work / "mixed", repeat)
    first_hashes = hashes(work / "out" / "mixed")
    second_hashes = hashes(repeat)
    deterministic = process.returncode == 0 and first_hashes == second_hashes
    results.append({"case": "determinism", "ok": deterministic, "artifacts": len(first_hashes), "mismatches": sorted(name for name in set(first_hashes) | set(second_hashes) if first_hashes.get(name) != second_hashes.get(name))})
    bad_output = work / "out" / "bad-metadata"
    bad = run_cli(work / "bad-metadata", bad_output)
    bad_ok = bad.returncode != 0 and not any((bad_output / name).exists() for name in ("figure.svg", "figure.pdf", "figure.png", "figure_info.json"))
    results.append({"case": "missing_metadata_rejected", "ok": bad_ok, "exit": bad.returncode})
    duplicate = run_cli(work / "duplicate-page", work / "out" / "duplicate-page")
    results.append({"case": "duplicate_page_rejected", "ok": duplicate.returncode != 0, "exit": duplicate.returncode})
    mismatch = work / "mismatch"
    shutil.copytree(work / "single", mismatch)
    specs = [{"name": "DAPI", "nm": 461}]
    save_sidecar(mismatch / "second.ome.tif", [signal((256, 256), 16, 3000, (0.4, 0.4))], [{"name": "DAPI-mismatch", "nm": 461}], [0], 0.108, "um", None)
    config = json.loads((mismatch / "figure.json").read_text())
    config["samples"].append({"name": "Second", "file": "second.ome.tif"})
    write_json(mismatch / "figure.json", config)
    mismatch_process = run_cli(mismatch, work / "out" / "mismatch")
    results.append({"case": "channel_mismatch_rejected", "ok": mismatch_process.returncode != 0, "exit": mismatch_process.returncode})
    context_case = work / "context"
    shutil.copytree(work / "single", context_case)
    write_json(context_case / "case.json", {"case_id": "s03-context-regression", "output_contract": {"figure_svg": "figure.svg"}})
    context_output = work / "out" / "context"
    context_process = run_cli(context_case, context_output)
    context_result = json.loads((context_output / "result.json").read_text()) if context_process.returncode == 0 else {}
    context_ok = (
        context_process.returncode == 0
        and context_result.get("case_id") == "s03-context-regression"
        and context_result.get("output_contract") == {"figure_svg": "figure.svg"}
        and context_result.get("figure_svg") == "figure.svg"
    )
    results.append({"case": "real_case_context_preserved", "ok": context_ok, "exit": context_process.returncode})
    strict_case = work / "strict-contract"
    shutil.copytree(work / "single", strict_case)
    strict_contract = {
        "type": "object",
        "additionalProperties": False,
        "required": ["case_id", "status", "figure_svg", "figure_pdf", "figure_png", "figure_info_json", "render_manifest_json", "artifacts"],
        "properties": {
            "case_id": {"type": "string"},
            "status": {"type": "string", "enum": ["complete", "partial"]},
            "figure_svg": {"type": "string"},
            "figure_pdf": {"type": "string"},
            "figure_png": {"type": "string"},
            "figure_info_json": {"type": "string"},
            "render_manifest_json": {"type": "string"},
            "artifacts": {"type": "object"},
        },
    }
    write_json(strict_case / "case.json", {"case_id": "s03-strict-contract", "output_contract": strict_contract})
    strict_process = run_cli(strict_case, work / "out" / "strict-contract")
    strict_result = json.loads((work / "out" / "strict-contract" / "result.json").read_text()) if strict_process.returncode == 0 else {}
    strict_expected = {
        "case_id": "s03-strict-contract", "status": "complete", "figure_svg": "figure.svg",
        "figure_pdf": "figure.pdf", "figure_png": "figure.png", "figure_info_json": "figure_info.json",
        "render_manifest_json": "render_manifest.json",
    }
    strict_ok = (
        strict_process.returncode == 0
        and all(strict_result.get(key) == value for key, value in strict_expected.items())
        and isinstance(strict_result.get("artifacts"), dict)
        and set(strict_result) == set(strict_contract["properties"])
    )
    results.append({"case": "strict_output_contract", "ok": strict_ok, "exit": strict_process.returncode})
    partial_case = work / "partial-contract"
    shutil.copytree(work / "single", partial_case)
    partial_contract = {
        "type": "object",
        "required": ["case_id", "status", "success", "figure_svg", "unavailable_required"],
        "properties": {
            "case_id": {"type": "string"},
            "status": {"type": "string", "enum": ["complete", "partial"]},
            "success": {"type": "boolean"},
            "figure_svg": {"type": "string"},
            "unavailable_required": {"type": "string"},
        },
    }
    write_json(partial_case / "case.json", {"case_id": "s03-partial-contract", "output_contract": partial_contract})
    partial_process = run_cli(partial_case, work / "out" / "partial-contract")
    partial_result = json.loads((work / "out" / "partial-contract" / "result.json").read_text()) if partial_process.returncode == 0 else {}
    partial_ok = (
        partial_process.returncode == 0
        and partial_result.get("status") == "partial"
        and partial_result.get("success") is False
        and partial_result.get("figure_svg") == "figure.svg"
        and "unavailable_required" in partial_result
        and partial_result["unavailable_required"] is None
    )
    results.append({"case": "unknown_required_field_is_partial", "ok": partial_ok, "exit": partial_process.returncode})
    tampered = work / "out" / "tampered"
    shutil.copytree(work / "out" / "single", tampered)
    info = json.loads((tampered / "figure_info.json").read_text())
    info["samples"][0]["channels"][0]["display_max"] += 1
    write_json(tampered / "figure_info.json", info)
    tamper_report = audit(work / "single", tampered)
    results.append({"case": "tampered_info_rejected", "ok": not tamper_report["ok"], "errors": tamper_report["errors"]})
    summary = {"ok": all(item["ok"] for item in results), "passed": sum(item["ok"] for item in results), "total": len(results), "results": results}
    write_json(work / "self-check-report.json", summary)
    print(json.dumps(summary, ensure_ascii=False, indent=2))
    return 0 if summary["ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
