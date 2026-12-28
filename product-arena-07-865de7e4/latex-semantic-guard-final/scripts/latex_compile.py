#!/usr/bin/env python3
"""Compile a LaTeX project and emit a hash-bound, machine-verifiable text receipt.

Uses an existing Tectonic or latexmk. Never edits source; binary PDFs/PNGs are
runtime artifacts and must not be included in the submitted Skill bundle.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import platform
import re
import shutil
import subprocess
import sys
import time
from pathlib import Path

SCHEMA = "latex-semantic-guard/build-receipt-v1"


def sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def source_tree_sha256(path: Path) -> str:
    if path.is_file():
        return sha256(path)
    digest = hashlib.sha256()
    for item in sorted(p for p in path.rglob("*") if p.is_file() and not p.is_symlink()):
        digest.update(item.relative_to(path).as_posix().encode("utf-8") + b"\0")
        digest.update(bytes.fromhex(sha256(item)))
    return digest.hexdigest()


def state_hashes(root: Path) -> dict:
    return {p.name: sha256(p) for p in sorted(root.iterdir())
            if p.is_file() and p.suffix in {".aux", ".bbl", ".toc", ".lof", ".lot", ".out", ".bcf"}}


def version(executable: str) -> str:
    run = subprocess.run([executable, "--version"], capture_output=True, text=True, timeout=20)
    return (run.stdout or run.stderr).splitlines()[0].strip()


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--project", type=Path, required=True)
    parser.add_argument("--main", default="main.tex")
    parser.add_argument("--work", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--engine", choices=("auto", "tectonic", "latexmk", "pdflatex", "xelatex", "lualatex"), default="auto")
    parser.add_argument("--max-passes", type=int, default=4)
    parser.add_argument("--timeout", type=int, default=180)
    args = parser.parse_args()
    try:
        project, work, output = args.project.resolve(), args.work.resolve(), args.output.resolve()
        single_file = project.is_file()
        if single_file:
            main = project
            project_root = project.parent
            main_name = project.name
        else:
            main = (project / args.main).resolve()
            project_root = project
            main_name = args.main
        if not main.is_file() or not project_root.is_dir():
            raise ValueError("project and main file must exist")
        main.relative_to(project_root)
        for left, right in ((project, work), (project, output), (work, output)):
            if left == right or left in right.parents or right in left.parents:
                raise ValueError("project, work and output must not overlap")
        if not 2 <= args.max_passes <= 8 or args.timeout < 1:
            raise ValueError("max-passes must be 2..8 and timeout positive")
        if args.engine == "auto":
            executable = shutil.which("tectonic") or shutil.which("latexmk")
            engine = "tectonic" if executable and Path(executable).name == "tectonic" else "latexmk"
        elif args.engine in {"pdflatex", "xelatex", "lualatex"}:
            executable = shutil.which("latexmk")
            engine = args.engine
        else:
            executable = shutil.which(args.engine)
            engine = args.engine
        if not executable:
            raise ValueError("No supported LaTeX compiler found")
        work.mkdir(parents=True, exist_ok=True)
        output.mkdir(parents=True, exist_ok=True)
        copied = work / "project"
        build = work / "build"
        for path in (copied, build):
            if path.exists():
                shutil.rmtree(path)
        if single_file:
            copied.mkdir()
            shutil.copyfile(project, copied / main_name)
        else:
            shutil.copytree(project, copied, symlinks=False,
                            ignore=shutil.ignore_patterns(".git", "__pycache__", "node_modules", "venv", ".venv"))
        build.mkdir()
        previous = None
        passes = []
        receipt = {"schema": SCHEMA, "status": "partial", "converged": False,
                   "source_tree_sha256": source_tree_sha256(project), "engine": engine,
                   "engine_executable": executable, "engine_version": version(executable),
                   "platform": platform.platform(), "passes": passes, "pdf_present": False,
                   "undefined_references": [], "undefined_citations": []}
        for number in range(1, args.max_passes + 1):
            if engine == "tectonic":
                command = [executable, main_name, "--outdir", "../build", "--keep-intermediates", "--keep-logs"]
            else:
                flag = {"pdflatex": "-pdf", "latexmk": "-pdf", "xelatex": "-xelatex", "lualatex": "-lualatex"}[engine]
                command = [executable, flag, "-interaction=nonstopmode", "-halt-on-error",
                           "-file-line-error", "-outdir=../build", main_name]
            started = time.monotonic()
            try:
                run = subprocess.run(command, cwd=copied, capture_output=True, text=True,
                                     timeout=args.timeout, env=os.environ.copy())
                code, stdout, stderr = run.returncode, run.stdout, run.stderr
            except subprocess.TimeoutExpired as exc:
                code = 124
                stdout = (exc.stdout or b"").decode("utf-8", errors="replace") if isinstance(exc.stdout, bytes) else (exc.stdout or "")
                stderr = (exc.stderr or b"").decode("utf-8", errors="replace") if isinstance(exc.stderr, bytes) else (exc.stderr or "")
                stderr += "\nCompiler timeout"
            log = build / (Path(main_name).stem + ".log")
            text = log.read_text(encoding="utf-8", errors="replace") if log.is_file() else ""
            undefined_refs = sorted(set(re.findall(r"Reference [`']([^']+)' on page .*? undefined", text)))
            undefined_cites = sorted(set(re.findall(r"Citation [`']([^']+)' on page .*? undefined", text)))
            state = state_hashes(build)
            converged = code == 0 and previous is not None and state == previous
            passes.append({"pass": number, "command": command, "returncode": code,
                           "duration_seconds": round(time.monotonic() - started, 6),
                           "state_converged": converged, "stdout": stdout[-12000:],
                           "stderr": stderr[-12000:], "undefined_references": undefined_refs,
                           "undefined_citations": undefined_cites})
            previous = state
            if code != 0:
                break
            if converged and not undefined_refs and not undefined_cites:
                break
        pdf = build / (Path(main_name).stem + ".pdf")
        receipt.update({"pdf_present": pdf.is_file(), "converged": bool(passes and passes[-1]["state_converged"]),
                        "undefined_references": passes[-1]["undefined_references"] if passes else [],
                        "undefined_citations": passes[-1]["undefined_citations"] if passes else []})
        receipt["status"] = "complete" if (receipt["pdf_present"] and receipt["converged"]
                                             and not receipt["undefined_references"]
                                             and not receipt["undefined_citations"]) else "partial"
        log = build / (Path(main_name).stem + ".log")
        if log.is_file():
            shutil.copyfile(log, output / "build.log.txt")
        for stream in ("stdout", "stderr"):
            (output / f"build_{stream}.txt").write_text(
                "\n\n".join(f"PASS {p['pass']}\n{p[stream]}" for p in passes), encoding="utf-8")
        if pdf.is_file():
            shutil.copyfile(pdf, output / "main.pdf")
        (output / "build_report.json").write_text(json.dumps(receipt, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        (output / "build_receipt.json").write_text(json.dumps(receipt, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        renderer = shutil.which("pdftoppm")
        inspection = output / "preview_inspection.md"
        inspection.write_text("# Preview inspection\n\nRuntime visual inspection record; not a Skill resource.\n", encoding="utf-8")
        if pdf.is_file() and renderer:
            prefix = output / "preview"
            subprocess.run([renderer, "-png", "-f", "1", "-singlefile", str(pdf), str(prefix)],
                           check=True, capture_output=True, timeout=60)
            inspection.write_text("# Preview inspection\n\nFirst page rendered to `preview.png`; inspect formulas, table width and references manually.\n", encoding="utf-8")
        print(json.dumps({"status": receipt["status"], "passes": len(passes),
                          "converged": receipt["converged"], "pdf_present": receipt["pdf_present"]}))
        return 0 if receipt["status"] == "complete" else 3
    except (OSError, ValueError, subprocess.SubprocessError) as exc:
        print(f"latex_compile: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
