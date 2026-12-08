#!/usr/bin/env python3
"""synth_case.py -- generate the SYNTHETIC demo case for mask-local-renderer.

Produces a schematic lab-apparatus figure (pure synthetic pixel art), a PNG
replacement asset, a fake case.json and a four-round edit plan exercising every
deterministic operator except `fill` (whose role is documented in
examples/minimal_example.md). No real scientific content, no real test case.
"""

import argparse
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import rasterkit as rk  # noqa: E402
import render_case  # for the small label font  # noqa: E402

W, H = 520, 400
BG = (250, 250, 252, 255)
BODY = (90, 140, 180, 255)
PIPE_L = (70, 160, 90, 255)
PIPE_R = (220, 150, 60, 255)
DARK = (70, 76, 84, 255)
GAUGE = (228, 230, 234, 255)

VESSEL = (180, 140, 150, 170)   # x, y, w, h  (fractions below derive from this)
OUTLET = (330, 240, 120, 20)
MOTOR = (228, 60, 54, 34)
VALVE_BOX = (110, 160, 50, 50)
IMPELLER = (255, 258)


def rect(img, x0, y0, x1, y1, col):
    for y in range(max(0, y0), min(img.h, y1)):
        for x in range(max(0, x0), min(img.w, x1)):
            img.set_pixel(x, y, col)


def ellipse(img, cx, cy, rx, ry, col):
    for y in range(max(0, cy - ry), min(img.h, cy + ry + 1)):
        for x in range(max(0, cx - rx), min(img.w, cx + rx + 1)):
            if ((x - cx) / rx) ** 2 + ((y - cy) / ry) ** 2 <= 1:
                img.set_pixel(x, y, col)


def draw_base():
    img = rk.Image(W, H)
    for i in range(W * H):
        img.px[i * 4:i * 4 + 4] = bytes(BG)
    for gx in range(0, W, 40):  # faint engineering grid
        for y in range(H):
            img.set_pixel(gx, y, (238, 239, 243, 255))
    for gy in range(0, H, 40):
        for x in range(W):
            img.set_pixel(x, gy, (238, 239, 243, 255))
    x, y, w, h = VESSEL
    rect(img, x, y, x + w, y + h, BODY)
    ellipse(img, x + w // 2, y, w // 2, 22, BODY)
    ellipse(img, x + w // 2, y, w // 2, 10, (120, 165, 200, 255))
    rect(img, x, y, x + 4, y + h, tuple(int(c * 0.7) for c in BODY[:3]) + (255,))
    # stirrer motor + rod + impeller
    mx, my, mw, mh = MOTOR
    rect(img, mx, my, mx + mw, my + mh, DARK)
    rect(img, mx + mw // 2 - 4, my + mh, mx + mw // 2 + 4, 258, DARK)
    ellipse(img, IMPELLER[0], IMPELLER[1], 40, 12, DARK)
    # inlet / outlet pipes
    rect(img, 60, 180, x, 200, PIPE_L)
    rect(img, x + w, OUTLET[1], x + w + OUTLET[2], OUTLET[1] + OUTLET[3], PIPE_R)
    # gauge
    ellipse(img, 400, 110, 35, 35, DARK)
    ellipse(img, 400, 110, 31, 31, GAUGE)
    for i in range(24):  # needle
        img.set_pixel(400 + i, 110 - i, (190, 70, 70, 255))
    render_case.label(img, 195, 210, "V1", (255, 255, 255), scale=3)
    render_case.label(img, 62, 160, "IN", DARK[:3], scale=2)
    render_case.label(img, 420, 250, "OUT", DARK[:3], scale=2)
    render_case.label(img, mx + 12, my + 8, "M", (255, 255, 255), scale=2)
    return img


def draw_asset():
    img = rk.Image(64, 64)
    for i in range(64 * 64):
        img.px[i * 4:i * 4 + 4] = bytes((0, 0, 0, 0))
    ellipse(img, 32, 32, 28, 28, (60, 130, 170, 255))
    ellipse(img, 32, 32, 12, 12, (240, 242, 246, 255))
    for y in range(64):  # cross spokes
        for x in range(64):
            if (28 <= x <= 36 and 10 <= y <= 54) or (28 <= y <= 36 and 10 <= x <= 54):
                if ((x - 32) / 28) ** 2 + ((y - 32) / 28) ** 2 > 1:
                    img.set_pixel(x, y, (60, 130, 170, 255))
    return img


def frac_region_rect(box, feather=0):
    x, y, w, h = box
    return {"type": "rect", "x": x / W, "y": y / H, "w": w / W, "h": h / H,
            "units": "fraction", "feather": feather}


def frac_ellipse(cx, cy, rx, ry, feather=0):
    return {"type": "ellipse", "cx": cx / W, "cy": cy / H,
            "rx": rx / W, "ry": ry / H, "units": "fraction", "feather": feather}


def write_plan(out_dir):
    plan = {
        "schema": "local-render/plan/v1",
        "case_id": "SYNTH-G03-DEMO",
        "synthetic": True,
        "rounds": [
            {"round": 1, "base": "v0", "op": "recolor",
             "label": "vessel body: steel blue -> teal green",
             "params": {"region": {"include": [frac_region_rect(VESSEL, feather=2)]},
                        "target_rgb": [46, 150, 120], "from_rgb": [90, 140, 180],
                        "tolerance": 45, "keep_luminance": True}},
            {"round": 2, "base": "head", "op": "material",
             "label": "outlet pipe: flat -> brushed metal",
             "params": {"region": {"include": [frac_region_rect(OUTLET, feather=1)]},
                        "material": "metal", "strength": 0.7}},
            {"round": 3, "base": "head", "op": "asset",
             "label": "inlet marker replaced by valve asset",
             "params": {"region": {"include": [frac_region_rect(VALVE_BOX, feather=0)]},
                        "asset": os.path.join(out_dir, "valve_asset.png")}},
            {"round": 4, "base": "head", "op": "shape",
             "label": "impeller highlight repaint",
             "params": {"region": {"include": [frac_ellipse(IMPELLER[0], IMPELLER[1], 40, 12)]},
                        "fill_rgb": [96, 104, 114], "stroke_rgb": [50, 56, 62],
                        "stroke": 1}},
        ],
    }
    with open(os.path.join(out_dir, "plan.json"), "w", encoding="utf-8") as fh:
        json.dump(plan, fh, ensure_ascii=False, indent=2)


def write_case(out_dir):
    case = {
        "case_id": "SYNTH-G03-DEMO",
        "synthetic": True,
        "note": "合成示例：仅演示确定性局部渲染与版本链，非平台隐藏测试案例。",
        "base_image": "base_apparatus.png",
        "replacement_assets": ["valve_asset.png"],
        "rounds": [
            {"round": 1, "base_version": "v0", "edit": "釜体由钢蓝色改为青绿色"},
            {"round": 2, "base_version": "r1", "edit": "出口管材质改为金属拉丝"},
            {"round": 3, "base_version": "r2", "edit": "入口标记替换为阀门素材"},
            {"round": 4, "base_version": "r3", "edit": "叶轮重绘为强调样式"},
        ],
        "output_contract": {"required": ["edited_image", "change_log",
                                         "round_reports"]},
    }
    with open(os.path.join(out_dir, "case.json"), "w", encoding="utf-8") as fh:
        json.dump(case, fh, ensure_ascii=False, indent=2)


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--out", required=True)
    args = ap.parse_args(argv)
    os.makedirs(args.out, exist_ok=True)
    rk.save(os.path.join(args.out, "base_apparatus.png"), draw_base())
    rk.save(os.path.join(args.out, "valve_asset.png"), draw_asset())
    write_plan(args.out)
    write_case(args.out)
    print(json.dumps({"ok": True, "out": args.out, "kind": "synthetic",
                      "files": ["base_apparatus.png", "valve_asset.png",
                                "plan.json", "case.json"]}))
    return 0


if __name__ == "__main__":
    sys.exit(main())
