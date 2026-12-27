#!/usr/bin/env python3
"""Validate the text-only Skill submission contract."""
from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path


ALLOWED = {".md", ".txt", ".json", ".yaml", ".yml", ".toml", ".csv", ".tex",
           ".py", ".sh", ".js", ".html", ".css", ".svg"}
REQUIRED = {"SKILL.md", "SUBMISSION.md", "GITHUB_URL.txt"}
SECRET_RE = re.compile(r"(?:api[_-]?key|access[_-]?token|password|secret)\s*[:=]\s*['\"]?[A-Za-z0-9_\-]{16,}", re.I)


def validate(root: Path) -> dict[str, object]:
    errors: list[str] = []
    warnings: list[str] = []
    files: list[dict[str, object]] = []
    if not root.is_dir():
        return {"status": "fail", "errors": ["bundle root is not a directory"], "files": []}
    for path in sorted(root.rglob("*")):
        relative = path.relative_to(root).as_posix()
        if path.is_symlink():
            errors.append(f"symlink not allowed: {relative}")
            continue
        if not path.is_file():
            continue
        size = path.stat().st_size
        allowed = path.suffix.lower() in ALLOWED or path.name == "LICENSE"
        if not allowed:
            errors.append(f"disallowed file type: {relative}")
        if size > 500 * 1024:
            errors.append(f"file exceeds 500 KiB: {relative} ({size} bytes)")
        try:
            text = path.read_text(encoding="utf-8")
        except (UnicodeError, OSError) as exc:
            errors.append(f"not UTF-8 text: {relative}: {exc}")
            continue
        if "\x00" in text:
            errors.append(f"NUL byte in text: {relative}")
        if SECRET_RE.search(text):
            errors.append(f"possible credential literal: {relative}")
        files.append({"path": relative, "bytes": size, "sha256": __import__("hashlib").sha256(path.read_bytes()).hexdigest()})
    names = {Path(item["path"]).name for item in files}
    for required in sorted(REQUIRED - names):
        errors.append(f"missing required file: {required}")
    if len(files) > 50:
        errors.append(f"too many files: {len(files)} > 50")
    total = sum(int(item["bytes"]) for item in files)
    if total > 2 * 1024 * 1024:
        errors.append(f"bundle exceeds 2 MiB: {total} bytes")
    skill = root / "SKILL.md"
    if skill.is_file():
        text = skill.read_text(encoding="utf-8")
        if not text.startswith("---\n"):
            errors.append("SKILL.md lacks YAML frontmatter")
        else:
            front = text.split("---", 2)[1]
            if not re.search(r"^name:\s*\S+", front, re.M):
                errors.append("SKILL.md frontmatter lacks name")
            if not re.search(r"^description:\s*\S+", front, re.M):
                errors.append("SKILL.md frontmatter lacks description")
    github = root / "GITHUB_URL.txt"
    if github.is_file():
        first = github.read_text(encoding="utf-8").splitlines()[0] if github.read_text(encoding="utf-8").splitlines() else ""
        if not first.startswith("https://github.com/"):
            errors.append("GITHUB_URL.txt first line must be an HTTPS GitHub URL")
    return {
        "status": "pass" if not errors else "fail",
        "file_count": len(files), "total_bytes": total,
        "max_file_bytes": max((int(item["bytes"]) for item in files), default=0),
        "errors": errors, "warnings": warnings, "files": files,
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("bundle", type=Path)
    parser.add_argument("--report", type=Path)
    args = parser.parse_args(argv)
    report = validate(args.bundle.resolve())
    text = json.dumps(report, ensure_ascii=False, indent=2) + "\n"
    if args.report:
        args.report.parent.mkdir(parents=True, exist_ok=True)
        args.report.write_text(text, encoding="utf-8")
    print(json.dumps({key: report[key] for key in ("status", "file_count", "total_bytes", "errors")}, ensure_ascii=False))
    return 0 if report["status"] == "pass" else 2


if __name__ == "__main__":
    raise SystemExit(main())
