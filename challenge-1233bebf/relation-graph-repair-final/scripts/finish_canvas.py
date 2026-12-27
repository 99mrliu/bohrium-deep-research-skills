#!/usr/bin/env python3
"""Remove a visually confirmed tool band and fit a canvas without cropping content.

The optional audit transform updates normalized node boxes and edge paths. It never
marks the transformed image as visually approved: the agent must reopen it and audit.
"""
import argparse
import hashlib
import json
from pathlib import Path
import statistics
import sys


def aspect_ratio(text):
    try:
        left, right = str(text).replace(":", "/").split("/", 1)
        value = float(left) / float(right)
        if value <= 0:
            raise ValueError
        return value
    except (ValueError, ZeroDivisionError):
        raise argparse.ArgumentTypeError("aspect must be positive, for example 3:4")


def read_json(path):
    with Path(path).open(encoding="utf-8") as handle:
        return json.load(handle)


def border_color(image):
    rgb = image.convert("RGB")
    width, height = rgb.size
    step = max(1, min(width, height) // 100)
    samples = []
    for x in range(0, width, step):
        samples.extend((rgb.getpixel((x, 0)), rgb.getpixel((x, height - 1))))
    for y in range(0, height, step):
        samples.extend((rgb.getpixel((0, y)), rgb.getpixel((width - 1, y))))
    return tuple(int(statistics.median(channel)) for channel in zip(*samples))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input", required=True)
    parser.add_argument("--output", required=True)
    parser.add_argument("--crop-bottom", type=int, default=0,
                        help="pixels in the visually confirmed tool-added bottom band")
    parser.add_argument("--confirm-tool-watermark", action="store_true",
                        help="required with crop-bottom; confirms the band was actually seen")
    parser.add_argument("--aspect", type=aspect_ratio)
    parser.add_argument("--width", type=int)
    parser.add_argument("--height", type=int)
    parser.add_argument("--audit-in", help="pre-canvas visual_audit.json with normalized geometry")
    parser.add_argument("--audit-out", help="transformed audit requiring fresh visual approval")
    parser.add_argument("--report", required=True)
    args = parser.parse_args()
    try:
        from PIL import Image
        image = Image.open(args.input)
        image.load()
        audit = read_json(args.audit_in) if args.audit_in else None
    except (ImportError, OSError, json.JSONDecodeError) as exc:
        print(f"canvas input error: {exc}", file=sys.stderr)
        return 2
    original_size = image.size
    if args.crop_bottom < 0 or args.crop_bottom >= original_size[1] * 0.25:
        print("crop-bottom must be nonnegative and less than 25% of image height", file=sys.stderr)
        return 2
    if args.crop_bottom and not args.confirm_tool_watermark:
        print("crop-bottom requires --confirm-tool-watermark after visual inspection", file=sys.stderr)
        return 2
    if (args.width is None) != (args.height is None):
        print("width and height must be supplied together", file=sys.stderr)
        return 2
    if args.width is not None and args.aspect:
        print("choose exact dimensions or aspect, not both", file=sys.stderr)
        return 2
    if args.width is None and not args.aspect and not args.crop_bottom:
        print("nothing to do: supply crop-bottom, aspect, or exact dimensions", file=sys.stderr)
        return 2
    if bool(args.audit_in) != bool(args.audit_out):
        print("audit-in and audit-out must be supplied together", file=sys.stderr)
        return 2

    if args.crop_bottom:
        image = image.crop((0, 0, original_size[0], original_size[1] - args.crop_bottom))
    cropped_size = image.size
    if args.width is not None:
        if args.width < 1 or args.height < 1:
            print("target dimensions must be positive", file=sys.stderr)
            return 2
        canvas_size = (args.width, args.height)
        scale = min(canvas_size[0] / image.width, canvas_size[1] / image.height)
        content_size = (max(1, round(image.width * scale)), max(1, round(image.height * scale)))
    elif args.aspect:
        if image.width / image.height < args.aspect:
            canvas_size = (max(image.width, round(image.height * args.aspect)), image.height)
        else:
            canvas_size = (image.width, max(image.height, round(image.width / args.aspect)))
        content_size = image.size
    else:
        canvas_size = image.size
        content_size = image.size
    if content_size != image.size:
        image = image.resize(content_size, Image.Resampling.LANCZOS)
    color = border_color(image)
    canvas = Image.new("RGB", canvas_size, color)
    offset = ((canvas_size[0] - content_size[0]) // 2, (canvas_size[1] - content_size[1]) // 2)
    canvas.paste(image.convert("RGB"), offset)
    output = Path(args.output)
    output.parent.mkdir(parents=True, exist_ok=True)
    canvas.save(output, format="PNG")
    output_hash = hashlib.sha256(output.read_bytes()).hexdigest()

    scale_x = content_size[0] / cropped_size[0]
    scale_y = content_size[1] / cropped_size[1]

    def transform(point):
        x = (point[0] * original_size[0] * scale_x + offset[0]) / canvas_size[0]
        y = (point[1] * original_size[1] * scale_y + offset[1]) / canvas_size[1]
        return [round(x, 6), round(y, 6)]

    if audit is not None:
        for node in audit.get("nodes", []):
            if "bbox" in node:
                left, top = transform(node["bbox"][:2])
                right, bottom = transform(node["bbox"][2:])
                node["bbox"] = [left, top, right, bottom]
        for edge in audit.get("edges", []):
            edge["points"] = [transform(point) for point in edge.get("points", [])]
        audit["image"] = output.name
        audit["image_size"] = list(canvas_size)
        audit["image_sha256"] = output_hash
        layout = audit.setdefault("layout", {})
        layout["status"] = "fail"
        layout["tool_watermark_present"] = None
        layout["canvas_reaudit_required"] = True
        limitations = audit.setdefault("limitations", [])
        message = "Canvas pixels and normalized geometry changed; reopen the output and replace this with a full visual audit."
        if message not in limitations:
            limitations.append(message)
        audit_path = Path(args.audit_out)
        audit_path.parent.mkdir(parents=True, exist_ok=True)
        audit_path.write_text(json.dumps(audit, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    report = {
        "status": "pass", "original_size": original_size, "cropped_size": cropped_size,
        "content_size": content_size, "canvas_size": list(canvas_size), "offset": offset,
        "crop_bottom": args.crop_bottom,
        "watermark_band": "visually confirmed by agent" if args.crop_bottom else "not removed",
        "content_cropped_except_confirmed_tool_band": True,
        "background_rgb": color, "audit_transformed": audit is not None,
        "visual_reaudit_required": True,
    }
    report_path = Path(args.report)
    report_path.parent.mkdir(parents=True, exist_ok=True)
    report_path.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(report))
    return 0


if __name__ == "__main__":
    sys.exit(main())
