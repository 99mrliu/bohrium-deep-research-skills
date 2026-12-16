#!/usr/bin/env python3
"""Inventory real case materials and bootstrap a source ledger without guessing.

Text materials are read directly. PDFs use pdftotext -layout when that binary is
already available; otherwise they remain explicitly pending for another tool.
No network, third-party Python package, or bibliographic inference is used.
"""
import argparse
import hashlib
import json
import shutil
import subprocess
import sys
import time
from pathlib import Path

TEXT_SUFFIXES = {".txt", ".md", ".json", ".jsonl", ".csv", ".tsv",
                 ".yaml", ".yml", ".html", ".htm", ".xml"}
SKIPPED_RELATIVE = {"task.md", "environment/resources.yaml"}


def write_json(path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value, ensure_ascii=False, indent=2) + "\n",
                    encoding="utf-8")


def sha256(path):
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def load_case(path):
    case = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(case, dict) or not isinstance(case.get("case_id"), str) or not case["case_id"]:
        raise ValueError("case.json must contain a nonempty case_id")
    return case["case_id"]


def inventory(input_dir, case_path, work_dir, pdf_budget_seconds=60.0):
    if pdf_budget_seconds <= 0:
        raise ValueError("pdf_budget_seconds must be positive")
    case_id = load_case(case_path)
    input_dir = input_dir.resolve()
    work_dir = work_dir.resolve()
    if not input_dir.is_dir():
        raise ValueError(f"input directory not found: {input_dir}")
    work_dir.mkdir(parents=True, exist_ok=True)
    extracted_dir = work_dir / "extracted_text"
    pdf_deadline = time.monotonic() + pdf_budget_seconds
    pdf_tool = shutil.which("pdftotext")
    records, warnings = [], []
    candidates = sorted(path for path in input_dir.rglob("*") if path.is_file())
    index = 0
    for path in candidates:
        relative = path.relative_to(input_dir).as_posix()
        if relative in SKIPPED_RELATIVE or any(part.startswith(".") for part in Path(relative).parts):
            continue
        if path.resolve() == case_path.resolve() or work_dir in path.resolve().parents:
            continue
        index += 1
        rid = f"R{index:02d}"
        suffix = path.suffix.lower()
        row = {"record_id": rid, "artifact_file": str(path),
               "relative_path": relative, "media_suffix": suffix,
               "artifact_sha256": None, "status": "pending",
               "text_file": None, "error": None}
        try:
            row["artifact_sha256"] = sha256(path)
            if suffix in TEXT_SUFFIXES:
                path.read_text(encoding="utf-8")
                row.update(status="ready", text_file=str(path))
            elif suffix == ".pdf":
                extracted_dir.mkdir(parents=True, exist_ok=True)
                text_path = extracted_dir / f"{rid}.txt"
                remaining = pdf_deadline - time.monotonic()
                if not pdf_tool:
                    row.update(status="needs_pdf_tool",
                               error="pdftotext unavailable; use an available PDF/OCR tool")
                    warnings.append(f"{rid}: pdftotext unavailable")
                elif remaining <= 0:
                    row.update(status="needs_pdf_tool",
                               error="aggregate PDF extraction budget exhausted; resume with another tool")
                    warnings.append(f"{rid}: aggregate PDF extraction budget exhausted")
                else:
                    try:
                        completed = subprocess.run(
                            [pdf_tool, "-layout", str(path), str(text_path)],
                            capture_output=True, text=True,
                            timeout=max(0.1, min(120.0, remaining)))
                        extracted = (text_path.read_text(encoding="utf-8")
                                     if completed.returncode == 0 and text_path.is_file() else "")
                        if completed.returncode == 0 and extracted.strip():
                            row.update(status="ready", text_file=str(text_path),
                                       extraction="pdftotext -layout")
                        else:
                            row.update(status="needs_pdf_tool",
                                       error=(completed.stderr.strip() or
                                              "PDF produced no usable text; OCR or visual inspection required")[:1000])
                            warnings.append(f"{rid}: PDF extraction needs OCR or manual inspection")
                    except subprocess.TimeoutExpired:
                        row.update(status="needs_pdf_tool",
                                   error="PDF extraction timed out; resume with another tool")
                        warnings.append(f"{rid}: PDF extraction timed out")
            else:
                row.update(status="needs_reader",
                           error="unsupported suffix; inspect with an appropriate reader")
                warnings.append(f"{rid}: no registered UTF-8/PDF reader for {suffix or 'unknown type'}")
        except (OSError, UnicodeError, subprocess.SubprocessError) as exc:
            row.update(status="needs_reader", error=str(exc)[:1000])
            warnings.append(f"{rid}: extraction failed: {exc}")
        records.append(row)
    if not records:
        warnings.append("no candidate material files found")
    content_groups = {}
    for row in records:
        if row["artifact_sha256"]:
            content_groups.setdefault(row["artifact_sha256"], []).append(row["record_id"])
    duplicates = [{"sha256": key, "record_ids": ids}
                  for key, ids in sorted(content_groups.items()) if len(ids) > 1]
    for group in duplicates:
        warnings.append("byte-identical artifacts: " + ", ".join(group["record_ids"]))
    ready = sum(row["status"] == "ready" for row in records)
    report = {
        "case_id": case_id,
        "status": "success" if records and ready == len(records) else "partial",
        "scope": "Physical file inventory only; titles and bibliographic identities require reading.",
        "tools": {"pdftotext": pdf_tool,
                  "aggregate_pdf_budget_seconds": pdf_budget_seconds},
        "counts": {"records": len(records), "ready": ready,
                   "pending": len(records) - ready,
                   "identical_artifact_groups": len(duplicates)},
        "records": records,
        "identical_artifact_groups": duplicates,
        "warnings": warnings,
    }
    draft = {
        "case_id": case_id,
        "question": {}, "search": {"mode": None, "entries": [], "limits": ""},
        "sources": [{"source_id": row["record_id"], "record_aliases": [row["record_id"]],
                     "title": "", "year": None, "doi": None,
                     "text_file": row["text_file"], "artifact_file": row["artifact_file"]}
                    for row in records if row["status"] == "ready"],
        "passages": [], "claims": [],
        "uncertainty": [row["error"] for row in records if row["error"]],
    }
    return report, draft


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input-dir", type=Path, required=True)
    parser.add_argument("--case", type=Path, required=True)
    parser.add_argument("--work-dir", type=Path, required=True)
    parser.add_argument("--pdf-budget-seconds", type=float, default=60.0,
                        help="aggregate wall-clock limit for all pdftotext calls (default: 60)")
    parser.add_argument("--out", type=Path, required=True,
                        help="directory for inventory.json and evidence.draft.json")
    args = parser.parse_args()
    try:
        report, draft = inventory(args.input_dir, args.case, args.work_dir,
                                  args.pdf_budget_seconds)
    except (OSError, UnicodeError, json.JSONDecodeError, ValueError) as exc:
        print(json.dumps({"status": "failed", "error": str(exc)}, ensure_ascii=False))
        return 1
    args.out.mkdir(parents=True, exist_ok=True)
    write_json(args.out / "inventory.json", report)
    write_json(args.out / "evidence.draft.json", draft)
    print(json.dumps({"status": report["status"], "counts": report["counts"],
                      "out": str(args.out)}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
