#!/usr/bin/env python3
"""Validate bundle file policy and the deliberately minimal SKILL.md frontmatter."""
from __future__ import annotations

import argparse
import os
import re
import sys
from pathlib import Path

BANNED_SUFFIXES = {".png", ".jpg", ".jpeg", ".gif", ".webp", ".pdf", ".docx", ".pptx", ".zip", ".pyc"}


def validate(root: Path) -> list[str]:
    errors = []
    files = []
    for directory, dirnames, filenames in os.walk(root, followlinks=False):
        for name in dirnames:
            if (Path(directory) / name).is_symlink():
                errors.append(f"Symlink directory: {Path(directory) / name}")
        for name in filenames:
            path = Path(directory) / name
            if path.is_symlink():
                errors.append(f"Symlink: {path}")
                continue
            files.append(path)
    if len(files) > 50:
        errors.append(f"Too many files: {len(files)} > 50")
    total = 0
    for path in files:
        size = path.stat().st_size
        total += size
        relative = path.relative_to(root)
        if size >= 500 * 1024:
            errors.append(f"File too large: {relative}")
        if path.suffix.lower() in BANNED_SUFFIXES:
            errors.append(f"Disallowed/binary suffix: {relative}")
        if path.stem.upper() == "README":
            errors.append(f"README is forbidden: {relative}")
        try:
            text = path.read_text(encoding="utf-8")
            if "\x00" in text:
                errors.append(f"NUL/binary content: {relative}")
        except (UnicodeError, OSError) as exc:
            errors.append(f"Not readable UTF-8 text: {relative}: {exc}")
    if total >= 2 * 1024 * 1024:
        errors.append(f"Bundle too large: {total} bytes")
    for required in ("SKILL.md", "SUBMISSION.md", "GITHUB_URL.txt"):
        if not (root / required).is_file():
            errors.append(f"Missing {required}")
    skill = root / "SKILL.md"
    if skill.is_file():
        lines = skill.read_text(encoding="utf-8").splitlines()
        if len(lines) < 3 or lines[0] != "---" or "---" not in lines[1:]:
            errors.append("SKILL.md lacks YAML frontmatter")
        else:
            front = lines[1:lines[1:].index("---") + 1]
            keys = []
            for line in front:
                match = re.match(r"^([A-Za-z_][A-Za-z0-9_-]*):", line)
                if match:
                    keys.append(match.group(1))
                elif line.strip():
                    errors.append(f"Unsupported frontmatter line: {line}")
            if sorted(keys) != ["description", "name"] or len(keys) != 2:
                errors.append(f"Frontmatter keys must be ONLY name and description: {keys}")
    for directory in ("scripts", "references", "examples"):
        if not (root / directory).is_dir():
            errors.append(f"Missing directory {directory}/")
    if total:
        print(f"Bundle: {len(files)} files, {total} bytes")
    return errors


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, default=Path(__file__).resolve().parents[1])
    args = parser.parse_args()
    errors = validate(args.root.resolve())
    for error in errors:
        print(f"FAIL: {error}", file=sys.stderr)
    if errors:
        return 1
    print("Bundle policy and frontmatter: PASS")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
