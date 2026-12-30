#!/usr/bin/env python3
"""Compile a LaTeX project and emit hash-bound, machine-verifiable text evidence.

Uses an existing Tectonic or latexmk. Never edits source. Binary PDF/PNG files are
runtime artifacts and must not be included in the submitted text-only Skill bundle.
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

SCHEMA = "latex-semantic-guard/build-receipt-v2"
REPORT_SCHEMA = "latex-semantic-guard/build-report-v1"
IGNORED_DIRS = {".git", "__pycache__", "node_modules", "venv", ".venv", "build", "out"}


def sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def source_tree_sha256(path: Path) -> str:
    if path.is_file():
        return sha256(path)
    digest = hashlib.sha256()
    for item in sorted(p for p in path.rglob("*") if p.is_file() and not p.is_symlink()
                       and not any(part in IGNORED_DIRS for part in p.relative_to(path).parts)):
        digest.update(item.relative_to(path).as_posix().encode("utf-8") + b"\0")
        digest.update(bytes.fromhex(sha256(item)))
    return digest.hexdigest()


def state_hashes(root: Path) -> dict:
    result = {}
    suffixes = {".aux", ".bbl", ".toc", ".lof", ".lot", ".out", ".bcf", ".run.xml"}
    for path in sorted(root.rglob("*")):
        if path.is_file() and path.suffix in suffixes:
            result[path.relative_to(root).as_posix()] = sha256(path)
    return result


def run_version(executable: str) -> str:
    try:
        run = subprocess.run([executable, "--version"], capture_output=True, text=True, timeout=20)
        return (run.stdout or run.stderr).splitlines()[0].strip()
    except (OSError, subprocess.SubprocessError):
        return "PENDING"


def renderer_version(executable: str) -> str:
    try:
        run = subprocess.run([executable, "-v"], capture_output=True, text=True, timeout=20)
        return (run.stdout or run.stderr).splitlines()[0].strip()
    except (OSError, subprocess.SubprocessError, IndexError):
        return "PENDING"


def find_build_file(build: Path, stem: str, suffix: str) -> Path | None:
    direct = build / f"{stem}{suffix}"
    if direct.is_file():
        return direct
    matches = sorted(build.rglob(f"{stem}{suffix}"))
    return matches[0] if matches else None


def parse_diagnostics(log: str) -> dict:
    errors, warnings = [], []
    lines = log.splitlines()
    current_tex = "PENDING"
    for index, line in enumerate(lines):
        stripped = line.strip()
        opened_tex = re.match(r"\(([^()]+\.tex)\s*$", stripped)
        if opened_tex:
            current_tex = opened_tex.group(1)
        file_line = re.match(r"(.+?):(\d+):\s*(.*)$", stripped)
        if file_line and (stripped.startswith(("./", "/")) or ".tex:" in stripped):
            errors.append({"file": file_line.group(1), "line": int(file_line.group(2)),
                           "message": file_line.group(3), "raw": stripped})
        elif stripped.startswith("!"):
            context = lines[index + 1].strip() if index + 1 < len(lines) else ""
            location = re.match(r"l\.(\d+)\s*(.*)", context)
            errors.append({"file": "PENDING", "line": "PENDING",
                           "message": stripped[1:].strip(), "raw": stripped,
                           "context": context})
            if location:
                errors[-1].update({"file": current_tex, "line": int(location.group(1)),
                                   "source": location.group(2).strip()})
        elif re.search(r"(?:LaTeX|Package|Class) .*Error|Undefined control sequence|Emergency stop|Fatal error", stripped):
            errors.append({"file": "PENDING", "line": "PENDING",
                           "message": stripped, "raw": stripped})
        elif re.search(r"Overfull|Underfull|Warning.*undefined|There were undefined", stripped):
            warnings.append(stripped)
    unique, seen = [], set()
    for item in errors:
        key = (item["file"], item["line"], item["message"])
        if key not in seen:
            seen.add(key)
            unique.append(item)
    return {"errors": unique, "warnings": warnings,
            "root_cause": unique[0] if unique else None,
            "cascade_error_count": max(0, len(unique) - 1)}


def dependency_inventory(project: Path) -> list[dict]:
    classes, packages = set(), set()
    for path in project.rglob("*.tex"):
        if path.is_symlink():
            continue
        text = path.read_text(encoding="utf-8", errors="replace")
        classes.update(re.findall(r"\\documentclass(?:\[[^\]]*\])?\s*\{([^}]+)\}", text))
        packages.update(re.findall(r"\\(?:usepackage|RequirePackage)(?:\[[^\]]*\])?\s*\{([^}]+)\}", text))
    named = [(name, ".cls") for group in classes for name in group.split(",") if name.strip()]
    named += [(name, ".sty") for group in packages for name in group.split(",") if name.strip()]
    inventory = []
    kpsewhich = shutil.which("kpsewhich")
    for raw_name, suffix in sorted(set(named)):
        name = raw_name.strip()
        filename = name + suffix
        local = list(project.rglob(filename))
        resolved = local[0] if local else None
        if resolved is None and kpsewhich:
            run = subprocess.run([kpsewhich, filename], capture_output=True, text=True, timeout=10)
            candidate = run.stdout.strip()
            resolved = Path(candidate) if candidate else None
        item = {"name": name, "file": filename,
                "resolution": "local" if local else "system" if resolved else "bundled-or-unresolved",
                "path": str(resolved) if resolved else "PENDING"}
        if resolved and resolved.is_file():
            item["sha256"] = sha256(resolved)
            try:
                provides = re.search(r"\\Provides(?:Class|Package)\s*\{[^}]*\}\s*\[([^]]*)\]",
                                     resolved.read_text(encoding="utf-8", errors="replace"))
                item["version"] = provides.group(1) if provides else "PENDING"
            except OSError:
                item["version"] = "PENDING"
        inventory.append(item)
    return inventory


def preflight_project(project: Path, main: Path, required_commands: list[str],
                      expected_class: str | None) -> dict:
    errors, checks = [], []
    text = main.read_text(encoding="utf-8", errors="replace")
    for command in required_commands:
        present = re.search(re.escape(command) + r"\s*\{", text) is not None
        checks.append({"kind": "required_command", "value": command, "present": present})
        if not present:
            errors.append({"kind": "required_command", "message": f"Missing required command: {command}",
                           "file": main.name, "line": "PENDING"})
    classes = re.findall(r"\\documentclass(?:\[[^\]]*\])?\s*\{([^}]+)\}", text)
    if expected_class:
        present = expected_class in classes
        checks.append({"kind": "expected_class", "value": expected_class, "present": present})
        if not present:
            errors.append({"kind": "expected_class",
                           "message": f"Expected document class {expected_class}, found {classes or 'none'}",
                           "file": main.name, "line": "PENDING"})
    dependencies = []
    for source in sorted(project.rglob("*.tex")):
        if source.is_symlink():
            continue
        source_text = source.read_text(encoding="utf-8", errors="replace")
        for match in re.finditer(r"\\(input|include|bibliography|addbibresource|includegraphics)(?:\[[^\]]*\])?\s*\{([^}]+)\}", source_text):
            command, raw_value = match.group(1), match.group(2).strip()
            values = ([part.strip() for part in raw_value.split(",") if part.strip()]
                      if command == "bibliography" else [raw_value])
            for value in values:
                if command in {"input", "include"}:
                    candidates = [value, value + ".tex"]
                elif command == "bibliography":
                    candidates = ([value] if Path(value).suffix.lower() in {".bib", ".bbl"}
                                  else [value + ".bib", value + ".bbl"])
                elif command == "addbibresource":
                    candidates = [value, value + ".bib"]
                else:
                    candidates = [value]
                    if not Path(value).suffix:
                        candidates += [value + extension for extension in
                                       (".pdf", ".png", ".jpg", ".jpeg", ".eps",
                                        ".PDF", ".PNG", ".JPG", ".JPEG", ".EPS")]
                found = None
                for candidate in candidates:
                    for base in (source.parent, project):
                        path = (base / candidate).resolve()
                        try:
                            path.relative_to(project.resolve())
                        except ValueError:
                            continue
                        if path.is_file():
                            found = path
                            break
                    if found:
                        break
                item = {"command": command, "value": value,
                        "file": source.relative_to(project).as_posix(), "resolved": found is not None}
                dependencies.append(item)
                if not found:
                    errors.append({"kind": "missing_dependency", "command": command,
                                   "message": f"Unresolved {command}: {value}",
                                   "file": item["file"], "line": "PENDING"})
    return {"errors": errors, "checks": checks, "dependencies": dependencies,
            "status": "passed" if not errors else "failed"}


def write_failure(output: Path, message: str, source_hash: str, engine: str) -> None:
    output.mkdir(parents=True, exist_ok=True)
    receipt = {"schema": SCHEMA, "status": "partial", "converged": False,
               "source_tree_sha256": source_hash, "engine": engine,
               "engine_version": "PENDING", "platform": platform.platform(),
               "passes": [], "pdf_present": False, "undefined_references": [],
               "undefined_citations": [], "artifact_sha256": {}, "error": message}
    report = {"schema": REPORT_SCHEMA, "receipt_file": "build_receipt.json",
              "status": "partial", "source_tree_sha256": source_hash,
              "engine": engine, "diagnostics": {"errors": [{"message": message}],
              "warnings": [], "root_cause": {"message": message}, "cascade_error_count": 0}}
    (output / "build_report.json").write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    hashes = {"build_report.json": sha256(output / "build_report.json")}
    receipt["artifact_sha256"] = hashes
    (output / "build_receipt.json").write_text(json.dumps(receipt, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    (output / "build_report.md").write_text("# LaTeX build report\n\nStatus: **partial**\n\n" + message + "\n", encoding="utf-8")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--project", type=Path, required=True)
    parser.add_argument("--main", default="main.tex")
    parser.add_argument("--work", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--engine", choices=("auto", "tectonic", "latexmk", "pdflatex", "xelatex", "lualatex"), default="auto")
    parser.add_argument("--max-passes", type=int, default=4)
    parser.add_argument("--timeout", type=int, default=180)
    parser.add_argument("--require-command", action="append", default=[],
                        help="Required template command such as \\title; may be repeated")
    parser.add_argument("--expected-class", default="", help="Expected document class without braces")
    parser.add_argument("--inspection-note", default="",
                        help="Observed visual inspection note to bind into the receipt")
    args = parser.parse_args()
    output = args.output.resolve()
    source_hash = "PENDING"
    selected_engine = args.engine
    try:
        project, work = args.project.resolve(), args.work.resolve()
        source_hash = source_tree_sha256(project)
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
            selected_engine = "tectonic" if executable and Path(executable).name == "tectonic" else "latexmk"
        elif args.engine in {"pdflatex", "xelatex", "lualatex"}:
            executable = shutil.which("latexmk")
            selected_engine = args.engine
        else:
            executable = shutil.which(args.engine)
            selected_engine = args.engine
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
                            ignore=shutil.ignore_patterns(*IGNORED_DIRS))
        build.mkdir()
        preflight = preflight_project(copied, copied / main_name, args.require_command,
                                      args.expected_class or None)
        previous = None
        passes = []
        diagnostics = {"errors": [], "warnings": [], "root_cause": None, "cascade_error_count": 0}
        for number in range(1, args.max_passes + 1):
            if selected_engine == "tectonic":
                command = [executable, main_name, "--outdir", "../build", "--keep-intermediates", "--keep-logs"]
            else:
                flag = {"pdflatex": "-pdf", "latexmk": "-pdf", "xelatex": "-xelatex", "lualatex": "-lualatex"}[selected_engine]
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
            log_path = find_build_file(build, Path(main_name).stem, ".log")
            log = log_path.read_text(encoding="utf-8", errors="replace") if log_path else ""
            current_diagnostics = parse_diagnostics(log)
            diagnostics["errors"].extend(current_diagnostics["errors"])
            diagnostics["warnings"].extend(current_diagnostics["warnings"])
            undefined_refs = sorted(set(re.findall(r"Reference [`']([^']+)' on page .*? undefined", log)))
            undefined_cites = sorted(set(re.findall(r"Citation [`']([^']+)' on page .*? undefined", log)))
            state = state_hashes(build)
            converged = code == 0 and previous is not None and state == previous
            passes.append({"pass": number, "command": command, "returncode": code,
                           "duration_seconds": round(time.monotonic() - started, 6),
                           "state_converged": converged, "state_sha256": state,
                           "stdout": stdout[-16000:], "stderr": stderr[-16000:],
                           "undefined_references": undefined_refs,
                           "undefined_citations": undefined_cites,
                           "diagnostics": current_diagnostics})
            previous = state
            if code != 0:
                break
            if converged and not undefined_refs and not undefined_cites:
                break
        diagnostics["root_cause"] = diagnostics["errors"][0] if diagnostics["errors"] else None
        diagnostics["cascade_error_count"] = max(0, len(diagnostics["errors"]) - 1)
        pdf = find_build_file(build, Path(main_name).stem, ".pdf")
        log_path = find_build_file(build, Path(main_name).stem, ".log")
        final_refs = passes[-1]["undefined_references"] if passes else []
        final_cites = passes[-1]["undefined_citations"] if passes else []
        converged = bool(passes and passes[-1]["state_converged"] and passes[-1]["returncode"] == 0)
        fatal = bool(diagnostics["errors"])
        complete = bool(pdf and converged and len(passes) >= 2 and not final_refs and
                        not final_cites and not fatal and preflight["status"] == "passed")
        receipt = {"schema": SCHEMA, "status": "complete" if complete else "partial",
                   "converged": converged, "source_tree_sha256": source_hash,
                   "engine": selected_engine, "engine_executable": executable,
                   "engine_version": run_version(executable), "platform": platform.platform(),
                   "main": main_name, "passes": passes, "pdf_present": bool(pdf),
                   "undefined_references": final_refs, "undefined_citations": final_cites,
                   "fatal_diagnostics": fatal, "artifact_sha256": {}}
        receipt["preflight"] = preflight
        if log_path and log_path.is_file():
            shutil.copyfile(log_path, output / "build.log.txt")
        for stream in ("stdout", "stderr"):
            (output / f"build_{stream}.txt").write_text(
                "\n\n".join(f"PASS {p['pass']}\n{p[stream]}" for p in passes), encoding="utf-8")
        if pdf and pdf.is_file():
            shutil.copyfile(pdf, output / "main.pdf")
        environment = {"schema": "latex-semantic-guard/environment-v1",
                       "engine": selected_engine, "engine_executable": executable,
                       "engine_version": receipt["engine_version"], "platform": platform.platform(),
                       "python": platform.python_version(), "main": main_name,
                       "source_tree_sha256": source_hash,
                       "dependencies": dependency_inventory(copied),
                       "renderer": shutil.which("pdftoppm") or "PENDING",
                       "renderer_version": renderer_version(shutil.which("pdftoppm")) if shutil.which("pdftoppm") else "PENDING"}
        (output / "environment.json").write_text(json.dumps(environment, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        (output / "diagnostics.json").write_text(json.dumps(diagnostics, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        report = {"schema": REPORT_SCHEMA, "receipt_file": "build_receipt.json",
                  "status": receipt["status"], "source_tree_sha256": source_hash,
                  "engine": selected_engine, "engine_version": receipt["engine_version"],
                  "passes": len(passes), "converged": converged,
                  "diagnostics": diagnostics, "preflight": preflight,
                  "environment_file": "environment.json"}
        (output / "build_report.json").write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        renderer = shutil.which("pdftoppm")
        inspection = output / "preview_inspection.md"
        inspection.write_text("# Preview inspection\n\n" +
                              (args.inspection_note or "Runtime visual inspection pending; not a Skill resource.") + "\n",
                              encoding="utf-8")
        if pdf and pdf.is_file() and renderer:
            prefix = output / "preview"
            try:
                subprocess.run([renderer, "-png", "-f", "1", "-singlefile", str(pdf), str(prefix)],
                               check=True, capture_output=True, timeout=60)
                inspection.write_text("# Preview inspection\n\n" +
                                      (args.inspection_note or "First page rendered to `preview.png`; inspect formulas, table width and references manually.") + "\n",
                                      encoding="utf-8")
            except (OSError, subprocess.SubprocessError) as exc:
                inspection.write_text(f"# Preview inspection\n\nRenderer failed: {exc}\n", encoding="utf-8")
        report_md = ["# LaTeX build report", "", f"Status: **{receipt['status']}**", "",
                     f"Engine: `{receipt['engine_version']}`", f"Passes: {len(passes)}",
                     f"Converged: `{converged}`", f"Source SHA-256: `{source_hash}`", "",
                     "## Diagnostics", ""]
        if diagnostics["root_cause"]:
            report_md.append(f"Root cause: `{diagnostics['root_cause'].get('file', 'PENDING')}:{diagnostics['root_cause'].get('line', 'PENDING')}` — {diagnostics['root_cause'].get('message', '')}")
        else:
            report_md.append("No fatal diagnostic parsed from the final available log.")
        report_md += ["", "## Review", "", "Inspect `main.pdf`/`preview.png` for formulas, table width, numbering, citations and template metadata. Compilation does not prove scientific correctness.", ""]
        (output / "build_report.md").write_text("\n".join(report_md), encoding="utf-8")
        hash_names = ["build_report.json", "build.log.txt", "build_stdout.txt", "build_stderr.txt",
                      "environment.json", "diagnostics.json", "build_report.md", "preview_inspection.md"]
        if (output / "main.pdf").is_file():
            hash_names.append("main.pdf")
        if (output / "preview.png").is_file():
            hash_names.append("preview.png")
        receipt["artifact_sha256"] = {name: sha256(output / name) for name in hash_names
                                      if (output / name).is_file()}
        (output / "build_receipt.json").write_text(json.dumps(receipt, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        print(json.dumps({"status": receipt["status"], "passes": len(passes),
                          "converged": converged, "pdf_present": receipt["pdf_present"],
                          "diagnostics": len(diagnostics["errors"])}))
        return 0 if complete else 3
    except (OSError, ValueError, subprocess.SubprocessError) as exc:
        write_failure(output, str(exc), source_hash, selected_engine)
        print(f"latex_compile: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
