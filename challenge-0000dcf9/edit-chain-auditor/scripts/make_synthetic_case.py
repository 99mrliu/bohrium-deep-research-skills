#!/usr/bin/env python3
"""make_synthetic_case.py -- build a SYNTHETIC demo case for this skill.

Everything it produces is synthetic and clearly labelled: a schematic
reaction-style figure drawn with primitive shapes, a fake case.json with the
same shape as the platform's case contract, and --emit-candidates candidates
that STAND IN for the image-generation model. The candidates deliberately
contain typical generative-edit failures so the audit gates can be exercised:

  round 1 candidate : recolours the target circle, but also shifts a protected
                      circle and injects background noise  -> protection FAIL
  round 2 candidate : was generated from the WRONG base (v0), so the round-1
                      edit is missing and protected areas drift -> FAIL

The real skill run replaces --emit-candidates with calls to the platform's
image-editing model; the audit/repair/ledger steps are identical.

Usage:
  python3 make_synthetic_case.py --out DEMO_DIR
  python3 make_synthetic_case.py --out DEMO_DIR --emit-candidates WORK_DIR
"""

import argparse
import json
import os
import random
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import png_lite  # noqa: E402

W, H = 480, 360
BG = (246, 247, 249, 255)
A_POS = (120, 150, 60)
B_POS = (300, 120, 50)
C_POS = (360, 265, 55)
RECT = (150, 235, 90, 95)  # x, y, w, h
COL_A = (211, 62, 62, 255)     # red
COL_B = (58, 163, 92, 255)     # green
COL_C = (54, 98, 190, 255)     # blue
COL_R = (232, 190, 60, 255)    # vessel yellow
COL_A2 = (146, 62, 190, 255)   # purple = requested round-1 colour
COL_R2 = (226, 126, 40, 255)   # orange = requested round-2 colour


def base_figure():
    img = png_lite.solid(W, H, BG)
    # panel frame
    png_lite.fill_rect(img, 0, 0, W, 3, (120, 126, 134, 255))
    png_lite.fill_rect(img, 0, H - 3, W, H, (120, 126, 134, 255))
    png_lite.fill_rect(img, 0, 0, 3, H, (120, 126, 134, 255))
    png_lite.fill_rect(img, W - 3, 0, W, H, (120, 126, 134, 255))
    png_lite.fill_rect(img, RECT[0], RECT[1], RECT[0] + RECT[2], RECT[1] + RECT[3], COL_R)
    png_lite.fill_circle(img, A_POS[0], A_POS[1], A_POS[2], COL_A)
    png_lite.fill_circle(img, B_POS[0], B_POS[1], B_POS[2], COL_B)
    png_lite.fill_circle(img, C_POS[0], C_POS[1], C_POS[2], COL_C)
    png_lite.draw_arrow(img, A_POS[0] + 62, A_POS[1] - 20, B_POS[0] - 54, B_POS[1] + 14, (90, 96, 104, 255))
    png_lite.draw_arrow(img, A_POS[0] + 40, A_POS[1] + 55, RECT[0] + 20, RECT[1] - 8, (90, 96, 104, 255))
    png_lite.draw_arrow(img, B_POS[0] + 20, B_POS[1] + 45, C_POS[0] - 26, C_POS[1] - 48, (90, 96, 104, 255))
    png_lite.draw_text(img, A_POS[0] - 5, A_POS[1] - 6, "A", (255, 255, 255, 255), scale=2)
    png_lite.draw_text(img, B_POS[0] - 5, B_POS[1] - 6, "B", (255, 255, 255, 255), scale=2)
    png_lite.draw_text(img, C_POS[0] - 5, C_POS[1] - 6, "C", (255, 255, 255, 255), scale=2)
    png_lite.draw_text(img, RECT[0] + 12, RECT[1] + RECT[3] // 2 - 5, "TANK", (60, 52, 20, 255), scale=1)
    return img


def ellipse_spec(cx, cy, rx, ry, margin=1.05):
    return {"type": "ellipse", "cx": cx / W, "cy": cy / H,
            "rx": rx * margin / W, "ry": ry * margin / H, "units": "fraction"}


def rect_spec(x, y, w, h, margin=1.03):
    return {"type": "rect", "x": (x - w * (margin - 1) / 2) / W,
            "y": (y - h * (margin - 1) / 2) / H,
            "w": w * margin / W, "h": h * margin / H, "units": "fraction"}


def recolor(img, mask, colour):
    for i in range(img.w * img.h):
        if mask[i]:
            o = i * 4
            r, g, b, a = img.px[o:o + 4]
            lum = (r * 30 + g * 59 + b * 11) // 100
            img.px[o:o + 4] = bytes((min(255, colour[0] * lum // 200),
                                     min(255, colour[1] * lum // 200),
                                     min(255, colour[2] * lum // 200), a))


def shift(img, x0, y0, x1, y1, factor):
    for y in range(max(0, y0), min(img.h, y1)):
        for x in range(max(0, x0), min(img.w, x1)):
            o = (y * img.w + x) * 4
            r, g, b, a = img.px[o:o + 4]
            img.px[o:o + 4] = bytes((int(r * factor), int(g * factor),
                                     int(b * factor), a))


def noise(img, amplitude, seed=42):
    rng = random.Random(seed)
    for i in range(img.w * img.h):
        if i % 3:  # sprinkle, not everywhere
            continue
        o = i * 4
        d = rng.randint(-amplitude, amplitude)
        r, g, b, a = img.px[o:o + 4]
        img.px[o:o + 4] = bytes((max(0, min(255, r + d)),
                                 max(0, min(255, g + d)),
                                 max(0, min(255, b + d)), a))


def write_case(out_dir):
    case = {
        "case_id": "SYNTH-G03-DEMO",
        "synthetic": True,
        "note": "合成示例：仅演示技能契约与管线，不来自平台隐藏测试案例。",
        "base_image": "base_figure.png",
        "rounds": [
            {"round": 1, "base_version": "v0",
             "target": "species A（红色圆形，左上）",
             "edit_instruction": "将对象 A 由红色改为紫色，形状、位置、字号与其余元素不变",
             "protect": ["species B", "species C", "TANK vessel", "background"],
             "target_regions": {"include": [ellipse_spec(A_POS[0], A_POS[1], A_POS[2], A_POS[2])]},
             "protect_regions": {"include": []}},
            {"round": 2, "base_version": "v1",
             "target": "TANK vessel（黄色矩形）",
             "edit_instruction": "将矩形槽体由黄色改为橙色，保持轮廓与其余元素不变",
             "protect": ["species A（含第 1 轮已确认的紫色）", "species B", "species C", "background"],
             "target_regions": {"include": [rect_spec(*RECT)]},
             "protect_regions": {"include": [ellipse_spec(A_POS[0], A_POS[1], A_POS[2], A_POS[2])]}},
        ],
        "output_contract": {"required": ["edited_image", "rounds_report",
                                         "comparison_sheet"]},
    }
    with open(os.path.join(out_dir, "case.json"), "w", encoding="utf-8") as fh:
        json.dump(case, fh, ensure_ascii=False, indent=2)


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--out", required=True)
    ap.add_argument("--emit-candidates", default=None,
                    help="also write stand-in model candidates into this dir")
    args = ap.parse_args(argv)
    os.makedirs(args.out, exist_ok=True)
    png_lite.write_png(os.path.join(args.out, "base_figure.png"), base_figure())
    write_case(args.out)
    print('{"ok": true, "out": "%s", "kind": "synthetic"}' % args.out)

    if args.emit_candidates:
        work = args.emit_candidates
        os.makedirs(work, exist_ok=True)
        img0 = base_figure()
        # ---- round 1: right edit + classic collateral damage ----------------
        import make_masks
        spec1 = {"include": [ellipse_spec(A_POS[0], A_POS[1], A_POS[2], A_POS[2])]}
        mask1 = make_masks.build_mask(spec1, W, H, img0)
        cand1 = img0.copy()
        recolor(cand1, mask1, COL_A2[:3])
        bx, by, br = B_POS
        shift(cand1, bx - br, by - br, bx + br, by + br, 0.82)
        noise(cand1, 10)
        png_lite.write_png(os.path.join(work, "cand_r1.png"), cand1)
        # ---- round 2: generated from the WRONG base (v0, not v1) ------------
        spec2 = {"include": [rect_spec(*RECT)]}
        mask2 = make_masks.build_mask(spec2, W, H, img0)
        cand2 = img0.copy()  # wrong base: round-1 purple edit is absent
        recolor(cand2, mask2, COL_R2[:3])
        png_lite.write_png(os.path.join(work, "cand_r2.png"), cand2)
        # reference masks (audit masks are regenerated from case text by
        # make_masks.py; the runner cross-checks them against these)
        make_masks.write_mask_png(os.path.join(work, "mask_r1.ref.png"), mask1, W, H)
        make_masks.write_mask_png(os.path.join(work, "mask_r2.ref.png"), mask2, W, H)
        print('{"ok": true, "candidates": ["cand_r1.png", "cand_r2.png"], '
              '"stand_in_for": "image-generation model, synthetic"}')
    return 0


if __name__ == "__main__":
    sys.exit(main())
