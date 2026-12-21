#!/usr/bin/env python3
"""Reproducible LaTeX build loop with log forensics and honest result assembly.

Python 3 standard library plus an existing latexmk or Tectonic installation.
No source edits are performed automatically. PDFs are runtime artifacts, never
required as Skill resources.
"""
from __future__ import annotations

import argparse
import collections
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

TEXT_SUFFIXES = {".tex", ".bib", ".sty", ".cls", ".bst", ".cfg", ".clo", ".def",
                 ".json", ".md", ".txt", ".csv", ".tsv", ".yaml", ".yml", ".ist"}
STATE_SUFFIXES = (".aux", ".bbl", ".toc", ".lof", ".lot", ".out", ".bcf", ".run.xml")


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for block in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def read_text(path: Path) -> str:
    return path.read_text(encoding="utf-8", errors="replace")


def process_text(value) -> str:
    if value is None:
        return ""
    if isinstance(value, bytes):
        return value.decode("utf-8", errors="replace")
    return str(value)


def dump_json(path: Path, value) -> None:
    path.write_text(json.dumps(value, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def within(path: Path, root: Path) -> bool:
    try:
        path.resolve().relative_to(root.resolve())
        return True
    except ValueError:
        return False


def copy_project(source: Path, destination: Path) -> None:
    if destination.exists():
        shutil.rmtree(destination)
    shutil.copytree(source, destination, symlinks=False,
                    ignore=shutil.ignore_patterns(".git", "__pycache__", "node_modules", "venv", ".venv"))


def tool_version(command: str) -> str:
    try:
        run = subprocess.run([command, "--version"], capture_output=True, text=True, timeout=20)
        return (run.stdout or run.stderr).splitlines()[0].strip()
    except (OSError, subprocess.TimeoutExpired, IndexError):
        return "unavailable"


def select_engine(requested: str) -> tuple[str, str] | tuple[None, None]:
    if requested != "auto":
        if requested == "tectonic":
            return ("tectonic", shutil.which("tectonic"))
        if requested in {"pdflatex", "xelatex", "lualatex"}:
            return ("latexmk", shutil.which("latexmk"))
        return (None, None)
    latexmk = shutil.which("latexmk")
    if latexmk:
        return ("latexmk", latexmk)
    tectonic = shutil.which("tectonic")
    if tectonic:
        return ("tectonic", tectonic)
    return (None, None)


def build_command(kind: str, executable: str, engine: str, main: str, build_dir: Path,
                  keep_logs: bool) -> list[str]:
    if kind == "tectonic":
        command = [executable, main, "--outdir", str(build_dir), "--keep-intermediates"]
        if keep_logs:
            command.append("--keep-logs")
        return command
    engine_flag = {"pdflatex": "-pdf", "xelatex": "-xelatex", "lualatex": "-lualatex"}[engine]
    return [executable, engine_flag, "-interaction=nonstopmode", "-halt-on-error",
            "-file-line-error", f"-outdir={build_dir}", main]


def find_log(main_stem: str, build_dir: Path) -> Path | None:
    candidate = build_dir / f"{main_stem}.log"
    if candidate.is_file():
        return candidate
    logs = sorted(build_dir.glob("*.log"), key=lambda p: p.stat().st_mtime, reverse=True)
    return logs[0] if logs else None


def parse_log(log_path: Path | None, project: Path) -> dict:
    if not log_path or not log_path.is_file():
        return {"errors": [], "warnings": [], "rerun_signals": [], "packages": [],
                "document_classes": [], "log": None}
    lines = read_text(log_path).splitlines()
    errors, warnings, reruns, packages, classes = [], [], [], [], []
    last_l_line = None
    file_stack = []
    for index, line in enumerate(lines):
        for token in re.finditer(r"\(([^()\s]+\.(?:tex|sty|cls|def|cfg|clo))?|\)", line):
            if token.group(0) == ")":
                if file_stack:
                    file_stack.pop()
            else:
                file_stack.append(token.group(1))
        location = re.match(r"l\.(\d+)(?:\s+(.*))?", line)
        if location:
            last_l_line = int(location.group(1))
        file_line = re.match(r"^(?:\./)?([^:\n]+\.(?:tex|sty|cls|def|cfg|bib)):(\d+):\s*(.*)$", line)
        if file_line and ("Error" in line or "error" in line or line.startswith("./") or "Undefined" in line):
            errors.append({"file": file_line.group(1), "line": int(file_line.group(2)),
                           "message": file_line.group(3) or line, "log_line": index + 1})
        if line.startswith("!"):
            message = line[1:].strip()
            following = lines[index + 1].strip() if index + 1 < len(lines) else ""
            following_location = next((re.match(r"l\.(\d+)", candidate)
                                       for candidate in lines[index + 1:index + 6]
                                       if re.match(r"l\.(\d+)", candidate)), None)
            error_line = int(following_location.group(1)) if following_location else last_l_line
            current_file = next((name for name in reversed(file_stack) if name), None)
            errors.append({"file": current_file, "line": error_line,
                           "message": message, "context": following, "log_line": index + 1})
        if "LaTeX Error:" in line or re.search(r"Package\s+\S+\s+Error:", line):
            errors.append({"file": None, "line": last_l_line, "message": line.strip(), "log_line": index + 1})
        if "Overfull \\hbox" in line or "Overfull \\vbox" in line or "Underfull \\hbox" in line:
            warnings.append({"kind": "box", "message": line.strip(), "log_line": index + 1})
        if "LaTeX Warning:" in line or "Package" in line and "Warning:" in line:
            warnings.append({"kind": "warning", "message": line.strip(), "log_line": index + 1})
        if re.search(r"Rerun|Label\(s\) may have changed|rerun LaTeX", line, re.I):
            reruns.append({"message": line.strip(), "log_line": index + 1})
        package = re.match(r"Package:\s+(\S+)\s+(.+)", line)
        if package:
            packages.append({"name": package.group(1), "version": package.group(2).strip()})
        doc_class = re.match(r"Document Class:\s+(\S+)\s+(.+)", line)
        if doc_class:
            classes.append({"name": doc_class.group(1), "version": doc_class.group(2).strip()})
    # Deduplicate parser overlaps while retaining log order.
    def unique(items):
        seen, output = set(), []
        for item in items:
            key = json.dumps(item, sort_keys=True, ensure_ascii=False)
            if key not in seen:
                seen.add(key)
                output.append(item)
        return output
    errors, warnings, reruns = unique(errors), unique(warnings), unique(reruns)
    full_text = "\n".join(lines)
    undefined_refs = re.findall(r"Reference [`']([^']+)' on page .*? undefined", full_text)
    undefined_cites = re.findall(r"Citation [`']([^']+)' on page .*? undefined", full_text)
    return {"errors": errors, "warnings": warnings, "rerun_signals": reruns,
            "packages": unique(packages), "document_classes": unique(classes),
            "undefined_references": sorted(set(undefined_refs)),
            "undefined_citations": sorted(set(undefined_cites)), "log": str(log_path)}


def classify(errors: list[dict], parsed: dict) -> list[dict]:
    diagnoses = []
    messages = "\n".join(item["message"] for item in errors)
    rules = [
        ("missing-file", r"File [`']?[^'\n]+[`']? not found|not found\.", "Verify relative path, filename case, required .sty/.cls and template files; install only the documented missing dependency."),
        ("undefined-control-sequence", r"Undefined control sequence", "Inspect the reported macro and package loading order; fix the first definition error before downstream cascades."),
        ("math-mode", r"Missing \$ inserted|Display math should end with \$\$|Extra \}, or forgotten \$", "Check math delimiters, subscripts/superscripts and environment pairing around the reported line."),
        ("environment", r"Environment .* undefined|\\begin\{.*\} ended by|Extra \\end", "Check environment spelling, matching begin/end and the package that defines it."),
        ("font", r"font .* not found|Font .* not loadable|Cannot find font", "Record the requested font and use the specified TeX engine; do not silently substitute a scientific symbol font."),
        ("bibliography", r"Empty .thebibliography.|Citation .* undefined|There were undefined references", "Check cite keys, .bib paths and bibliography tool; rerun only after the citation input is valid."),
        ("generic", r".", "Use the file/line and log context to repair the primary error; later messages may be cascades."),
    ]
    if not errors:
        if parsed.get("undefined_references") or parsed.get("undefined_citations"):
            return [{"kind": "unresolved-cross-reference", "file": None, "line": None,
                     "message": "References or citations remain undefined after a completed engine run.",
                     "action": "Check labels/cite keys and the bibliography pass; do not hard-code printed numbers."}]
        return []
    primary = errors[0]
    for kind, pattern, action in rules:
        if re.search(pattern, messages, re.I):
            item = dict(primary)
            item.update({"kind": kind, "action": action, "cascade_count": max(0, len(errors) - 1)})
            diagnoses.append(item)
            break
    return diagnoses


def state_hashes(build_dir: Path) -> dict[str, str]:
    result = {}
    for suffix in STATE_SUFFIXES:
        for path in sorted(build_dir.glob(f"*{suffix}")):
            if path.is_file():
                result[path.name] = sha256(path)
    return result


def source_inventory(project: Path) -> list[dict]:
    inventory = []
    for path in sorted(project.rglob("*")):
        if path.is_file() and not path.is_symlink() and path.suffix.lower() in TEXT_SUFFIXES:
            inventory.append({"path": str(path.relative_to(project)), "sha256": sha256(path),
                              "bytes": path.stat().st_size})
    return inventory


def contract_fields(contract) -> list[str]:
    if isinstance(contract, dict):
        return [str(key) for key in contract]
    fields = []
    if isinstance(contract, list):
        for item in contract:
            if isinstance(item, str):
                fields.append(item)
            elif isinstance(item, dict):
                field = item.get("field", item.get("name", item.get("key")))
                if field:
                    fields.append(str(field))
    return fields


def report_markdown(report: dict) -> str:
    lines = ["# Reproducible LaTeX build report", "", f"Status: **{report['status']}**", "",
             f"Engine: `{report.get('engine') or 'PENDING'}`; passes executed: {len(report['passes'])}; converged: `{report['converged']}`.", "",
             "## Commands and outcomes", ""]
    for item in report["passes"]:
        lines.append(f"- Pass {item['pass']}: return code `{item['returncode']}`, {item['duration_seconds']:.3f} s; command: `{' '.join(item['command'])}`.")
    lines += ["", "## Primary diagnoses", ""]
    if not report["diagnoses"]:
        lines.append("No build error diagnosis. Scientific correctness and visual layout still require review.")
    for item in report["diagnoses"]:
        lines.append(f"- `{item['kind']}` at `{item.get('file') or 'PENDING'}:{item.get('line') or 'PENDING'}`: {item['message']} Action: {item['action']}")
    lines += ["", "## Warnings and convergence", ""]
    lines.append(f"- Last-pass warnings: {len(report['warnings'])}")
    lines.append(f"- Undefined references: {', '.join(report['undefined_references']) or 'none'}")
    lines.append(f"- Undefined citations: {', '.join(report['undefined_citations']) or 'none'}")
    lines.append(f"- PDF present: `{report['pdf_present']}`")
    lines += ["", "## Scope", "", report["note"] or "No additional note.",
              "A successful build does not establish scientific correctness. Inspect the rendered artifact and preserve the editable source.", ""]
    return "\n".join(lines)


def write_outputs(output: Path, case: dict, report: dict, environment: dict, note: str) -> None:
    fields = contract_fields(case.get("output_contract", {}))
    uncertainty = []
    if report["status"] != "complete":
        uncertainty.extend(item["message"] for item in report["diagnoses"])
        if not report["diagnoses"]:
            uncertainty.append("Build did not meet all completion conditions")
    if report["warnings"]:
        uncertainty.append(f"{len(report['warnings'])} TeX warning(s) require visual/layout review")
    uncertainty.append("Compilation does not verify scientific claims")
    changes = [{"action": "build", "pass": item["pass"], "returncode": item["returncode"],
                "state_converged": item["state_converged"]} for item in report["passes"]]
    sources = environment["source_inventory"]
    result = {"case_id": case.get("case_id", "PENDING")}
    for field in fields:
        if field != "case_id":
            result[field] = "PENDING"
    aliases = {
        "deliverable": "main.tex", "main_result": "main.tex", "target": "main.tex",
        "pdf": "main.pdf" if report["pdf_present"] else "PENDING",
        "preview": "main.pdf" if report["pdf_present"] else "PENDING",
        "build_report": "build_report.md", "build_log": "build.log",
        "sources": sources, "source_map": sources, "evidence_map": sources,
        "change_log": changes, "changes": changes, "change_records": changes,
        "uncertainty": uncertainty, "limitations": uncertainty, "status": report["status"],
        "build": {"engine": report.get("engine"), "converged": report["converged"],
                  "passes": len(report["passes"]), "pdf_present": report["pdf_present"]},
    }
    for field, value in aliases.items():
        if field in result:
            result[field] = value
    result.update({"status": report["status"], "deliverable": "main.tex",
                   "pdf": aliases["pdf"], "sources": sources, "uncertainty": uncertainty,
                   "change_records": changes, "build": aliases["build"], "note": note})
    dump_json(output / "result.json", result)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--project", type=Path, required=True)
    parser.add_argument("--main", required=True, help="Main .tex path relative to project")
    parser.add_argument("--case", type=Path, required=True)
    parser.add_argument("--work", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--engine", default="auto", choices=["auto", "pdflatex", "xelatex", "lualatex", "tectonic"])
    parser.add_argument("--tectonic-bin", help="Explicit Tectonic path for local reproduction")
    parser.add_argument("--max-passes", type=int, default=4)
    parser.add_argument("--timeout", type=int, default=180, help="Timeout per engine invocation in seconds")
    parser.add_argument("--note", default="")
    args = parser.parse_args()
    try:
        args.project = args.project.resolve()
        args.case = args.case.resolve()
        args.work = args.work.resolve()
        args.output = args.output.resolve()
        named_paths = (("project", args.project), ("work", args.work), ("output", args.output))
        for index, (left_name, left) in enumerate(named_paths):
            for right_name, right in named_paths[index + 1:]:
                if within(left, right) or within(right, left):
                    raise ValueError(f"--{left_name} and --{right_name} must not overlap")
        if not args.project.is_dir() or not args.case.is_file():
            raise ValueError("Project directory or case.json is missing")
        if not (args.project / args.main).is_file() or not within(args.project / args.main, args.project):
            raise ValueError("Main file must exist inside project")
        if not 1 <= args.max_passes <= 8 or args.timeout < 1:
            raise ValueError("max-passes must be 1..8 and timeout positive")
        case = json.loads(read_text(args.case))
        args.work.mkdir(parents=True, exist_ok=True)
        args.output.mkdir(parents=True, exist_ok=True)
        for generated in ("main.pdf", "build.log", "build_stdout.txt", "build_stderr.txt"):
            (args.output / generated).unlink(missing_ok=True)
        work_project = args.work / "project"
        build_dir = args.work / "build"
        copy_project(args.project, work_project)
        if build_dir.exists():
            shutil.rmtree(build_dir)
        build_dir.mkdir(parents=True, exist_ok=True)
        kind, executable = select_engine(args.engine)
        if args.tectonic_bin:
            kind, executable = "tectonic", args.tectonic_bin
        if executable and not Path(executable).is_file() and not shutil.which(str(executable)):
            executable = None
        engine_name = "tectonic" if kind == "tectonic" else ("pdflatex" if args.engine == "auto" else args.engine)
        environment = {"platform": platform.platform(), "python": sys.version.split()[0],
                       "engine_kind": kind, "engine_executable": executable,
                       "engine_version": tool_version(executable) if executable else "unavailable",
                       "source_inventory": source_inventory(work_project)}
        dump_json(args.output / "environment.json", environment)
        report = {"status": "partial", "engine": engine_name if executable else None,
                  "passes": [], "diagnoses": [], "warnings": [], "undefined_references": [],
                  "undefined_citations": [], "converged": False, "pdf_present": False, "note": args.note}
        if not executable:
            report["diagnoses"] = [{"kind": "compiler-unavailable", "file": None, "line": None,
                                     "message": "No requested LaTeX compiler was found.",
                                     "action": "Install/use the runtime's declared TeX engine; do not claim a PDF was built."}]
        previous_state = None
        last_parsed = {"warnings": [], "undefined_references": [], "undefined_citations": []}
        for pass_number in range(1, args.max_passes + 1):
            if not executable:
                break
            relative_build_dir = Path(os.path.relpath(build_dir, work_project))
            command = build_command(kind, executable, engine_name, args.main, relative_build_dir, True)
            started = time.monotonic()
            try:
                run = subprocess.run(command, cwd=work_project, capture_output=True, text=True,
                                     timeout=args.timeout, env=os.environ.copy())
                returncode, stdout, stderr = run.returncode, run.stdout, run.stderr
            except subprocess.TimeoutExpired as exc:
                returncode = 124
                stdout = process_text(exc.stdout)
                stderr = process_text(exc.stderr) + "\nCompiler timeout"
            log_path = find_log(Path(args.main).stem, build_dir)
            parsed = parse_log(log_path, work_project)
            last_parsed = parsed
            state = state_hashes(build_dir)
            converged = returncode == 0 and previous_state is not None and state == previous_state
            record = {"pass": pass_number, "command": command, "returncode": returncode,
                      "duration_seconds": time.monotonic() - started, "state_converged": converged,
                      "stdout": stdout[-12000:], "stderr": stderr[-12000:],
                      "error_count": len(parsed["errors"]), "warning_count": len(parsed["warnings"]),
                      "rerun_signal_count": len(parsed["rerun_signals"])}
            report["passes"].append(record)
            previous_state = state
            if returncode != 0:
                report["diagnoses"] = classify(parsed["errors"], parsed)
                if not report["diagnoses"]:
                    report["diagnoses"] = [{"kind": "engine-failure", "file": None, "line": None,
                                             "message": (stderr or stdout or "Compiler failed without a parsed error")[-1000:],
                                             "action": "Inspect the complete retained log and engine environment."}]
                break
            unresolved = parsed.get("undefined_references") or parsed.get("undefined_citations")
            if converged and not unresolved:
                report["converged"] = True
                break
            if pass_number == args.max_passes:
                report["converged"] = converged
        if log_path := find_log(Path(args.main).stem, build_dir):
            shutil.copyfile(log_path, args.output / "build.log")
        for stream in ("stdout", "stderr"):
            text = "\n\n".join(f"PASS {p['pass']}\n{p[stream]}" for p in report["passes"])
            (args.output / f"build_{stream}.txt").write_text(text, encoding="utf-8")
        pdf = build_dir / f"{Path(args.main).stem}.pdf"
        report["pdf_present"] = pdf.is_file()
        report["warnings"] = last_parsed.get("warnings", [])
        report["undefined_references"] = last_parsed.get("undefined_references", [])
        report["undefined_citations"] = last_parsed.get("undefined_citations", [])
        if report["pdf_present"]:
            shutil.copyfile(pdf, args.output / "main.pdf")
        if (executable and report["passes"] and report["passes"][-1]["returncode"] == 0
                and report["pdf_present"] and report["converged"]
                and not report["undefined_references"] and not report["undefined_citations"]):
            report["status"] = "complete"
        if report["status"] != "complete" and not report["diagnoses"]:
            report["diagnoses"] = classify(last_parsed.get("errors", []), last_parsed)
        # Preserve editable source, including all runtime text dependencies.
        delivered_project = args.output / "project"
        copy_project(work_project, delivered_project)
        shutil.copyfile(work_project / args.main, args.output / "main.tex")
        environment["packages"] = last_parsed.get("packages", [])
        environment["document_classes"] = last_parsed.get("document_classes", [])
        dump_json(args.output / "environment.json", environment)
        dump_json(args.output / "build_report.json", report)
        (args.output / "build_report.md").write_text(report_markdown(report), encoding="utf-8")
        write_outputs(args.output, case, report, environment, args.note)
        print(json.dumps({"status": report["status"], "passes": len(report["passes"]),
                          "converged": report["converged"], "pdf_present": report["pdf_present"],
                          "diagnoses": len(report["diagnoses"])}, ensure_ascii=False))
        return 0 if report["status"] == "complete" else 3
    except (OSError, ValueError, json.JSONDecodeError) as exc:
        print(f"tex_build: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
