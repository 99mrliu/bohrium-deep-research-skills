#!/usr/bin/env python3
"""Validate the text-only Skill bundle and emit a deterministic file manifest."""
from __future__ import annotations

import argparse
import ast
import hashlib
import json
import re
import subprocess
from pathlib import Path


ALLOWED = {".md", ".txt", ".json", ".yaml", ".yml", ".toml", ".csv", ".py", ".sh", ".svg"}
SECRET = re.compile(r"(?i)(api[_-]?key|access[_-]?token|password|secret)\s*[:=]\s*['\"]?[A-Za-z0-9_\-]{16,}")


def validate(root: Path) -> dict:
    errors, warnings, files = [], [], []
    paths = sorted(path for path in root.rglob("*") if path.is_file() and "__pycache__" not in path.parts)
    if len(paths) > 50:
        errors.append(f"submission tree has {len(paths)} files; limit is 50")
    for path in paths:
        relative = path.relative_to(root).as_posix()
        if path.is_symlink():
            errors.append(f"symlink not allowed: {relative}")
            continue
        if path.suffix.lower() not in ALLOWED and path.suffix != "":
            errors.append(f"forbidden file type: {relative}")
            continue
        data = path.read_bytes()
        try:
            text = data.decode("utf-8")
        except UnicodeDecodeError:
            errors.append(f"not UTF-8 text: {relative}")
            continue
        if b"\x00" in data:
            errors.append(f"binary NUL byte: {relative}")
        if SECRET.search(text):
            errors.append(f"possible credential: {relative}")
        if path.suffix == ".json":
            try:
                json.loads(text)
            except Exception as exc:
                errors.append(f"invalid JSON {relative}: {exc}")
        if path.suffix == ".py":
            try:
                ast.parse(text, filename=relative)
            except Exception as exc:
                errors.append(f"invalid Python {relative}: {exc}")
        if path.suffix == ".sh":
            completed = subprocess.run(["bash", "-n", str(path)], capture_output=True, text=True, check=False)
            if completed.returncode:
                errors.append(f"invalid shell {relative}: {completed.stderr.strip()}")
        files.append({"path": relative, "bytes": len(data), "sha256": hashlib.sha256(data).hexdigest()})
    skill = root / "SKILL.md"
    if not skill.exists():
        errors.append("SKILL.md missing")
    else:
        text = skill.read_text(encoding="utf-8")
        if not text.startswith("---\n") or "\nname:" not in text or "\ndescription:" not in text:
            errors.append("SKILL.md lacks valid name/description frontmatter")
    submission = root / "SUBMISSION.md"
    if not submission.exists():
        errors.append("SUBMISSION.md missing")
    else:
        text = submission.read_text(encoding="utf-8")
        for heading in ("# 好任务", "# 好作品", "# 好效果"):
            if heading not in text:
                errors.append(f"SUBMISSION.md lacks {heading}")
    return {"status": "passed" if not errors else "failed", "file_count": len(files),
            "total_bytes": sum(item["bytes"] for item in files), "max_file_bytes": max((item["bytes"] for item in files), default=0),
            "binary_files": 0 if not any("binary" in error or "UTF-8" in error or "forbidden" in error for error in errors) else 1,
            "errors": errors, "warnings": warnings, "files": files}


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", type=Path, nargs="?", default=Path(__file__).resolve().parents[1])
    parser.add_argument("--report", type=Path)
    args = parser.parse_args()
    report = validate(args.root.resolve())
    if args.report:
        args.report.parent.mkdir(parents=True, exist_ok=True)
        args.report.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({key: value for key, value in report.items() if key != "files"}, indent=2))
    return 0 if report["status"] == "passed" else 1


if __name__ == "__main__":
    raise SystemExit(main())
