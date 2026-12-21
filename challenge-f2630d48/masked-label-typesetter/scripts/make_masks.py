#!/usr/bin/env python3
"""Create explicit binary canvas masks from reviewed rectangles and polygons."""
from __future__ import annotations

import argparse
from pathlib import Path

from PIL import Image, ImageDraw, ImageFilter

from raster_common import PlanError, as_rect, dump_json, load_json, open_raster, resolve_path, sha256_file


def make_masks(spec: dict[str, object], spec_path: str | Path, output_dir: str | Path) -> list[dict[str, object]]:
    output = Path(output_dir)
    output.mkdir(parents=True, exist_ok=True)
    if spec.get("source_image"):
        with_image = open_raster(resolve_path(spec_path, str(spec["source_image"])))
        size = with_image.size
    else:
        canvas = spec.get("canvas")
        if not isinstance(canvas, dict):
            raise PlanError("mask spec needs source_image or canvas.width/height")
        size = (int(canvas["width"]), int(canvas["height"]))
    entries = spec.get("masks")
    if not isinstance(entries, list) or not entries:
        raise PlanError("mask spec needs a non-empty masks list")
    manifest: list[dict[str, object]] = []
    for entry in entries:
        if not isinstance(entry, dict) or not entry.get("id"):
            raise PlanError("each mask needs an id")
        mask = Image.new("L", size, 0)
        draw = ImageDraw.Draw(mask)
        for value in entry.get("rectangles", []):
            rect = as_rect(value)
            draw.rectangle((rect[0], rect[1], rect[2] - 1, rect[3] - 1), fill=255)
        for polygon in entry.get("polygons", []):
            points = [(int(point[0]), int(point[1])) for point in polygon]
            if len(points) < 3:
                raise PlanError("a mask polygon needs at least three points")
            draw.polygon(points, fill=255)
        dilation = int(entry.get("dilate", 0))
        if dilation < 0:
            raise PlanError("dilate cannot be negative")
        if dilation:
            mask = mask.filter(ImageFilter.MaxFilter(2 * dilation + 1))
        if mask.getbbox() is None:
            raise PlanError(f"mask {entry['id']!r} is empty")
        path = output / f"{entry['id']}.png"
        mask.save(path, format="PNG")
        manifest.append({"id": entry["id"], "path": str(path.resolve()), "sha256": sha256_file(path), "authorized_pixels": sum(value == 255 for value in mask.getdata()), "canvas": list(size), "binary": True})
    dump_json(output / "mask_manifest.json", {"masks": manifest})
    return manifest


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("spec")
    parser.add_argument("--output-dir", required=True)
    args = parser.parse_args()
    try:
        manifest = make_masks(load_json(args.spec), args.spec, args.output_dir)
    except (PlanError, OSError, KeyError, TypeError, ValueError) as error:
        print(f"MASK ERROR: {error}")
        return 2
    print(f"Wrote {len(manifest)} reviewed binary mask(s)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
