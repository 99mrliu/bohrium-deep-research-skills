#!/usr/bin/env python3
"""Generate and run a wholly synthetic flat-panel raster example offline."""
from __future__ import annotations

import argparse
from pathlib import Path

import PIL
from PIL import Image, ImageDraw, ImageFont

from raster_common import discover_fonts, dump_json, load_json
from run_case import run


def build_source(output: Path) -> tuple[Path, list[Path]]:
    """All content is invented; no scientific measurements or external images are used."""
    output.mkdir(parents=True, exist_ok=True)
    masks_dir = output / "masks"
    masks_dir.mkdir(parents=True, exist_ok=True)
    image = Image.new("RGB", (1000, 720), (237, 242, 248))
    draw = ImageDraw.Draw(image)
    font_paths = discover_fonts()
    if not font_paths:
        raise RuntimeError("No local font found; set MASKED_LABEL_FONT to a Unicode TTF/OTF/TTC")
    title_font = ImageFont.truetype(str(font_paths[0]), 22)
    old_font = ImageFont.truetype(str(font_paths[0]), 25)
    small_font = ImageFont.truetype(str(font_paths[0]), 17)
    draw.text((35, 20), "SYNTHETIC - MASKED LABEL TYPESETTING", font=title_font, fill=(35, 52, 75))
    panels = [(35, 60, 490, 680), (510, 60, 965, 680)]
    for panel in panels:
        draw.rectangle((panel[0], panel[1], panel[2] - 1, panel[3] - 1), fill=(255, 255, 255), outline=(165, 180, 198), width=2)
    # Deliberately incorrect old labels, entirely inside their authorized flat white masks.
    draw.text((58, 84), "Sampel conc.: 10^-6 mol/L", font=old_font, fill=(40, 45, 55))
    draw.text((540, 84), "Mitochondrial membrain potencial", font=old_font, fill=(40, 45, 55))
    draw.text((540, 121), "膜电势", font=old_font, fill=(40, 45, 55))
    # Invented schematic marks, not data. These protected objects stay byte-identical.
    for offset, color in ((0, (45, 115, 190)), (475, (160, 78, 160))):
        x0 = 70 + offset
        draw.rectangle((x0, 255, x0 + 385, 610), outline=(105, 120, 140), width=2)
        for y in (310, 380, 450, 520, 590):
            draw.line((x0, y, x0 + 385, y), fill=(225, 231, 238), width=1)
        points = [(x0 + 20 + i * 45, y) for i, y in enumerate((550, 500, 525, 410, 435, 330, 355, 285))]
        draw.line(points, fill=color, width=5, joint="curve")
        for point in points:
            x, y = point
            draw.ellipse((x - 6, y - 6, x + 6, y + 6), fill=color)
        draw.line((x0 + 270, 630, x0 + 370, 630), fill=color, width=4)
        draw.text((x0 + 20, 620), "protected schematic (invented)", font=small_font, fill=(60, 70, 85))
    source = output / "source.png"
    image.save(source, format="PNG")
    mask_rects = [(40, 65, 485, 215), (515, 65, 960, 225)]
    mask_paths: list[Path] = []
    for index, rect in enumerate(mask_rects, 1):
        mask = Image.new("L", image.size, 0)
        ImageDraw.Draw(mask).rectangle((rect[0], rect[1], rect[2] - 1, rect[3] - 1), fill=255)
        path = masks_dir / f"label_{index}.png"
        mask.save(path, format="PNG")
        mask_paths.append(path)
    return source, mask_paths


def make_plan(output: Path) -> tuple[Path, Path]:
    source, masks = build_source(output)
    fonts = [str(path) for path in discover_fonts()[:2]]
    plan = {
        "schema_version": "1.0",
        "case_id": "synthetic-masked-label-001",
        "source_image": "source.png",
        "language_mode": "bilingual",
        "font_paths": fonts,
        "min_font_size": 15,
        "max_font_size": 27,
        "min_contrast": 4.5,
        "line_spacing": 1.12,
        "padding": 5,
        "label_gap": 3,
        "protected_objects": [
            {"id": "left_protected_schematic", "bbox": [65, 248, 460, 650]},
            {"id": "right_protected_schematic", "bbox": [540, 248, 935, 650]},
        ],
        "labels": [
            {
                "id": "concentration",
                "mask": "masks/label_1.png",
                "bounds": [48, 73, 477, 207],
                "text": {
                    "zh": "样本浓度（10⁻⁶ mol·L⁻¹）",
                    "en": "Sample concentration (10⁻⁶ mol·L⁻¹)",
                },
                "language_order": ["zh", "en"],
                "align": "center",
                "valign": "center",
                "background": {"strategy": "solid", "color": [255, 255, 255]},
                "plate": {"allow": False},
            },
            {
                "id": "membrane_potential",
                "mask": "masks/label_2.png",
                "bounds": [523, 73, 952, 217],
                "text": {
                    "zh": "线粒体膜电位变化率",
                    "en": "Mitochondrial membrane potential change rate",
                },
                "language_order": ["zh", "en"],
                "align": "center",
                "valign": "center",
                "background": {"strategy": "solid", "color": [255, 255, 255]},
                "plate": {"allow": False},
            },
        ],
        "reconstruction_note": "No image model is needed for this explicitly synthetic example: each old label lies on a known, uniform white panel. Nontrivial hidden-case backgrounds require an actual image-edit call.",
    }
    case = {
        "case_id": "synthetic-masked-label-001",
        "output_contract": {
            "corrected_image": "corrected.png",
            "label_audit": "label_audit.json",
            "pixel_preservation": "pixel_preservation.json",
        },
    }
    plan_path = output / "plan.json"
    case_path = output / "case.json"
    dump_json(plan_path, plan)
    dump_json(case_path, case)
    return plan_path, case_path


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    default_output = Path(__file__).resolve().parents[2] / "outputs" / "example"
    parser.add_argument("--output-dir", default=str(default_output))
    args = parser.parse_args()
    output = Path(args.output_dir).resolve()
    plan, case = make_plan(output)
    ok, errors = run(case, plan, output, output / "work")
    metadata = {
        "explicitly_synthetic": True,
        "source_generated_by": "skill/scripts/make_example.py",
        "pillow_version": PIL.__version__,
        "pipeline_complete": ok,
        "errors": errors,
        "image_model_called": False,
        "image_model_not_called_reason": "Authorized old-label regions have known uniform white backgrounds; solid reconstruction is exact and avoids an unnecessary model edit.",
    }
    dump_json(output / "run_metadata.json", metadata)
    if not ok:
        print("Synthetic example failed: " + "; ".join(errors))
        return 1
    result = load_json(output / "result.json")
    print(f"Synthetic example complete with Pillow {PIL.__version__}: {result['status']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
