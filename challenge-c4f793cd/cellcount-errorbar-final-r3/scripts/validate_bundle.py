#!/usr/bin/env python3
"""Validate the text-only Skill submission contract and write a JSON report."""
from __future__ import annotations

import argparse
import hashlib
import json
import re
from pathlib import Path

ALLOWED = {".md", ".txt", ".json", ".yaml", ".yml", ".toml", ".csv", ".tex",
           ".py", ".sh", ".js", ".html", ".css", ".svg"}


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--root", type=Path, default=Path(__file__).resolve().parents[1])
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    root = args.root.resolve()
    errors: list[str] = []
    files: list[dict[str, object]] = []
    if not root.is_dir():
        raise SystemExit(f"not a directory: {root}")
    for path in sorted(root.rglob("*")):
        if path.is_symlink():
            errors.append(f"symlink forbidden: {path.relative_to(root)}")
            continue
        if not path.is_file():
            continue
        rel = path.relative_to(root).as_posix()
        size = path.stat().st_size
        if size > 500_000:
            errors.append(f"single file exceeds 500000 bytes: {rel}")
        if path.suffix.lower() not in ALLOWED and path.name != "LICENSE":
            errors.append(f"unsupported extension: {rel}")
        raw = path.read_bytes()
        if b"\x00" in raw:
            errors.append(f"binary NUL byte: {rel}")
        try:
            text = raw.decode("utf-8")
        except UnicodeDecodeError:
            errors.append(f"not UTF-8: {rel}")
            continue
        if re.search(r"(?i)(api[_-]?key|access[_-]?token|password)\s*[:=]\s*['\"][^'\"]+['\"]", text):
            errors.append(f"possible credential literal: {rel}")
        files.append({"path": rel, "bytes": size, "sha256": hashlib.sha256(raw).hexdigest()})
    if len(files) > 50:
        errors.append(f"file count {len(files)} exceeds 50")
    total = sum(int(item["bytes"]) for item in files)
    if total > 2_000_000:
        errors.append(f"total bytes {total} exceeds 2000000")
    required = ("SKILL.md", "SUBMISSION.md", "make_plot.py", "cellcount_core.py", "GITHUB_URL.txt")
    for name in required:
        if not (root / name).is_file():
            errors.append(f"missing required file: {name}")
    github = (root / "GITHUB_URL.txt").read_text(encoding="utf-8") if (root / "GITHUB_URL.txt").is_file() else ""
    github_lines = github.splitlines()
    if len(github_lines) != 2 or not github_lines[0].startswith("https://github.com/") or github_lines[1] != "SKILL.md":
        errors.append("GITHUB_URL.txt must contain URL on line 1 and SKILL.md on line 2")
    skill = (root / "SKILL.md").read_text(encoding="utf-8") if (root / "SKILL.md").is_file() else ""
    frontmatter = skill.split("\n---", 2)[0] if skill.startswith("---\n") else ""
    if "\nname:" not in frontmatter or "\ndescription:" not in frontmatter:
        errors.append("SKILL.md lacks valid name/description frontmatter")
    submission = (root / "SUBMISSION.md").read_text(encoding="utf-8") if (root / "SUBMISSION.md").is_file() else ""
    for heading in ("# 好任务", "# 好作品", "# 好效果"):
        if heading not in submission:
            errors.append(f"SUBMISSION.md missing {heading}")
    report = {
        "status": "passed" if not errors else "failed",
        "root": str(root),
        "file_count": len(files),
        "total_bytes": total,
        "errors": errors,
        "files": files,
        "bundle_sha256": hashlib.sha256(json.dumps(files, ensure_ascii=False, sort_keys=True).encode()).hexdigest(),
    }
    if args.output:
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({key: report[key] for key in ("status", "file_count", "total_bytes", "bundle_sha256", "errors")},
                     ensure_ascii=False, indent=2))
    return 0 if not errors else 1


if __name__ == "__main__":
    raise SystemExit(main())
