#!/usr/bin/env python3
"""make_comparison.py -- before/after/diff comparison sheet (PNG, stdlib only).

Usage:
  python3 make_comparison.py --out comparison_r1.png \
      --panels v0.png edited_r1.png diff_r1.png \
      --labels "BASE V0" "ROUND 1 EDIT" "DIFF HEATMAP"

Every panel must have identical dimensions (they do when produced by
audit_round.py). Labels are rendered with the built-in 5x7 bitmap font, so the
sheet is self-describing without external fonts.
"""

import argparse
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import png_lite  # noqa: E402

GUTTER = 8
MARGIN = 12
TITLE_H = 34


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--panels", nargs="+", required=True)
    ap.add_argument("--labels", nargs="+", required=True)
    ap.add_argument("--out", required=True)
    args = ap.parse_args(argv)
    if len(args.panels) != len(args.labels):
        ap.error("--panels and --labels must have the same length")
    images = [png_lite.read_png(p) for p in args.panels]
    w, h = images[0].w, images[0].h
    for path, img in zip(args.panels, images):
        if (img.w, img.h) != (w, h):
            ap.error("panel size mismatch: %s is %dx%d, expected %dx%d"
                     % (path, img.w, img.h, w, h))
    n = len(images)
    total_w = MARGIN * 2 + n * w + (n - 1) * GUTTER
    total_h = MARGIN * 2 + TITLE_H + h
    sheet = png_lite.solid(total_w, total_h, (255, 255, 255, 255))
    for k, (img, label) in enumerate(zip(images, args.labels)):
        ox = MARGIN + k * (w + GUTTER)
        oy = MARGIN + TITLE_H
        png_lite.paste(sheet, img, ox, oy)
        # frame + label
        for x in range(ox - 1, ox + w + 1):
            sheet.put(x, oy - 1, (180, 180, 180, 255))
            sheet.put(x, oy + h, (180, 180, 180, 255))
        for y in range(oy - 1, oy + h + 1):
            sheet.put(ox - 1, y, (180, 180, 180, 255))
            sheet.put(ox + w, y, (180, 180, 180, 255))
        label_w = png_lite.text_width(label, scale=2)
        png_lite.draw_text(sheet, ox + max(0, (w - label_w) // 2),
                           MARGIN + 6, label, (25, 25, 25, 255), scale=2)
    png_lite.write_png(args.out, sheet)
    print('{"ok": true, "out": %s, "size": [%d, %d]}'
          % (json_string(args.out), total_w, total_h))
    return 0


def json_string(s):
    import json
    return json.dumps(s)


if __name__ == "__main__":
    sys.exit(main())
