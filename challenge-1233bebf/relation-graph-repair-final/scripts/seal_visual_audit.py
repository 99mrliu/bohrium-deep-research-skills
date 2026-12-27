#!/usr/bin/env python3
"""Bind a visual audit to exact final image bytes after a fresh inspection."""
import argparse
import hashlib
import json
from pathlib import Path
import sys

from finalize_delivery import image_info


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--audit", required=True)
    parser.add_argument("--image", required=True)
    parser.add_argument("--confirm-visual-reaudit", action="store_true")
    parser.add_argument("--report")
    args = parser.parse_args()
    try:
        audit_path, image_path = Path(args.audit), Path(args.image)
        audit = json.loads(audit_path.read_text(encoding="utf-8"))
        info = image_info(image_path)
        digest = hashlib.sha256(image_path.read_bytes()).hexdigest()
    except (OSError, ValueError, json.JSONDecodeError) as exc:
        print(f"seal input error: {exc}", file=sys.stderr)
        return 2
    errors = []
    if audit.get("image_size") != [info[1], info[2]]:
        errors.append(f"audit image_size {audit.get('image_size')} does not match {[info[1], info[2]]}")
    layout = audit.setdefault("layout", {})
    if args.confirm_visual_reaudit:
        if layout.get("status") != "pass":
            errors.append("layout.status must be pass only after all nodes and edges were rechecked")
        if layout.get("tool_watermark_present") is not False:
            errors.append("tool_watermark_present must be false after inspection")
        if any(layout.get(key) for key in ("overlaps", "unreadable_labels",
                                           "unintended_junctions", "out_of_scope_changes")):
            errors.append("layout issue lists must be empty before confirming")
        layout["canvas_reaudit_required"] = bool(errors)
    audit["image_sha256"] = digest
    audit_path.write_text(json.dumps(audit, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    report = {"status": "pass" if not errors else "fail", "image": str(image_path),
              "image_size": [info[1], info[2]], "image_sha256": digest,
              "visual_reaudit_confirmed": args.confirm_visual_reaudit and not errors,
              "errors": errors}
    if args.report:
        report_path = Path(args.report)
        report_path.parent.mkdir(parents=True, exist_ok=True)
        report_path.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(report, ensure_ascii=False))
    return 0 if not errors else 1


if __name__ == "__main__":
    sys.exit(main())
