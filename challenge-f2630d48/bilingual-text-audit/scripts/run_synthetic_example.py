#!/usr/bin/env python3
"""Run the fully offline synthetic SVG/Pillow plumbing example.

This is NOT an image-model or OCR test. It edits only the SVG labels group,
draws a matching PNG with Pillow, audits the actual output SVG DOM, and builds
result.json through the same CLI tools intended for runtime use.
"""

from __future__ import annotations

import copy
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
import xml.etree.ElementTree as ET

try:
    from PIL import Image, ImageDraw, ImageFont
except ImportError as exc:  # The two audit/result tools themselves are stdlib-only.
    raise SystemExit("The synthetic PNG backend requires Pillow; install it outside the submission bundle.") from exc

ROOT = Path(__file__).resolve().parents[2]
EXAMPLE = ROOT / "skill" / "examples" / "minimal"
SCRIPTS = ROOT / "skill" / "scripts"
SVG_NS = "http://www.w3.org/2000/svg"
ET.register_namespace("", SVG_NS)

LAYOUT = {
    "title_bilingual": {"x": 420, "y": 48, "size": 25, "weight": "600", "center_y": [45]},
    "control_zh": {"x": 185, "y": 183, "size": 22, "weight": "400", "center_y": [174]},
    "control_en": {"x": 185, "y": 220, "size": 20, "weight": "400", "center_y": [211]},
    "treatment_zh": {"x": 662, "y": 154, "size": 22, "weight": "400", "center_y": [145]},
    "treatment_en": {
        "x": 662,
        "y": 192,
        "size": 19,
        "weight": "400",
        "center_y": [183, 211],
        "lines": ["Lipopolysaccharide-", "stimulated group"],
    },
}
BOXES = {
    "title_bilingual": [190, 25, 460, 40],
    "control_zh": [120, 157, 130, 34],
    "control_en": [95, 194, 180, 34],
    "treatment_zh": [585, 128, 155, 34],
    "treatment_en": [535, 168, 255, 62],
    "replicates": [385, 334, 70, 30],
}


def write_json(path: Path, value: object) -> None:
    path.write_text(json.dumps(value, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def local_name(tag: str) -> str:
    return tag.rsplit("}", 1)[-1]


def canonical_non_target(root: ET.Element) -> bytes:
    root = copy.deepcopy(root)
    for parent in root.iter():
        for child in list(parent):
            if child.attrib.get("id") == "labels":
                parent.remove(child)

    def encode(element: ET.Element) -> tuple:
        text = element.text if element.text and element.text.strip() else ""
        return (
            element.tag,
            tuple(sorted(element.attrib.items())),
            text,
            tuple(encode(child) for child in element),
        )

    return repr(encode(root)).encode("utf-8")


def edit_svg(ledger: dict, output_path: Path) -> tuple[ET.Element, dict]:
    source_tree = ET.parse(EXAMPLE / "source.svg")
    source_root = source_tree.getroot()
    output_tree = ET.parse(EXAMPLE / "source.svg")
    output_root = output_tree.getroot()
    labels_group = next(
        element for element in output_root.iter() if element.attrib.get("id") == "labels"
    )
    group_attributes = dict(labels_group.attrib)
    labels_group.clear()
    labels_group.attrib.update(group_attributes)
    labels_group.attrib.update({
        "font-family": "PingFang SC, Noto Sans CJK SC, Arial, sans-serif",
        "fill": "#172733",
    })
    expected = {item["id"]: item["target"] for item in ledger["labels"]}
    for label_id, spec in LAYOUT.items():
        lines = spec.get("lines", [expected[label_id]])
        text = ET.SubElement(labels_group, f"{{{SVG_NS}}}text", {
            "id": label_id,
            "x": str(spec["x"]),
            "y": str(spec["y"]),
            "text-anchor": "middle",
            "font-size": str(spec["size"]),
            "font-weight": spec["weight"],
        })
        for index, line in enumerate(lines):
            tspan = ET.SubElement(text, f"{{{SVG_NS}}}tspan", {
                "x": str(spec["x"]),
                "dy": "0" if index == 0 else "28",
            })
            tspan.text = line
    output_tree.write(output_path, encoding="utf-8", xml_declaration=True)

    before = canonical_non_target(source_root)
    after = canonical_non_target(output_root)
    if before != after:
        raise RuntimeError("Synthetic edit changed a non-target SVG element")
    preservation = {
        "method": "canonical XML comparison with only the target labels group excluded",
        "passed": True,
        "source_sha256": hashlib.sha256(before).hexdigest(),
        "output_sha256": hashlib.sha256(after).hexdigest(),
    }
    return output_root, preservation


def observe_svg(root: ET.Element, ledger: dict) -> dict:
    by_id = {element.attrib.get("id"): element for element in root.iter() if element.attrib.get("id")}
    observations = []
    for expected in ledger["labels"]:
        label_id = expected["id"]
        svg_id = "label-replicates" if label_id == "replicates" else label_id
        element = by_id.get(svg_id)
        if element is None:
            observations.append({"id": label_id, "method": "svg_dom"})
            continue
        tspans = [child for child in element if local_name(child.tag) == "tspan"]
        if tspans:
            lines = ["".join(child.itertext()) for child in tspans]
            item = {"id": label_id, "rendered_lines": lines}
        else:
            item = {"id": label_id, "text": "".join(element.itertext())}
        item.update({"method": "svg_dom", "bbox": BOXES[label_id]})
        observations.append(item)
    return {
        "case_id": ledger["case_id"],
        "output_language": ledger["output_language"],
        "image_size": [840, 400],
        "labels": observations,
    }


def choose_font(size: int):
    candidates = [
        Path("/System/Library/Fonts/PingFang.ttc"),
        Path("/System/Library/Fonts/STHeiti Light.ttc"),
        Path("/System/Library/Fonts/Supplemental/Arial Unicode.ttf"),
        Path("/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc"),
        Path("/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf"),
    ]
    for path in candidates:
        if path.is_file():
            return ImageFont.truetype(str(path), size=size), str(path)
    raise RuntimeError("No known offline font found; set up a CJK-capable font before running the demo")


def draw_png(path: Path, ledger: dict) -> str:
    image = Image.new("RGB", (840, 400), "#ffffff")
    draw = ImageDraw.Draw(image)
    draw.rounded_rectangle((55, 120, 315, 275), radius=16, fill="#edf5fa", outline="#28465f", width=3)
    draw.rounded_rectangle((525, 100, 800, 295), radius=16, fill="#fff3e6", outline="#9b5a24", width=3)
    draw.ellipse((77, 142, 93, 158), fill="#4f8fb3")
    draw.ellipse((547, 122, 563, 138), fill="#d7863c")
    draw.line((315, 197.5, 518, 197.5), fill="#28465f", width=3)
    draw.polygon(((516, 190), (516, 205), (531, 197.5)), fill="#28465f")
    expected = {item["id"]: item["target"] for item in ledger["labels"]}
    selected_fonts = []
    for label_id, spec in LAYOUT.items():
        font, font_path = choose_font(spec["size"])
        selected_fonts.append(font_path)
        lines = spec.get("lines", [expected[label_id]])
        for line, center_y in zip(lines, spec["center_y"]):
            draw.text((spec["x"], center_y), line, font=font, fill="#172733", anchor="mm")
    font, font_path = choose_font(18)
    selected_fonts.append(font_path)
    draw.text((420, 349), expected["replicates"], font=font, fill="#425766", anchor="mm")
    image.save(path, format="PNG")
    with Image.open(path) as check:
        check.load()
        if check.size != (840, 400) or check.format != "PNG":
            raise RuntimeError("PNG output failed verification")
    return selected_fonts[0]


def run_cli(command: list[str]) -> None:
    env = dict(os.environ, PYTHONDONTWRITEBYTECODE="1")
    completed = subprocess.run(command, text=True, capture_output=True, env=env, check=False)
    if completed.stdout:
        print(completed.stdout, end="")
    if completed.stderr:
        print(completed.stderr, end="", file=sys.stderr)
    if completed.returncode != 0:
        raise RuntimeError(f"Command failed ({completed.returncode}): {' '.join(command)}")


def main() -> int:
    output = Path(os.environ.get("SYNTHETIC_OUTPUT_DIR", str(ROOT / "outputs" / "example"))).resolve()
    expected_root = ROOT / "outputs" / "example"
    if output != expected_root.resolve():
        raise SystemExit(f"This competition demo writes only to {expected_root}")
    output.mkdir(parents=True, exist_ok=True)
    ledger = json.loads((EXAMPLE / "label_ledger.json").read_text(encoding="utf-8"))
    svg_path = output / "corrected.svg"
    png_path = output / "corrected.png"
    root, preservation = edit_svg(ledger, svg_path)
    observed = observe_svg(root, ledger)
    write_json(output / "label_observed.json", observed)
    font_path = draw_png(png_path, ledger)

    run_cli([
        sys.executable,
        str(SCRIPTS / "validate_labels.py"),
        "--ledger", str(EXAMPLE / "label_ledger.json"),
        "--observed", str(output / "label_observed.json"),
        "--report", str(output / "label_audit.json"),
    ])
    audit = json.loads((output / "label_audit.json").read_text(encoding="utf-8"))
    if not audit.get("passed"):
        raise RuntimeError("Synthetic label audit failed")
    audit["synthetic"] = True
    audit["model_or_ocr_test"] = False
    audit["non_target_preservation"] = preservation
    audit["limitations"] += [
        "Synthetic SVG DOM audit only; no OCR or image generation/edit model was invoked.",
        "PNG drawing was programmatically reopened and size-checked; visual inspection remains separate.",
    ]
    write_json(output / "label_audit.json", audit)

    manifest = {
        "case_id": ledger["case_id"],
        "synthetic": True,
        "offline": True,
        "backend": "stdlib ElementTree targeted SVG edit and deterministic Pillow PNG drawing",
        "image_model_invoked": False,
        "ocr_invoked": False,
        "font": font_path,
        "target_label_ids": list(LAYOUT),
        "unchanged_label_ids": ["replicates"],
        "non_target_preservation": preservation,
        "outputs": ["corrected.svg", "corrected.png"],
    }
    write_json(output / "edit_manifest.json", manifest)
    run_cli([
        sys.executable,
        str(SCRIPTS / "build_result.py"),
        "--case", str(EXAMPLE / "case.json"),
        "--output-dir", str(output),
        "--image", str(png_path),
        "--svg", str(svg_path),
        "--audit", str(output / "label_audit.json"),
        "--candidate", str(EXAMPLE / "result_values.json"),
        "--status", "success",
    ])
    result = json.loads((output / "result.json").read_text(encoding="utf-8"))
    required = json.loads((EXAMPLE / "case.json").read_text(encoding="utf-8"))["output_contract"]["required"]
    if any(key not in result for key in required) or result.get("status") != "success":
        raise RuntimeError("Synthetic result.json is incomplete")
    print("SYNTHETIC ONLY: no image model or OCR was tested.")
    print(f"Validated {audit['summary']['comparisons']} exact labels; non-target SVG preserved.")
    print(f"Wrote {svg_path}")
    print(f"Wrote {png_path}")
    print(f"Wrote {output / 'label_audit.json'}")
    print(f"Wrote {output / 'result.json'}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
