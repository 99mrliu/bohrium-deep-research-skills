#!/usr/bin/env python3
"""Validate the text-only skill bundle and optionally verify a submission ZIP."""
from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path
import re
import sys
import zipfile


ALLOWED = {".md", ".txt", ".json", ".yaml", ".yml", ".toml", ".csv", ".py", ".sh", ".js", ".html", ".css", ".svg", ".tex"}
REQUIRED = {"SKILL.md", "SUBMISSION.md", "plot_cycles.py", "GITHUB_URL.txt", "example-figure/figure.svg"}
EXPECTED_URL = "https://github.com/99mrliu/bohrium-deep-research-skills/tree/main/challenge-c855eb23/battery-plot-final-r3"


def bundle_files(root: Path) -> list[Path]:
    files = []
    for path in root.rglob("*"):
        if not path.is_file():
            continue
        relative = path.relative_to(root)
        if "__pycache__" in relative.parts or path.suffix == ".pyc":
            continue
        files.append(path)
    return sorted(files, key=lambda path: path.relative_to(root).as_posix())


def bundle_digest(root: Path, files: list[Path]) -> str:
    digest = hashlib.sha256()
    for path in files:
        relative = path.relative_to(root).as_posix().encode("utf-8")
        digest.update(relative)
        digest.update(b"\0")
        digest.update(path.read_bytes())
        digest.update(b"\0")
    return digest.hexdigest()


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("bundle", type=Path)
    parser.add_argument("--zip", dest="zip_path", type=Path)
    parser.add_argument("--json-out", type=Path)
    args = parser.parse_args()
    root = args.bundle.resolve()
    errors: list[str] = []
    files = bundle_files(root)
    names = {path.relative_to(root).as_posix() for path in files}
    missing = sorted(REQUIRED - names)
    if missing:
        errors.append(f"missing required files: {missing}")
    if len(files) > 50:
        errors.append(f"too many files: {len(files)}")
    total = sum(path.stat().st_size for path in files)
    if total > 2 * 1024 * 1024:
        errors.append(f"bundle exceeds 2 MiB: {total}")
    for path in files:
        relative = path.relative_to(root).as_posix()
        if path.is_symlink():
            errors.append(f"symbolic link is not allowed: {relative}")
        if path.suffix and path.suffix.lower() not in ALLOWED:
            errors.append(f"unsupported extension: {relative}")
        if path.stat().st_size > 500 * 1024:
            errors.append(f"file exceeds 500 KiB: {relative}")
        data = path.read_bytes()
        if b"\0" in data:
            errors.append(f"binary NUL byte: {relative}")
        try:
            data.decode("utf-8")
        except UnicodeDecodeError:
            errors.append(f"not UTF-8 text: {relative}")
    skill = (root / "SKILL.md").read_text(encoding="utf-8") if (root / "SKILL.md").exists() else ""
    if not re.search(r"^---\s*\nname:\s*[^\n]+\ndescription:\s*[^\n]+\n---\s*$", skill, re.MULTILINE):
        errors.append("SKILL.md frontmatter is invalid")
    github = (root / "GITHUB_URL.txt").read_text(encoding="utf-8").splitlines() if (root / "GITHUB_URL.txt").exists() else []
    if github != [EXPECTED_URL, "SKILL.md"]:
        errors.append("GITHUB_URL.txt does not match the required two-line contract")
    zip_report = None
    if args.zip_path:
        with zipfile.ZipFile(args.zip_path) as archive:
            bad_member = archive.testzip()
            if bad_member is not None:
                errors.append(f"ZIP CRC failure: {bad_member}")
            output_names = sorted(
                name[len("outputs/"):] for name in archive.namelist()
                if name.startswith("outputs/") and not name.endswith("/")
            )
            if output_names != sorted(names):
                errors.append("ZIP outputs/ tree differs from bundle tree")
            for name in sorted(names):
                member = f"outputs/{name}"
                if member not in archive.namelist():
                    errors.append(f"ZIP missing {member}")
                elif archive.read(member) != (root / name).read_bytes():
                    errors.append(f"ZIP byte mismatch: {member}")
        zip_report = {"path": str(args.zip_path.resolve()), "byte_verification": "passed" if not errors else "failed"}
    report = {
        "status": "passed" if not errors else "failed",
        "bundle_directory": str(root),
        "file_count": len(files),
        "total_bytes": total,
        "bundle_sha256": bundle_digest(root, files),
        "files": sorted(names),
        "zip": zip_report,
        "errors": errors,
    }
    text = json.dumps(report, ensure_ascii=False, indent=2) + "\n"
    if args.json_out:
        args.json_out.write_text(text, encoding="utf-8")
    print(text, end="")
    return 0 if not errors else 1


if __name__ == "__main__":
    raise SystemExit(main())
